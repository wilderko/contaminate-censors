"""The manifesto on the page is generated from the manifesto in the repository.

The domain is named after the manifesto but the site never carried it. It does
now, and it is rendered by tools/build_site.py rather than hand-copied, so these
tests hold the copy on the page to the file it came from.
"""
import importlib.util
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
    the page, so silent loss is not possible."""
    for code, page in PAGES.items():
        body = read(page)
        for _, _, blocks in build_site.parse_sections(read(SOURCES[code])):
            for kind, payload in blocks:
                if kind != "p":
                    continue
                if any(c in payload for c in "*[`"):
                    continue  # carries inline markup; checked by rendering it
                assert payload in body, f"{code}: paragraph missing from page: {payload[:60]!r}"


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
    """The generator owns the region between the sentinels and nothing else."""
    for code, page in PAGES.items():
        body = read(page)
        assert body.count(build_site.BEGIN) == 1
        assert body.count(build_site.END) == 1
        assert body.index(build_site.BEGIN) < body.index(build_site.END)
        before = body[: body.index(build_site.BEGIN)]
        after = body[body.index(build_site.END) :]
        assert 'id="hero-chat"' in before
        assert 'id="tiers"' in before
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
