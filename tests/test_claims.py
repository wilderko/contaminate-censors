"""The manifesto, held to the standard it publishes — in every language.

There used to be one set of tests for the English manifesto and a shorter set
for the Slovak one, and everything the second set did not repeat went unchecked.
There are eight manifestos now, so the checks are tables keyed by locale and
parametrised over them: a language that is missing an entry fails here, and a
language whose entry is wrong fails by name rather than somewhere inside a loop.

The tables are the point. Writing a manifesto in a ninth language means adding a
row, and the row is the list of things a translation is not allowed to lose: the
seven headings in order, the two canonical claims verbatim, the vote that was
lost, and the date Meta began removing Instagram DM encryption.

What Telegram is is checked against standard/tiers.json rather than from a table
here, because the standard is where a channel's tier is decided.
"""
import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLAIMS = json.loads((ROOT / "standard" / "claims.json").read_text(encoding="utf-8"))
DISCLOSURE = json.loads(
    (ROOT / "standard" / "disclosure.json").read_text(encoding="utf-8")
)
TIERS = json.loads((ROOT / "standard" / "tiers.json").read_text(encoding="utf-8"))["tiers"]

LOCALES = tuple(DISCLOSURE["locales"])

# The seven sections, in the one order every manifesto keeps.
HEADINGS = {
    "en": [
        "What happened",
        "What we are not going to do",
        "The rule",
        "Why this works",
        "What it costs",
        "Where this comes from",
        "How to join",
    ],
    "sk": [
        "Čo sa stalo",
        "Čo robiť nebudeme",
        "Pravidlo",
        "Prečo to funguje",
        "Čo to stojí",
        "Odkiaľ to je",
        "Ako sa pridať",
    ],
    "de": [
        "Was passiert ist",
        "Was wir nicht tun werden",
        "Die Regel",
        "Warum das funktioniert",
        "Was es kostet",
        "Woher das kommt",
        "Wie du mitmachst",
    ],
    "fr": [
        "Ce qui s'est passé",
        "Ce que nous ne ferons pas",
        "La règle",
        "Pourquoi ça marche",
        "Ce que ça coûte",
        "D'où ça vient",
        "Comment s'y mettre",
    ],
    "es": [
        "Qué ha pasado",
        "Lo que no vamos a hacer",
        "La regla",
        "Por qué funciona",
        "Lo que cuesta",
        "De dónde viene esto",
        "Cómo sumarte",
    ],
    "it": [
        "Cos'è successo",
        "Quello che non faremo",
        "La regola",
        "Perché funziona",
        "Quanto costa",
        "Da dove viene",
        "Come partecipare",
    ],
    "pl": [
        "Co się stało",
        "Czego robić nie będziemy",
        "Zasada",
        "Dlaczego to działa",
        "Ile to kosztuje",
        "Skąd to się wzięło",
        "Jak dołączyć",
    ],
    "cs": [
        "Co se stalo",
        "Co dělat nebudeme",
        "Pravidlo",
        "Proč to funguje",
        "Co to stojí",
        "Odkud to je",
        "Jak se přidat",
    ],
}

# The facts a translation is most likely to soften, in each language's own
# words. `refusal` is the clause that keeps the Council's acceptance
# conditional: English states it as a deadline to accept, the other seven add
# the alternative outright.
FACTS = {
    "en": {
        "vote": "9 July 2026",
        "instagram": "8 May 2026",
    },
    "sk": {
        "vote": "9. júla 2026",
        "instagram": "8. mája 2026",
    },
    "de": {
        "vote": "9. Juli 2026",
        "instagram": "8. Mai 2026",
    },
    "fr": {
        "vote": "9 juillet 2026",
        "instagram": "8 mai 2026",
    },
    "es": {
        "vote": "9 de julio de 2026",
        "instagram": "8 de mayo de 2026",
    },
    "it": {
        "vote": "9 luglio 2026",
        "instagram": "8 maggio 2026",
    },
    "pl": {
        "vote": "9 lipca 2026",
        "instagram": "8 maja 2026",
    },
    "cs": {
        "vote": "9. července 2026",
        "instagram": "8. května 2026",
    },
}

SOURCES = (
    "https://fightchatcontrol.eu/chat-control-overview",
    "https://stateofsurveillance.org/articles/government/eu-chat-control-surveillance-architecture-2026/",
    "https://www.macrumors.com/2026/05/08/instagram-end-to-end-encryption/",
)

HEADING = re.compile(r"^##\s+\d*\.?\s*(.+?)\s*$", re.M)


def manifesto_path(code):
    return ROOT / ("MANIFESTO.md" if code == "en" else f"MANIFESTO.{code}.md")


def body(code):
    return manifesto_path(code).read_text(encoding="utf-8")


def channels_of(tier_id):
    return next(tier["channels"] for tier in TIERS if tier["id"] == tier_id)


def test_the_tables_name_every_locale_the_standard_declares():
    """The guard on every parametrised test below: a locale added to the standard
    with no row here would otherwise be checked by nothing at all."""
    assert set(HEADINGS) == set(LOCALES)
    assert set(FACTS) == set(LOCALES)
    assert len(LOCALES) >= 8


def test_the_tables_cover_every_manifesto_in_the_repository():
    """And the other direction: a manifesto on disk that no table knows about."""
    found = {path.name for path in ROOT.glob("MANIFESTO*.md")}
    assert found == {manifesto_path(code).name for code in LOCALES}


@pytest.mark.parametrize("code", LOCALES)
def test_every_declared_locale_has_a_manifesto(code):
    assert manifesto_path(code).exists()


@pytest.mark.parametrize("code", LOCALES)
def test_every_manifesto_has_the_same_seven_sections_in_the_same_order(code):
    """Counting sections or checking membership is not enough: both pass on
    shuffled headings, and the argument is built in this order."""
    found = HEADING.findall(body(code))
    assert found == HEADINGS[code], f"MANIFESTO {code} sections are {found}"


@pytest.mark.parametrize("code", LOCALES)
def test_every_manifesto_states_both_canonical_claims(code):
    """Verbatim from standard/claims.json. A translation that re-words the claim
    on its own is a second version of the standard's central sentence."""
    text = body(code)
    for key in ("evidentiary_value", "adoption_not_volume"):
        assert CLAIMS["canonical"][key][code] in text, f"{code}: {key} re-worded"


@pytest.mark.parametrize("code", LOCALES)
def test_every_manifesto_cites_the_vote_it_lost(code):
    """314 against a 361 threshold, on the date it happened, with a source."""
    text = body(code)
    assert FACTS[code]["vote"] in text
    assert "361" in text and "314" in text
    assert "2028" in text


@pytest.mark.parametrize("code", LOCALES)
def test_every_manifesto_records_the_instagram_encryption_removal(code):
    """A platform that had end-to-end encryption and whose owner removed it on
    8 May 2026 because too few people had switched it on is the strongest single
    argument the document has for why Tier 1 is not a resting place. Pinned so an
    edit — or a translation — cannot quietly drop it."""
    text = body(code)
    assert FACTS[code]["instagram"] in text
    assert "Instagram DM" in text
    assert "2023" in text


@pytest.mark.parametrize("code", LOCALES)
def test_every_manifesto_cites_the_same_sources(code):
    for url in SOURCES:
        assert url in body(code), f"{code} does not cite {url}"


@pytest.mark.parametrize("code", LOCALES)
def test_no_manifesto_calls_telegram_end_to_end_encrypted(code):
    """Telegram's default cloud chats are not end-to-end encrypted — only Secret
    Chats are, and those are opt-in, per-conversation and mobile-only. Listing it
    beside WhatsApp and Signal in anything defined by end-to-end encryption is
    the most recognisable privacy-literacy error there is.

    This used to be enforced by banning the word: the manifesto named Telegram
    nowhere, so nowhere could get it wrong. The standard now sorts it, into Tier
    2, where the operator reads the plaintext — which is what the docstring
    always claimed was true of it. So the rule becomes the one the ban stood in
    for, and it is checked in three places rather than one: Telegram is a Tier 2
    channel and no other tier's, it is named with the qualifier that carries the
    distinction, and no manifesto may name it bare.
    """
    listed = [c for c in channels_of(2) if c.startswith("Telegram")]
    assert listed == ["Telegram (cloud chats)"], (
        "Telegram belongs in Tier 2, named so that the reader is told which "
        f"chats are meant rather than being left to know: {listed}"
    )
    for tier_id in (1, 0):
        assert not [c for c in channels_of(tier_id) if c.startswith("Telegram")], (
            f"Telegram is in tier {tier_id}, which this standard defines by "
            "end-to-end encryption its default chats do not have"
        )
    text = body(code)
    for found in re.finditer("Telegram", text):
        assert text.startswith(listed[0], found.start()), (
            f"{code} names Telegram without the qualifier, at "
            f"{text[found.start():found.start() + 40]!r}"
        )


@pytest.mark.parametrize("code", LOCALES)
def test_every_manifesto_names_tier_zero_messengers_as_off_limits(code):
    for messenger in ("Signal", "SimpleX", "Threema"):
        assert messenger in body(code)


def scanned_files():
    return sorted(ROOT.glob("MANIFESTO*.md")) + [ROOT / "README.md"]


def test_no_forbidden_liability_phrase_anywhere():
    """Every text surface against every language's list, not just its own: a
    German manifesto can reach for a French phrasing, and the claim that matters
    is the one some reader recognises."""
    scanned = scanned_files()
    assert ROOT / "MANIFESTO.md" in scanned, "MANIFESTO.md must be among the files scanned"
    assert len(scanned) >= 9, f"only scanning {[p.name for p in scanned]}"
    for path in scanned:
        text = path.read_text(encoding="utf-8").lower()
        for locale in LOCALES:
            for phrase in CLAIMS["forbidden_phrases"][locale]:
                assert phrase.lower() not in text, (
                    f"{path.name} contains a forbidden {locale} claim: {phrase}"
                )
