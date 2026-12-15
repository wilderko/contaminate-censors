"""Open-source hygiene tests: example config validity and zero secret/local-path leakage."""

from __future__ import annotations

import re
from pathlib import Path

from notme.config import load_config

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "runtime"

_SECRET_PATTERNS = [
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"), "Google/Gemini API key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{25,}\b"), "GitHub token"),
    (re.compile(r"\bEAAG[A-Za-z0-9]{25,}\b"), "Meta access token"),
    (re.compile(r"\bnsec1[0-9a-z]{50,}\b"), "Nostr nsec private key"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]{40,}"), "PEM private key"),
    (re.compile(r"/home/[a-z0-9._-]+/"), "local user home directory path"),
]

_EXCLUDED_PARTS = {".git", ".venv", "__pycache__", ".pytest_cache", ".superpowers", "notme_agent.egg-info"}
_ALLOWED_SECRET_FIXTURE_FILES = {"test_guardrails_and_disclosure.py"}


def test_example_config_validates_cleanly() -> None:
    cfg = load_config(RUNTIME_DIR / "config.example.yaml")
    assert cfg.runtime.mode.value == "shadow"
    assert len(cfg.accounts) >= 6
    # All example accounts are disabled by default for safe first boot
    assert all(not acc.enabled for acc in cfg.accounts)


def test_no_real_secrets_or_home_paths_in_runtime_and_docs() -> None:
    for root in (RUNTIME_DIR, REPO_ROOT / "docs"):
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            if any(part in _EXCLUDED_PARTS for part in path.parts):
                continue
            if path.suffix in (".pyc", ".db", ".png", ".jpg", ".webp"):
                continue
            if path.name in _ALLOWED_SECRET_FIXTURE_FILES:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pat, label in _SECRET_PATTERNS:
                match = pat.search(text)
                assert match is None, f"{path.relative_to(REPO_ROOT)} contains {label}: {match.group(0)[:40]!r}"
