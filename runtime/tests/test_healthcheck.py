"""Tests for daily monitored-account dropout detection and alerting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from notme.adapters.base import sanitize_error_text
from notme.cli import run_poll_once
from notme.guardrails import GuardrailEngine
from notme.healthcheck import (
    dispatch_health_alert,
    evaluate_monitoring_health,
    format_health_alert,
)
from notme.knowledge import KnowledgeRetriever
from notme.triage import TriageEngine
from _fakes import FakeAdapter, FakeLLMRouter, FakeSignalNotifier


def test_sanitize_error_text_redacts_tokens() -> None:
    raw = "Client error on https://graph.facebook.com/v20.0/123/posts?access_token=EAASECRET123&limit=10"
    cleaned = sanitize_error_text(raw)
    assert "EAASECRET123" not in cleaned
    assert "access_token=[REDACTED]" in cleaned


def test_poll_records_adapter_last_error_and_healthcheck_alerts(sample_config, db, standard) -> None:
    guardrails = GuardrailEngine(sample_config, standard)
    llm = FakeLLMRouter()
    retriever = KnowledgeRetriever(db)
    triage = TriageEngine(sample_config, db, guardrails, llm, retriever)
    sig = FakeSignalNotifier()

    adapters = {}
    for acc in sample_config.accounts:
        adapters[acc.id] = FakeAdapter(acc, db, standard)

    rt = {"db": db, "triage": triage, "signal": sig, "adapters": adapters}

    # 1. All accounts poll cleanly -> healthcheck OK, zero alert sent!
    run_poll_once(sample_config, rt)
    rep_ok = evaluate_monitoring_health(sample_config, db, adapters)
    assert rep_ok["ok"] is True
    assert rep_ok["accounts_ok"] == len(sample_config.accounts)

    res_no_alert = dispatch_health_alert(sample_config, db, rep_ok, signal_notifier=sig)
    assert res_no_alert["notified"] is False
    assert len(sig.alerts) == 0

    # 2. Simulate silent session dropout (e.g. LinkedIn challenge returning [] while setting last_error)
    failing_id = sample_config.accounts[0].id

    def _failing_poll():
        adapters[failing_id]._record_error("LinkedIn security challenge or logged-out page detected")
        return []

    adapters[failing_id].poll = _failing_poll  # type: ignore[method-assign]

    # One single transient failure does not trigger alert when min_consecutive_errors=2
    run_poll_once(sample_config, rt)
    rep_one = evaluate_monitoring_health(sample_config, db, adapters, min_consecutive_errors=2)
    assert rep_one["ok"] is True

    # Second consecutive failure triggers alert!
    run_poll_once(sample_config, rt)
    rep_fail = evaluate_monitoring_health(sample_config, db, adapters, min_consecutive_errors=2)
    assert rep_fail["ok"] is False
    assert len(rep_fail["issues"]) == 1
    assert rep_fail["issues"][0]["id"] == failing_id

    alert_text = format_health_alert(sample_config, rep_fail)
    assert failing_id in alert_text
    assert "security challenge" in alert_text

    res_alert = dispatch_health_alert(sample_config, db, rep_fail, signal_notifier=sig)
    assert res_alert["notified"] is True
    assert res_alert["signal_sent"] is True
    assert len(sig.alerts) == 1
    assert "MONITORING ALERT" in sig.alerts[0]["text"]


def test_healthcheck_detects_stale_polling_and_inactive_systemd_unit(sample_config, db, standard) -> None:
    adapters = {acc.id: FakeAdapter(acc, db, standard) for acc in sample_config.accounts}
    for acc in sample_config.accounts:
        db.record_account_poll(acc.id, ok=True)

    # Fast-forward clock 90 minutes -> every account becomes stale!
    future = datetime.now(timezone.utc) + timedelta(minutes=90)
    with patch(
        "notme.healthcheck._check_systemd_unit",
        return_value={"unit": "notme-worker.service", "ok": False, "state": "inactive"},
    ):
        report = evaluate_monitoring_health(
            sample_config,
            db,
            adapters,
            stale_minutes=45,
            systemd_units=["notme-worker.service"],
            now=future,
        )

    assert report["ok"] is False
    assert report["accounts_ok"] == 0
    assert any(i["kind"] == "service" and i["id"] == "notme-worker.service" for i in report["issues"])
    assert any("not polled for" in "; ".join(i["reasons"]) for i in report["issues"] if i["kind"] == "account")


def test_healthcheck_proxy_offline_grace_period(sample_config, db, standard) -> None:
    import json
    from notme.adapters.linkedin_cdp import LinkedInCDPAdapter

    adapters = {acc.id: FakeAdapter(acc, db, standard) for acc in sample_config.accounts}
    for acc in sample_config.accounts:
        db.record_account_poll(acc.id, ok=True)

    target = sample_config.accounts[0]
    base_now = datetime.now(timezone.utc)
    # Simulate 85 consecutive proxy-offline errors (sleeping laptop proxy) while worker keeps polling
    proxy_err = "Page.goto: net::ERR_PROXY_CONNECTION_FAILED at https://www.linkedin.com/messaging/"
    for _ in range(5):
        db.record_account_poll(target.id, ok=False, error=proxy_err)

    # 1) 8 hours after last OK -> within 36h grace -> NO alert, standby_note recorded
    state = db.get_account_poll_health(target.id)
    assert state is not None
    state["last_ok_at"] = (base_now - timedelta(hours=8)).isoformat()
    state["last_poll_at"] = base_now.isoformat()
    state["consecutive_errors"] = 85
    db.set_state(f"account_health:{target.id}", json.dumps(state))

    rep_grace = evaluate_monitoring_health(
        sample_config,
        db,
        adapters,
        proxy_offline_grace_hours=36.0,
        now=base_now,
    )
    assert rep_grace["ok"] is True
    assert rep_grace["issues"] == []
    target_rep = next(a for a in rep_grace["accounts"] if a["account_id"] == target.id)
    assert "proxy offline" in target_rep["standby_note"]

    # 2) 40 hours after last OK -> exceeds 36h grace -> MUST alert!
    state["last_ok_at"] = (base_now - timedelta(hours=40)).isoformat()
    db.set_state(f"account_health:{target.id}", json.dumps(state))
    rep_expired = evaluate_monitoring_health(
        sample_config,
        db,
        adapters,
        proxy_offline_grace_hours=36.0,
        now=base_now,
    )
    assert rep_expired["ok"] is False
    assert len(rep_expired["issues"]) == 1
    assert "proxy offline for 40.0h" in rep_expired["issues"][0]["reasons"][0]

    # 3) Real session dropout (not proxy error) MUST alert immediately even if last OK was 10 min ago
    state["last_ok_at"] = (base_now - timedelta(minutes=10)).isoformat()
    state["last_error"] = "LinkedIn security challenge or logged-out page detected"
    db.set_state(f"account_health:{target.id}", json.dumps(state))
    rep_session = evaluate_monitoring_health(
        sample_config,
        db,
        adapters,
        proxy_offline_grace_hours=36.0,
        now=base_now,
    )
    assert rep_session["ok"] is False
    assert "security challenge" in rep_session["issues"][0]["reasons"][0]

    # 4) Never-succeeded proxy account (last_ok_at empty) MUST alert immediately
    state["last_ok_at"] = ""
    state["last_error"] = proxy_err
    db.set_state(f"account_health:{target.id}", json.dumps(state))
    rep_never_ok = evaluate_monitoring_health(
        sample_config,
        db,
        adapters,
        proxy_offline_grace_hours=36.0,
        now=base_now,
    )
    assert rep_never_ok["ok"] is False

    # 5) LinkedInCDPAdapter defaults to 60s page timeout and respects override
    li_ad = LinkedInCDPAdapter(target, db, standard)
    assert li_ad._page_timeout_ms() == 60000
    target.settings["page_timeout_ms"] = 45000
    assert li_ad._page_timeout_ms() == 45000


def test_healthcheck_shared_cdp_timeout_inherits_sibling_proxy_offline_grace(
    sample_config, db, standard
) -> None:
    import json

    assert len(sample_config.accounts) >= 2
    li_acc = sample_config.accounts[0]
    fb_acc = sample_config.accounts[1]
    li_acc.settings["cdp_url"] = "http://127.0.0.1:9222"
    fb_acc.settings["cdp_url"] = "http://127.0.0.1:9222"

    adapters = {acc.id: FakeAdapter(acc, db, standard) for acc in sample_config.accounts}
    for acc in sample_config.accounts:
        db.record_account_poll(acc.id, ok=True)

    base_now = datetime.now(timezone.utc)
    for acc_id, err, count in (
        (
            li_acc.id,
            "Page.goto: net::ERR_PROXY_CONNECTION_FAILED at https://www.linkedin.com/messaging/",
            55,
        ),
        (
            fb_acc.id,
            'Facebook poll failed: Page.goto: Timeout 60000ms exceeded.\n  - navigating to "https://www.facebook.com/notifications/"',
            50,
        ),
    ):
        db.record_account_poll(acc_id, ok=False, error=err)
        st = db.get_account_poll_health(acc_id)
        assert st is not None
        st["last_ok_at"] = (base_now - timedelta(hours=9)).isoformat()
        st["last_poll_at"] = base_now.isoformat()
        st["consecutive_errors"] = count
        db.set_state(f"account_health:{acc_id}", json.dumps(st))

    # 1) Sibling on same cdp_url has ERR_PROXY_CONNECTION_FAILED -> timeout inherits 36h grace!
    rep = evaluate_monitoring_health(
        sample_config,
        db,
        adapters,
        proxy_offline_grace_hours=36.0,
        now=base_now,
    )
    assert rep["ok"] is True
    assert rep["issues"] == []
    fb_rep = next(a for a in rep["accounts"] if a["account_id"] == fb_acc.id)
    assert "proxy offline" in fb_rep["standby_note"]

    # 2) When sibling recovers (proxy online) but fb_acc STILL times out -> MUST alert!
    db.record_account_poll(li_acc.id, ok=True)
    rep_real_timeout = evaluate_monitoring_health(
        sample_config,
        db,
        adapters,
        proxy_offline_grace_hours=36.0,
        now=base_now,
    )
    assert rep_real_timeout["ok"] is False
    assert [i["id"] for i in rep_real_timeout["issues"]] == [fb_acc.id]

    # 3) Standalone CDP account with proxy_url unreachable -> timeout silenced under grace!
    fb_acc.settings["proxy_url"] = "socks5://192.0.2.2:1080"
    with patch("notme.healthcheck.check_proxy_reachable", return_value=(False, "unreachable")):
        rep_probe_down = evaluate_monitoring_health(
            sample_config,
            db,
            adapters,
            proxy_offline_grace_hours=36.0,
            now=base_now,
        )
    assert rep_probe_down["ok"] is True
    assert rep_probe_down["issues"] == []

    # 4) Standalone CDP account with proxy_url REACHABLE -> timeout MUST alert!
    with patch("notme.healthcheck.check_proxy_reachable", return_value=(True, "")):
        rep_probe_up = evaluate_monitoring_health(
            sample_config,
            db,
            adapters,
            proxy_offline_grace_hours=36.0,
            now=base_now,
        )
    assert rep_probe_up["ok"] is False
    assert [i["id"] for i in rep_probe_up["issues"]] == [fb_acc.id]
