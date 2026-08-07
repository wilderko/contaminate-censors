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
    assert "Facebook Messenger" in read["channels"]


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


def test_disclosure_covers_the_three_required_moments():
    assert set(load("disclosure")["strings"]) == {"opening", "bot_question", "redirect"}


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
