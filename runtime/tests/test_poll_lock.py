"""Tests for exclusive flock-based poll serialization preventing concurrent duplicate replies."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from notme.cli import acquire_poll_lock, poll_lock_path, run_poll_once
from notme.db import NotMeDB
from notme.guardrails import GuardrailEngine
from notme.knowledge import KnowledgeRetriever
from notme.triage import TriageEngine
from _fakes import FakeAdapter, FakeLLMRouter, FakeSignalNotifier


def test_poll_lock_prevents_overlapping_cycles_and_releases_cleanly(tmp_path: Path) -> None:
    db_path = str(tmp_path / "notme.db")
    assert poll_lock_path(db_path) == tmp_path / "notme.poll.lock"
    assert poll_lock_path(":memory:") is None

    with acquire_poll_lock(db_path, wait_timeout=0.0) as first:
        assert first is True
        # Second caller with wait_timeout=0 must immediately see contention
        with acquire_poll_lock(db_path, wait_timeout=0.0) as second:
            assert second is False

    # After release, another caller acquires cleanly
    with acquire_poll_lock(db_path, wait_timeout=0.0) as third:
        assert third is True


def test_poll_lock_waits_for_active_holder_then_succeeds(tmp_path: Path) -> None:
    db_path = str(tmp_path / "notme.db")
    acquired_event = threading.Event()
    results: list[bool] = []

    def _holder() -> None:
        with acquire_poll_lock(db_path, wait_timeout=0.0) as ok:
            assert ok is True
            acquired_event.set()
            time.sleep(0.4)

    t = threading.Thread(target=_holder)
    t.start()
    assert acquired_event.wait(timeout=2.0)

    with acquire_poll_lock(db_path, wait_timeout=2.0) as waited_ok:
        results.append(waited_ok)
    t.join(timeout=2.0)
    assert results == [True]


def test_run_poll_once_skips_when_lock_held(tmp_path: Path, sample_config, standard) -> None:
    db_path = str(tmp_path / "notme.db")
    cfg = sample_config.model_copy(deep=True)
    cfg.runtime.db_path = db_path
    db = NotMeDB(db_path)
    try:
        guardrails = GuardrailEngine(cfg, standard)
        llm = FakeLLMRouter()
        retriever = KnowledgeRetriever(db)
        triage = TriageEngine(cfg, db, guardrails, llm, retriever)
        acc = cfg.accounts[0]
        adapter = FakeAdapter(acc, db, standard)
        rt = {
            "db": db,
            "triage": triage,
            "signal": FakeSignalNotifier(),
            "adapters": {acc.id: adapter},
        }
        with acquire_poll_lock(db_path, wait_timeout=0.0) as held:
            assert held is True
            res = run_poll_once(cfg, rt, lock_wait_timeout=0.0)
            assert res.get("_locked") is True
    finally:
        db.close()
