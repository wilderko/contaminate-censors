import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACK = ROOT / "promptpack"


def load(name):
    return json.loads((ROOT / "standard" / f"{name}.json").read_text(encoding="utf-8"))


def test_every_prompt_pack_file_exists():
    for name in (
        "QUICKSTART.md",
        "persona.md",
        "disclosure.md",
        "operating-rules.md",
        "escalation.md",
    ):
        assert (PACK / name).exists(), f"missing {name}"


def test_disclosure_strings_appear_verbatim():
    body = (PACK / "disclosure.md").read_text(encoding="utf-8")
    for translations in load("disclosure")["strings"].values():
        for locale in ("en", "sk"):
            assert translations[locale] in body


def test_operating_rules_contain_every_guardrail():
    body = (PACK / "operating-rules.md").read_text(encoding="utf-8")
    for guardrail in load("guardrails")["guardrails"]:
        assert guardrail["title"]["en"] in body
        assert guardrail["rationale"]["en"] in body


def test_operating_rules_list_tier_zero_as_forbidden():
    body = (PACK / "operating-rules.md").read_text(encoding="utf-8")
    sacred = next(t for t in load("tiers")["tiers"] if t["id"] == 0)
    for channel in sacred["channels"]:
        assert channel in body


def test_operating_rules_warn_that_prompt_rules_are_weaker_than_code():
    body = (PACK / "operating-rules.md").read_text(encoding="utf-8").lower()
    assert "weaker" in body
    assert "you are the enforcement layer" in body


def test_generated_files_are_up_to_date():
    before = {
        name: (PACK / name).read_text(encoding="utf-8")
        for name in ("disclosure.md", "operating-rules.md")
    }
    subprocess.run(
        [sys.executable, str(ROOT / "tools" / "build_promptpack.py")],
        cwd=ROOT,
        check=True,
    )
    for name, text in before.items():
        assert (PACK / name).read_text(encoding="utf-8") == text, (
            f"{name} is stale — re-run tools/build_promptpack.py and commit"
        )


def test_persona_template_declares_the_required_fields():
    body = (PACK / "persona.md").read_text(encoding="utf-8")
    for field in ("<NAME>", "<SIGNAL>", "TONE", "TOPICS THE AGENT MAY HANDLE", "NEVER PROMISE"):
        assert field in body


def test_quickstart_promises_twenty_minutes_and_needs_no_install():
    body = (PACK / "QUICKSTART.md").read_text(encoding="utf-8").lower()
    assert "20 minutes" in body
    assert "nothing to install" in body
