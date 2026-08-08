"""Bind every document that restates the taxonomy back to standard/tiers.json.

The surfaces that state the three tiers are standard/tiers.json, every
manifesto, README.md, every site page and the generated
promptpack/operating-rules.md. Only the last two are generated, and until now
only the Slovak page's *definitions* were pinned. Nothing at all pinned the
channel lists, so moving a channel between tiers in the JSON left five documents
quietly contradicting the source of truth — and a standard that says two
different things about which tier a channel belongs to has no answer to "which
one is it?".

Each surface renders the same list with its own separator, so the expected
string is built per format and matched exactly. That catches drift in both
directions: a channel dropped from a surface and a channel added to one.

The manifestos and the pages are enumerated rather than listed: every
MANIFESTO*.md in the repository and every locale in site/copy/ is covered, so a
language added later is held to this without an edit here.
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


def tiers():
    body = (ROOT / "standard" / "tiers.json").read_text(encoding="utf-8")
    return json.loads(body)["tiers"]


def read(path):
    return path.read_text(encoding="utf-8")


def manifestos():
    """Every manifesto in the repository, whatever language it is in."""
    found = sorted(ROOT.glob("MANIFESTO*.md"))
    assert len(found) >= 2, "the manifestos went missing"
    return found


def pages():
    """Every page the site publishes, as (locale, path)."""
    locales = sorted(path.stem for path in (SITE / "copy").glob("*.json"))
    assert locales, "site/copy/ has no locales"
    return [
        (code, SITE / "index.html" if code == "en" else SITE / code / "index.html")
        for code in locales
    ]


def test_every_manifesto_lists_each_tiers_channels_exactly():
    for path in manifestos():
        body = read(path)
        for tier in tiers():
            run = ", ".join(tier["channels"]) + "."
            assert run in body, f"{path.name} tier {tier['id']} does not read {run!r}"


def test_every_manifestos_final_section_names_the_channels_an_agent_goes_on():
    """Section 7 is the last thing a reader sees before deciding, so its steps
    say which apps each tier means instead of sending the reader back to section
    3. The test above would pass on a section 7 that had gone stale, because it
    only asks whether the run appears anywhere in the file — and section 3 always
    carries it. This one asks the closing section itself.

    Tier 0 is skipped by policy rather than by number: its step would be "do
    nothing", so it names no channels. tools/build_site.py refuses to render a
    page whose section 7 fails this, which is the same line held at build time.
    """
    for path in manifestos():
        closing = read(path).split("\n## ")[-1]
        for tier in tiers():
            if tier["agent_policy"] == "forbidden":
                continue
            run = ", ".join(tier["channels"]) + "."
            assert run in closing, (
                f"{path.name}: the closing section does not name tier "
                f"{tier['id']} as {run!r}"
            )


def test_readme_lists_each_tiers_channels_exactly():
    body = read(ROOT / "README.md")
    for tier in tiers():
        run = "| " + ", ".join(tier["channels"]) + " |"
        assert run in body, f"README.md tier {tier['id']} does not read {run!r}"


def test_every_site_page_lists_each_tiers_channels_exactly():
    """The page writes the separator as an entity — one spelling, everywhere,
    from tools/build_site.py::escape — so that is what is matched."""
    for _, path in pages():
        body = read(path)
        for tier in tiers():
            run = ">" + " &middot; ".join(tier["channels"]) + "<"
            assert run in body, f"{path} tier {tier['id']} does not read {run!r}"


def test_every_site_page_quotes_the_tier_definitions_verbatim():
    """The Slovak page has been held to this since it was written; the English
    page never was, so a definition could be edited on the page alone and the
    site would disagree with the standard it publishes. Now every locale is."""
    for code, path in pages():
        body = read(path)
        for tier in tiers():
            assert tier["definition"][code] in body, (
                f"{path}: tier {tier['id']} definition re-worded"
            )


def test_the_channel_naming_is_the_same_on_every_surface():
    """standard/tiers.json said "Facebook Messenger" while the manifestos and
    README said "Messenger". Both are the same product, but a reader checking one
    document against another cannot know that, and neither can a test."""
    surfaces = manifestos() + [ROOT / "README.md"] + [path for _, path in pages()]
    for tier in tiers():
        for channel in tier["channels"]:
            for path in surfaces:
                assert channel in read(path), f"{path.name} never names {channel!r}"
