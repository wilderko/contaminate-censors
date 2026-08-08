"""The manifesto, held to the standard it publishes — in every language.

There used to be one set of tests for the English manifesto and a shorter set
for the Slovak one, and everything the second set did not repeat went unchecked.
There are eight manifestos now, so the checks are tables keyed by locale and
parametrised over them: a language that is missing an entry fails here, and a
language whose entry is wrong fails by name rather than somewhere inside a loop.

The tables are the point. Writing a manifesto in a ninth language means adding a
row, and the row is the list of things a translation is not allowed to lose: the
eight headings in order, the two canonical claims verbatim, the vote that was
lost, the date Meta began removing Instagram DM encryption, and — the passage
that has already been overstated once — the encryption carve-out as a Parliament
negotiating position rather than as law.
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

LOCALES = tuple(DISCLOSURE["locales"])

# The eight sections, in the one order every manifesto keeps.
HEADINGS = {
    "en": [
        "What happened",
        "What we are not going to do",
        "The rule",
        "Why this works",
        "What it costs",
        "What we are not building",
        "Where this comes from",
        "How to join",
    ],
    "sk": [
        "Čo sa stalo",
        "Čo robiť nebudeme",
        "Pravidlo",
        "Prečo to funguje",
        "Čo to stojí",
        "Čo nestaviame",
        "Odkiaľ to je",
        "Ako sa pridať",
    ],
    "de": [
        "Was passiert ist",
        "Was wir nicht tun werden",
        "Die Regel",
        "Warum das funktioniert",
        "Was es kostet",
        "Was wir nicht bauen",
        "Woher das kommt",
        "Wie du mitmachst",
    ],
    "fr": [
        "Ce qui s'est passé",
        "Ce que nous ne ferons pas",
        "La règle",
        "Pourquoi ça marche",
        "Ce que ça coûte",
        "Ce que nous ne construisons pas",
        "D'où ça vient",
        "Comment s'y mettre",
    ],
    "es": [
        "Qué ha pasado",
        "Lo que no vamos a hacer",
        "La regla",
        "Por qué funciona",
        "Lo que cuesta",
        "Lo que no construimos",
        "De dónde viene esto",
        "Cómo sumarte",
    ],
    "it": [
        "Cos'è successo",
        "Quello che non faremo",
        "La regola",
        "Perché funziona",
        "Quanto costa",
        "Quello che non costruiamo",
        "Da dove viene",
        "Come partecipare",
    ],
    "pl": [
        "Co się stało",
        "Czego robić nie będziemy",
        "Zasada",
        "Dlaczego to działa",
        "Ile to kosztuje",
        "Czego nie budujemy",
        "Skąd to się wzięło",
        "Jak dołączyć",
    ],
    "cs": [
        "Co se stalo",
        "Co dělat nebudeme",
        "Pravidlo",
        "Proč to funguje",
        "Co to stojí",
        "Co nestavíme",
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
        "council": "Council",
        "not_law": "not law",
        "deadline": "October",
        "council_position": "2 July",
        "refusal": "until October to accept them",
    },
    "sk": {
        "vote": "9. júla 2026",
        "instagram": "8. mája 2026",
        "council": "Rady",
        "not_law": "nie zákon",
        "deadline": "októbra",
        "council_position": "2. júla",
        "refusal": "buď schváli, alebo nie",
    },
    "de": {
        "vote": "9. Juli 2026",
        "instagram": "8. Mai 2026",
        "council": "Rat",
        "not_law": "kein Gesetz",
        "deadline": "Oktober",
        "council_position": "2. Juli",
        "refusal": "oder eben nicht",
    },
    "fr": {
        "vote": "9 juillet 2026",
        "instagram": "8 mai 2026",
        "council": "Conseil",
        "not_law": "pas la loi",
        "deadline": "octobre",
        "council_position": "2 juillet",
        "refusal": "ou pas",
    },
    "es": {
        "vote": "9 de julio de 2026",
        "instagram": "8 de mayo de 2026",
        "council": "Consejo",
        "not_law": "no es ley",
        "deadline": "octubre",
        "council_position": "2 de julio",
        "refusal": "aceptarlas, o no",
    },
    "it": {
        "vote": "9 luglio 2026",
        "instagram": "8 maggio 2026",
        "council": "Consiglio",
        "not_law": "non è legge",
        "deadline": "ottobre",
        "council_position": "2 luglio",
        "refusal": "oppure no",
    },
    "pl": {
        "vote": "9 lipca 2026",
        "instagram": "8 maja 2026",
        "council": "Rady",
        "not_law": "nie prawo",
        "deadline": "października",
        "council_position": "2 lipca",
        "refusal": "albo nie",
    },
    "cs": {
        "vote": "9. července 2026",
        "instagram": "8. května 2026",
        "council": "Rady",
        "not_law": "ne zákon",
        "deadline": "října",
        "council_position": "2. července",
        "refusal": "nebo ne",
    },
}

SOURCES = (
    "https://fightchatcontrol.eu/chat-control-overview",
    "https://stateofsurveillance.org/articles/government/eu-chat-control-surveillance-architecture-2026/",
    "https://www.macrumors.com/2026/05/08/instagram-end-to-end-encryption/",
    "https://www.euronews.com/my-europe/2026/07/09/european-parliament-aims-to-exclude-end-to-end-chats-from-message-scanning-regime",
)

HEADING = re.compile(r"^##\s+\d*\.?\s*(.+?)\s*$", re.M)


def manifesto_path(code):
    return ROOT / ("MANIFESTO.md" if code == "en" else f"MANIFESTO.{code}.md")


def body(code):
    return manifesto_path(code).read_text(encoding="utf-8")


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
def test_every_manifesto_has_the_same_eight_sections_in_the_same_order(code):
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
def test_every_manifesto_states_the_encryption_carve_out_as_pending_not_as_law(code):
    """Parliament adopted the end-to-end encryption exclusion at second reading on
    9 July 2026, by 369 votes. That is a negotiating position: the amendments go
    to the Council, whose own position of 2 July reinstated the derogation
    unchanged, and the very article this manifesto cites is headlined "aims to
    exclude". Section 1 argues procedure scrupulously on a vote that went against
    us; arguing it loosely on a vote that went our way is the first thing a
    hostile reader looks for.

    This is the passage that was overstated once already and corrected, so every
    translation has to carry all of it: the number, the Council, the refusal of
    the word law, the October deadline, the Council's own 2 July position, the
    possibility that it says no, and Chat Control 2.0 in the same breath."""
    text = body(code)
    facts = FACTS[code]
    assert "369" in text
    assert facts["council"] in text, "the Council step is not named"
    assert facts["not_law"] in text, "the carve-out is not refused the word law"
    assert facts["deadline"] in text, "the October deadline is missing"
    assert facts["council_position"] in text, "the Council's own 2 July position"
    assert facts["refusal"] in text, "acceptance is not stated as conditional"
    assert "Chat Control 2.0" in text


@pytest.mark.parametrize("code", LOCALES)
def test_every_manifesto_cites_the_same_four_sources(code):
    for url in SOURCES:
        assert url in body(code), f"{code} does not cite {url}"


@pytest.mark.parametrize("code", LOCALES)
def test_no_manifesto_calls_telegram_end_to_end_encrypted(code):
    """Telegram's default cloud chats are not end-to-end encrypted — only Secret
    Chats are, and those are opt-in, per-conversation and mobile-only. Listing it
    beside WhatsApp and Signal in a carve-out defined by end-to-end encryption is
    the most recognisable privacy-literacy error there is, and by this standard's
    own Tier 2 definition Telegram's cloud chats are readable: section 4 would
    contradict section 3 two screens apart."""
    assert "Telegram" not in body(code)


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
