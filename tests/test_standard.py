import json
import pathlib
import re
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / "standard" / f"{name}.json").read_text(encoding="utf-8"))


# standard/disclosure.json is the locale register: a language exists in this
# standard exactly when it can make the disclosure. Deriving the list from there
# rather than hard-coding it means that adding a locale to disclosure.json makes
# every localisation test below demand that locale in tiers, guardrails and
# claims too, so a half-finished translation fails loudly instead of silently
# shipping the other half in English.
LOCALES = tuple(load("disclosure")["locales"])

PLACEHOLDER = re.compile(r"<[A-Z][A-Z0-9_]*>")
TOKEN = re.compile(r"^<[A-Z][A-Z0-9_]*>$")


def placeholders(locale):
    return load("disclosure")["locales"][locale]["placeholders"]


def tokens(locale):
    return [p["token"] for p in placeholders(locale)]


def strings_of(locale):
    return {key: t[locale] for key, t in load("disclosure")["strings"].items()}


def form_counts(locale):
    """How many forms of each field this locale declares."""
    return Counter(p["field"] for p in placeholders(locale))


def test_sacred_tier_forbids_agents():
    tiers = load("tiers")["tiers"]
    sacred = [t for t in tiers if t["id"] == 0]
    assert len(sacred) == 1, "there must be exactly one Tier 0"
    assert sacred[0]["agent_policy"] == "forbidden"


def test_open_e2ee_messengers_are_sacred():
    sacred = next(t for t in load("tiers")["tiers"] if t["id"] == 0)
    for messenger in ("Signal", "SimpleX", "Threema"):
        assert messenger in sacred["channels"]


def test_read_tier_requires_an_agent():
    read = next(t for t in load("tiers")["tiers"] if t["id"] == 2)
    assert read["agent_policy"] == "required"
    assert "Instagram DM" in read["channels"]


def channels_by_tier():
    return {t["id"]: t["channels"] for t in load("tiers")["tiers"]}


def test_facebook_messenger_is_tier_one():
    """Messenger's personal chats have been end-to-end encrypted by default since
    December 2023. Calling it a channel the operator reads in plaintext is simply
    false, and one false line is all an operator's press office needs to dismiss
    the whole standard. Group chats stay opt-in and pre-2023 history is still
    scanned — which is precisely what Tier 1 describes."""
    tiers = channels_by_tier()
    assert "Facebook Messenger" in tiers[1]
    assert "Facebook Messenger" not in tiers[2]


def test_employer_controlled_channels_are_not_listed():
    """Slack is deliberately absent. Tier 2's policy is "always", and "always run
    a declared agent on your employer's Slack" is advice that costs people their
    jobs: the operator there is not merely a company that can suspend an account,
    it is one that can end your income. Corporate Slack is also absent from the
    Chat Control voluntary-scanning list, so an agent there contaminates nothing
    the standard exists to devalue, and the opening disclosure is incoherent sent
    to a colleague. Discord covers community chat."""
    for tier in load("tiers")["tiers"]:
        assert "Slack" not in tier["channels"]


def test_instagram_dm_is_tier_two():
    """Meta removed end-to-end encryption from Instagram DM on 8 May 2026 — it had
    been opt-in since December 2023 and almost nobody enabled it, which was the
    stated reason. Instagram DM is now among the services actually scanned under
    Chat Control 1.0, and it is the standard's strongest single example: a
    platform that had encryption and lost it."""
    tiers = channels_by_tier()
    assert "Instagram DM" in tiers[2]
    assert "Instagram DM" not in tiers[1]


def test_no_channel_appears_in_two_tiers():
    seen = {}
    for tier in load("tiers")["tiers"]:
        for channel in tier["channels"]:
            assert channel not in seen, f"{channel} in tiers {seen[channel]} and {tier['id']}"
            seen[channel] = tier["id"]


def test_agent_policies_are_from_the_known_set():
    policies = {t["agent_policy"] for t in load("tiers")["tiers"]}
    assert policies <= {"required", "recommended", "forbidden"}


def test_every_tier_is_localised():
    for tier in load("tiers")["tiers"]:
        for locale in LOCALES:
            assert tier["name"][locale].strip()
            assert tier["definition"][locale].strip()


def test_rule_is_localised():
    rule = load("tiers")["rule"]
    assert rule["en"] == "If it's not encrypted, it's not me."
    assert rule["sk"] == "Ak to nie je šifrované, nie som to ja."


def test_every_string_is_translated_into_every_declared_locale():
    for key, translations in load("disclosure")["strings"].items():
        assert set(translations) == set(LOCALES), (
            f"{key} is written in {sorted(translations)} but the standard declares "
            f"{sorted(LOCALES)}"
        )


def test_placeholder_tokens_are_well_formed_and_unique_within_a_locale():
    for locale in LOCALES:
        declared = tokens(locale)
        for token in declared:
            assert TOKEN.match(token), f"{locale} declares malformed token {token!r}"
        assert len(declared) == len(set(declared)), (
            f"{locale} declares the same token twice: {declared}"
        )


def test_every_placeholder_names_a_declared_field_and_carries_an_example():
    fields = load("disclosure")["fields"]
    for locale in LOCALES:
        for placeholder in placeholders(locale):
            assert placeholder["field"] in fields, (
                f"{locale}/{placeholder['token']} belongs to undeclared field "
                f"{placeholder['field']!r}"
            )
            assert placeholder["example"].strip(), (
                f"{locale}/{placeholder['token']} has no example, so a translator "
                "cannot tell what belongs in it"
            )


def test_strings_use_only_the_placeholders_their_own_locale_declares():
    """Per locale, not globally. One global list let the Slovak case forms count
    as declared for English too, so an English string could quietly grow a
    <NAME_ACC> that no English adopter is ever asked to fill in."""
    for locale in LOCALES:
        declared = set(tokens(locale))
        for key, text in strings_of(locale).items():
            used = set(PLACEHOLDER.findall(text))
            assert used <= declared, (
                f"{key}/{locale} uses {sorted(used - declared)}, which {locale} does "
                "not declare — nothing would ever fill it in"
            )


def test_every_declared_placeholder_is_used_by_its_own_locale():
    """Also per locale. A French adopter asked for three identical forms of their
    name because Slovak needs three is exactly what this scheme exists to stop."""
    for locale in LOCALES:
        used = set()
        for text in strings_of(locale).values():
            used |= set(PLACEHOLDER.findall(text))
        unused = set(tokens(locale)) - used
        assert not unused, (
            f"{locale} declares {sorted(unused)} but no {locale} string uses it — "
            "adopters would fill it in for nothing"
        )


def test_name_case_suffixes_come_from_the_shared_registry():
    """Placeholder names are machine tokens, so they use one set of abbreviations
    for every language rather than each language's own word for the case. Slovak
    and Czech would both write AKUZATIV, Polish BIERNIK, German AKKUSATIV,
    Finnish AKKUSATIIVI — four spellings of one grammatical relation, and no
    validator able to check any of them. `name_cases` is the whole vocabulary; a
    language whose case is not in it adds the case there."""
    cases = load("disclosure")["name_cases"]
    for locale in LOCALES:
        for token in tokens(locale):
            inner = token[1:-1]
            if "_" not in inner:
                continue
            suffix = inner.split("_", 1)[1]
            assert suffix in cases, (
                f"{locale} uses {token}, whose case {suffix!r} is not in name_cases. "
                "Use the shared abbreviation for the case, or add it to the registry."
            )


def test_the_base_name_form_is_never_spelled_out_as_a_case():
    """`<NAME>` is the citation form every language starts from — the nominative
    where there is one. A locale that also declared `<NAME_NOM>` would be asking
    for the same word twice."""
    for locale in LOCALES:
        assert "<NAME_NOM>" not in tokens(locale), (
            f"{locale} declares <NAME_NOM>; the base form is spelled <NAME>"
        )


def test_a_locale_that_inflects_a_field_identifies_every_form_by_its_question():
    """The name of the case does not tell an adopter which form to type. The
    question that identifies the case does, in their own language — Slovak
    *koho?* for the accusative, *s kým?* for the instrumental — and it is the one
    part of this scheme that cannot be generated."""
    for locale in LOCALES:
        counts = form_counts(locale)
        asked = Counter()
        for placeholder in placeholders(locale):
            if counts[placeholder["field"]] > 1:
                question = placeholder.get("question", "").strip()
                assert question, (
                    f"{locale}/{placeholder['token']} is one of several forms of "
                    f"{placeholder['field']!r} but names no question to tell it apart"
                )
                asked[(placeholder["field"], question)] += 1
        for (field, question), count in asked.items():
            assert count == 1, (
                f"{locale} asks {question!r} for {count} different forms of {field!r}"
            )


def test_a_locale_that_does_not_inflect_a_field_asks_no_case_question():
    """The other half of the rule. A French entry copied from the Slovak one and
    left with *koho?* on it asks an adopter about a case their language does not
    have."""
    for locale in LOCALES:
        counts = form_counts(locale)
        for placeholder in placeholders(locale):
            if counts[placeholder["field"]] == 1:
                assert "question" not in placeholder, (
                    f"{locale}/{placeholder['token']} is the only form of "
                    f"{placeholder['field']!r}, so there is nothing to tell it apart from"
                )


def test_the_forms_of_one_field_have_distinct_examples():
    """Three placeholders whose examples all read "Jean" mean that language does
    not inflect the field, and two of the three are asking adopters for nothing."""
    for locale in LOCALES:
        seen = {}
        for placeholder in placeholders(locale):
            key = (placeholder["field"], placeholder["example"])
            assert key not in seen, (
                f"{locale} declares {placeholder['token']} and {seen[key]} with the "
                f"same example {placeholder['example']!r} — that language does not "
                "inflect this field, so one form is enough"
            )
            seen[key] = placeholder["token"]


def test_english_declares_only_the_uninflected_name():
    """English does not inflect names, so it is asked for one form and no more."""
    assert tokens("en") == ["<NAME>", "<SIGNAL>"]


# Slovak inflects personal names, so one <NAME> substituted into every position
# produces "nie s Jana" where the sentence needs "nie s Janou". Each position
# below is pinned to the case that position governs. The wording is normative,
# so these fragments are not expected to drift.
SK_CASE_POSITIONS = (
    ("opening", "nie s <NAME_INS>"),
    ("opening", "tu <NAME> nevedie"),
    ("opening", "priamo <NAME_ACC>"),
    ("opening_tier1", "nie s <NAME_INS>"),
    ("opening_tier1", "tu <NAME> nevedie"),
    ("opening_tier1", "priamo <NAME_ACC>"),
    ("bot_question", "zastupuje <NAME_ACC>"),
    ("redirect", "rozhovor s <NAME_INS>"),
)


def test_slovak_disclosure_inflects_the_name_by_case():
    strings = load("disclosure")["strings"]
    for key, fragment in SK_CASE_POSITIONS:
        assert fragment in strings[key]["sk"], (
            f"{key}/sk no longer reads {fragment!r} — the name must carry the case "
            "its position governs, or substitution produces ungrammatical Slovak"
        )


def test_no_string_puts_the_base_name_after_a_word_that_governs_another_case():
    """A rule rather than a fixture, so it covers strings and locales added later.

    Each inflecting locale lists the words after which the bare `<NAME>` is
    ungrammatical — Slovak *s*, *pre*, *od* and the rest govern a case the
    nominative is not. Holding that list in the standard rather than in this file
    is the point: the Polish list is not the Slovak one, and a check hard-coded
    to Slovak prepositions would silently pass every other language."""
    locales = load("disclosure")["locales"]
    for locale in LOCALES:
        governed = locales[locale].get("words_that_govern_an_inflected_name", [])
        for key, text in strings_of(locale).items():
            for word in governed:
                assert f" {word} <NAME>" not in text, (
                    f"{key}/{locale} puts the base form <NAME> after {word!r}, which "
                    "governs another case — substitution produces an ungrammatical "
                    "sentence"
                )


def test_a_locale_that_inflects_names_says_which_words_govern_them():
    """An inflecting locale that omits the list opts itself out of the check above
    by accident. An empty list is allowed — German inflects the name in the
    genitive, which no preposition forces — but it has to be deliberate."""
    locales = load("disclosure")["locales"]
    for locale in LOCALES:
        if max(form_counts(locale).values(), default=0) <= 1:
            continue
        assert "words_that_govern_an_inflected_name" in locales[locale], (
            f"{locale} declares several forms of a name but never says which words "
            "make the base form wrong; list them, or declare an empty list to say "
            "there are none"
        )


def test_disclosure_covers_every_required_moment():
    assert set(load("disclosure")["strings"]) == {
        "opening",
        "opening_tier1",
        "bot_question",
        "redirect",
    }


def test_the_tier_one_opening_does_not_call_the_channel_unencrypted():
    """Tier 1 is set to agent_policy "recommended", so adopters run agents there —
    on WhatsApp, iMessage and Messenger's personal chats, all of which are
    end-to-end encrypted. With only the Tier 2 opening on offer, such an adopter
    must either send a false statement about their own channel or reword a string
    the standard says not to reword. Hence a second opening, accurate for a
    channel that is encrypted but whose client belongs to the operator."""
    strings = load("disclosure")["strings"]
    assert "not end-to-end encrypted" in strings["opening"]["en"]
    assert "not end-to-end encrypted" not in strings["opening_tier1"]["en"]
    assert "nie je end-to-end šifrovaný" in strings["opening"]["sk"]
    assert "nie je end-to-end šifrovaný" not in strings["opening_tier1"]["sk"]


def test_both_openings_declare_the_agent_and_point_at_signal():
    """The two openings differ only in what they say about the channel. Everything
    that makes an opening a NOT ME disclosure — naming the agent, refusing private
    conversation here, handing over to Signal — has to survive in both."""
    strings = load("disclosure")["strings"]
    for key in ("opening", "opening_tier1"):
        assert strings[key]["en"].startswith("Before we start: you're talking to an AI agent, not <NAME>.")
        assert "holds no private conversations here" in strings[key]["en"]
        assert "use Signal: <SIGNAL>" in strings[key]["en"]
        assert strings[key]["sk"].startswith("Než začneme: píšeš s AI agentom, nie s <NAME_INS>.")
        assert "nevedie súkromné rozhovory" in strings[key]["sk"]
        assert "napíš na Signal: <SIGNAL>" in strings[key]["sk"]


def test_bot_question_answer_is_affirmative():
    strings = load("disclosure")["strings"]["bot_question"]
    assert strings["en"].lstrip().lower().startswith("yes")
    assert strings["sk"].lstrip().lower().startswith("áno")


def test_every_guardrail_is_localised_and_has_a_rationale():
    guardrails = load("guardrails")["guardrails"]
    assert len(guardrails) >= 6
    ids = [g["id"] for g in guardrails]
    assert len(ids) == len(set(ids))
    assert "no-media" in ids
    assert "crisis-escalation" in ids
    for guardrail in guardrails:
        for locale in LOCALES:
            assert guardrail["title"][locale].strip()
            assert guardrail["rationale"][locale].strip()
            assert guardrail["manual_enforcement"][locale].strip()


def test_claims_declare_canonical_and_forbidden_text():
    claims = load("claims")
    assert "evidentiary_value" in claims["canonical"]
    for locale in LOCALES:
        assert claims["canonical"]["evidentiary_value"][locale].strip()
        assert len(claims["forbidden_phrases"][locale]) >= 3
