"""The manifesto, held to the standard it publishes — in every language.

There used to be one set of tests for the English manifesto and a shorter set
for the Slovak one, and everything the second set did not repeat went unchecked.
There are eight manifestos now, so the checks are tables keyed by locale and
parametrised over them: a language that is missing an entry fails here, and a
language whose entry is wrong fails by name rather than somewhere inside a loop.

The tables are the point. Writing a manifesto in a ninth language means adding a
row, and the row is the list of things a translation is not allowed to lose: the
seven headings in order, the two canonical claims verbatim, the vote that was
lost, the date Meta began removing Instagram DM encryption, the three
one-sentence answers the argument would otherwise be missing, the crisis rule,
and the badge every adopter is told to post.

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
GUARDRAILS = json.loads(
    (ROOT / "standard" / "guardrails.json").read_text(encoding="utf-8")
)["guardrails"]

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

# Three sentences, each carrying an answer the manifesto used to leave to the
# reader. They are one sentence long in every language, which is exactly what a
# translator revising a paragraph drops without noticing:
#
#   model_has_an_owner   section 5, the run-up the bold line needs. Without it
#                        the line arrives with nothing to conclude from.
#   never_moved_privately section 4, the answer to "what about the people who
#                        will never install Signal?" — the softest place in the
#                        argument, and the only sentence that addresses it.
#   lists_are_not_every_scanned_service
#                        section 3, why Gmail, iCloud Mail and Xbox are named in
#                        section 1 and appear in no tier. Drop it and the tier
#                        lists read as an oversight rather than a choice.
ADDED_SENTENCES = {
    "en": {
        "model_has_an_owner": "The model writing in your place belongs to somebody too.",
        "never_moved_privately": (
            "The ones who never move were never talking to you privately in the "
            "first place: the operator was reading all along, and the agent only "
            "says so out loud."
        ),
        "lists_are_not_every_scanned_service": (
            "The lists name the channels where an agent is practical, not every "
            "service that is scanned."
        ),
    },
    "sk": {
        "model_has_an_owner": "Aj model, ktorý píše namiesto teba, niekomu patrí.",
        "never_moved_privately": (
            "Kto nikdy neprejde, ten sa s tebou aj tak nikdy nerozprával súkromne: "
            "prevádzkovateľ čítal celý čas a agent to len hovorí nahlas."
        ),
        "lists_are_not_every_scanned_service": (
            "Zoznamy uvádzajú kanály, kde má agent zmysel, nie každú službu, "
            "ktorá sa skenuje."
        ),
    },
    "de": {
        "model_has_an_owner": (
            "Auch das Modell, das an deiner Stelle schreibt, gehört jemandem."
        ),
        "never_moved_privately": (
            "Wer nie wechselt, hat ohnehin nie privat mit dir geredet: der "
            "Betreiber hat die ganze Zeit mitgelesen, und der Agent spricht es "
            "nur aus."
        ),
        "lists_are_not_every_scanned_service": (
            "Die Listen nennen die Kanäle, auf denen ein Agent praktikabel ist, "
            "nicht jeden Dienst, der gescannt wird."
        ),
    },
    "fr": {
        "model_has_an_owner": (
            "Le modèle qui écrit à ta place appartient lui aussi à quelqu'un."
        ),
        "never_moved_privately": (
            "Ceux qui ne bougeront jamais ne t'ont de toute façon jamais parlé en "
            "privé : l'opérateur lisait depuis le début, et l'agent ne fait que "
            "le dire tout haut."
        ),
        "lists_are_not_every_scanned_service": (
            "Les listes nomment les canaux où faire tourner un agent a du sens, "
            "pas tous les services qui sont analysés."
        ),
    },
    "es": {
        "model_has_an_owner": "El modelo que escribe en tu lugar también es de alguien.",
        "never_moved_privately": (
            "El que no se mueva nunca estuvo hablando contigo en privado: el "
            "operador llevaba leyendo desde el principio, y el agente solo lo "
            "dice en voz alta."
        ),
        "lists_are_not_every_scanned_service": (
            "Las listas nombran los canales donde un agente es viable, no todos "
            "los servicios que se escanean."
        ),
    },
    "it": {
        "model_has_an_owner": "Anche il modello che scrive al posto tuo è di qualcuno.",
        "never_moved_privately": (
            "Chi non si sposta non ha mai parlato con te in privato: il gestore "
            "leggeva da sempre, e l'agente lo dice soltanto ad alta voce."
        ),
        "lists_are_not_every_scanned_service": (
            "Gli elenchi nominano i canali dove un agente ha senso, non tutti i "
            "servizi che vengono scansionati."
        ),
    },
    "pl": {
        "model_has_an_owner": "Model, który pisze za ciebie, też do kogoś należy.",
        "never_moved_privately": (
            "Kto nigdy się nie przeniesie, ten i tak nigdy nie rozmawiał z tobą "
            "prywatnie: operator czytał od początku, a agent tylko mówi to na głos."
        ),
        "lists_are_not_every_scanned_service": (
            "Listy wymieniają kanały, na których agent ma sens, a nie wszystkie "
            "skanowane usługi."
        ),
    },
    "cs": {
        "model_has_an_owner": "I model, který píše místo tebe, někomu patří.",
        "never_moved_privately": (
            "Kdo nikdy nepřejde, ten s tebou stejně nikdy nemluvil soukromě: "
            "provozovatel četl celou dobu a agent to jen říká nahlas."
        ),
        "lists_are_not_every_scanned_service": (
            "Seznamy uvádějí kanály, kde má agent smysl, ne každou službu, "
            "která se skenuje."
        ),
    },
}

# The crisis rule, in section 3, at the end of the paragraph that sets out how
# the agent behaves. standard/guardrails.json has carried it as
# `crisis-escalation` from the start, but only the adopter reads that file. The
# scenario it covers — somebody in trouble reaching a machine — is the one a
# hostile write-up leads with, so the manifesto states it too, and one sentence
# is exactly the size a translator revising a paragraph drops without noticing.
CRISIS = {
    "en": (
        "If the person on the other side is in trouble, it stops and hands over "
        "to the human."
    ),
    "sk": "Ak je druhá strana v tiesni, prestane a odovzdá to človeku.",
    "de": "Ist die andere Person in Not, hört er auf und holt den Menschen dazu.",
    "fr": (
        "Si la personne en face est en détresse, il s'arrête et va chercher "
        "l'humain."
    ),
    "es": (
        "Si la persona del otro lado está en apuros, se detiene y avisa a la "
        "persona real."
    ),
    "it": "Se l'altra persona è in difficoltà, si ferma e chiama la persona vera.",
    "pl": "Jeśli druga strona jest w kryzysie, przerywa i woła człowieka.",
    "cs": "Když je druhá strana v tísni, přestane a zavolá člověka.",
}

# Step 4 of section 7: the one line of this project that gets copied into other
# people's profiles. It used to read "🤖 Non-E2EE = AI. Real me: Signal
# @yourhandle" — in English, on all eight pages, so a Polish or Czech reader got
# an untranslated abbreviation in the line meant for everybody. It now carries
# each locale's own compression of the standing rule, and the placeholder handle
# is in that language too.
BADGES = {
    "en": "🤖 Not encrypted = not me. Signal: @yourhandle",
    "sk": "🤖 Nešifrované = nie som to ja. Signal: @tvojhandle",
    "de": "🤖 Nicht verschlüsselt = nicht ich. Signal: @deinhandle",
    "fr": "🤖 Pas chiffré = pas moi. Signal : @tonpseudo",
    "es": "🤖 Sin cifrar = no soy yo. Signal: @tuusuario",
    "it": "🤖 Non crittografato = non sono io. Signal: @tuonome",
    "pl": "🤖 Niezaszyfrowane = nie ja. Signal: @twojnick",
    "cs": "🤖 Nešifrované = nejsem to já. Signal: @tvujnick",
}

# What every translation of the badge has to keep, so that it stays the same
# badge across languages: the robot, the equals sign the whole line turns on,
# and Signal followed by a handle the badge generator would accept.
BADGE_SHAPE = re.compile(r"^🤖 .+ = .+\. Signal ?: @[A-Za-z0-9._-]{1,64}$")

# The jargon the badge was rewritten to remove. Banned outright rather than
# checked in one place: it survived in the manifestos, the README, the prompt
# pack and the page script at once, which is how it stayed English in all eight.
RETIRED_BADGE_JARGON = "Non-E2EE"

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


def paragraphs(code, number):
    """One numbered section's paragraphs, without its heading."""
    text = body(code)
    start = text.index(f"\n## {number}.")
    end = text.index(f"\n## {number + 1}.") if number < 7 else len(text)
    chunks = text[start:end].split("\n\n")
    return [chunk.strip() for chunk in chunks[1:] if chunk.strip()]


def channels_of(tier_id):
    return next(tier["channels"] for tier in TIERS if tier["id"] == tier_id)


def test_the_tables_name_every_locale_the_standard_declares():
    """The guard on every parametrised test below: a locale added to the standard
    with no row here would otherwise be checked by nothing at all."""
    assert set(HEADINGS) == set(LOCALES)
    assert set(FACTS) == set(LOCALES)
    assert set(ADDED_SENTENCES) == set(LOCALES)
    assert set(CRISIS) == set(LOCALES)
    assert set(BADGES) == set(LOCALES)
    keys = {frozenset(row) for row in ADDED_SENTENCES.values()}
    assert len(keys) == 1, f"the rows do not carry the same sentences: {keys}"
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
def test_every_manifesto_carries_the_three_answers_it_used_to_leave_out(code):
    """Each of these is one sentence doing a job no other sentence does: the
    premise the bold line of section 5 concludes from, the answer to the contact
    who will never move, and the reason the tier lists are shorter than the list
    of scanned services. A translation that tightens the paragraph around one of
    them loses the argument without losing anything that looks load-bearing."""
    text = body(code)
    for key, sentence in ADDED_SENTENCES[code].items():
        assert sentence in text, f"{code}: {key} is missing or re-worded"


@pytest.mark.parametrize("code", LOCALES)
def test_the_three_answers_stand_in_the_section_that_needs_them(code):
    """A sentence pinned only by its presence can drift into the wrong section
    and stop answering anything. The run-up belongs in front of section 5's bold
    line; the migration answer belongs in section 4, where the migration
    argument is made; the note about the lists belongs in section 3, where the
    lists are introduced."""
    text = body(code)
    added = ADDED_SENTENCES[code]
    heads = [text.index(f"\n## {n}.") for n in range(1, 8)]

    def section_of(sentence):
        at = text.index(sentence)
        return sum(1 for head in heads if head < at)

    assert section_of(added["lists_are_not_every_scanned_service"]) == 3
    assert section_of(added["never_moved_privately"]) == 4
    assert section_of(added["model_has_an_owner"]) == 5
    bold = text.index("**", text.index("\n## 5."))
    assert text.index(added["model_has_an_owner"]) < bold, (
        f"{code}: the run-up no longer comes before the line it sets up"
    )


@pytest.mark.parametrize("code", LOCALES)
def test_every_manifesto_states_the_crisis_rule_where_the_conduct_rules_are(code):
    """The rule that stops the agent when the person on the other side is in
    trouble is normative — standard/guardrails.json has carried it as
    `crisis-escalation` from the start — but the standard is what an adopter
    reads and the manifesto is what a critic reads. It used to appear in only
    one of those two.

    Pinned to the last paragraph of section 3 rather than to the section alone,
    because it earns its place by standing with the other conduct rules: the
    agent introduces itself, never pretends to be a person, admits to being a
    bot, and stops for someone in trouble. Anywhere else in the document it
    reads as an afterthought."""
    ids = [rail["id"] for rail in GUARDRAILS]
    assert "crisis-escalation" in ids, "the manifesto would be stating a rule the standard dropped"
    conduct = paragraphs(code, 3)[-1]
    assert CRISIS[code] in conduct, (
        f"{code}: the crisis rule is missing from the end of section 3"
    )


@pytest.mark.parametrize("code", LOCALES)
def test_section_two_promises_nothing_about_the_law(code):
    """Section 2 used to open "We are not going to break the law." Section 5
    admits that running an agent breaks the platforms' terms of service. Terms
    of service are not law, but two sections apart a reader sees a promise and
    an admission and cannot tell them apart, so the promise went rather than the
    document growing a paragraph on the distinction.

    Counted rather than phrase-banned: what has to stay gone is a fourth line,
    in whatever wording a translator would reach for, and three refusals is the
    shape section 2 now has in every language."""
    assert len(paragraphs(code, 2)) == 3, (
        f"{code}: section 2 has {len(paragraphs(code, 2))} paragraphs, expected 3"
    )


@pytest.mark.parametrize("code", LOCALES)
def test_every_manifesto_tells_the_reader_to_post_this_locales_badge(code):
    """The badge is the one line of this project that ends up in other people's
    profiles, so it is the one line that has to be readable without knowing what
    E2EE stands for — and readable in the reader's own language.

    Each locale's badge is its own compression of the standing rule the document
    opens and closes with, so the badge and the manifesto say the same thing.
    Pinned as a code span, because that is how section 7 offers it to be
    copied."""
    text = body(code)
    assert BADGE_SHAPE.match(BADGES[code]), f"{code}: badge is not shaped like a badge"
    assert f"`{BADGES[code]}`" in text, f"{code}: section 7 does not offer this badge"
    posted = re.findall(r"`(🤖[^`]*)`", text)
    assert posted == [BADGES[code]], f"{code}: the manifesto states {posted}"


def test_the_badge_reads_the_same_wherever_it_is_restated():
    """Three surfaces restate the English badge in prose — the manifesto, the
    README and the prompt pack's quickstart — and site/copy/<lang>.json holds
    the template the generator fills in. A badge that differs between any two of
    them is worse than the jargon it replaced, because an adopter cannot tell
    which one is the standard."""
    for path in (ROOT / "README.md", ROOT / "promptpack" / "QUICKSTART.md"):
        assert BADGES["en"] in path.read_text(encoding="utf-8"), (
            f"{path.name} states a different badge"
        )


def test_no_surface_still_carries_the_retired_badge_jargon():
    """"Non-E2EE" was left in English in all eight manifestos, the README, the
    prompt pack and the page script at once. Banned everywhere rather than
    checked where it happened to be, because that is how it survived."""
    surfaces = scanned_files() + [
        ROOT / "promptpack" / "QUICKSTART.md",
        *sorted((ROOT / "site" / "copy").glob("*.json")),
        *sorted((ROOT / "site" / "assets").glob("*.js")),
    ]
    for path in surfaces:
        assert RETIRED_BADGE_JARGON not in path.read_text(encoding="utf-8"), (
            f"{path.name} still says {RETIRED_BADGE_JARGON}"
        )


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
