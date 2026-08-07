import importlib.util
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
PACK = ROOT / "promptpack"


def load(name):
    return json.loads((ROOT / "standard" / f"{name}.json").read_text(encoding="utf-8"))


def _load_build_promptpack():
    """Load tools/build_promptpack.py by path.

    `tools/` is not a package, so it cannot be imported normally. Loading the
    module by path lets the test call `build_disclosure`/`build_operating_rules`
    in-process instead of shelling out to the script (see
    test_generated_files_are_up_to_date), which would otherwise write into the
    tracked promptpack/ files as a side effect of running the test suite.
    """
    path = ROOT / "tools" / "build_promptpack.py"
    spec = importlib.util.spec_from_file_location("build_promptpack", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_promptpack = _load_build_promptpack()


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


def test_disclosure_says_which_opening_belongs_to_which_tier():
    """Two openings in one file are only safe if the file says which goes where.
    The wording is normative, so an adopter who cannot tell them apart has no
    licence to resolve it by rewriting one."""
    body = (PACK / "disclosure.md").read_text(encoding="utf-8")
    assert "## Opening message — Tier 2" in body
    assert "## Opening message — Tier 1" in body


def test_disclosure_carves_messenger_group_chats_out_of_the_tier_one_opening():
    """Facebook Messenger is the one named channel that straddles two tiers: its
    personal chats are end-to-end encrypted by default, its group chats never
    were. An adopter who reads "Messenger — Tier 1" and sends the Tier 1 opening
    into a group chat states something false about the channel, which is the very
    failure the second opening was added to prevent."""
    body = (PACK / "disclosure.md").read_text(encoding="utf-8")
    section = body.split("## Opening message — Tier 1", 1)[1].split("\n## ", 1)[0]
    assert "group chat" in section, (
        "the Tier 1 opening section does not tell adopters that Messenger group "
        "chats take the Tier 2 opening"
    )


def test_operating_rules_contain_every_guardrail():
    body = (PACK / "operating-rules.md").read_text(encoding="utf-8")
    for guardrail in load("guardrails")["guardrails"]:
        assert guardrail["title"]["en"] in body
        assert guardrail["rationale"]["en"] in body


def test_operating_rules_list_tier_zero_as_forbidden():
    body = (PACK / "operating-rules.md").read_text(encoding="utf-8")
    sacred = next(t for t in load("tiers")["tiers"] if t["id"] == 0)

    # Isolate the Tier 0 section rather than searching the whole document, so
    # a generator that prints the channel names but attaches the wrong policy
    # (e.g. mislabels Tier 0 as "required") is caught: the forbidden policy
    # line must appear alongside these specific channels, not merely anywhere
    # in the file.
    heading = f"### Tier {sacred['id']} — {sacred['name']['en']}"
    start = body.index(heading)
    next_heading = re.search(r"\n#{2,3} ", body[start + len(heading):])
    end = start + len(heading) + next_heading.start() if next_heading else len(body)
    section = body[start:end]

    for channel in sacred["channels"]:
        assert channel in section
    assert "No agent, ever." in section, (
        "Tier 0 section is missing the forbidden policy line "
        '"No agent, ever." — Signal/SimpleX/Threema must never be agent-handled'
    )


def test_operating_rules_warn_that_prompt_rules_are_weaker_than_code():
    body = (PACK / "operating-rules.md").read_text(encoding="utf-8").lower()
    assert "weaker" in body
    assert "you are the enforcement layer" in body


def test_generated_files_are_up_to_date():
    # Compare in-process instead of shelling out to tools/build_promptpack.py.
    # Running the script as a subprocess would write into the tracked
    # promptpack/ files: on failure it destroys the very staleness it was
    # meant to report (a second run then passes), any uncommitted edit to a
    # generated file is silently overwritten, and a read-only checkout fails
    # with an I/O error instead of a clean assertion. Calling the builder
    # functions directly reads standard/*.json and writes nothing.
    expected = {
        "disclosure.md": build_promptpack.build_disclosure(build_promptpack.load("disclosure")),
        "operating-rules.md": build_promptpack.build_operating_rules(
            build_promptpack.load("tiers"),
            build_promptpack.load("guardrails"),
            build_promptpack.load("claims"),
        ),
    }
    for name, text in expected.items():
        assert (PACK / name).read_text(encoding="utf-8") == text, (
            f"{name} is stale — re-run tools/build_promptpack.py and commit the result"
        )


def test_persona_template_declares_the_required_fields():
    body = (PACK / "persona.md").read_text(encoding="utf-8")
    for field in ("<NAME>", "<SIGNAL>", "TONE", "TOPICS THE AGENT MAY HANDLE", "NEVER PROMISE"):
        assert field in body


def test_persona_template_asks_for_every_name_form_the_standard_uses():
    """An adopter fills in persona.md and nothing else. Any name placeholder the
    disclosure strings use has to be requested there, or it is never supplied and
    the agent sends a literal <NAME_AKUZATIV> to a stranger."""
    body = (PACK / "persona.md").read_text(encoding="utf-8")
    for placeholder in load("disclosure")["placeholders"]:
        assert placeholder in body, f"persona.md never asks for {placeholder}"


def test_disclosure_documents_every_placeholder_it_uses():
    body = (PACK / "disclosure.md").read_text(encoding="utf-8")
    instructions = body.split("## ", 1)[0]
    for placeholder in load("disclosure")["placeholders"]:
        assert f"`{placeholder}`" in instructions, (
            f"promptpack/disclosure.md does not explain {placeholder} — update the "
            "prose in tools/build_promptpack.py"
        )


def slovak_handover_phrase():
    """The Slovak blockquote in escalation.md, as one string.

    Unlike the disclosure strings, this phrase is hand-written prose with no
    JSON source of truth, so it needs its own pins rather than being checked
    against standard/disclosure.json.
    """
    body = (PACK / "escalation.md").read_text(encoding="utf-8")
    blocks = [b for b in body.split("\n\n") if b.startswith("> ") and "vybavujem" in b]
    assert len(blocks) == 1, "expected exactly one Slovak handover phrase in escalation.md"
    return " ".join(line[2:] for line in blocks[0].splitlines())


# Slovak inflects personal names here too, and escalation.md has no generator to
# keep it honest: reverting "za <NAME_AKUZATIV>" to "za <NAME>" would otherwise
# ship "za Jana vybavujem" with every test still green. "za" in the sense of "on
# behalf of" governs the accusative; the second clause names the person in the
# nominative as its subject, which is also what keeps the phrase gender-neutral.
ESCALATION_SK_CASE_POSITIONS = (
    "za <NAME_AKUZATIV> vybavujem",
    "<NAME> sa ozve",
)


def test_escalation_slovak_phrase_inflects_the_name_by_case():
    slovak = slovak_handover_phrase()
    for fragment in ESCALATION_SK_CASE_POSITIONS:
        assert fragment in slovak, (
            f"the Slovak handover phrase no longer reads {fragment!r} — the name must "
            "carry the case its position governs, or substitution produces "
            "ungrammatical Slovak"
        )


def test_escalation_slovak_phrase_uses_only_declared_placeholders():
    """A case form invented here but never declared in standard/disclosure.json
    is a field persona.md never asks for, so nothing would ever fill it in."""
    declared = set(load("disclosure")["placeholders"])
    used = set(re.findall(r"<[A-Z_]+>", slovak_handover_phrase()))
    assert used <= declared, f"escalation.md uses undeclared {used - declared}"


def test_escalation_slovak_phrase_makes_no_assumption_about_the_owners_gender():
    """The standard does not know whether the account owner is a man or a woman,
    so the Slovak handover must not use a gendered pronoun for them."""
    slovak = slovak_handover_phrase()
    for gendered in ("jemu", "mu", "jej", "ho", "ju", "neho", "nemu", "ňu", "nej", "ňou", "nim"):
        assert not re.search(rf"\b{gendered}\b", slovak, re.IGNORECASE), (
            f"Slovak handover phrase uses gendered pronoun '{gendered}' for the owner"
        )


def test_quickstart_promises_twenty_minutes_and_needs_no_install():
    body = (PACK / "QUICKSTART.md").read_text(encoding="utf-8").lower()
    assert "20 minutes" in body
    assert "nothing to install" in body
