import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOCALES = ("en", "sk")


def load(name):
    return json.loads((ROOT / "standard" / f"{name}.json").read_text(encoding="utf-8"))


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


def test_disclosure_strings_use_only_declared_placeholders():
    import re

    data = load("disclosure")
    declared = set(data["placeholders"])
    for key, translations in data["strings"].items():
        for locale in LOCALES:
            used = set(re.findall(r"<[A-Z_]+>", translations[locale]))
            assert used <= declared, f"{key}/{locale} uses undeclared {used - declared}"


def test_every_declared_placeholder_is_actually_used():
    import re

    data = load("disclosure")
    used = set()
    for translations in data["strings"].values():
        for locale in LOCALES:
            used |= set(re.findall(r"<[A-Z_]+>", translations[locale]))
    unused = set(data["placeholders"]) - used
    assert not unused, f"declared but never used: {unused} — adopters would fill them in for nothing"


# Slovak inflects personal names, so one <NAME> substituted into every position
# produces "nie s Jana" where the sentence needs "nie s Janou". Each position
# below is pinned to the case that position governs. The wording is normative,
# so these fragments are not expected to drift.
SK_CASE_POSITIONS = (
    ("opening", "nie s <NAME_INSTRUMENTAL>"),
    ("opening", "tu <NAME> nevedie"),
    ("opening", "priamo <NAME_AKUZATIV>"),
    ("opening_tier1", "nie s <NAME_INSTRUMENTAL>"),
    ("opening_tier1", "tu <NAME> nevedie"),
    ("opening_tier1", "priamo <NAME_AKUZATIV>"),
    ("bot_question", "zastupuje <NAME_AKUZATIV>"),
    ("redirect", "rozhovor s <NAME_INSTRUMENTAL>"),
)


def test_slovak_disclosure_inflects_the_name_by_case():
    strings = load("disclosure")["strings"]
    for key, fragment in SK_CASE_POSITIONS:
        assert fragment in strings[key]["sk"], (
            f"{key}/sk no longer reads {fragment!r} — the name must carry the case "
            "its position governs, or substitution produces ungrammatical Slovak"
        )


def test_no_slovak_string_puts_the_nominative_name_after_a_preposition():
    """A rule rather than a fixture, so it also covers strings added later."""
    for key, translations in load("disclosure")["strings"].items():
        for preposition in (" s ", " so ", " pre ", " od ", " k ", " u ", " na "):
            assert preposition + "<NAME>" not in translations["sk"], (
                f"{key}/sk has nominative <NAME> after '{preposition.strip()}' — "
                "that preposition governs another case"
            )


def test_english_disclosure_uses_no_case_marked_placeholders():
    """English does not inflect names: <NAME> is the only name form it may use,
    otherwise English adopters are asked for fields their language has no use for."""
    import re

    for key, translations in load("disclosure")["strings"].items():
        names = set(re.findall(r"<NAME[A-Z_]*>", translations["en"]))
        assert names <= {"<NAME>"}, f"{key}/en uses {names - {'<NAME>'}}"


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
        assert strings[key]["sk"].startswith("Než začneme: píšeš s AI agentom, nie s <NAME_INSTRUMENTAL>.")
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
