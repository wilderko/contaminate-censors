import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
EN = SITE / "index.html"
SK = SITE / "sk" / "index.html"
SK_SCRIPTS = (SITE / "assets" / "hero-chat.sk.js", SITE / "assets" / "badge-ui.sk.js")


def standard(name):
    return json.loads((ROOT / "standard" / name).read_text(encoding="utf-8"))


# The demo owner is Jana, and the values her name takes are the examples the
# standard itself declares for each locale — nominative (kto? Jana), accusative
# (koho? Janu) and instrumental (s kým? Janou) for Slovak, one form for English.
# Reading them from standard/disclosure.json rather than restating them here
# means a locale added later needs no edit to this file, and the demo page can
# never illustrate the standard with a form the standard does not declare.
def demo_values(locale):
    return {
        p["token"]: p["example"]
        for p in standard("disclosure.json")["locales"][locale]["placeholders"]
    }


def filled(template, locale):
    """A disclosure template as the demo conversation renders it."""
    text = template
    for placeholder, value in demo_values(locale).items():
        text = text.replace(placeholder, value)
    left = re.findall(r"<[A-Z][A-Z0-9_]*>", text)
    assert not left, f"{locale} declares no example for {left}"
    return text


def test_slovak_page_exists():
    assert SK.exists()


def test_both_pages_expose_the_same_element_ids():
    ids = lambda p: set(re.findall(r'id="([^"]+)"', p.read_text(encoding="utf-8")))
    assert ids(EN) == ids(SK)


def test_both_pages_have_the_same_number_of_sections():
    count = lambda p: len(re.findall(r"<h2[ >]", p.read_text(encoding="utf-8")))
    assert count(EN) == count(SK) > 0


def test_slovak_page_declares_its_language_and_links_back():
    """The link names index.html rather than the directory: under file:// a
    directory href opens a file listing, because nothing resolves the index."""
    body = SK.read_text(encoding="utf-8")
    assert '<html lang="sk">' in body
    assert 'href="../index.html"' in body


def test_english_page_links_to_the_slovak_page_by_filename():
    assert 'href="sk/index.html"' in EN.read_text(encoding="utf-8")


def test_slovak_page_uses_relative_asset_paths():
    body = SK.read_text(encoding="utf-8")
    assert '"../assets/style.css"' in body


def test_slovak_page_loads_the_slovak_scripts():
    body = SK.read_text(encoding="utf-8")
    assert '"../assets/hero-chat.sk.js"' in body
    assert '"../assets/badge-ui.sk.js"' in body


def test_slovak_page_states_the_rule_and_the_tiers():
    body = SK.read_text(encoding="utf-8")
    tiers = json.loads((ROOT / "standard" / "tiers.json").read_text(encoding="utf-8"))
    assert tiers["rule"]["sk"] in body
    for tier in tiers["tiers"]:
        assert tier["name"]["sk"] in body
    for messenger in ("Signal", "SimpleX", "Threema"):
        assert messenger in body


def test_slovak_page_quotes_the_tier_definitions_verbatim():
    """The definitions are normative: a re-translation on the page would make the
    site and standard/tiers.json disagree about what a tier is."""
    body = SK.read_text(encoding="utf-8")
    for tier in standard("tiers.json")["tiers"]:
        assert tier["definition"]["sk"] in body, f"tier {tier['id']} definition re-worded"


def test_slovak_page_quotes_the_canonical_evidentiary_claim_verbatim():
    body = SK.read_text(encoding="utf-8")
    assert standard("claims.json")["canonical"]["evidentiary_value"]["sk"] in body


def test_slovak_page_makes_no_forbidden_liability_claim():
    claims = standard("claims.json")
    for path in (SK,) + SK_SCRIPTS:
        body = path.read_text(encoding="utf-8").lower()
        for locale in ("en", "sk"):
            for phrase in claims["forbidden_phrases"][locale]:
                assert phrase.lower() not in body, f"{path.name} contains forbidden claim: {phrase}"


def test_slovak_hero_chat_quotes_the_slovak_disclosure_verbatim():
    disclosure = standard("disclosure.json")
    body = (SITE / "assets" / "hero-chat.sk.js").read_text(encoding="utf-8")
    assert filled(disclosure["strings"]["opening"]["sk"], "sk") in body


def test_slovak_hero_chat_quotes_the_slovak_bot_question_verbatim():
    disclosure = standard("disclosure.json")
    body = (SITE / "assets" / "hero-chat.sk.js").read_text(encoding="utf-8")
    assert filled(disclosure["strings"]["bot_question"]["sk"], "sk") in body


# The two demo scripts were forked from one another, and the incoming messages
# were never translated: the English page shipped "ahoj, mas cas vo stvrtok?"
# and "si bot?" with English replies, so the first thing an English reader saw
# was a conversation in a language the page is not written in. Only the human's
# lines differ between the files — the agent's are pinned to disclosure.json —
# so those are what these tests read.
HUMAN_LINE = re.compile(r'side:\s*"them",\s*text:\s*"([^"]+)"')
SLOVAK_WORDS = ("ahoj", "mas", "cas", "stvrtok", "aha", "si bot", "tak")
ENGLISH_WORDS = ("hey", "thursday", "free", "you", " u ", "r u")


def human_lines(name):
    body = (SITE / "assets" / name).read_text(encoding="utf-8")
    lines = HUMAN_LINE.findall(body)
    assert lines, f"{name} has no incoming messages to check"
    return lines


def contains_word(text, word):
    return re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", text) is not None


def test_the_english_demo_conversation_is_entirely_in_english():
    for line in human_lines("hero-chat.js"):
        for word in SLOVAK_WORDS:
            assert not contains_word(line.lower(), word), (
                f"the English demo has a Slovak incoming message: {line!r}"
            )


def test_the_slovak_demo_conversation_is_entirely_in_slovak():
    for line in human_lines("hero-chat.sk.js"):
        for word in ENGLISH_WORDS:
            assert not contains_word(line.lower(), word), (
                f"the Slovak demo has an English incoming message: {line!r}"
            )


def test_the_two_demo_conversations_share_no_message_text():
    """Identical human lines in both files means one language was left
    untranslated, whichever way round it happened."""
    english = set(human_lines("hero-chat.js"))
    slovak = set(human_lines("hero-chat.sk.js"))
    assert len(english) == len(slovak)
    assert not english & slovak, f"both demos send {english & slovak}"
