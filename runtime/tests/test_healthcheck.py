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
