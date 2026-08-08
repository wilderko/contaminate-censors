"""The cover and the contamination grid, pinned in every language.

The page used to lead with its own name. It leads with a proposition now, and
that sentence is the whole claim the project makes: eight languages have to
state it, and a locale that quietly ships the English one is the failure this
file exists to catch. So all three cover lines are written out below, per
locale, rather than read back out of the copy file they came from — a test that
compares a file to itself passes for a language nobody has translated.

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


# ---- the three lines -------------------------------------------------------
#
# Settled with the project owner in English and Slovak, and translated from
# those two. The rule is an obligation in every language — must, musí, muss,
# doit, debe, deve, musi — because the standard it states makes Tier 2
# `required`, and a rule that reads as advice is not the rule.
#
# The campaign line and the payoff are the same voice: both exhort. Six of the
# eight take the first person plural in both — Kontaminujme/Urobme,
# Contaminons/Rendons, Contaminemos/Hagamos, Contaminiamo/Rendiamo,
# Skażajmy/Uczyńmy, Kontaminujme/Udělejme — and English, which has no hortative,
# is the plain imperative in both. German is the one cover that changes mood
# between its two lines: the campaign is the plural imperative `Kontaminiert`
# and the payoff is the hortative `Machen wir`. Both were settled with the
# owner, so it stands, but it is the one thing here worth his second look.
#
# `Chat Control` is the legislation's own name and is carried untranslated and
# without an article in all eight.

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

# The clause after the colon names no actor. It used to: `state-spied`,
# `Was der Staat mitliest`, `to, co państwo szpieguje`. But Tier 2 is defined by
# what an *operator* can read — Meta reads Instagram DM whether or not a state
# ever asks — so a rule that only bound state surveillance was narrower than the
# taxonomy it introduces. Every language now says "any", in whatever construction
# it actually uses for that: akákoľvek, jakákoli, jede, toute, toda, qualsiasi,
# wszelka.
#
# And the verb is the one the law and the press use about interference with
# communications, not the one a placard uses: odpočúvaná and odposlouchávaná are
# the words in §115 of the Slovak and §88 of the Czech criminal procedure codes,
# abgehört is what a German Abhörmaßnahme does, and interceptée/interceptada/
# intercettata/przechwytywana are the same term in the other four. `spied`,
# `špehovaná`, `espionne`, `spia` were the vocabulary of a slogan, and a standard
# needs its headline to read as a rule.

PROPOSITION = {
    "en": (
        "A new privacy rule for the AI age: any intercepted communication must "
        "always be AI-generated."
    ),
    "sk": (
        "Nové pravidlo súkromia pre éru AI: Akákoľvek odpočúvaná komunikácia "
        "musí byť vždy generovaná AI."
    ),
    "de": (
        "Eine neue Regel für Privatsphäre im KI-Zeitalter: Jede abgehörte "
        "Kommunikation muss immer KI-generiert sein."
    ),
    "fr": (
        "Une nouvelle règle de vie privée à l'ère de l'IA : toute communication "
        "interceptée doit toujours être générée par une IA."
    ),
    "es": (
        "Una nueva regla de privacidad para la era de la IA: toda comunicación "
        "interceptada debe generarla siempre una IA."
    ),
    "it": (
        "Una nuova regola di privacy per l'era dell'IA: qualsiasi comunicazione "
        "intercettata deve essere sempre generata da un'IA."
    ),
    "pl": (
        "Nowa zasada prywatności na erę AI: wszelka przechwytywana komunikacja "
        "musi zawsze być generowana przez AI."
    ),
    "cs": (
        "Nové pravidlo soukromí pro éru AI: Jakákoli odposlouchávaná komunikace "
        "musí být vždycky generovaná AI."
    ),
}

# The conclusion the rule leads to, directly under it. Settled with the project
# owner in all eight — none of these is a translation made here, and none of
# them is to be re-worded without going back to him.
PAYOFF = {
    "en": "Make Chat Control unusable.",
    "sk": "Urobme Chat Control nepoužiteľným.",
    "de": "Machen wir Chat Control unbrauchbar.",
    "fr": "Rendons Chat Control inutilisable.",
    "es": "Hagamos que Chat Control sea inservible.",
    "it": "Rendiamo Chat Control inutilizzabile.",
    "pl": "Uczyńmy Chat Control bezużytecznym.",
    "cs": "Udělejme Chat Control nepoužitelným.",
}


def test_every_table_names_every_locale_the_site_publishes():
    """The guard on the guard: a locale missing from a table would be a locale
    every loop below skips, which is exactly the silence being tested for."""
    assert set(CAMPAIGN) == set(LOCALES) == set(PROPOSITION) == set(PAYOFF)
    assert len(LOCALES) >= 8


def test_the_english_and_slovak_lines_are_the_two_that_were_settled():
    """Written out once, in full, because the other fourteen are translations of
    these two and a drifted source drifts all of them."""
    assert CAMPAIGN["en"] == "Contaminate censors"
    assert CAMPAIGN["sk"] == "Kontaminujme cenzorov"
    assert PROPOSITION["en"] == (
        "A new privacy rule for the AI age: any intercepted communication must "
        "always be AI-generated."
    )
    assert PROPOSITION["sk"] == (
        "Nové pravidlo súkromia pre éru AI: Akákoľvek odpočúvaná komunikácia "
        "musí byť vždy generovaná AI."
    )


def test_every_locale_carries_its_own_campaign_line():
    for code in LOCALES:
        assert copy(code)["cover"]["campaign"] == CAMPAIGN[code]
        assert build_site.escape(CAMPAIGN[code]) in page(code)


def test_every_locale_carries_its_own_proposition():
    for code in LOCALES:
        assert copy(code)["cover"]["proposition"] == PROPOSITION[code]
        assert build_site.escape(PROPOSITION[code]) in page(code)


def test_every_locale_carries_its_own_payoff():
    for code in LOCALES:
        assert copy(code)["cover"]["payoff"] == PAYOFF[code]
        assert build_site.escape(PAYOFF[code]) in page(code)


def test_no_two_locales_ship_the_same_cover():
    """Two languages agreeing word for word on a sentence this long means one of
    them was never translated."""
    for first, second in itertools.combinations(LOCALES, 2):
        assert CAMPAIGN[first] != CAMPAIGN[second], f"{first} and {second} share a campaign line"
        assert PROPOSITION[first] != PROPOSITION[second], (
            f"{first} and {second} share a proposition"
        )
        assert PAYOFF[first] != PAYOFF[second], f"{first} and {second} share a payoff"


def test_every_payoff_names_the_legislation_by_its_own_name():
    """`Chat Control` is what the thing is called. Translating it, or giving it
    an article, would name something the reader cannot then look up — and a
    locale that has quietly localised it is the drift this catches."""
    for code in LOCALES:
        assert "Chat Control" in PAYOFF[code], f"{code}: the payoff does not name Chat Control"
        assert build_site.escape(PAYOFF[code]) in page(code)


def test_the_payoff_is_its_own_sentence_and_not_the_campaign_line_again():
    """Two exhortations in the same voice, a few lines apart, have to be two
    different sentences or the cover says one thing twice."""
    for code in LOCALES:
        assert PAYOFF[code] != CAMPAIGN[code]
        assert CAMPAIGN[code] not in PAYOFF[code]
        assert PAYOFF[code].endswith("."), f"{code}: the payoff is not a sentence"
        assert PAYOFF[code] not in PROPOSITION[code]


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


def test_the_payoff_reads_on_from_the_proposition():
    """It is the conclusion the rule leads to, so it comes straight off the end
    of the rule: after the headline, before everything else, with nothing
    between the two. A payoff under the short form is a footnote."""
    for code in LOCALES:
        body = page(code)
        assert f'<p class="payoff">{build_site.escape(PAYOFF[code])}</p>' in body, (
            f"{code}: the payoff is not on the cover"
        )
        assert (
            body.index('class="proposition"')
            < body.index('class="payoff"')
            < body.index('class="rule-line"')
        ), f"{code}: the payoff does not sit between the rule and its short form"
        between = body.split("</h1>", 1)[1].split('<p class="payoff">', 1)[0]
        assert not between.strip(), (
            f"{code}: {between.strip()!r} has come between the rule and its payoff"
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


def size(selector):
    """The one font-size a rule takes, in rem, for the rules that do not clamp."""
    found = re.search(r"font-size:\s*([\d.]+)rem\s*;", rule_body(selector))
    assert found, f"{selector} does not set a font-size in rem"
    return float(found.group(1))


def tracking(selector):
    found = re.search(r"letter-spacing:\s*(-?[\d.]+)em", rule_body(selector))
    assert found, f"{selector} does not set letter-spacing in em"
    return float(found.group(1))


def leading(selector):
    """The space a cover rule keeps above itself, in rem."""
    found = re.search(r"margin:\s*([\d.]+)rem", rule_body(selector))
    assert found, f"{selector} does not set a top margin in rem"
    return float(found.group(1))


def test_the_proposition_is_set_as_a_sentence_and_not_as_a_wordmark():
    """A whole sentence cannot take the setting two words could. The old cover
    set NOT ME at 5.25rem with -0.05em tracking; a sentence at that size and
    that tracking is a wall rather than a headline. The proposition is human
    text, so it is in the sans stack, and the display rule is gone rather than
    left behind for something else to inherit."""
    assert ".display" not in CSS, "the wordmark's display setting is still in the stylesheet"
    block = rule_body(".proposition")
    assert "var(--sans)" in block, "the proposition is not set in the human sans"
    assert tracking(".proposition") > -0.03, "the proposition is tracked like a two-word logo"
    assert "var(--mono)" in rule_body(".wordmark"), "the wordmark is not machine type"


def test_the_wordmark_is_no_longer_the_largest_thing_on_the_page():
    """It yields the top spot to the message: smaller than the proposition at
    every viewport width, not only at the one the designer looked at."""
    smallest, largest = sizes(".proposition")
    mark_smallest, mark_largest = sizes(".wordmark .mark")
    assert mark_largest < largest, "the wordmark is still the biggest text on a wide screen"
    assert mark_smallest < smallest, "the wordmark is still the biggest text on a phone"


def test_the_payoff_is_set_as_the_second_half_of_the_proposition():
    """One movement, not a headline and a subtitle. Same family, same weight,
    same tracking as the rule above it, and closer to that rule than the rule is
    to anything else — the gap is the whole device. The colour is the one thing
    that differs, and it is the campaign line's own magenta, because the payoff
    is that line's sentence rather than the headline's. --flag-ink, never --flag:
    tests/test_site_contrast.py holds the reason."""
    block = rule_body(".payoff")
    assert "var(--sans)" in block, "the payoff is not set in the human sans"
    assert "font-weight: 700" in block, "the payoff is lighter than the rule it concludes"
    assert tracking(".payoff") == tracking(".proposition"), (
        "the payoff is tracked differently from the sentence it reads on from"
    )
    assert "var(--flag-ink)" in block, "the payoff is not in the campaign's voice"
    assert leading(".payoff") < leading(".proposition"), (
        "the payoff is no closer to the rule than the rule is to the wordmark"
    )
    assert leading(".payoff") < leading(".rule-line"), (
        "the short form is as close to the payoff as the payoff is to the rule"
    )


def test_the_payoff_does_not_break_the_legislations_name_in_half():
    """`balance` minimises the longest line, and Chat Control sits near the
    middle of all eight of these sentences, so on a phone it breaks the name
    across two lines — measured in seven of the eight at 390, 360 or 320px.
    `pretty` optimises the end of the paragraph instead and never does. This is
    a browser finding, not a preference: the headline above still balances."""
    assert "text-wrap: pretty" in rule_body(".payoff"), (
        "the payoff wraps by some other rule; balance splits Chat Control in two"
    )
    assert "text-wrap: balance" not in rule_body(".payoff")


def test_the_cover_still_reads_in_one_order_of_size():
    """Five things is more than a cover should carry, so the sizes have to say
    which two of them matter. Proposition, then payoff, then the wordmark, then
    the short form, then the campaign line — checked at both ends of every clamp
    rather than at the width the designer happened to look at."""
    proposition = sizes(".proposition")
    payoff = sizes(".payoff")
    mark = sizes(".wordmark .mark")
    for end, where in enumerate(("on a phone", "on a wide screen")):
        assert payoff[end] < proposition[end], f"the payoff is not below the rule {where}"
        assert mark[end] < payoff[end], f"the wordmark still outranks the payoff {where}"
    assert size(".rule-line") < mark[0], "the short form was not demoted below the wordmark"
    assert size(".wordmark .campaign") < size(".rule-line")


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
