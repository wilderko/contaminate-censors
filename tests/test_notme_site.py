"""Tests for the 8-language migration & automation manuals and the notme.chat site builder."""

from __future__ import annotations

import importlib.util
import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DISCLOSURE = json.loads((ROOT / "standard" / "disclosure.json").read_text(encoding="utf-8"))
CLAIMS = json.loads((ROOT / "standard" / "claims.json").read_text(encoding="utf-8"))
TIERS = json.loads((ROOT / "standard" / "tiers.json").read_text(encoding="utf-8"))
LOCALES = tuple(DISCLOSURE["locales"])


def _load_module(name: str, rel_path: str):
    path = ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_notme = _load_module("build_notme_page", "tools/build_notme_page.py")
site_offline = _load_module("test_site_offline", "tests/test_site_offline.py")
test_claims = _load_module("test_claims", "tests/test_claims.py")


def manual_path(code: str) -> pathlib.Path:
    return ROOT / "docs" / ("MANUAL.md" if code == "en" else f"MANUAL.{code}.md")


def test_every_declared_locale_has_a_manual_and_notme_copy() -> None:
    assert set(build_notme.LOCALES) == set(LOCALES)
    assert set(build_notme.COPY) == set(LOCALES)
    for code in LOCALES:
        assert manual_path(code).is_file(), f"missing docs manual for {code}"


@pytest.mark.parametrize("code", LOCALES)
def test_every_manual_has_all_nine_sections_and_normative_strings(code: str) -> None:
    text = manual_path(code).read_text(encoding="utf-8")
    sections = re.findall(r"^## (\d+)\.\s+.+$", text, re.M)
    assert sections == [str(i) for i in range(1, 10)], f"{code} manual sections: {sections}"

    # Must carry this locale's standing rule and localized badge
    assert TIERS["rule"][code] in text, f"{code} manual missing standing rule"
    assert test_claims.BADGES[code] in text, f"{code} manual missing localized badge"

    # Must cover all core v0.2 components & adapters
    for needle in (
        "notme-agent",
        "tuwunel",
        "mautrix-meta",
        "x_cookie_api",
        "facebook_cdp",
        "linkedin_cdp",
        "wordpress_comments",
        "nostr",
        "notme-signal-alert",
        "/socials",
        "https://github.com/wilderko/contaminate-censors",
        f"https://notme.chat/#{code}",
        "Telegram (cloud chats)",
    ):
        assert needle in text, f"{code} manual missing {needle!r}"

    # Must never make a forbidden liability claim in any language
    low = text.lower()
    for loc, phrases in CLAIMS["forbidden_phrases"].items():
        for phrase in phrases:
            assert phrase.lower() not in low, f"{code} manual contains forbidden {loc} phrase: {phrase}"


def test_notme_site_builds_cleanly_offline_and_links_all_locales(tmp_path: pathlib.Path) -> None:
    out = build_notme.build_all(tmp_path)
    root_html = (out / "index.html").read_text(encoding="utf-8")

    # Zero leftover "coming soon" notice
    for retired in ("Coming soon", "Čoskoro", "Muy pronto", "Wkrótce", "Brzy"):
        assert retired not in root_html, f"notme.chat still says {retired!r}"

    # Every locale anchor #<code> exists (used directly by live agents: https://notme.chat/#<lang>)
    for code in LOCALES:
        assert f'id="{code}" lang="{code}"' in root_html
        manual_file = out / ("manual/index.html" if code == "en" else f"manual/{code}/index.html")
        assert manual_file.is_file(), f"missing rendered manual HTML for {code}"

    # Standard JSONs and prompt pack are published statically
    for name in ("tiers.json", "disclosure.json", "guardrails.json", "claims.json"):
        assert (out / "standard" / name).is_file()
    for name in ("QUICKSTART.md", "persona.md", "disclosure.md", "operating-rules.md", "escalation.md"):
        assert (out / "promptpack" / name).is_file()

    # Offline & privacy guarantees hold across EVERY generated HTML file on notme.chat
    for html_file in sorted(out.rglob("*.html")):
        body = html_file.read_text(encoding="utf-8")
        parser = site_offline.RemoteRefs()
        parser.feed(body)
        assert not parser.hits, f"{html_file} loads remote resources: {parser.hits}"
        assert "<script" not in body.lower(), f"{html_file} must ship zero JavaScript"
        assert "innerHTML" not in body
        # Verify every relative local link resolves to an existing file (file:// safe)
        for href in re.findall(r'href="([^"]+)"', body):
            if site_offline.is_remote(href) or href.startswith(("#", "mailto:")):
                continue
            rel = href.split("#")[0].split("?")[0]
            assert (html_file.parent / rel).resolve().is_file(), (
                f"{html_file.relative_to(out)} has broken relative link: {href!r}"
            )
