"""The manifesto on the page is generated from the manifesto in the repository.

The domain is named after the manifesto but the site never carried it. It does
now, and it is rendered by tools/build_site.py rather than hand-copied, so these
tests hold the copy on the page to the file it came from.
"""
import importlib.util
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
PAGES = {"en": SITE / "index.html", "sk": SITE / "sk" / "index.html"}
SOURCES = {"en": ROOT / "MANIFESTO.md", "sk": ROOT / "MANIFESTO.sk.md"}


def _load_build_site():
    """Load tools/build_site.py by path; `tools/` is not a package.

    Same reason as tests/test_promptpack.py: calling the builder functions
    in-process lets the staleness test compare without writing, where shelling
    out to the script would overwrite the tracked pages as a side effect of
    running the suite.
    """
    path = ROOT / "tools" / "build_site.py"
    spec = importlib.util.spec_from_file_location("build_site", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_site = _load_build_site()


def read(path):
    return path.read_text(encoding="utf-8")


def test_generated_files_are_up_to_date():
    # build() reads the page and the manifesto and returns what the page should
    # be. Nothing is written, so a stale page fails cleanly instead of being
    # silently repaired by the act of testing it.
    for code, page in PAGES.items():
        assert read(page) == build_site.build(code), (
            f"{page.relative_to(ROOT)} is stale — re-run tools/build_site.py and "
            "commit the result"
        )


def test_both_pages_carry_every_manifesto_section():
    for code, page in PAGES.items():
        sections = build_site.parse_sections(read(SOURCES[code]))
        body = read(page)
        assert len(sections) == 8
        for index, (number, title, _) in enumerate(sections, start=1):
            assert f'id="manifesto-{index}"' in body, f"{code}: no block for section {index}"
            assert f'<span class="h2-n">{number}</span>{title}</h2>' in body, (
                f"{code}: section {number} heading is not on the page"
            )


def test_the_full_text_of_every_paragraph_reaches_the_page():
    """A renderer that drops a block it does not understand would still produce a
    page that looks finished. Every plain paragraph of the source has to be on
    the page, so silent loss is not possible.

    The one exception is the taxonomy prose of section 3, which the tier cards
    state instead — verbatim from standard/tiers.json, and checked by the two
    tests below and by tests/test_taxonomy_parity.py."""
    for code, page in PAGES.items():
        body = read(page)
        for number, _, blocks in build_site.parse_sections(read(SOURCES[code])):
            for kind, payload in blocks:
                if kind != "p":
                    continue
                if number == build_site.CARDS_SECTION and build_site.states_a_tier(payload):
                    continue  # the cards stand in for this paragraph
                if any(c in payload for c in "*[`"):
                    continue  # carries inline markup; checked by rendering it
                assert payload in body, f"{code}: paragraph missing from page: {payload[:60]!r}"


def test_the_tier_cards_replace_the_taxonomy_prose_rather_than_joining_it():
    """The cards are section 3. Carrying both them and the prose they restate is
    the fault this arrangement exists to remove, so the prose must be gone from
    the page and the cards must be standing where it was — inside the section
    that keeps the manifesto's own number 3, between sections 2 and 4."""
    for code, page in PAGES.items():
        body = read(page)
        sections = build_site.parse_sections(read(SOURCES[code]))
        replaced = [
            payload
            for number, _, blocks in sections
            if number == build_site.CARDS_SECTION
            for kind, payload in blocks
            if kind == "p" and build_site.states_a_tier(payload)
        ]
        assert len(replaced) == 3, f"{code}: section 3 states {len(replaced)} tiers, expected 3"
        for prose in replaced:
            assert prose not in body, f"{code}: the page states a tier twice: {prose[:60]!r}"
        assert body.index('id="manifesto-2"') < body.index('id="tiers"') < body.index(
            'id="manifesto-4"'
        ), f"{code}: the tier register is not where section 3 falls"


def test_the_tier_cards_are_built_from_the_standard():
    """Nothing on a card is typed onto the page: the names, definitions and
    channel lists come from standard/tiers.json and the policy line from the
    tier's agent_policy. A card that disagrees with the standard is a standard
    that disagrees with itself."""
    tiers = json.loads((ROOT / "standard" / "tiers.json").read_text(encoding="utf-8"))
    for code, page in PAGES.items():
        body = read(page)
        language = build_site.LANGUAGES[code]
        for tier in tiers["tiers"]:
            assert f'<h3>Tier {tier["id"]} &middot; {tier["name"][code]}</h3>' in body
            assert f'<p class="def">{tier["definition"][code]}</p>' in body
            assert f'<p class="policy">{language["policies"][tier["agent_policy"]]}</p>' in body


def test_a_slovak_date_is_not_rendered_as_a_list_item():
    """MANIFESTO.sk.md section 1 opens "9. júla 2026 …". A numbered-list rule that
    only looks for `\\d+\\. ` swallows the "9." and ships "júla 2026 to Európsky
    parlament nezastavil" — a date with its day removed, in the one paragraph
    where the date is the whole point."""
    assert not build_site.is_ordered_list(["9. júla 2026 to Európsky parlament nezastavil."])
    assert build_site.is_ordered_list(["1. Prvé.", "2. Druhé."])
    assert not build_site.is_ordered_list(["2. Druhé.", "3. Tretie."])
    assert "9. júla 2026 to Európsky parlament nezastavil." in read(PAGES["sk"])


def test_the_hand_written_parts_of_the_page_are_left_alone():
    """The generator owns the region between the sentinels and nothing else.

    The tier register moved inside that region when the cards became section 3,
    so it is asserted there rather than above it: the hand-written hero stays
    before the manifesto and the hand-written badge form stays after it."""
    for code, page in PAGES.items():
        body = read(page)
        assert body.count(build_site.BEGIN) == 1
        assert body.count(build_site.END) == 1
        assert body.index(build_site.BEGIN) < body.index(build_site.END)
        before = body[: body.index(build_site.BEGIN)]
        generated = body[body.index(build_site.BEGIN) : body.index(build_site.END)]
        after = body[body.index(build_site.END) :]
        assert 'id="hero-chat"' in before
        assert 'id="tiers"' not in before
        assert 'id="tiers"' in generated
        assert 'id="badge-form"' in after


def test_the_generated_region_is_replaced_rather_than_appended():
    """splice() has to be idempotent, or every build stacks another copy of the
    manifesto onto the page."""
    once = build_site.build("en")
    twice = build_site.splice(
        once,
        build_site.render_manifesto(read(SOURCES["en"]), build_site.LANGUAGES["en"]),
    )
    assert once == twice


BLOCK = re.compile(r'<section class="block"')
SCAN = re.compile(r'<aside class="scan"')
VERDICT_ROW = re.compile(r'<p class="scan-row scan-verdict"[^>]*>.*?</p>')


def test_every_block_is_annotated_by_the_scan_gutter():
    """The gutter is the argument the design makes, not decoration sprinkled
    about: one readout per block, tied to the block it annotates."""
    for code, page in PAGES.items():
        body = read(page)
        blocks = len(BLOCK.findall(body))
        assert blocks >= 12, f"{code}: only {blocks} annotated blocks"
        assert len(SCAN.findall(body)) == blocks, f"{code}: a block has no readout"
        assert len(VERDICT_ROW.findall(body)) == blocks, f"{code}: a block has no verdict"


def test_the_censor_returns_the_same_verdict_on_every_block():
    """Total legibility, zero information. If one block came back with a
    different verdict the page would be claiming the scanner learned something,
    which is the opposite of what the standard argues."""
    for code, page in PAGES.items():
        verdicts = {
            re.search(r'<span class="scan-v">(.*?)</span>', row).group(1)
            for row in VERDICT_ROW.findall(read(page))
        }
        assert len(verdicts) == 1, f"{code}: the scanner reported {verdicts}"


def test_the_hero_verdict_is_present_without_scripting():
    """hero-chat.js withholds the hero verdict until the conversation lands. That
    is an enhancement applied to markup that already reads correctly, so the
    verdict must be in the HTML and .is-pending must only ever be added by JS."""
    for code, page in PAGES.items():
        body = read(page)
        assert 'id="scan-verdict-hero"' in body
        assert "is-pending" not in body, f"{code}: the hero verdict is hidden in the markup"
    for script in ("hero-chat.js", "hero-chat.sk.js"):
        assert "is-pending" in read(SITE / "assets" / script)
