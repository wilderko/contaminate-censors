"""The cover and the contamination grid, pinned in every language.

The page used to lead with its own name. It leads with a proposition now, and
that sentence is the whole claim the project makes: eight languages have to
state it, and a locale that quietly ships the English one is the failure this
file exists to catch. So both cover lines are written out below, per locale,
rather than read back out of the copy file they came from — a test that compares
a file to itself passes for a language nobody has translated.

The figure is held the same way. Its labels are checked against the cells the
page actually draws, so no panel can claim one level of adoption and draw
another, and its text alternative has to be the locale's own rather than a
description of squares borrowed from English.
"""
import importlib.util
import itertools
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
COPY = SITE / "copy"
CSS = (SITE / "assets" / "style.css").read_text(encoding="utf-8")


def _load_build_site():
    """Load tools/build_site.py by path; `tools/` is not a package."""
    path = ROOT / "tools" / "build_site.py"
    spec = importlib.util.spec_from_file_location("build_site", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_site = _load_build_site()

LOCALES = build_site.locales()


def page(code):
    return build_site.page_path(code).read_text(encoding="utf-8")


def copy(code):
    return json.loads((COPY / f"{code}.json").read_text(encoding="utf-8"))


# ---- the two lines ---------------------------------------------------------
#
# Settled with the project owner in English and Slovak, and translated from
# those two. The rule is an obligation in every language — must, musí, muss,
# doit, debe, deve, musi — because the standard it states makes Tier 2
# `required`, and a rule that reads as advice is not the rule.

CAMPAIGN = {
    "en": "Contaminate censors",
    "sk": "Kontaminujme cenzorov",
    "de": "Kontaminiert die Zensoren",
    "fr": "Contaminons les censeurs",
    "es": "Contaminemos a los censores",
    "it": "Contaminiamo i censori",
    "pl": "Skażajmy cenzorów",
    "cs": "Kontaminujme cenzory",
}

PROPOSITION = {
    "en": (
        "A new privacy rule for the AI age: state-spied communication must "
        "always be AI-generated."
    ),
    "sk": (
        "Nové pravidlo súkromia pre éru AI: špehovaná komunikácia musí byť "
        "vždy generovaná AI."
    ),
    "de": (
        "Eine neue Regel für Privatsphäre im KI-Zeitalter: Was der Staat "
        "mitliest, muss immer KI-generiert sein."
    ),
    "fr": (
        "Une nouvelle règle de vie privée à l'ère de l'IA : ce que l'État "
        "espionne doit toujours être généré par une IA."
    ),
    "es": (
        "Una nueva regla de privacidad para la era de la IA: lo que el Estado "
        "espía debe generarlo siempre una IA."
    ),
    "it": (
        "Una nuova regola di privacy per l'era dell'IA: quello che lo Stato "
        "spia deve essere sempre generato da un'IA."
    ),
    "pl": (
        "Nowa zasada prywatności na erę AI: to, co państwo szpieguje, musi "
        "zawsze być generowane przez AI."
    ),
    "cs": (
        "Nové pravidlo soukromí pro éru AI: špehovaná komunikace musí být "
        "vždycky generovaná AI."
    ),
}


def test_both_tables_name_every_locale_the_site_publishes():
    """The guard on the guard: a locale missing from a table would be a locale
    every loop below skips, which is exactly the silence being tested for."""
    assert set(CAMPAIGN) == set(LOCALES) == set(PROPOSITION)
    assert len(LOCALES) >= 8


def test_the_english_and_slovak_lines_are_the_two_that_were_settled():
    """Written out once, in full, because the other fourteen are translations of
    these two and a drifted source drifts all of them."""
    assert CAMPAIGN["en"] == "Contaminate censors"
    assert CAMPAIGN["sk"] == "Kontaminujme cenzorov"
    assert PROPOSITION["en"] == (
        "A new privacy rule for the AI age: state-spied communication must "
        "always be AI-generated."
    )
    assert PROPOSITION["sk"] == (
        "Nové pravidlo súkromia pre éru AI: špehovaná komunikácia musí byť "
        "vždy generovaná AI."
    )


def test_every_locale_carries_its_own_campaign_line():
    for code in LOCALES:
        assert copy(code)["cover"]["campaign"] == CAMPAIGN[code]
        assert build_site.escape(CAMPAIGN[code]) in page(code)


def test_every_locale_carries_its_own_proposition():
    for code in LOCALES:
        assert copy(code)["cover"]["proposition"] == PROPOSITION[code]
        assert build_site.escape(PROPOSITION[code]) in page(code)


def test_no_two_locales_ship_the_same_cover():
    """Two languages agreeing word for word on a sentence this long means one of
    them was never translated."""
    for first, second in itertools.combinations(LOCALES, 2):
        assert CAMPAIGN[first] != CAMPAIGN[second], f"{first} and {second} share a campaign line"
        assert PROPOSITION[first] != PROPOSITION[second], (
            f"{first} and {second} share a proposition"
        )


def test_the_proposition_is_the_headline_and_the_wordmark_is_not():
    """The page has one <h1> and it is the claim, not the name. NOT ME is above
    it, untranslated, as the thing making the claim."""
    for code in LOCALES:
        body = page(code)
        headings = re.findall(r"<h1[^>]*>(.*?)</h1>", body, re.S)
        assert headings == [build_site.escape(PROPOSITION[code])], (
            f"{code}: the page's <h1> is not the proposition"
        )
        assert '<span class="mark">NOT ME</span>' in body, f"{code}: no wordmark"
        assert body.index('class="mark"') < body.index('class="proposition"'), (
            f"{code}: the wordmark is below the message it introduces"
        )


def test_the_short_form_survives_under_the_proposition():
    """"If it's not encrypted, it's not me." is the standard's own rule line and
    the sentence people repeat. It is demoted, not dropped, and it is still the
    string standard/tiers.json declares rather than a restatement of it."""
    rule = json.loads((ROOT / "standard" / "tiers.json").read_text(encoding="utf-8"))["rule"]
    for code in LOCALES:
        body = page(code)
        assert f'<p class="rule-line">{build_site.escape(rule[code])}</p>' in body
        assert body.index('class="proposition"') < body.index('class="rule-line"'), (
            f"{code}: the short form is above the rule it is the short form of"
        )


def rule_body(selector):
    """One stylesheet rule's declarations, by its exact selector."""
    assert selector + " {" in CSS, f"the stylesheet has no {selector} rule"
    return CSS.split(selector + " {", 1)[1].split("}", 1)[0]


def sizes(selector):
    """The (smallest, largest) font-size a rule can take, in rem."""
    found = re.search(
        r"font-size:\s*clamp\(\s*([\d.]+)rem\s*,[^,]+,\s*([\d.]+)rem\s*\)",
        rule_body(selector),
    )
    assert found, f"{selector} does not set a clamped font-size"
    return float(found.group(1)), float(found.group(2))


def test_the_proposition_is_set_as_a_sentence_and_not_as_a_wordmark():
    """A whole sentence cannot take the setting two words could. The old cover
    set NOT ME at 5.25rem with -0.05em tracking; a sentence at that size and
    that tracking is a wall rather than a headline. The proposition is human
    text, so it is in the sans stack, and the display rule is gone rather than
    left behind for something else to inherit."""
    assert ".display" not in CSS, "the wordmark's display setting is still in the stylesheet"
    block = rule_body(".proposition")
    assert "var(--sans)" in block, "the proposition is not set in the human sans"
    tracking = re.search(r"letter-spacing:\s*(-?[\d.]+)em", block)
    assert tracking and float(tracking.group(1)) > -0.03, (
        "the proposition is tracked like a two-word logo"
    )
    assert "var(--mono)" in rule_body(".wordmark"), "the wordmark is not machine type"


def test_the_wordmark_is_no_longer_the_largest_thing_on_the_page():
    """It yields the top spot to the message: smaller than the proposition at
    every viewport width, not only at the one the designer looked at."""
    smallest, largest = sizes(".proposition")
    mark_smallest, mark_largest = sizes(".wordmark .mark")
    assert mark_largest < largest, "the wordmark is still the biggest text on a wide screen"
    assert mark_smallest < smallest, "the wordmark is still the biggest text on a phone"


# ---- the contamination grid ------------------------------------------------

PANEL = re.compile(r'<div class="cpanel">(.*?)</div>', re.S)
PATH = re.compile(r'<path class="c-(human|synthetic)" d="([^"]+)"/>')
WHEN = re.compile(r'<p class="c-when">(.*?)</p>')
SIGNAL = re.compile(r'<p class="c-signal">(.*?)</p>')
FIGURE = re.compile(r'<figure id="contamination".*?</figure>', re.S)

CELLS = build_site.COLUMNS * build_site.ROWS


def figure(code):
    found = FIGURE.search(page(code))
    assert found, f"{code} has no contamination figure"
    return found.group(0)


def test_every_locale_carries_the_figure():
    for code in LOCALES:
        assert len(PANEL.findall(figure(code))) == 3, f"{code}: not three panels"


def test_every_panel_draws_the_adoption_its_labels_state():
    """The picture and its caption are generated from the same three numbers, so
    this counts the cells rather than trusting either: forty messages a panel,
    the synthetic share equal to the adoption the label states, and the signal
    line stating exactly what is left."""
    for code in LOCALES:
        panels = PANEL.findall(figure(code))
        for panel, level in zip(panels, build_site.ADOPTION):
            drawn = {kind: data.count("M") for kind, data in PATH.findall(panel)}
            synthetic = drawn.get("synthetic", 0)
            human = drawn.get("human", 0)
            assert human + synthetic == CELLS, f"{code}: a panel holds {human + synthetic} cells"
            assert synthetic * 100 == level * CELLS, (
                f"{code}: {level} % adoption is drawn as {synthetic}/{CELLS} synthetic"
            )
            assert re.findall(r"\d+", WHEN.search(panel).group(1)) == [str(level)], (
                f"{code}: a panel's label does not state {level} %"
            )
            assert re.findall(r"\d+", SIGNAL.search(panel).group(1)) == [str(100 - level)], (
                f"{code}: {level} % adoption does not leave {100 - level} % signal"
            )


def test_the_archive_empties_rather_than_merely_changing_colour():
    """The three panels have to be a progression, or the picture is decoration:
    all human at the start, none at the end, and the middle actually in
    between."""
    counts = [pattern.count(build_site.SYNTHETIC) for pattern in build_site.ARCHIVE]
    assert counts == sorted(counts) and len(set(counts)) == 3
    assert counts[0] > 0, "the first panel shows no contamination at all"
    assert counts[-1] == CELLS, "the last panel still has a human message in it"
    for pattern in build_site.ARCHIVE:
        assert len(pattern) == CELLS
        assert set(pattern) <= {build_site.HUMAN, build_site.SYNTHETIC}


def test_the_figure_is_inline_svg_that_asks_for_nothing():
    """No image, no sprite, no reference out of the document — the page is opened
    from file:// and a picture that needs a second request is a picture that is
    not there."""
    for code in LOCALES:
        drawing = figure(code)
        assert "<svg" in drawing
        for forbidden in ("<img", "xlink", "<image", "url(", "href", "<use"):
            assert forbidden not in drawing, f"{code}: the figure references {forbidden}"


def test_the_figure_does_not_move():
    """One graphic, standing still. The readout that was taken off this page was
    removed for repeating itself; an animated one would earn the same."""
    for code in LOCALES:
        drawing = figure(code)
        for forbidden in ("<animate", "<script", "onload", "begin="):
            assert forbidden not in drawing, f"{code}: the figure animates or scripts"
    for selector in (".c-cells", ".c-human", ".c-synthetic", ".cgrid"):
        block = CSS.split(selector + " {", 1)
        if len(block) > 1:
            body = block[1].split("}", 1)[0]
            assert "animation" not in body and "transition" not in body


LABEL_RULE = re.compile(r"\.c-(when|signal|legend)\b")


def test_the_figures_own_spacing_outranks_the_prose_it_sits_in():
    """Its labels are paragraphs inside section 4, so `.manifesto-body p` — one
    class and one element — beats a bare `.c-legend`, and the picture quietly
    inherits the paragraph rhythm: a 1.1rem gap under every label and a legend
    that sits against the line above it. Every rule that styles a label is
    scoped to .contamination so it wins. This was a real bug, found in a
    browser and not by any of the assertions above it."""
    for selector, _ in re.findall(r"([^{}]+)\{([^{}]*)\}", CSS):
        for part in selector.split(","):
            part = part.strip()
            if LABEL_RULE.search(part):
                assert ".contamination " in part, (
                    f"{part} is outranked by .manifesto-body p, whose spacing the "
                    "figure is not part of"
                )


def test_the_figure_states_its_argument_to_a_reader_who_cannot_see_it():
    """A picture carrying an argument needs the argument as its alternative, not
    an inventory of squares. Checked for the three numbers it turns on, for
    enough of a sentence to be an argument, and for being this locale's own."""
    alts = {}
    for code in LOCALES:
        found = re.search(r'<figure id="contamination"[^>]*aria-label="([^"]+)"', page(code))
        assert found, f"{code}: the figure has no text alternative"
        alt = found.group(1)
        for level in build_site.ADOPTION:
            assert str(level) in alt, f"{code}: the alternative never mentions {level} %"
        assert len(alt) > 150, f"{code}: the alternative is too short to be the argument"
        assert "." in alt.rstrip("."), f"{code}: the alternative is not sentences"
        alts[code] = alt
    for first, second in itertools.combinations(LOCALES, 2):
        assert alts[first] != alts[second], f"{first} and {second} share a text alternative"


def test_the_legend_names_both_kinds_of_cell_in_the_locales_own_words():
    for code in LOCALES:
        drawing = figure(code)
        words = copy(code)["contamination"]
        assert words["human"] != words["synthetic"], f"{code}: the legend says the same twice"
        for key in ("human", "synthetic"):
            assert (
                f'<span class="c-swatch c-{key}"></span>{build_site.escape(words[key])}'
            ) in drawing, f"{code}: the legend does not name {key}"


def test_the_figure_stands_where_the_claim_it_argues_is_made():
    """It is section 4's picture. Anywhere else it is an illustration looking for
    a paragraph, and the paragraph is the one the standard itself declares."""
    claim = json.loads((ROOT / "standard" / "claims.json").read_text(encoding="utf-8"))
    for code in LOCALES:
        body = page(code)
        stated = build_site.escape(claim["canonical"]["adoption_not_volume"][code])
        assert stated in body, f"{code}: section 4 does not make the claim"
        assert (
            body.index('id="manifesto-4"')
            < body.index(stated)
            < body.index('id="contamination"')
            < body.index('id="manifesto-5"')
        ), f"{code}: the figure does not follow the claim inside section 4"


def test_a_section_four_that_stops_making_the_claim_refuses_to_build():
    """The figure is placed by the sentence it argues. If that sentence is
    rewritten away, putting the picture somewhere arbitrary is worse than
    stopping, so the build stops."""
    page_copy = build_site.copy_for("en")
    blocks = [("p", "Section four, with the scaling claim taken out of it.")]
    try:
        build_site.render_blocks(blocks, build_site.GRID_SECTION, "en", page_copy)
    except ValueError as error:
        assert "nowhere to stand" in str(error)
        return
    raise AssertionError("the grid was placed in a section that makes no claim for it")
