import pathlib
import re
from html.parser import HTMLParser

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"

LOADING_ATTRS = ("src", "action", "poster", "data", "srcset")
NETWORK_APIS = re.compile(
    r"\b(fetch\s*\(|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts)"
)
STORAGE_APIS = re.compile(r"\b(document\.cookie|localStorage|sessionStorage|indexedDB)")


def is_remote(url):
    return url.strip().lower().startswith(("http://", "https://", "//"))


class RemoteRefs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hits = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        for name in LOADING_ATTRS:
            value = attributes.get(name)
            if value and is_remote(value):
                self.hits.append(f"<{tag} {name}={value}>")
        if tag == "link" and is_remote(attributes.get("href") or ""):
            self.hits.append(f"<link href={attributes['href']}>")


def html_files():
    return sorted(SITE.rglob("*.html"))


def script_files():
    return sorted(SITE.rglob("*.js"))


def test_english_page_exists():
    assert (SITE / "index.html").exists()


def test_no_html_element_loads_anything_remote():
    for path in html_files():
        parser = RemoteRefs()
        parser.feed(path.read_text(encoding="utf-8"))
        assert not parser.hits, f"{path} loads remote resources: {parser.hits}"


def test_no_stylesheet_imports_anything_remote():
    for path in SITE.rglob("*.css"):
        body = path.read_text(encoding="utf-8")
        for match in re.findall(r"url\(\s*['\"]?([^'\")]+)", body) + re.findall(
            r"@import\s+['\"]([^'\"]+)", body
        ):
            assert not is_remote(match), f"{path} references {match}"


def test_no_script_uses_a_network_api():
    for path in script_files() + html_files():
        body = path.read_text(encoding="utf-8")
        found = NETWORK_APIS.search(body)
        assert not found, f"{path} uses network API: {found.group(0)}"


def test_no_script_uses_persistent_storage():
    for path in script_files() + html_files():
        body = path.read_text(encoding="utf-8")
        found = STORAGE_APIS.search(body)
        assert not found, f"{path} uses storage API: {found.group(0)}"


def test_page_declares_the_rule_and_the_three_tiers():
    body = (SITE / "index.html").read_text(encoding="utf-8")
    assert "If it&#39;s not encrypted, it&#39;s not me." in body or "If it's not encrypted, it's not me." in body
    for tier_name in ("Read", "Promised", "Sacred"):
        assert tier_name in body
    for messenger in ("Signal", "SimpleX", "Threema"):
        assert messenger in body


def test_page_exposes_the_ids_later_tasks_bind_to():
    body = (SITE / "index.html").read_text(encoding="utf-8")
    for element_id in ("hero-chat", "tiers", "badge-form", "badge-input", "badge-output", "badge-copy"):
        assert f'id="{element_id}"' in body, f"missing #{element_id}"
