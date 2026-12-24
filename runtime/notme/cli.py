"""CLI entrypoint for `notme-agent` (worker daemon, web UI, KB indexer, digest, secrets)."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import getpass
import json
import logging
import os
from pathlib import Path
import random
import signal
import sys
import time
from typing import Any, Iterator

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

import pyotp
import uvicorn

from .adapters import PostizCredentialLoader, build_adapter
from .adapters.base import sanitize_error_text
from .config import NotMeConfig, load_config
from .db import NotMeDB
from .guardrails import GuardrailEngine
from .healthcheck import dispatch_health_alert, evaluate_monitoring_health
from .knowledge import KnowledgeIndexer, KnowledgeRetriever
from .llm import LLMRouter
from .models import RuntimeMode
from .notifications import EmailDigestNotifier, SignalAlertNotifier
from .triage import TriageEngine
from .web import create_web_app
from .web.auth import generate_token, hash_password, sha256_token

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
# Avoid leaking query-string credentials (e.g. Meta Graph ?access_token=...) into system logs
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger("notme.cli")


def _build_runtime(cfg: NotMeConfig) -> dict[str, Any]:
    standard = cfg.resolve_standard()
    db = NotMeDB(cfg.runtime.db_path)
    guardrails = GuardrailEngine(cfg, standard)
    sig_notifier = SignalAlertNotifier(cfg)
    llm = LLMRouter(cfg.llm, db, on_failover=sig_notifier.send_llm_failover_alert)
    retriever = KnowledgeRetriever(db, cfg.knowledge_sources)
    triage = TriageEngine(cfg, db, guardrails, llm, retriever)
    postiz = PostizCredentialLoader()
    adapters = {}
    for acc in cfg.accounts:
        if acc.enabled:
            adapters[acc.id] = build_adapter(
                acc,
                db,
                standard,
                postiz=postiz,
                runtime_settings=cfg.runtime,
            )
    return {
        "standard": standard,
        "db": db,
        "guardrails": guardrails,
        "llm": llm,
        "retriever": retriever,
        "triage": triage,
        "signal": sig_notifier,
        "adapters": adapters,
    }


def poll_lock_path(db_path: str) -> Path | None:
    """Return the exclusive poll lock file path beside the SQLite database."""
    raw = (db_path or "").strip()
    if not raw or raw == ":memory:" or raw.startswith("file::memory:"):
        return None
    return Path(raw).with_suffix(".poll.lock")


@contextmanager
def acquire_poll_lock(db_path: str, *, wait_timeout: float = 0.0) -> Iterator[bool]:
    """Acquire an OS-level exclusive `flock` preventing concurrent poll cycles.

    Automatically released by the OS kernel even on abrupt crashes (no stale locks).
    Yields True if the lock is held (or locking is not applicable, e.g. `:memory:`),
    or False if another `notme-agent` process holds the lock past `wait_timeout`.
    """
    lock_file = poll_lock_path(db_path)
    if lock_file is None or fcntl is None:
        yield True
        return

    lock_file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o600)
    acquired = False
    deadline = time.monotonic() + max(0.0, wait_timeout)
    logged_wait = False
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    break
                if not logged_wait:
                    log.info("Another poll cycle is running (%s); waiting for lock...", lock_file)
                    logged_wait = True
                time.sleep(0.25)
        if acquired:
            os.ftruncate(fd, 0)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        yield acquired
    finally:
        if acquired:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        try:
            os.close(fd)
        except OSError:
            pass


def run_poll_once(
    cfg: NotMeConfig,
    rt: dict[str, Any],
    *,
    account_filter: str = "",
    lock_wait_timeout: float = 0.0,
    force: bool = False,
) -> dict[str, Any]:
    with acquire_poll_lock(cfg.runtime.db_path, wait_timeout=lock_wait_timeout) as acquired:
        if not acquired:
            log.warning("Skipping poll cycle: another notme-agent poll is already active")
            return {"_locked": True, "message": "Another poll cycle is already running"}

        results: dict[str, Any] = {}
        db: NotMeDB = rt["db"]
        triage: TriageEngine = rt["triage"]
        sig_notifier: SignalAlertNotifier = rt["signal"]
        adapters = rt["adapters"]
        mode = db.get_runtime_mode(cfg.runtime.mode)

        for acc in cfg.accounts:
            if not acc.enabled or acc.id not in adapters:
                continue
            if account_filter and acc.id != account_filter and acc.group != account_filter:
                continue
            ad = adapters[acc.id]
            try:
                msgs = ad.poll_forced() if force and hasattr(ad, "poll_forced") else ad.poll()
                if getattr(ad, "last_poll_skipped", False) and not getattr(ad, "last_error", ""):
                    reason = str(getattr(ad, "last_skip_reason", "") or "paced")
                    results[acc.id] = {"skipped": True, "reason": reason}
                    log.debug("Skipped %s (%s): %s", acc.id, acc.platform, reason)
                    continue
                processed = 0
                for msg in msgs:
                    res = triage.process_message(
                        msg,
                        acc,
                        adapter=ad,
                        signal_notifier=sig_notifier,
                    )
                    if not res.get("skipped"):
                        processed += 1
                        # Human-like jitter only when actively sending in live mode
                        if mode == RuntimeMode.LIVE and res.get("status") == "sent_auto":
                            delay = random.uniform(
                                cfg.runtime.reply_delay_min_seconds,
                                cfg.runtime.reply_delay_max_seconds,
                            )
                            time.sleep(min(delay, 30.0))
                if getattr(ad, "last_error", ""):
                    err_text = sanitize_error_text(ad.last_error)
                    db.record_account_poll(acc.id, ok=False, error=err_text)
                    results[acc.id] = {"fetched": len(msgs), "processed": processed, "error": err_text}
                    log.warning(
                        "Polled %s (%s) with error: %s (fetched=%d processed=%d)",
                        acc.id,
                        acc.platform,
                        err_text,
                        len(msgs),
                        processed,
                    )
                else:
                    db.record_account_poll(acc.id, ok=True)
                    results[acc.id] = {"fetched": len(msgs), "processed": processed}
                    log.info("Polled %s (%s): fetched=%d processed=%d", acc.id, acc.platform, len(msgs), processed)
            except Exception as exc:
                err_text = sanitize_error_text(str(exc))
                db.record_account_poll(acc.id, ok=False, error=err_text)
                log.exception("Poll failed for account %s", acc.id)
                results[acc.id] = {"error": err_text}
        return results


def cmd_poll_once(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    rt = _build_runtime(cfg)
    try:
        wait_timeout = 0.0 if getattr(args, "no_wait", False) else float(getattr(args, "wait_timeout", 120.0))
        force = bool(getattr(args, "force", False) or getattr(args, "account", ""))
        summary = run_poll_once(
            cfg,
            rt,
            account_filter=args.account or "",
            lock_wait_timeout=wait_timeout,
            force=force,
        )
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 2 if summary.get("_locked") else 0
    finally:
        rt["db"].close()


def cmd_run(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    rt = _build_runtime(cfg)
    stop = False

    def _handle_sig(_signum, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    log.info(
        "NOT ME worker starting (mode=%s, accounts=%d, interval=%ds)",
        rt["db"].get_runtime_mode(cfg.runtime.mode).value,
        len(rt["adapters"]),
        cfg.runtime.poll_interval_seconds,
    )
    try:
        while not stop:
            run_poll_once(cfg, rt)
            # Sleep in small chunks so SIGTERM exits promptly
            target = cfg.runtime.poll_interval_seconds
            for _ in range(target):
                if stop:
                    break
                time.sleep(1)
    finally:
        rt["db"].close()
        log.info("NOT ME worker stopped cleanly.")
    return 0


def cmd_serve_ui(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    app = create_web_app(cfg)
    uvicorn.run(
        app,
        host=args.host or cfg.web.host,
        port=args.port or cfg.web.port,
        log_level="info",
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1,::1",
    )
    return 0


def cmd_index_kb(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    db = NotMeDB(cfg.runtime.db_path)
    try:
        indexer = KnowledgeIndexer(db)
        stats = indexer.index_all(cfg.knowledge_sources)
        db.log_audit("system", "kb_indexed", summary=f"CLI KB index: {stats}")
        print(json.dumps(stats, indent=2, ensure_ascii=False))
        return 0
    finally:
        db.close()


def cmd_send_digest(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    db = NotMeDB(cfg.runtime.db_path)
    try:
        login_url = None
        if args.magic_link:
            raw_tok = generate_token(32)
            db.create_magic_link(
                sha256_token(raw_tok),
                username=cfg.web.admin_username,
                ttl_minutes=cfg.web.magic_link_ttl_minutes,
            )
            login_url = f"{cfg.notifications.email.review_url.rstrip('/')}/magic?token={raw_tok}"
        notifier = EmailDigestNotifier(cfg, db)
        res = notifier.send_daily_digest(force=args.force, login_url=login_url)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("sent") else 1
    finally:
        db.close()


def cmd_magic_link(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    db = NotMeDB(cfg.runtime.db_path)
    try:
        raw_tok = generate_token(32)
        db.create_magic_link(
            sha256_token(raw_tok),
            username=cfg.web.admin_username,
            ttl_minutes=args.ttl or cfg.web.magic_link_ttl_minutes,
        )
        url = f"{cfg.notifications.email.review_url.rstrip('/')}/magic?token={raw_tok}"
        if args.signal:
            sig = SignalAlertNotifier(cfg)
            ok = sig.send_operator_text(f"🔑 Jednorazový login link do NOT ME /socials (platný {args.ttl or cfg.web.magic_link_ttl_minutes} min):\n{url}")
            print(json.dumps({"sent_via_signal": ok}))
            return 0 if ok else 1
        print(url)
        return 0
    finally:
        db.close()


def cmd_set_mode(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    db = NotMeDB(cfg.runtime.db_path)
    try:
        db.set_runtime_mode(RuntimeMode(args.mode), actor="cli")
        print(f"Runtime mode set to: {args.mode}")
        return 0
    finally:
        db.close()


def cmd_status(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    rt = _build_runtime(cfg)
    try:
        db: NotMeDB = rt["db"]
        llm: LLMRouter = rt["llm"]
        out = {
            "mode": db.get_runtime_mode(cfg.runtime.mode).value,
            "llm_providers": [f"{p.name}:{p.model}" for p in llm.available_providers()],
            "llm_calls_today": db.count_llm_calls_today(),
            "status_counts": db.status_counts(),
            "kb_stats": db.kb_stats(),
            "accounts": [
                {**ad.health(), "poll_health": db.get_account_poll_health(acc_id)}
                for acc_id, ad in rt["adapters"].items()
            ],
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    finally:
        rt["db"].close()


def cmd_check_health(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    rt = _build_runtime(cfg)
    try:
        report = evaluate_monitoring_health(
            cfg,
            rt["db"],
            rt["adapters"],
            stale_minutes=int(args.stale_minutes),
            min_consecutive_errors=int(args.min_errors),
            proxy_offline_grace_hours=float(args.proxy_grace_hours),
            systemd_units=list(args.systemd_unit or []),
        )
        if args.alert:
            report["notification"] = dispatch_health_alert(
                cfg,
                rt["db"],
                report,
                signal_notifier=rt["signal"],
                notify_ok=bool(args.notify_ok),
                also_email=bool(args.also_email),
            )
        print(json.dumps(report, indent=2, ensure_ascii=False))
        if report["ok"] or args.exit_zero:
            return 0
        return 1
    finally:
        rt["db"].close()


def cmd_test_signal(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    sig = SignalAlertNotifier(cfg)
    ok = sig.send_operator_text(args.message)
    print(json.dumps({"sent": ok}))
    return 0 if ok else 1


def cmd_init_secrets(args: argparse.Namespace) -> int:
    pw = args.password or getpass.getpass("Admin password for /socials (min 8 chars): ")
    pw_hash = hash_password(pw)
    web_secret = generate_token(32)
    totp_secret = pyotp.random_base32() if args.totp else ""
    print("# Add these lines to your /etc/notme-agent/env (chmod 600):")
    print(f"NOTME_WEB_SECRET_KEY={web_secret}")
    print(f"NOTME_ADMIN_PASSWORD_HASH={pw_hash}")
    if totp_secret:
        uri = pyotp.TOTP(totp_secret).provisioning_uri(name="admin", issuer_name="NOT ME /socials")
        print(f"NOTME_ADMIN_TOTP_SECRET={totp_secret}")
        print(f"# TOTP URI (scan with authenticator app): {uri}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="notme-agent", description="NOT ME v0.2 social agent runtime")
    p.add_argument("-c", "--config", default="", help="Path to YAML config (or NOTME_CONFIG env)")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("run", help="Run continuous polling & triage daemon").set_defaults(func=cmd_run)

    p_once = sub.add_parser("poll-once", help="Run one polling & triage cycle")
    p_once.add_argument("--account", default="", help="Limit to one account_id or group")
    p_once.add_argument("--force", action="store_true", help="Bypass per-account poll pacing and cooldowns")
    p_once.add_argument("--no-wait", action="store_true", help="Exit immediately if another poll is active")
    p_once.add_argument("--wait-timeout", type=float, default=120.0, help="Seconds to wait for active poll lock")
    p_once.set_defaults(func=cmd_poll_once)

    p_ui = sub.add_parser("serve-ui", help="Run hardened /socials FastAPI web app")
    p_ui.add_argument("--host", default="")
    p_ui.add_argument("--port", type=int, default=0)
    p_ui.set_defaults(func=cmd_serve_ui)

    sub.add_parser("index-kb", help="Fetch and index all configured knowledge sources").set_defaults(func=cmd_index_kb)

    p_dig = sub.add_parser("send-digest", help="Send daily email digest")
    p_dig.add_argument("--force", action="store_true", help="Send even if email.enabled is false")
    p_dig.add_argument("--magic-link", action="store_true", help="Include a single-use login link in digest")
    p_dig.set_defaults(func=cmd_send_digest)

    p_ml = sub.add_parser("magic-link", help="Generate a one-time login link for /socials")
    p_ml.add_argument("--ttl", type=int, default=0, help="Validity in minutes")
    p_ml.add_argument("--signal", action="store_true", help="Deliver link directly to operator via Signal")
    p_ml.set_defaults(func=cmd_magic_link)

    p_mode = sub.add_parser("set-mode", help="Switch runtime mode between shadow and live")
    p_mode.add_argument("mode", choices=["shadow", "live"])
    p_mode.set_defaults(func=cmd_set_mode)

    sub.add_parser("status", help="Print runtime health and queue status").set_defaults(func=cmd_status)

    p_hc = sub.add_parser("check-health", help="Check all monitored accounts/services and alert on dropouts")
    p_hc.add_argument("--alert", action="store_true", help="Send Signal/email alert if any monitored channel dropped")
    p_hc.add_argument("--notify-ok", action="store_true", help="Also send notification when all channels are healthy")
    p_hc.add_argument("--also-email", action="store_true", help="Send alert via both Signal and email")
    p_hc.add_argument("--stale-minutes", type=int, default=45, help="Flag account if not polled within N minutes")
    p_hc.add_argument("--min-errors", type=int, default=2, help="Consecutive poll errors required to alert")
    p_hc.add_argument(
        "--proxy-grace-hours",
        type=float,
        default=36.0,
        help="Suppress proxy-offline errors (e.g. sleeping laptop proxy) if last OK poll was within N hours; 0 disables",
    )
    p_hc.add_argument(
        "--systemd-unit",
        action="append",
        default=[],
        help="Optional systemd unit name to assert active (repeatable)",
    )
    p_hc.add_argument("--exit-zero", action="store_true", help="Return exit code 0 even when alerts are sent")
    p_hc.set_defaults(func=cmd_check_health)

    p_ts = sub.add_parser("test-signal", help="Send a test urgent Signal notification to operator")
    p_ts.add_argument("--message", default="🧪 NOT ME v0.2 test alert — Signal notifikácie fungujú.")
    p_ts.set_defaults(func=cmd_test_signal)

    p_sec = sub.add_parser("init-secrets", help="Generate scrypt password hash & session secrets")
    p_sec.add_argument("--password", default="", help="Password (omit to prompt securely)")
    p_sec.add_argument("--totp", action="store_true", help="Also generate a TOTP 2FA secret")
    p_sec.set_defaults(func=cmd_init_secrets)

    return p


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
