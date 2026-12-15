#!/usr/bin/env python3
"""Render every page of the site from one template and one file of copy per locale.

The site used to be two hand-written pages that happened to be parallel, held
together by a test comparing their id sets. At two languages that is redundancy.
At eight it is eight chances for every string to drift, and the standard's whole
claim is that its documents do not disagree with each other.

So there is one page template — this file — and three sources of text:

  standard/*.json    the normative strings: the rule, the tier names and
                     definitions, the agent's disclosure lines, and the label
                     each locale calls itself by. Never re-typed onto a page.
  MANIFESTO*.md      the manifesto prose, one file per locale. A locale without
                     one falls back to English and must say so on the page.
  site/copy/<code>.json   the page's own chrome: hero caption, badge section,
                     adopt section, colophon. This is site copy, not the
                     standard, so it lives with the site.

Adding a language is: add the locale to standard/*.json (done for eight
already), write site/copy/<code>.json, optionally write MANIFESTO.<code>.md,
and run this. No HTML and no JavaScript is copied or edited.

Every page is generated whole, including the language switcher, which is built
from the locales that have a copy file rather than hand-maintained on each page.
The per-locale runtime strings are generated too, as site/assets/copy.<code>.js:
one classic script that assigns window.NOT_ME, read by the single copies of
hero-chat.js and badge-ui.js. A module would not load from file://, and a second
copy of the logic per language is the drift this file exists to remove.

Run it, then commit the changed files:

    python tools/build_site.py

tests/test_site_manifesto.py::test_generated_files_are_up_to_date calls the
functions below in-process and compares, so running the suite never writes.
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
COPY = SITE / "copy"
ASSETS = SITE / "assets"


def standard(name):
    return json.loads((ROOT / "standard" / f"{name}.json").read_text(encoding="utf-8"))


TIERS_DOC = standard("tiers")
TIERS = TIERS_DOC["tiers"]
DISCLOSURE = standard("disclosure")
CLAIMS = standard("claims")

# The locale whose page is the site root, and whose manifesto stands in for a
# manifesto not yet translated.
ROOT_LOCALE = "en"

# The date in the masthead. Machine metadata about the document, in ISO form in
# every language, so it is not something a translator is asked to restate.
PUBLISHED = "2026-12-15"

# The manifesto section the tier cards stand in for, by its own number.
CARDS_SECTION = "3"

# The manifesto section the contamination grid illustrates. The grid is placed
# by the sentence it argues, not by a line number: see states_the_adoption_claim.
GRID_SECTION = "4"

# The manifesto section that tells a reader what to do. Its steps name the
# channels of every tier an agent belongs on, so the last thing a reader sees
# before deciding says which apps "Tier 2" and "Tier 1" actually mean, rather
# than sending them back up the page to section 3 to find out.
#
# Section 3 can hand that job to the cards because it is prose the register
# stands in for. Section 7 is a numbered list of actions, and the channels sit
# inside a step in the middle of a sentence the language owns — so the names are
# written in the manifesto and pinned here instead: the build refuses to render
# a page whose section 7 no longer lists a tier exactly as standard/tiers.json
# does. Adding a channel to the standard therefore fails the build until every
# manifesto's section 7 says so too, which is the drift this guards against.
# tests/test_taxonomy_parity.py holds the same line over the manifestos.
JOIN_SECTION = "7"

# ---- the contamination grid ------------------------------------------------
#
# The censor's archive at three levels of adoption, forty messages each, ten to
# a row. "h" is a message a human wrote, "s" one a declared agent wrote. The
# counts are 4, 20 and 40 of 40 — exactly the percentages the labels state, and
# tests/test_site_hero.py counts the cells rather than taking the labels' word
# for it. The scatter is hand-placed: a seeded shuffle would be a number nobody
# can check, and these are forty squares.

HUMAN = "h"
SYNTHETIC = "s"

ADOPTION = (10, 50, 100)

ARCHIVE = (
    "hhhhhhhhhh"
    "hhshhhhhhh"
    "hhhhhhshhh"
    "hhhshhhhhs",
    "hhshsshshh"
    "shsshshhsh"
    "hshhshsshs"
    "sshsshhssh",
    "ssssssssss"
    "ssssssssss"
    "ssssssssss"
    "ssssssssss",
)

# One cell is 60 units on a 72-unit pitch, so the gap between cells is a fifth
# of a cell at every size. A synthetic cell is the same 60-unit footprint drawn
# as a 50-unit square with a 10-unit stroke centred on its edge, which is why it
# is inset by 5: the two kinds of cell then occupy exactly the same grid.
COLUMNS = 10
ROWS = 4
CELL = 60
PITCH = 72
INSET = 5
INNER = 50
STROKE = 10
GRID_WIDTH = COLUMNS * CELL + (COLUMNS - 1) * (PITCH - CELL)
GRID_HEIGHT = ROWS * CELL + (ROWS - 1) * (PITCH - CELL)

HEADING = re.compile(r"^##\s+(\d+)\.\s+(.+?)\s*$")
LIST_ITEM = re.compile(r"^(\d+)\.\s+(.+?)\s*$")
# Block-level markdown this renderer does not implement. A bullet marker needs
# the trailing space, or "**If it's not encrypted, it's not me.**" reads as one.
BLOCK_MARKER = re.compile(r"^(#{1,6}\s|>|[-+*]\s|\||    )")

CODE_SPAN = re.compile(r"`([^`]+)`")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
BOLD = re.compile(r"\*\*([^*]+)\*\*")
EM = re.compile(r"\*([^*]+)\*")

PLACEHOLDER = re.compile(r"<[A-Z][A-Z0-9_]*>")

# The figure's own strings, derived from ADOPTION so that the copy a locale is
# asked for and the panels the builder draws cannot come to disagree about how
# many levels there are or what each one leaves behind.
CONTAMINATION = (
    tuple(f"contamination.adoption_{level}" for level in ADOPTION)
    + tuple(f"contamination.signal_{100 - level}" for level in ADOPTION)
    + ("contamination.human", "contamination.synthetic", "contamination.alt")
)

# Every string a locale's copy file has to carry, as dotted paths. Checked
# before anything is rendered, so a half-translated locale fails with the list
# of what is missing instead of shipping a page with holes in it.
REQUIRED = (
    "page.title",
    "page.description",
    "masthead.standard",
    "cover.campaign",
    "cover.proposition",
    "cover.payoff",
    "hero.label",
    "hero.chip",
    "hero.channel",
    "hero.caption",
    "manifesto.heading",
    "tier_policies.required",
    "tier_policies.recommended",
    "tier_policies.forbidden",
    "badge.heading",
    "badge.intro",
    "badge.template",
    "badge.placeholder",
    "badge.label",
    "badge.copy",
    "badge.copied",
    "badge.select",
    "badge.prompt",
    "badge.invalid",
    "badge.note",
    "adopt.heading",
    "adopt.body",
    "colophon",
) + CONTAMINATION

# hero.chat is a list, not a string; manifesto.untranslated is required exactly
# when the locale has no manifesto of its own, and forbidden when it has one.
OPTIONAL = ("manifesto.untranslated",)

# The badge strings that only exist at runtime, and so have to be handed to the
# script. badge.copy is not among them: it is the button's label in the markup,
# and badge-ui.js reads it back off the button rather than being told it twice.
#
# badge.template is the badge itself, with {handle} where the reader's handle
# goes. It is a translated line like any other — "Non-E2EE" was English jargon
# on all eight pages — so it lives in the copy file and reaches badge.js from
# here rather than being hard-coded once for every language.
BADGE_RUNTIME = ("template", "prompt", "invalid", "copied", "select")

SIDES = ("them", "agent")


# ---- text ------------------------------------------------------------------


def escape(text):
    """Text as page markup.

    The interpunct is written as an entity everywhere it appears — separators in
    the scan verdict, the tier headings, the channel runs and the colophon —
    rather than being an entity in some places and a bare character in others.
    One rule, applied by one function, so no page can spell it two ways.
    """
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("·", "&middot;")
    )


def attribute(text):
    return escape(text).replace('"', "&quot;")


def render_inline(text):
    """Markdown inline spans, as the manifestos and the copy files use them.

    Code spans are pulled out first and put back last so that a backtick run
    containing an asterisk or a bracket is never reinterpreted as emphasis or as
    a link.
    """
    spans = []

    def stash(match):
        spans.append(match.group(1))
        return f"\x00{len(spans) - 1}\x00"

    text = CODE_SPAN.sub(stash, text)
    text = escape(text)
    text = LINK.sub(lambda m: f'<a href="{escape(m.group(2))}">{m.group(1)}</a>', text)
    text = BOLD.sub(r"<strong>\1</strong>", text)
    text = EM.sub(r"<em>\1</em>", text)

    if "*" in text:
        raise ValueError(f"unbalanced emphasis in: {text}")

    return re.sub(
        r"\x00(\d+)\x00",
        lambda m: f"<code>{escape(spans[int(m.group(1))])}</code>",
        text,
    )


def filled(template, code):
    """A disclosure string with the locale's own example values substituted.

    The demo conversation illustrates the standard with the forms the standard
    actually declares for that language — Slovak needs Janou and Janu where
    English needs Jana — so the examples come from standard/disclosure.json and
    are never restated in the copy file.
    """
    text = template
    for placeholder in DISCLOSURE["locales"][code]["placeholders"]:
        text = text.replace(placeholder["token"], placeholder["example"])
    left = PLACEHOLDER.findall(text)
    if left:
        raise ValueError(f"{code} declares no example for {left}")
    return text


# ---- the locale register ---------------------------------------------------


def locales():
    """Every locale with a page, in the order standard/disclosure.json declares.

    Membership comes from site/copy/, order comes from the standard. Dropping a
    copy file in is therefore the whole of adding a language to the site, and
    the language switcher, the tests and the build all pick it up from there.
    """
    declared = list(DISCLOSURE["locales"])
    present = {path.stem for path in COPY.glob("*.json")}
    unknown = present - set(declared)
    if unknown:
        raise ValueError(
            f"site/copy/ has {sorted(unknown)}, which standard/disclosure.json "
            "does not declare — add the locale to the standard first"
        )
    return [code for code in declared if code in present]


def copy_for(code):
    page = json.loads((COPY / f"{code}.json").read_text(encoding="utf-8"))
    check_copy(code, page)
    return page


def leaves(node, prefix=""):
    """Every dotted path in a copy file, treating a list as a leaf."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield from leaves(value, f"{prefix}{key}.")
    else:
        yield prefix.rstrip(".")


def at(page, path):
    node = page
    for key in path.split("."):
        node = node[key]
    return node


def check_copy(code, page):
    """Everything wrong with a locale's copy, in one exception.

    A translator adding the seventh language should not have to run the site to
    find out which key they spelled wrong, and a locale that quietly renders an
    empty caption is worse than one that refuses to build.
    """
    present = set(leaves(page))
    problems = []

    missing = [path for path in REQUIRED + ("hero.chat",) if path not in present]
    if missing:
        problems.append(f"missing {missing}")

    unknown = sorted(present - set(REQUIRED) - set(OPTIONAL) - {"hero.chat"})
    if unknown:
        problems.append(f"does not belong here: {unknown}")

    for path in REQUIRED:
        if path in present:
            value = at(page, path)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"{path} is not a non-empty string")

    for tier in TIERS:
        policy = tier["agent_policy"]
        if f"tier_policies.{policy}" not in present:
            problems.append(f"tier {tier['id']} needs tier_policies.{policy}")

    problems += chat_problems(code, page)
    problems += manifesto_problems(code, page)

    if problems:
        raise ValueError(f"site/copy/{code}.json: " + "; ".join(problems))


def chat_problems(code, page):
    entries = at(page, "hero.chat") if "hero.chat" in set(leaves(page)) else []
    if not isinstance(entries, list) or not entries:
        return ["hero.chat must be a non-empty list of messages"]

    problems = []
    for index, entry in enumerate(entries):
        where = f"hero.chat[{index}]"
        if not entry.get("who", "").strip():
            problems.append(f"{where} has no who")
        if entry.get("side") not in SIDES:
            problems.append(f"{where}.side must be one of {SIDES}")
        key = entry.get("disclosure")
        if key and entry.get("text"):
            problems.append(f"{where} gives both text and disclosure")
        elif key:
            if entry.get("side") != "agent":
                problems.append(f"{where} quotes the disclosure but is not the agent")
            if key not in DISCLOSURE["strings"]:
                problems.append(f"{where} quotes unknown disclosure string {key!r}")
            elif code not in DISCLOSURE["strings"][key]:
                problems.append(f"standard/disclosure.json has no {key} for {code}")
        elif not entry.get("text", "").strip():
            problems.append(f"{where} has neither text nor disclosure")
    return problems


def manifesto_problems(code, page):
    """The notice is required exactly when the manifesto is not translated.

    Both mistakes are silent otherwise: a locale whose manifesto is still in
    English and does not say so is passing off a translation it has not made,
    and a locale that keeps the notice after being translated is telling readers
    to go and read the English one that is no longer there."""
    translated = (ROOT / manifesto_name(code)).exists()
    declared = "untranslated" in page.get("manifesto", {})
    if translated and declared:
        return [
            f"manifesto.untranslated is set, but {manifesto_name(code)} exists — "
            "drop the notice"
        ]
    if not translated and not declared:
        return [
            f"there is no {manifesto_name(code)}, so manifesto.untranslated has "
            "to say on the page that the manifesto below is still in "
            f"{DISCLOSURE['locales'][ROOT_LOCALE]['label']}"
        ]
    return []


def manifesto_name(code):
    return "MANIFESTO.md" if code == ROOT_LOCALE else f"MANIFESTO.{code}.md"


def manifesto_source(code):
    """(path, translated) — the markdown this locale's manifesto is rendered from."""
    path = ROOT / manifesto_name(code)
    if path.exists():
        return path, True
    return ROOT / manifesto_name(ROOT_LOCALE), False


def page_path(code):
    return SITE / "index.html" if code == ROOT_LOCALE else SITE / code / "index.html"


def strings_path(code):
    return ASSETS / f"copy.{code}.js"


def prefix(code):
    """The path from a locale's page back to site/."""
    return "" if code == ROOT_LOCALE else "../"


def href(here, there):
    """The link one locale's page uses to reach another's.

    Every href names index.html rather than the directory: under file:// a
    directory href opens a file listing, because nothing resolves the index.
    """
    target = "index.html" if there == ROOT_LOCALE else f"{there}/index.html"
    return prefix(here) + target


# ---- the manifesto ---------------------------------------------------------


def is_ordered_list(lines):
    """True for a real numbered list, false for a Slovak date.

    Slovak writes dates as "9. júla 2026", and MANIFESTO.sk.md opens section 1
    with exactly that. Matching `\\d+\\. ` alone turned the paragraph into a
    one-item <ol> and ate the "9.", so the site read "júla 2026 to Európsky
    parlament nezastavil". A list therefore has to be more than one line and has
    to count 1, 2, 3, … from the top, which "9." alone is not.
    """
    if len(lines) < 2:
        return False
    matches = [LIST_ITEM.match(line) for line in lines]
    if not all(matches):
        return False
    return [int(m.group(1)) for m in matches] == list(range(1, len(lines) + 1))


def parse_sections(markdown):
    """The numbered sections of a manifesto, as (number, title, blocks).

    Everything before the first `## n.` heading is the title, the standing rule
    and the version line, all three of which the page already states in its
    masthead and cover. Rendering them again would put two <h1>s on the page.

    Block kinds are ("p", text) and ("ol", [item, ...]). Anything else raises:
    a generator that silently drops a construct it does not understand is how
    the site quietly stops matching the manifesto.
    """
    sections = []
    for chunk in markdown.split("\n\n"):
        chunk = chunk.strip("\n")
        if not chunk:
            continue

        heading = HEADING.match(chunk)
        if heading:
            sections.append((heading.group(1), heading.group(2), []))
            continue

        if not sections:
            continue  # front matter, deliberately not rendered

        lines = chunk.split("\n")
        if is_ordered_list(lines):
            sections[-1][2].append(("ol", [LIST_ITEM.match(l).group(2) for l in lines]))
            continue

        if any(BLOCK_MARKER.match(line.lstrip()) for line in lines):
            raise ValueError(f"unsupported markdown block: {chunk[:60]!r}")

        sections[-1][2].append(("p", " ".join(line.strip() for line in lines)))

    if not sections:
        raise ValueError("no numbered sections found")
    return sections


def states_a_tier(paragraph):
    """True for a paragraph of the manifesto that states one tier of the taxonomy.

    Recognised by its run of channels, which tests/test_taxonomy_parity.py pins
    to standard/tiers.json in every manifesto. Matching the channels rather than
    "Tier n" means the rule reads the same list the cards are built from, so the
    prose and the cards cannot be about different taxonomies — and it holds for
    a locale whose manifesto is still the English one.
    """
    return any(", ".join(tier["channels"]) in paragraph for tier in TIERS)


def render_tiers(code, page):
    """The tier register, built from standard/tiers.json.

    Every string here is either the standard's own or the policy sentence for
    this tier's agent_policy. Nothing is re-worded on the way to the page.
    """
    lines = ['      <div id="tiers">']
    for tier in TIERS:
        lines += [
            f'        <div class="tier t{tier["id"]}">',
            f'          <p class="tier-n" aria-hidden="true">{tier["id"]}</p>',
            '          <div class="tier-text">',
            f'            <h3>Tier {tier["id"]} &middot; {escape(tier["name"][code])}</h3>',
            f'            <p class="def">{escape(tier["definition"][code])}</p>',
            f'            <p class="channels">{escape(" · ".join(tier["channels"]))}</p>',
            f'            <p class="policy">{escape(page["tier_policies"][tier["agent_policy"]])}</p>',
            "          </div>",
            "        </div>",
        ]
    lines.append("      </div>")
    return lines


def agent_tiers():
    """The tiers section 7 has a step for: the ones an agent belongs on.

    Read off agent_policy rather than listed by number, so a tier whose policy
    changes takes its step with it. Tier 0's answer is "no agent", so it has no
    step and no channels to name.
    """
    return [tier for tier in TIERS if tier["agent_policy"] != "forbidden"]


def tiers_the_steps_name(blocks):
    """The tiers whose channel run appears verbatim in a section's steps."""
    steps = "\n".join(
        item for kind, payload in blocks if kind == "ol" for item in payload
    )
    return {tier["id"] for tier in TIERS if ", ".join(tier["channels"]) in steps}


def states_the_adoption_claim(paragraph, code):
    """True for the paragraph of section 4 that makes the scaling claim.

    Recognised by standard/claims.json's canonical wording, which every
    manifesto carries verbatim and tests/test_claims.py pins in every language.
    Matching the claim rather than counting paragraphs means the figure lands on
    the sentence it argues in all eight locales, and that a manifesto rewritten
    around that sentence takes the figure with it instead of leaving it behind.
    """
    return CLAIMS["canonical"]["adoption_not_volume"][code] in paragraph


def cells(pattern, kind):
    """One panel's cells of one kind, as the `d` of a single path.

    Forty rects a panel is a hundred and twenty elements on the page for a
    picture with no interaction in it. One path per kind is six, and the shape
    of a cell is written once here instead of forty times in the markup.
    """
    drawn = []
    for index, cell in enumerate(pattern):
        if cell != kind:
            continue
        x = (index % COLUMNS) * PITCH
        y = (index // COLUMNS) * PITCH
        if kind == HUMAN:
            drawn.append(f"M{x} {y}h{CELL}v{CELL}h-{CELL}z")
        else:
            drawn.append(f"M{x + INSET} {y + INSET}h{INNER}v{INNER}h-{INNER}z")
    return "".join(drawn)


def render_contamination(page):
    """The censor's archive at three levels of adoption.

    Inline SVG for the cells, real text for everything a reader has to read:
    the labels and the legend are the locale's own copy, so no language is
    reading English off a picture, and none of it is in the path data.

    The figure carries an argument rather than a decoration, so it is one
    role="img" with the argument as its label. Its children are presentational
    by that role, which is the intended reading: a screen reader is given the
    point of the picture, not a tour of a hundred and twenty squares.
    """
    figure = page["contamination"]
    lines = [
        '      <figure id="contamination" class="contamination" role="img" '
        f'aria-label="{attribute(figure["alt"])}">',
        '        <div class="cgrid">',
    ]
    for pattern, level in zip(ARCHIVE, ADOPTION):
        lines += [
            '          <div class="cpanel">',
            f'            <p class="c-when">{escape(figure[f"adoption_{level}"])}</p>',
            f'            <svg class="c-cells" viewBox="0 0 {GRID_WIDTH} {GRID_HEIGHT}">',
        ]
        for kind, name in ((HUMAN, "human"), (SYNTHETIC, "synthetic")):
            path = cells(pattern, kind)
            if path:  # the full archive has no human cells left to draw
                lines.append(f'              <path class="c-{name}" d="{path}"/>')
        lines += [
            "            </svg>",
            f'            <p class="c-signal">{escape(figure[f"signal_{100 - level}"])}</p>',
            "          </div>",
        ]
    lines += [
        "        </div>",
        '        <p class="c-legend">',
        '          <span class="c-key"><span class="c-swatch c-human"></span>'
        f'{escape(figure["human"])}</span>',
        '          <span class="c-key"><span class="c-swatch c-synthetic"></span>'
        f'{escape(figure["synthetic"])}</span>',
        "        </p>",
        "      </figure>",
    ]
    return lines


def render_blocks(blocks, number, code, page):
    """One section's blocks, with the cards standing in for the tier prose and
    the contamination grid following the claim it illustrates."""
    lines = []
    cards_placed = False
    grid_placed = False
    for kind, payload in blocks:
        if kind == "p" and number == CARDS_SECTION and states_a_tier(payload):
            if not cards_placed:
                lines += render_tiers(code, page)
                cards_placed = True
            continue  # the cards say this, verbatim from the standard
        if kind == "p":
            lines.append(f"      <p>{render_inline(payload)}</p>")
            if number == GRID_SECTION and states_the_adoption_claim(payload, code):
                lines += render_contamination(page)
                grid_placed = True
        else:
            lines.append("      <ol>")
            for item in payload:
                lines.append(f"        <li>{render_inline(item)}</li>")
            lines.append("      </ol>")
    if number == GRID_SECTION and not grid_placed:
        # The figure exists to make one paragraph's argument visible. A section 4
        # that no longer makes that argument is a figure with nothing to
        # illustrate, and shipping it somewhere arbitrary is worse than stopping.
        raise ValueError(
            f"section {GRID_SECTION} no longer makes the adoption claim, so the "
            "contamination grid has nowhere to stand"
        )
    if number == CARDS_SECTION and not cards_placed:
        # Section 3 no longer states the tiers the way states_a_tier() looks for.
        # Shipping the cards nowhere, or the prose and the cards both, are the
        # two failures this replacement exists to prevent, so neither is allowed
        # to happen quietly.
        raise ValueError(
            f"section {CARDS_SECTION} states no tier, so the cards have no place to go"
        )
    if number == JOIN_SECTION:
        missing = {tier["id"] for tier in agent_tiers()} - tiers_the_steps_name(blocks)
        if missing:
            raise ValueError(
                f"section {JOIN_SECTION} does not name the channels of tier(s) "
                f"{sorted(missing, reverse=True)} exactly as standard/tiers.json "
                "lists them — the steps tell a reader which apps to act on, so "
                "update the manifesto rather than shipping a page that names a "
                "taxonomy the standard no longer has"
            )
    return lines


def render_manifesto(markdown, code, page):
    """The manifesto's sections, one block each: the head, then the prose."""
    blocks = []
    for index, (number, title, body) in enumerate(parse_sections(markdown), start=1):
        lines = [
            f'  <section class="block" id="manifesto-{index}">',
            f'    <h2><span class="h2-n">{number}</span>{render_inline(title)}</h2>',
            '    <div class="block-body manifesto-body">',
        ]
        lines += render_blocks(body, number, code, page)
        lines += ["    </div>", "  </section>"]
        blocks.append(lines)
    return blocks


# ---- the page --------------------------------------------------------------
#
# A block is a head and a body. The head is the section's own title, which the
# stylesheet hangs in the left margin on a wide screen and stacks above the
# prose on a narrow one; the body is one column set to a reading measure. The
# hero is the one block with no head, because its heading is the transcript.


def render_hero(page):
    hero = page["hero"]
    return [
        '  <section class="block" id="block-hero">',
        '    <div class="block-body">',
        f'      <section id="hero-chat" class="chat" aria-label="{attribute(hero["label"])}">',
        f'        <p class="chat-head"><span class="chip">{escape(hero["chip"])}</span> '
        f'<span>{escape(hero["channel"])}</span></p>',
        "      </section>",
        f'      <p class="caption">{escape(hero["caption"])}</p>',
        "    </div>",
        "  </section>",
    ]


def render_cover(code, page):
    """The first thing on the page: the proposition, at the top, in full.

    The order is identity, campaign, proposition, payoff, short form. NOT ME is
    the wordmark and is never translated; it names the document rather than
    making its case, so it sits above the message instead of being the message.
    The proposition is the <h1> because it is what the page is claiming, and the
    payoff is the conclusion that rule leads to — a separate sentence in a
    different mood, so it is its own paragraph rather than a second clause of
    the headline, but set close enough that the two read as one movement. The
    standard's own rule line survives under both as the short form — the
    sentence people repeat, which is not the same job as the sentence that
    states the rule.
    """
    cover = page["cover"]
    return [
        '<div class="cover">',
        '  <p class="wordmark"><span class="mark">NOT ME</span>'
        f'<span class="campaign">{escape(cover["campaign"])}</span></p>',
        f'  <h1 class="proposition">{escape(cover["proposition"])}</h1>',
        f'  <p class="payoff">{escape(cover["payoff"])}</p>',
        f'  <p class="rule-line">{escape(TIERS_DOC["rule"][code])}</p>',
        "</div>",
    ]


def render_manifesto_intro(page, translated):
    manifesto = page["manifesto"]
    lines = [
        '  <section class="block" id="block-manifesto">',
        f'    <h2>{escape(manifesto["heading"])}</h2>',
        '    <div class="block-body">',
    ]
    if not translated:
        # The gap is stated on the page, in the reader's language, rather than
        # left for them to discover by hitting a wall of English.
        lines.append(
            f'      <p class="pending">{render_inline(manifesto["untranslated"])}</p>'
        )
    lines += ["    </div>", "  </section>"]
    return lines


def render_badge(page):
    badge = page["badge"]
    return [
        '  <section class="block" id="block-badge">',
        f'    <h2>{escape(badge["heading"])}</h2>',
        '    <div class="block-body">',
        f'      <p>{render_inline(badge["intro"])}</p>',
        '      <form id="badge-form" autocomplete="off">',
        f'        <input id="badge-input" type="text" placeholder="{attribute(badge["placeholder"])}" '
        f'aria-label="{attribute(badge["label"])}">',
        f'        <button id="badge-copy" type="button">{escape(badge["copy"])}</button>',
        "      </form>",
        '      <div id="badge-output" role="status" aria-live="polite"></div>',
        f'      <p class="badge-note">{escape(badge["note"])}</p>',
        "    </div>",
        "  </section>",
    ]


def render_adopt(page):
    adopt = page["adopt"]
    return [
        '  <section class="block" id="block-adopt">',
        f'    <h2>{escape(adopt["heading"])}</h2>',
        '    <div class="block-body">',
        f'      <p>{render_inline(adopt["body"])}</p>',
        "    </div>",
        "  </section>",
    ]


def render_switcher(code):
    """Every other locale, named in its own language.

    Built from the register rather than typed into each page: at eight locales a
    hand-maintained switcher is fifty-six links to keep in step, and the first
    one anybody forgets is the one pointing back at the language they left.
    """
    others = [other for other in locales() if other != code]
    if not others:
        return ['    <span class="doc-lang"></span>']
    lines = ['    <span class="doc-lang">']
    for other in others:
        label = DISCLOSURE["locales"][other]["label"]
        lines.append(
            f'      <a href="{href(code, other)}" hreflang="{other}" lang="{other}">'
            f"{escape(label)}</a>"
        )
    lines.append("    </span>")
    return lines


def render_page(code):
    page = copy_for(code)
    source, translated = manifesto_source(code)

    head = [
        "<!doctype html>",
        f'<html lang="{code}">',
        "<head>",
        '<meta charset="utf-8">',
        f"<!-- GENERATED by tools/build_site.py from site/copy/{code}.json, "
        f"standard/*.json and {source.name}. Edit those, not this. -->",
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f'<title>{escape(page["page"]["title"])}</title>',
        f'<meta name="description" content="{attribute(page["page"]["description"])}">',
        f'<link rel="stylesheet" href="{prefix(code)}assets/style.css">',
        "</head>",
        "<body>",
    ]

    masthead = (
        [
            '<header class="masthead">',
            '  <p class="docline">',
            '    <span class="doc-id">NOT ME</span>',
            f'    <span>{escape(page["masthead"]["standard"])}</span>',
            f"    <span>{PUBLISHED}</span>",
        ]
        + render_switcher(code)
        + ["  </p>", "</header>"]
    )

    cover = render_cover(code, page)

    blocks = (
        [render_hero(page), render_manifesto_intro(page, translated)]
        + render_manifesto(source.read_text(encoding="utf-8"), code, page)
        + [render_badge(page), render_adopt(page)]
    )

    body = ["<main>"]
    for block in blocks:
        body += [""] + block
    body += ["", "</main>"]

    footer = [
        '<footer class="colophon">',
        f'  <p>{escape(page["colophon"])}</p>',
        "</footer>",
    ]

    # Order matters and nothing but order enforces it: copy.<code>.js declares
    # the strings the other two read, and badge.js declares buildBadge. All four
    # are classic scripts, because a module script is not fetched from file://.
    scripts = [
        f'<script src="{prefix(code)}assets/copy.{code}.js"></script>',
        f'<script src="{prefix(code)}assets/hero-chat.js"></script>',
        f'<script src="{prefix(code)}assets/badge.js"></script>',
        f'<script src="{prefix(code)}assets/badge-ui.js"></script>',
        "</body>",
        "</html>",
    ]

    parts = [head, masthead, cover, body, footer, scripts]
    return "\n\n".join("\n".join(part) for part in parts) + "\n"


# ---- the runtime strings ---------------------------------------------------


def chat_script(code, page):
    """The demo conversation, as the page will render it.

    The human's lines are the locale's own copy. The agent's are pulled from
    standard/disclosure.json and substituted here, so the normative wording on
    the page cannot drift from the normative wording of the standard, in any
    language, without the build changing.
    """
    entries = []
    for entry in page["hero"]["chat"]:
        key = entry.get("disclosure")
        text = filled(DISCLOSURE["strings"][key][code], code) if key else entry["text"]
        entries.append({"who": entry["who"], "side": entry["side"], "text": text})
    return entries


def render_strings(code):
    """site/assets/copy.<code>.js — one locale's strings, as a classic script."""
    page = copy_for(code)
    data = {
        "chat": chat_script(code, page),
        "badge": {key: page["badge"][key] for key in BADGE_RUNTIME},
    }
    # "<" cannot appear raw inside a <script> element without risking an early
    # close; < is the same character to the JSON parser and to a reader.
    body = json.dumps(data, ensure_ascii=False, indent=2).replace("<", "\\u003c")
    return (
        f"// GENERATED by tools/build_site.py from site/copy/{code}.json and\n"
        "// standard/disclosure.json. Edit those, not this.\n"
        "//\n"
        "// The logic that reads these strings is in hero-chat.js and badge-ui.js,\n"
        "// one copy for every language. A classic script, assigning a global,\n"
        "// because a module script is blocked when the page is opened from file://.\n"
        f"window.NOT_ME = {body};\n"
    )


# ---- build -----------------------------------------------------------------


def build(code):
    """The page as it should be on disk. Reads only; writes nothing."""
    return render_page(code)


def build_strings(code):
    """The strings file as it should be on disk. Reads only; writes nothing."""
    return render_strings(code)


def main():
    written = []
    for code in locales():
        page = page_path(code)
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(build(code), encoding="utf-8")
        strings_path(code).write_text(build_strings(code), encoding="utf-8")
        written.append(code)
    print("wrote " + ", ".join(f"{code} ({page_path(code).relative_to(ROOT)})" for code in written))


if __name__ == "__main__":
    main()
