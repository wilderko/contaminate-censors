"""Bind every document that restates the taxonomy back to standard/tiers.json.

Seven surfaces state the three tiers: standard/tiers.json, both manifestos,
README.md, both site pages and the generated promptpack/operating-rules.md.
Only the last is generated, and until now only the Slovak page's *definitions*
were pinned. Nothing at all pinned the channel lists, so moving a channel
between tiers in the JSON left five documents quietly contradicting the source
of truth — and a standard that says two different things about which tier a
channel belongs to has no answer to "which one is it?".

Each surface renders the same list with its own separator, so the expected
string is built per format and matched exactly. That catches drift in both
directions: a channel dropped from a surface and a channel added to one.
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
EN_PAGE = ROOT / "site" / "index.html"
SK_PAGE = ROOT / "site" / "sk" / "index.html"


def tiers():
    body = (ROOT / "standard" / "tiers.json").read_text(encoding="utf-8")
    return json.loads(body)["tiers"]


def read(path):
    return path.read_text(encoding="utf-8")


def test_both_manifestos_list_each_tiers_channels_exactly():
    for path in (ROOT / "MANIFESTO.md", ROOT / "MANIFESTO.sk.md"):
        body = read(path)
        for tier in tiers():
            run = ", ".join(tier["channels"]) + "."
            assert run in body, f"{path.name} tier {tier['id']} does not read {run!r}"


def test_readme_lists_each_tiers_channels_exactly():
    body = read(ROOT / "README.md")
    for tier in tiers():
        run = "| " + ", ".join(tier["channels"]) + " |"
        assert run in body, f"README.md tier {tier['id']} does not read {run!r}"


def test_both_site_pages_list_each_tiers_channels_exactly():
    for path in (EN_PAGE, SK_PAGE):
        body = read(path)
        for tier in tiers():
            run = ">" + " · ".join(tier["channels"]) + "<"
            assert run in body, f"{path} tier {tier['id']} does not read {run!r}"


def test_english_page_quotes_the_tier_definitions_verbatim():
    """The Slovak page has been held to this since it was written; the English
    page never was, so a definition could be edited on the page alone and the
    site would disagree with the standard it publishes."""
    body = read(EN_PAGE)
    for tier in tiers():
        assert tier["definition"]["en"] in body, f"tier {tier['id']} definition re-worded"


def test_the_channel_naming_is_the_same_on_every_surface():
    """standard/tiers.json said "Facebook Messenger" while the manifestos and
    README said "Messenger". Both are the same product, but a reader checking one
    document against another cannot know that, and neither can a test."""
    for tier in tiers():
        for channel in tier["channels"]:
            for path in (
                ROOT / "MANIFESTO.md",
                ROOT / "MANIFESTO.sk.md",
                ROOT / "README.md",
                EN_PAGE,
                SK_PAGE,
            ):
                assert channel in read(path), f"{path.name} never names {channel!r}"
