"""CLI entrypoint for `notme-agent` (worker daemon, web UI, KB indexer, digest, secrets)."""

from __future__ import annotations

import argparse
import getpass
import json
import logging
import random
import signal
import sys
import time
from typing import Any

import pyotp
import uvicorn

from .adapters import PostizCredentialLoader, build_adapter
from .config import NotMeConfig, load_config
from .db import NotMeDB
from .guardrails import GuardrailEngine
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
            adapters[acc.id] = build_adapter(acc, db, standard, postiz=postiz)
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


def run_poll_once(cfg: NotMeConfig, rt: dict[str, Any], *, account_filter: str = "") -> dict[str, Any]:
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
            msgs = ad.poll()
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
            results[acc.id] = {"fetched": len(msgs), "processed": processed}
            log.info("Polled %s (%s): fetched=%d processed=%d", acc.id, acc.platform, len(msgs), processed)
        except Exception as exc:
            log.exception("Poll failed for account %s", acc.id)
            results[acc.id] = {"error": str(exc)}
    return results


def cmd_poll_once(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    rt = _build_runtime(cfg)
    try:
        summary = run_poll_once(cfg, rt, account_filter=args.account or "")
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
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
            "accounts": [ad.health() for ad in rt["adapters"].values()],
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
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
