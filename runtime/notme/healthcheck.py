"""Daily & on-demand monitoring health check detecting dropped social networks.

Catches BOTH:
1. Immediate adapter health failures (missing tokens/cookies, unreachable Chrome CDP,
   Matrix homeserver error, broken WP wrapper).
2. Silent session dropouts observed during live polling (LinkedIn logged-out/challenge,
   expired X cookies HTTP 401/403, expired Meta Graph token, repeated timeouts, or
   stale polling when `notme-worker` stops updating an account).
3. Optional systemd unit checks (e.g. `notme-worker`, `notme-tuwunel`, `notme-mautrix-*`,
   `notme-x-bridge@*`).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import logging
import os
import smtplib
import subprocess
from typing import Any, Sequence
from zoneinfo import ZoneInfo

from .adapters.base import BaseChannelAdapter, check_proxy_reachable
from .config import AccountConfig, NotMeConfig
from .db import NotMeDB
from .notifications.signal_alert import SignalAlertNotifier

log = logging.getLogger(__name__)

_PROXY_OFFLINE_MARKERS = (
    "ERR_PROXY_CONNECTION_FAILED",
    "ERR_SOCKS_CONNECTION_FAILED",
    "ERR_TUNNEL_CONNECTION_FAILED",
)
_NAVIGATION_TIMEOUT_MARKERS = (
    "PAGE.GOTO: TIMEOUT",
    "ERR_TIMED_OUT",
    "ERR_CONNECTION_TIMED_OUT",
)


def is_proxy_offline_error(error_text: str) -> bool:
    """Return True when an error clearly indicates an unreachable client-side proxy."""
    upper = (error_text or "").upper()
    return any(marker in upper for marker in _PROXY_OFFLINE_MARKERS)


def is_navigation_timeout_error(error_text: str) -> bool:
    """Return True when a browser CDP poll failed with a page navigation timeout."""
    upper = (error_text or "").upper()
    return any(marker in upper for marker in _NAVIGATION_TIMEOUT_MARKERS)


def _parse_iso(ts: str) -> datetime | None:
    raw = (ts or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


_PACED_CDP_PLATFORMS = frozenset({"linkedin_cdp", "facebook_cdp"})


def _account_stale_minutes(acc: AccountConfig, default_stale_minutes: int) -> int:
    """Adjust staleness threshold upward for accounts with slower per-account poll intervals."""
    default_interval = 900 if acc.platform in _PACED_CDP_PLATFORMS else 0
    raw = acc.settings.get("poll_interval_seconds", default_interval)
    try:
        interval_sec = max(0, int(raw))
    except (TypeError, ValueError):
        interval_sec = default_interval
    if interval_sec <= 0:
        return default_stale_minutes
    # Account for ±25% jitter plus safe headroom
    computed = int((interval_sec * 1.5) / 60.0) + 15
    return max(default_stale_minutes, computed)


def _account_sleep_window(cfg: NotMeConfig, acc: AccountConfig) -> tuple[int | None, int | None, str]:
    default_pause = acc.platform in _PACED_CDP_PLATFORMS
    if not bool(acc.settings.get("pause_during_sleep_hours", default_pause)):
        return None, None, cfg.runtime.timezone
    raw_start = acc.settings.get("sleep_start_hour", cfg.runtime.sleep_start_hour)
    raw_end = acc.settings.get("sleep_end_hour", cfg.runtime.sleep_end_hour)
    tz_name = str(acc.settings.get("timezone", cfg.runtime.timezone) or "UTC")
    try:
        start_h = int(raw_start) if raw_start is not None else None
        end_h = int(raw_end) if raw_end is not None else None
    except (TypeError, ValueError):
        return None, None, tz_name
    if start_h is None or end_h is None or start_h == end_h:
        return None, None, tz_name
    return start_h, end_h, tz_name


def _is_in_sleep_window_at(current: datetime, start_h: int, end_h: int, tz_name: str) -> bool:
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    hour = current.astimezone(tz).hour
    if start_h < end_h:
        return start_h <= hour < end_h
    return hour >= start_h or hour < end_h


def _awake_elapsed_minutes(
    start_dt: datetime,
    end_dt: datetime,
    *,
    sleep_start_hour: int,
    sleep_end_hour: int,
    tz_name: str,
) -> float:
    """Compute elapsed non-sleep minutes between `start_dt` and `end_dt`."""
    total_sec = (end_dt - start_dt).total_seconds()
    if total_sec <= 0:
        return 0.0
    if total_sec > 30 * 86400:
        return total_sec / 60.0
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    start_local = start_dt.astimezone(tz)
    end_local = end_dt.astimezone(tz)

    sleep_overlap_sec = 0.0
    day = start_local.date() - timedelta(days=1)
    last_day = end_local.date() + timedelta(days=1)
    while day <= last_day:
        w_start = datetime(day.year, day.month, day.day, sleep_start_hour, 0, tzinfo=tz)
        if sleep_start_hour < sleep_end_hour:
            w_end = datetime(day.year, day.month, day.day, sleep_end_hour, 0, tzinfo=tz)
        else:
            next_day = day + timedelta(days=1)
            w_end = datetime(next_day.year, next_day.month, next_day.day, sleep_end_hour, 0, tzinfo=tz)
        ov_start = max(start_local, w_start)
        ov_end = min(end_local, w_end)
        if ov_end > ov_start:
            sleep_overlap_sec += (ov_end - ov_start).total_seconds()
        day += timedelta(days=1)

    return max(0.0, total_sec - sleep_overlap_sec) / 60.0


def _check_systemd_unit(unit: str) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            ["systemctl", "is-active", unit],
            capture_output=True,
            text=True,
            timeout=10,
        )
        state = (proc.stdout or proc.stderr or "").strip() or f"exit-{proc.returncode}"
        return {"unit": unit, "ok": proc.returncode == 0 and state == "active", "state": state}
    except Exception as exc:
        return {"unit": unit, "ok": False, "state": str(exc)[:120]}


def evaluate_monitoring_health(
    cfg: NotMeConfig,
    db: NotMeDB,
    adapters: dict[str, BaseChannelAdapter],
    *,
    stale_minutes: int = 45,
    min_consecutive_errors: int = 2,
    proxy_offline_grace_hours: float = 36.0,
    systemd_units: Sequence[str] = (),
    now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate all enabled social accounts and optional systemd services."""
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    account_reports: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []

    enabled_accounts = [acc for acc in cfg.accounts if acc.enabled]
    poll_states: dict[str, dict[str, Any] | None] = {
        acc.id: db.get_account_poll_health(acc.id) for acc in enabled_accounts
    }
    proxy_offline_cdp_urls: set[str] = set()
    for acc in enabled_accounts:
        cdp_url = str(acc.settings.get("cdp_url") or "").strip().rstrip("/")
        st = poll_states.get(acc.id)
        if cdp_url and st and not st.get("ok") and is_proxy_offline_error(str(st.get("last_error") or "")):
            proxy_offline_cdp_urls.add(cdp_url)

    proxy_probe_cache: dict[str, bool] = {}

    for acc in enabled_accounts:
        reasons: list[str] = []
        standby_note = ""
        ad = adapters.get(acc.id)
        live_health: dict[str, Any] = {}
        if ad is None:
            reasons.append("adapter not initialized")
        else:
            try:
                live_health = ad.health()
                if not live_health.get("ok"):
                    reasons.append(str(live_health.get("error") or "adapter health check failed"))
            except Exception as exc:
                reasons.append(f"health check exception: {exc}")

        raw_grace = acc.settings.get("proxy_offline_grace_hours", proxy_offline_grace_hours)
        try:
            acct_proxy_grace = max(0.0, float(raw_grace))
        except (TypeError, ValueError):
            acct_proxy_grace = max(0.0, float(proxy_offline_grace_hours))

        acct_stale_minutes = _account_stale_minutes(acc, stale_minutes)
        sleep_start, sleep_end, sleep_tz = _account_sleep_window(cfg, acc)

        poll_state = poll_states.get(acc.id)
        if poll_state is None:
            reasons.append("no poll recorded yet")
        else:
            last_poll_dt = _parse_iso(str(poll_state.get("last_poll_at") or ""))
            last_ok_dt = _parse_iso(str(poll_state.get("last_ok_at") or ""))
            consec = int(poll_state.get("consecutive_errors") or 0)
            last_err = str(poll_state.get("last_error") or "").strip()

            if last_poll_dt is None:
                reasons.append("missing last_poll_at timestamp")
            else:
                age_min = (current - last_poll_dt).total_seconds() / 60.0
                if sleep_start is not None and sleep_end is not None:
                    awake_min = _awake_elapsed_minutes(
                        last_poll_dt,
                        current,
                        sleep_start_hour=sleep_start,
                        sleep_end_hour=sleep_end,
                        tz_name=sleep_tz,
                    )
                    if awake_min > acct_stale_minutes:
                        reasons.append(
                            f"not polled for {int(age_min)} min ({int(awake_min)} awake min; threshold {acct_stale_minutes} min)"
                        )
                    elif age_min > acct_stale_minutes and _is_in_sleep_window_at(
                        current, sleep_start, sleep_end, sleep_tz
                    ):
                        standby_note = "paused during sleep hours"
                elif age_min > acct_stale_minutes:
                    reasons.append(f"not polled for {int(age_min)} min (threshold {acct_stale_minutes} min)")

            is_failing = (consec >= min_consecutive_errors) or (
                not poll_state.get("ok")
                and last_ok_dt is not None
                and ((current - last_ok_dt).total_seconds() / 60.0) > acct_stale_minutes
            )
            if is_failing:
                is_proxy_issue = is_proxy_offline_error(last_err)
                if not is_proxy_issue and is_navigation_timeout_error(last_err):
                    cdp_url = str(acc.settings.get("cdp_url") or "").strip().rstrip("/")
                    proxy_url = str(acc.settings.get("proxy_url") or "").strip()
                    if cdp_url and cdp_url in proxy_offline_cdp_urls:
                        is_proxy_issue = True
                    elif proxy_url:
                        if proxy_url not in proxy_probe_cache:
                            proxy_probe_cache[proxy_url] = check_proxy_reachable(proxy_url)[0]
                        if not proxy_probe_cache[proxy_url]:
                            is_proxy_issue = True

                if acct_proxy_grace > 0 and is_proxy_issue and last_ok_dt is not None:
                    offline_hours = max(0.0, (current - last_ok_dt).total_seconds() / 3600.0)
                    if offline_hours <= acct_proxy_grace:
                        standby_note = (
                            f"proxy offline ({offline_hours:.1f}h since last OK <= {acct_proxy_grace:g}h grace)"
                        )
                    else:
                        reasons.append(
                            f"proxy offline for {offline_hours:.1f}h (threshold {acct_proxy_grace:g}h); "
                            f"{consec} consecutive poll errors: {last_err}"
                        )
                elif consec >= min_consecutive_errors:
                    detail = f": {last_err}" if last_err else ""
                    reasons.append(f"{consec} consecutive poll errors{detail}")
                elif last_ok_dt is not None:
                    ok_age_min = (current - last_ok_dt).total_seconds() / 60.0
                    detail = f": {last_err}" if last_err else ""
                    reasons.append(f"failing for {int(ok_age_min)} min{detail}")

        entry = {
            "account_id": acc.id,
            "name": acc.name,
            "platform": acc.platform,
            "ok": len(reasons) == 0,
            "reasons": reasons,
            "standby_note": standby_note,
            "live_health": live_health,
            "poll_state": poll_state,
        }
        account_reports.append(entry)
        if reasons:
            issues.append(
                {
                    "kind": "account",
                    "id": acc.id,
                    "label": f"{acc.id} ({acc.platform})",
                    "reasons": reasons,
                }
            )

    service_reports: list[dict[str, Any]] = []
    for unit in systemd_units:
        u = unit.strip()
        if not u:
            continue
        res = _check_systemd_unit(u)
        service_reports.append(res)
        if not res["ok"]:
            issues.append(
                {
                    "kind": "service",
                    "id": u,
                    "label": u,
                    "reasons": [f"systemd state={res['state']}"],
                }
            )

    ok_accounts = sum(1 for a in account_reports if a["ok"])
    return {
        "checked_at": current.isoformat(),
        "ok": len(issues) == 0,
        "accounts_ok": ok_accounts,
        "accounts_total": len(account_reports),
        "accounts": account_reports,
        "services": service_reports,
        "issues": issues,
    }


def format_health_alert(cfg: NotMeConfig, report: dict[str, Any]) -> str:
    """Format a concise, actionable Signal/email notification when monitoring degrades."""
    issues = report.get("issues") or []
    review_url = cfg.notifications.email.review_url.rstrip("/")
    audit_url = f"{review_url}/audit" if review_url else ""

    if not issues:
        return (
            f"✅ NOT ME Health Check OK: "
            f"{report['accounts_ok']}/{report['accounts_total']} monitorovaných účtov funguje bez problémov."
        )

    lines = [
        f"⚠️ NOT ME MONITORING ALERT ({report['accounts_ok']}/{report['accounts_total']} účtov OK)",
        "Nasledujúce sociálne siete / služby vypadli alebo hlásia chybu:",
        "",
    ]
    for issue in issues:
        reason_str = "; ".join(issue.get("reasons") or [])
        lines.append(f"• {issue['label']}: {reason_str}")

    if audit_url:
        lines.extend(["", f"Detail a stav účtov: {audit_url}"])
    return "\n".join(lines)


def _send_email_alert(cfg: NotMeConfig, subject: str, body: str) -> bool:
    mail_cfg = cfg.notifications.email
    if not mail_cfg.enabled or not mail_cfg.to_address:
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = mail_cfg.from_address
    msg["To"] = mail_cfg.to_address
    msg.set_content(body)

    smtp_host = os.environ.get("SMTP_HOST", "127.0.0.1").strip() or "127.0.0.1"
    smtp_port = int(os.environ.get("SMTP_PORT", "25") or "25")
    smtp_user = os.environ.get("SMTP_USERNAME", "").strip()
    smtp_pass = os.environ.get("SMTP_PASSWORD", "").strip()
    use_tls = os.environ.get("SMTP_USE_TLS", "false").lower() in ("1", "true", "yes")
    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
            if use_tls:
                server.starttls()
            if smtp_user and smtp_pass:
                server.login(smtp_user, smtp_pass)
            server.send_message(msg)
        return True
    except Exception as exc:
        log.error("Healthcheck email alert failed: %s", exc)
        return False


def dispatch_health_alert(
    cfg: NotMeConfig,
    db: NotMeDB,
    report: dict[str, Any],
    *,
    signal_notifier: SignalAlertNotifier | None = None,
    notify_ok: bool = False,
    also_email: bool = False,
) -> dict[str, Any]:
    """Send Signal (and optional/fallback email) notification if any channel dropped out."""
    has_issues = not report.get("ok", True)
    if not has_issues and not notify_ok:
        db.log_audit(
            "system",
            "healthcheck_ok",
            summary=f"Healthcheck OK ({report['accounts_ok']}/{report['accounts_total']} accounts healthy)",
        )
        return {"notified": False, "signal_sent": False, "email_sent": False}

    text = format_health_alert(cfg, report)
    sig = signal_notifier or SignalAlertNotifier(cfg)
    sig_sent = sig.send_operator_text(text)

    email_sent = False
    if also_email or (has_issues and not sig_sent):
        subj = (
            f"{cfg.notifications.email.subject_prefix} Monitoring ALERT "
            f"({report['accounts_ok']}/{report['accounts_total']} OK)"
            if has_issues
            else f"{cfg.notifications.email.subject_prefix} Monitoring OK"
        )
        email_sent = _send_email_alert(cfg, subj, text)

    db.log_audit(
        "system",
        "healthcheck_alert" if has_issues else "healthcheck_ok",
        summary=text.splitlines()[0][:180],
        details={
            "issues": report.get("issues") or [],
            "signal_sent": sig_sent,
            "email_sent": email_sent,
        },
    )
    return {
        "notified": sig_sent or email_sent,
        "signal_sent": sig_sent,
        "email_sent": email_sent,
    }
