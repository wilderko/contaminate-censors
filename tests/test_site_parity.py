"""Every locale's page, held to the same shape and to the same standard.

There used to be two hand-written pages and a test comparing English to Slovak.
The pages are generated now, from one template and one copy file per locale, so
these tests check the property that arrangement is supposed to guarantee: every
page the site publishes has the same sections, the same ids and the same wiring,
carries its own locale's copy in every one of them, and quotes the standard
rather than restating it.

Nothing here names a language. The locale register is read off site/copy/, so a
locale added by dropping in one JSON file is a locale this file already covers —
and a locale whose copy or page has drifted fails here rather than shipping.
"""
import importlib.util
import itertools
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
COPY = SITE / "copy"
ASSETS = SITE / "assets"

# The scripts that hold the logic, one copy each for every language.
SHARED_SCRIPTS = ("hero-chat.js", "badge.js", "badge-ui.js")


def _load_build_site():
    """Load tools/build_site.py by path; `tools/` is not a package."""
    path = ROOT / "tools" / "build_site.py"
    spec = importlib.util.spec_from_file_location("build_site", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_site = _load_build_site()


def standard(name):
    return json.loads((ROOT / "standard" / name).read_text(encoding="utf-8"))


DISCLOSURE = standard("disclosure.json")


def locales():
    """Every locale the site publishes, in the order the standard declares them.

    Read off the filesystem on purpose: the list of languages lives in exactly
    one place — the copy files — and a test that repeated it here would pass
    while a new locale went unchecked.
    """
    declared = list(DISCLOSURE["locales"])
    present = {path.stem for path in COPY.glob("*.json")}
    assert present, "site/copy/ has no locales"
    assert present <= set(declared), f"undeclared locales: {sorted(present - set(declared))}"
    return [code for code in declared if code in present]


LOCALES = locales()


def page(code):
    return SITE / "index.html" if code == "en" else SITE / code / "index.html"


def read(code):
    return page(code).read_text(encoding="utf-8")


def strings(code):
    return (ASSETS / f"copy.{code}.js").read_text(encoding="utf-8")


def copy(code):
    return json.loads((COPY / f"{code}.json").read_text(encoding="utf-8"))


def at(node, path):
    for key in path.split("."):
        node = node[key]
    return node


def human_lines(code):
    lines = [
        entry["text"]
        for entry in copy(code)["hero"]["chat"]
        if entry["side"] == "them"
    ]
    assert lines, f"{code} demo has no incoming messages"
    return lines


# The demo owner is Jana, and the values her name takes are the examples the
# standard itself declares for each locale — nominative (kto? Jana), accusative
# (koho? Janu) and instrumental (s kým? Janou) for Slovak, one form for English.
# Reading them from standard/disclosure.json rather than restating them here
# means a locale added later needs no edit to this file, and the demo page can
# never illustrate the standard with a form the standard does not declare.
def filled(key, code):
    """A disclosure string as the demo conversation renders it."""
    text = DISCLOSURE["strings"][key][code]
    for placeholder in DISCLOSURE["locales"][code]["placeholders"]:
        text = text.replace(placeholder["token"], placeholder["example"])
    left = re.findall(r"<[A-Z][A-Z0-9_]*>", text)
    assert not left, f"{code} declares no example for {left}"
    return text


def test_the_site_publishes_every_locale_the_standard_declares():
    """A guard on the guard: if the register ever came back empty or short,
    every loop below would pass by iterating nothing. The standard speaks eight
    languages and the site now publishes all eight, so anything less is a page
    that was dropped rather than a language that was never added."""
    assert set(LOCALES) == set(DISCLOSURE["locales"])
    assert len(LOCALES) >= 8


def test_every_locale_has_a_page_and_a_strings_file():
    for code in LOCALES:
        assert page(code).exists(), f"{code} has no page"
        assert (ASSETS / f"copy.{code}.js").exists(), f"{code} has no strings file"


def test_every_page_exposes_the_same_element_ids():
    ids = {code: set(re.findall(r'id="([^"]+)"', read(code))) for code in LOCALES}
    reference = ids["en"]
    for code, found in ids.items():
        assert found == reference, (
            f"{code} differs from en: missing {sorted(reference - found)}, "
            f"extra {sorted(found - reference)}"
        )


def test_every_page_has_the_same_number_of_sections():
    counts = {code: len(re.findall(r"<h2[ >]", read(code))) for code in LOCALES}
    assert len(set(counts.values())) == 1, f"section counts differ: {counts}"
    assert counts["en"] > 0


def test_every_page_declares_its_own_language():
    for code in LOCALES:
        assert f'<html lang="{code}">' in read(code)


def test_every_page_links_to_every_other_locale_by_name_and_by_filename():
    """The switcher is generated from the register, so this is what that has to
    produce: on every page, a link to every other locale, labelled in that
    locale's own language, resolving to a file that exists. A directory href
    would open a listing under file://, which is why the filename is asserted."""
    for code in LOCALES:
        body = read(code)
        for other in LOCALES:
            label = DISCLOSURE["locales"][other]["label"]
            if other == code:
                assert f'lang="{other}">{label}</a>' not in body, (
                    f"{code} links to itself"
                )
                continue
            href = build_site.href(code, other)
            assert f'<a href="{href}" hreflang="{other}" lang="{other}">{label}</a>' in body, (
                f"{code} does not link to {other}"
            )
            assert (page(code).parent / href).resolve() == page(other).resolve()
            assert "." in href.rstrip("/").split("/")[-1]


def test_every_page_uses_asset_paths_that_resolve_from_where_it_sits():
    for code in LOCALES:
        for href in re.findall(r'(?:href|src)="([^"]*assets/[^"]+)"', read(code)):
            assert (page(code).parent / href).resolve().exists(), f"{code}: {href} is dead"


def test_every_page_loads_the_shared_logic_and_its_own_strings():
    """One copy of the logic for every language, and the strings before it.

    copy.<locale>.js declares window.NOT_ME; hero-chat.js and badge-ui.js read
    it. Nothing but source order enforces that, and a page that loaded them the
    other way round would render an empty chat box."""
    for code in LOCALES:
        body = read(code)
        prefix = "" if code == "en" else "../"
        own = f'<script src="{prefix}assets/copy.{code}.js"></script>'
        assert own in body, f"{code} does not load its own strings"
        for script in SHARED_SCRIPTS:
            tag = f'<script src="{prefix}assets/{script}"></script>'
            assert tag in body, f"{code} does not load {script}"
        for reader in ("hero-chat.js", "badge-ui.js"):
            assert body.index(own) < body.index(reader), (
                f"{code} loads {reader} before the strings it reads"
            )


def test_no_locale_has_its_own_copy_of_the_logic():
    """The whole point of the rework: adding a language adds content, not code.

    site/assets holds the logic once and one generated strings file per locale,
    and nothing else. hero-chat.sk.js and badge-ui.sk.js were the drift this
    replaced, so their shape is what is banned here."""
    found = {path.name for path in ASSETS.glob("*.js")}
    expected = set(SHARED_SCRIPTS) | {f"copy.{code}.js" for code in LOCALES}
    assert found == expected, (
        f"unexpected scripts: {sorted(found - expected)}; missing {sorted(expected - found)}"
    )


def test_every_page_states_the_rule_and_the_tiers_of_the_standard():
    tiers = standard("tiers.json")
    for code in LOCALES:
        body = read(code)
        assert build_site.escape(tiers["rule"][code]) in body, f"{code} does not state the rule"
        for tier in tiers["tiers"]:
            assert build_site.escape(tier["name"][code]) in body
        for messenger in ("Signal", "SimpleX", "Threema"):
            assert messenger in body


def test_every_page_quotes_the_tier_definitions_verbatim():
    """The definitions are normative: a re-translation on the page would make
    the site and standard/tiers.json disagree about what a tier is."""
    for code in LOCALES:
        body = read(code)
        for tier in standard("tiers.json")["tiers"]:
            assert build_site.escape(tier["definition"][code]) in body, (
                f"{code}: tier {tier['id']} definition re-worded"
            )


# Every copy string that reaches the page, and every one that reaches the
# script instead. A page missing one of these has a section that did not come
# from its own copy file — which is exactly how a locale goes stale.
ON_THE_PAGE = (
    "page.title",
    "page.description",
    "masthead.standard",
    "cover.campaign",
    "cover.proposition",
    "cover.payoff",
    "contamination.adoption_10",
    "contamination.adoption_50",
    "contamination.adoption_100",
    "contamination.signal_90",
    "contamination.signal_50",
    "contamination.signal_0",
    "contamination.human",
    "contamination.synthetic",
    "contamination.alt",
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
    "badge.placeholder",
    "badge.label",
    "badge.copy",
    "badge.note",
    "adopt.heading",
    "colophon",
)

IN_THE_SCRIPT = (
    "badge.template",
    "badge.prompt",
    "badge.invalid",
    "badge.copied",
    "badge.select",
)

# The badge as section 7 offers it to be copied: a code span opening with the
# robot. One per manifesto.
BADGE_SPAN = re.compile(r"`(🤖[^`]*)`")


def test_every_page_carries_its_own_locales_copy_in_every_section():
    for code in LOCALES:
        body = read(code)
        page_copy = copy(code)
        for path in ON_THE_PAGE:
            value = build_site.escape(at(page_copy, path))
            assert value in body, f"{code}: {path} is not on the page"


def test_every_strings_file_carries_the_runtime_copy():
    for code in LOCALES:
        body = strings(code)
        for path in IN_THE_SCRIPT:
            assert json.dumps(at(copy(code), path), ensure_ascii=False)[1:-1] in body, (
                f"{code}: {path} never reaches the browser"
            )


def test_every_badge_generator_produces_the_badge_its_own_manifesto_states():
    """The badge lives in two places on every page — printed in step 4 of the
    manifesto, and generated from the reader's own handle by the form below it —
    and the two used to be one hard-coded English string in badge.js and eight
    hand-written lines in the manifestos. This is the assertion that they are
    now the same sentence: the locale's template with an example handle in it is
    exactly the line its manifesto tells the reader to post.

    The handle is read out of the manifesto rather than tabulated here, so a
    locale is free to write the placeholder in its own language — and it still
    has to be a handle the generator would accept, or the printed badge is
    advertising something the form would refuse."""
    for code in LOCALES:
        template = at(copy(code), "badge.template")
        assert "{handle}" in template, f"{code}: the template has nowhere to put a handle"
        assert template.endswith("{handle}"), f"{code}: the handle is not the last thing in the badge"
        assert template.startswith("🤖 "), f"{code}: the badge lost the robot"
        assert " = " in template, f"{code}: the badge lost the equation it is built on"
        assert "Signal" in template, f"{code}: the badge does not point at Signal"

        source, translated = build_site.manifesto_source(code)
        assert translated, f"{code} has no manifesto of its own to agree with"
        printed = BADGE_SPAN.findall(source.read_text(encoding="utf-8"))
        assert len(printed) == 1, f"{code}: manifesto states {len(printed)} badges"

        prefix = template[: -len("{handle}")]
        assert printed[0].startswith(prefix), (
            f"{code}: the manifesto's badge is not the generator's:\n"
            f"  manifesto {printed[0]!r}\n  template  {template!r}"
        )
        handle = printed[0][len(prefix) :]
        assert re.fullmatch(r"[A-Za-z0-9._-]{1,64}", handle), (
            f"{code}: the manifesto's example handle {handle!r} is one the "
            "badge generator would reject"
        )


def test_a_locale_whose_manifesto_is_not_translated_says_so_on_the_page():
    """The one thing a locale is allowed to be missing, and the one thing it is
    not allowed to be quiet about. A page whose manifesto is still English says
    that in its own language; a page whose manifesto is its own carries the
    canonical claim of standard/claims.json in that language, which the English
    fallback cannot."""
    claim = standard("claims.json")["canonical"]["evidentiary_value"]
    for code in LOCALES:
        body = read(code)
        source, translated = build_site.manifesto_source(code)
        if translated:
            assert source.name == build_site.manifesto_name(code)
            assert claim[code] in body, f"{code}: the manifesto does not make the canonical claim"
            assert 'class="pending"' not in body, f"{code} is translated but still apologising"
        else:
            notice = copy(code)["manifesto"]["untranslated"]
            assert f'<p class="pending">{build_site.escape(notice)}</p>' in body, (
                f"{code}: the manifesto is English and the page does not say so"
            )


def test_no_page_or_script_makes_a_forbidden_liability_claim():
    """Checked in every language against every language's list: the phrase that
    matters is the one a reader of that page would recognise, and a page can
    quote another locale's wording by accident."""
    claims = standard("claims.json")
    surfaces = [page(code) for code in LOCALES]
    surfaces += sorted(ASSETS.glob("*.js"))
    for path in surfaces:
        body = path.read_text(encoding="utf-8").lower()
        for locale, phrases in claims["forbidden_phrases"].items():
            for phrase in phrases:
                assert phrase.lower() not in body, (
                    f"{path.name} contains a forbidden {locale} claim: {phrase}"
                )


def test_every_hero_chat_quotes_its_locales_disclosure_verbatim():
    """The agent's normative lines are the standard's, in every language, with
    the standard's own example values substituted. They are pulled from
    standard/disclosure.json at build time, so this is the assertion that the
    pull actually happened for every locale rather than for the first one."""
    for code in LOCALES:
        body = strings(code)
        for key in ("opening", "bot_question"):
            expected = json.dumps(filled(key, code), ensure_ascii=False)[1:-1]
            assert expected in body, f"{code}: the demo does not quote {key} verbatim"


def test_every_demo_opens_with_the_disclosure_and_answers_the_bot_question():
    for code in LOCALES:
        agent = [e for e in copy(code)["hero"]["chat"] if e["side"] == "agent"]
        quoted = [e.get("disclosure") for e in agent]
        assert quoted[0] == "opening", f"{code}: the demo does not open with the disclosure"
        assert "bot_question" in quoted, f"{code}: the demo never asks whether it is a bot"


def test_no_two_demo_conversations_send_the_same_message():
    """Identical human lines in two locales means one of them was left
    untranslated, whichever way round it happened."""
    for first, second in itertools.combinations(LOCALES, 2):
        shared = set(human_lines(first)) & set(human_lines(second))
        assert not shared, f"{first} and {second} both send {shared}"


def test_every_demo_has_the_same_number_of_messages():
    counts = {code: len(copy(code)["hero"]["chat"]) for code in LOCALES}
    assert len(set(counts.values())) == 1, f"demo lengths differ: {counts}"


# The English and Slovak demos were once forked from one another and the
# incoming messages were never translated: the English page shipped "ahoj, mas
# cas vo stvrtok?" with English replies. Both are now data rather than code, but
# the mistake is worth keeping a regression test for on the two locales it
# actually happened to.
SLOVAK_WORDS = ("ahoj", "mas", "cas", "stvrtok", "aha", "si bot", "tak")
ENGLISH_WORDS = ("hey", "thursday", "free", "you", " u ", "r u")


def contains_word(text, word):
    return re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", text) is not None


def test_the_english_demo_conversation_is_entirely_in_english():
    for line in human_lines("en"):
        for word in SLOVAK_WORDS:
            assert not contains_word(line.lower(), word), (
                f"the English demo has a Slovak incoming message: {line!r}"
            )


def test_the_slovak_demo_conversation_is_entirely_in_slovak():
    for line in human_lines("sk"):
        for word in ENGLISH_WORDS:
            assert not contains_word(line.lower(), word), (
                f"the Slovak demo has an English incoming message: {line!r}"
            )


# ---- what a half-added locale does -----------------------------------------


def missing(code, path):
    """One locale's copy with one string taken out of it."""
    page_copy = copy(code)
    node = page_copy
    keys = path.split(".")
    for key in keys[:-1]:
        node = node[key]
    del node[keys[-1]]
    return page_copy


def raises(code, page_copy, needle):
    try:
        build_site.check_copy(code, page_copy)
    except ValueError as error:
        assert needle in str(error), f"expected {needle!r} in: {error}"
        return
    raise AssertionError(f"check_copy accepted a copy file that is {needle}")


def test_a_locale_missing_a_string_fails_loudly():
    """Every string a page needs is checked before anything is rendered, so the
    seventh translator finds out from the build and not from the page."""
    for path in ("hero.caption", "badge.copied", "masthead.standard", "colophon"):
        raises("en", missing("en", path), f"missing ['{path}']")


def test_a_locale_with_a_key_that_does_not_belong_fails_loudly():
    page_copy = copy("en")
    page_copy["manifesto"]["notice"] = "typo for untranslated"
    raises("en", page_copy, "does not belong here")


def test_a_locale_with_an_empty_string_fails_loudly():
    page_copy = copy("en")
    page_copy["hero"]["caption"] = "   "
    raises("en", page_copy, "hero.caption is not a non-empty string")


def test_a_locale_whose_manifesto_is_missing_must_declare_the_notice():
    """Every published locale now has its own manifesto, so the rule is checked
    against the state the next locale arrives in rather than against one of
    ours: no MANIFESTO.<code>.md on disk, and no notice saying so."""
    assert not (ROOT / build_site.manifesto_name("xx")).exists()
    problems = build_site.manifesto_problems("xx", {"manifesto": {}})
    assert problems, "a locale with no manifesto and no notice was accepted"
    assert "there is no MANIFESTO.xx.md" in problems[0]
    assert not build_site.manifesto_problems("xx", {"manifesto": {"untranslated": "x"}})


def test_every_published_locale_has_its_own_manifesto():
    """The fallback is for a locale in transit. A locale the site publishes with
    the English manifesto under it is a locale that is not finished, and it is
    worth failing rather than shipping quietly."""
    for code in LOCALES:
        _, translated = build_site.manifesto_source(code)
        assert translated, f"{code} still falls back to the English manifesto"


def test_a_locale_whose_manifesto_arrives_must_drop_the_notice():
    page_copy = copy("en")
    page_copy["manifesto"]["untranslated"] = "still being translated"
    raises("en", page_copy, "drop the notice")


def test_a_demo_line_that_quotes_nothing_and_says_nothing_fails_loudly():
    page_copy = copy("en")
    page_copy["hero"]["chat"][0] = {"who": "Marek", "side": "them"}
    raises("en", page_copy, "hero.chat[0] has neither text nor disclosure")


def test_a_demo_line_that_quotes_an_unknown_disclosure_fails_loudly():
    page_copy = copy("en")
    page_copy["hero"]["chat"][1] = {"who": "x", "side": "agent", "disclosure": "greeting"}
    raises("en", page_copy, "unknown disclosure string 'greeting'")
