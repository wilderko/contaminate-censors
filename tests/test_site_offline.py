import json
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
CSS_URL_PATTERN = r"url\(\s*['\"]?([^'\")]+)"
CSS_IMPORT_PATTERN = r"@import\s+['\"]([^'\"]+)"
META_REFRESH_URL_PATTERN = re.compile(r"url\s*=\s*(.+)$", re.IGNORECASE)


def is_remote(url):
    return url.strip().lower().startswith(("http://", "https://", "//"))


def remote_css_refs(css_text):
    """Remote URLs referenced via CSS url(...) or @import in the given text.

    Shared by the standalone stylesheet check and by RemoteRefs, so inline
    <style> blocks / style="" attributes and *.css files are held to the
    exact same rule instead of two hand-maintained copies of it.
    """
    return [
        match
        for match in re.findall(CSS_URL_PATTERN, css_text) + re.findall(CSS_IMPORT_PATTERN, css_text)
        if is_remote(match)
    ]


def is_remote_attr(name, value):
    """True if a loading attribute points at a remote origin.

    srcset is a comma-separated list of "url descriptor" candidates (e.g.
    "a.jpg 1x, https://evil.example/b.jpg 2x"), so is_remote() on the raw
    attribute string would miss a remote candidate that isn't first. Every
    other loading attribute is a single URL.
    """
    if name == "srcset":
        candidates = []
        for part in value.split(","):
            part = part.strip()
            if part:
                candidates.append(part.split()[0])
        return any(is_remote(candidate) for candidate in candidates)
    return is_remote(value)


class RemoteRefs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hits = []
        self._in_style = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)

        if tag == "base":
            # <base href="..."> silently retargets every relative URL on the
            # page (stylesheets, scripts, the sk/ link) to whatever origin it
            # names, while every individual attribute in the file stays
            # relative. There is no legitimate use of <base> on this site,
            # so it is banned outright rather than judged case by case.
            self.hits.append(f"<base {attrs}>: <base> elements are forbidden")

        for name in LOADING_ATTRS:
            value = attributes.get(name)
            if value and is_remote_attr(name, value):
                self.hits.append(f"<{tag} {name}={value}>")

        if tag == "link" and is_remote(attributes.get("href") or ""):
            self.hits.append(f"<link href={attributes['href']}>")

        if tag == "meta" and (attributes.get("http-equiv") or "").strip().lower() == "refresh":
            content = attributes.get("content") or ""
            match = META_REFRESH_URL_PATTERN.search(content)
            if match and is_remote(match.group(1)):
                self.hits.append(f"<meta http-equiv=refresh content={content}>")

        style_attr = attributes.get("style")
        if style_attr:
            for ref in remote_css_refs(style_attr):
                self.hits.append(f"<{tag} style={style_attr}> references {ref}")

        if tag == "style":
            self._in_style = True

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            for ref in remote_css_refs(data):
                self.hits.append(f"<style> block references {ref}")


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
        hits = remote_css_refs(body)
        assert not hits, f"{path} references {hits}"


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


def test_no_page_loads_a_module_script():
    """Module scripts are fetched with CORS semantics, and a file:// document has
    an opaque origin, so every browser blocks them when the page is opened from
    disk: the hero chat renders as an empty box and the badge generator is dead.
    The site must open correctly from file://, so all of its scripts are classic
    scripts."""
    for path in html_files():
        body = path.read_text(encoding="utf-8")
        # Attribute quoting is the author's choice, so match the attribute rather
        # than one spelling of it: type='module' and type=module are the same
        # blocked fetch as type="module".
        found = re.search(r"""type\s*=\s*['"]?module""", body)
        assert not found, f"{path} loads a module script — it will not run from file://"


def test_no_site_script_uses_es_module_syntax():
    """Same reason, one level down: a classic script cannot import, and a nested
    import from a module is blocked from file:// even when the outer script
    somehow loads. Cross-file wiring is done by script order in the HTML."""
    for path in script_files():
        body = path.read_text(encoding="utf-8")
        # \b rather than \s: `import{x}from"y"` is valid, minified and would
        # otherwise slip through. \b still refuses to match importScripts,
        # which is a worker API and is caught by the network-API check instead.
        found = re.search(r"^\s*(import|export)\b", body, re.M)
        assert not found, f"{path} uses ES module syntax: {found.group(0).strip()}"


def test_the_badge_helper_loads_before_the_badge_ui():
    """badge-ui.js reads buildBadge off the global scope, which only exists if
    badge.js ran first. Nothing but source order enforces that."""
    for path in html_files():
        body = path.read_text(encoding="utf-8")
        if "badge-ui" not in body:
            continue
        assert body.index("badge.js") < body.index("badge-ui"), (
            f"{path} loads the badge UI before badge.js"
        )


def test_local_links_name_a_file_not_a_directory():
    """A directory href opens a file listing under file://, not the page: only an
    HTTP server resolves "sk/" to "sk/index.html". Tested by requiring the last
    path segment to carry an extension, because "sk" is as broken as "sk/" and
    only the trailing slash is obvious."""
    for path in html_files():
        body = path.read_text(encoding="utf-8")
        for href in re.findall(r'href="([^"]+)"', body):
            if is_remote(href) or href.startswith(("#", "mailto:")):
                continue
            last_segment = href.split("#")[0].split("?")[0].split("/")[-1]
            assert "." in last_segment, (
                f"{path} links to {href!r}, which names a directory — under file:// "
                "that opens a listing. Name the file."
            )


def test_no_script_assigns_innerhtml():
    for path in script_files() + html_files():
        body = path.read_text(encoding="utf-8")
        assert "innerHTML" not in body, f"{path} uses innerHTML; use textContent"
        assert "outerHTML" not in body, f"{path} uses outerHTML; use textContent"


def filled_english(key):
    """An English disclosure string as the demo conversation renders it.

    The demo values are the examples standard/disclosure.json declares for `en`,
    not a copy of them kept here: the English page may only illustrate the
    standard with the forms the standard actually asks English adopters for.
    """
    disclosure = json.loads(
        (ROOT / "standard" / "disclosure.json").read_text(encoding="utf-8")
    )
    text = disclosure["strings"][key]["en"]
    for placeholder in disclosure["locales"]["en"]["placeholders"]:
        text = text.replace(placeholder["token"], placeholder["example"])
    left = re.findall(r"<[A-Z][A-Z0-9_]*>", text)
    assert not left, f"en declares no example for {left}"
    return text


def english_strings():
    """What the English page hands its scripts.

    The conversation moved out of hero-chat.js when the logic stopped being
    copied per language: hero-chat.js is now one file for every locale and
    copy.en.js is the English demo. tests/test_site_parity.py holds every locale
    to this; these two keep the check on the page this file is about.
    """
    return (SITE / "assets" / "copy.en.js").read_text(encoding="utf-8")


def test_hero_chat_uses_the_normative_opening_verbatim():
    assert filled_english("opening") in english_strings(), (
        "hero chat must quote standard/disclosure.json verbatim"
    )


def test_hero_chat_uses_the_normative_bot_question_verbatim():
    assert filled_english("bot_question") in english_strings(), (
        "hero chat must quote standard/disclosure.json verbatim"
    )
