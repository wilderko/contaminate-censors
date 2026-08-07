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

LOCALES = tuple(load("disclosure")["locales"])


def declared_tokens(locale):
    return [p["token"] for p in load("disclosure")["locales"][locale]["placeholders"]]


def every_declared_token():
    return {token for locale in LOCALES for token in declared_tokens(locale)}


def test_every_prompt_pack_file_exists():
    for name in (
        "QUICKSTART.md",
        "persona.md",
        "disclosure.md",
        "operating-rules.md",
        "escalation.md",
    ):
        assert (PACK / name).exists(), f"missing {name}"


def test_disclosure_strings_appear_verbatim_in_every_declared_locale():
    body = (PACK / "disclosure.md").read_text(encoding="utf-8")
    for key, translations in load("disclosure")["strings"].items():
        for locale in LOCALES:
            assert translations[locale] in body, f"{key}/{locale} is missing from the pack"


def test_the_generated_disclosure_labels_every_declared_locale():
    """A locale whose strings are printed under no heading, or under the heading
    of the language above it, is worse than one that is missing."""
    body = (PACK / "disclosure.md").read_text(encoding="utf-8")
    for locale in LOCALES:
        label = load("disclosure")["locales"][locale]["label"]
        assert f"**{label}**" in body, f"{locale} has no labelled block in the pack"


def test_the_generator_names_no_language_of_its_own():
    """The regression this scheme exists to prevent. A generator that hard-codes
    the pair ("en", "English"), ("sk", "Slovensky") stops being a generator the
    moment a third language arrives. Only the documentation locale is named in
    code, once, as DOC_LOCALE — so "en" is allowed, and every other locale code
    and every label is not.
    """
    source = (ROOT / "tools" / "build_promptpack.py").read_text(encoding="utf-8")
    forbidden = set()
    for locale in LOCALES:
        if locale != build_promptpack.DOC_LOCALE:
            forbidden.add(f'"{locale}"')
        forbidden.add(f'"{load("disclosure")["locales"][locale]["label"]}"')
    for literal in sorted(forbidden):
        assert literal not in source, (
            f"tools/build_promptpack.py hard-codes {literal} — the pack has to be "
            "built from standard/disclosure.json, not from a list of languages"
        )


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
        # persona.md is spliced rather than written whole, so the text it should
        # hold is a function of the file itself. Handing the builder the file's
        # own contents is exactly what main() does, and it still writes nothing.
        "persona.md": build_promptpack.build_persona(
            build_promptpack.load("disclosure"),
            (PACK / "persona.md").read_text(encoding="utf-8"),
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


def test_persona_template_asks_for_every_placeholder_any_locale_declares():
    """An adopter fills in persona.md and nothing else. Any placeholder any locale
    declares has to be requested there, or it is never supplied and the agent
    sends a literal <NAME_ACC> to a stranger."""
    body = (PACK / "persona.md").read_text(encoding="utf-8")
    for token in sorted(every_declared_token()):
        assert token in body, f"persona.md never asks for {token}"


def test_persona_asks_for_each_form_under_its_own_language():
    """Asking for `<NAME_ACC>` is useless without saying which language needs it
    and which form goes in it. Every declared placeholder has to appear inside
    its own locale's block, between that language's label and the next one,
    together with the question that identifies its case."""
    body = (PACK / "persona.md").read_text(encoding="utf-8")
    locales = load("disclosure")["locales"]
    labels = [f"**{locale['label']}**" for locale in locales.values()]
    for index, (code, locale) in enumerate(locales.items()):
        start = body.index(labels[index])
        end = body.index(labels[index + 1]) if index + 1 < len(labels) else len(body)
        block = body[start:end]
        for placeholder in locale["placeholders"]:
            assert f"`{placeholder['token']}`" in block, (
                f"persona.md does not ask for {placeholder['token']} under {code}"
            )
            question = placeholder.get("question")
            if question:
                assert question in block, (
                    f"persona.md does not tell a {code} adopter which form goes in "
                    f"{placeholder['token']} — the question {question!r} is missing"
                )


def test_disclosure_documents_every_placeholder_any_locale_declares():
    body = (PACK / "disclosure.md").read_text(encoding="utf-8")
    instructions = body.split("\n## ", 1)[0]
    for token in sorted(every_declared_token()):
        assert f"`{token}`" in instructions, (
            f"promptpack/disclosure.md does not explain {token} — the guide is built "
            "from standard/disclosure.json by tools/build_promptpack.py"
        )


def test_the_pack_asks_for_no_placeholder_the_standard_does_not_declare():
    """The mirror of the two tests above, and the one that catches a token left
    behind by a rename: the pack may name only placeholders some locale actually
    declares, or adopters fill in a field nothing ever substitutes."""
    declared = every_declared_token()
    for name in ("persona.md", "disclosure.md", "escalation.md"):
        used = set(re.findall(r"<[A-Z][A-Z0-9_]*>", (PACK / name).read_text(encoding="utf-8")))
        assert used <= declared, f"{name} names undeclared {sorted(used - declared)}"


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
    "za <NAME_ACC> vybavujem",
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


def test_escalation_slovak_phrase_uses_only_placeholders_slovak_declares():
    """A case form invented here but never declared for `sk` in
    standard/disclosure.json is a field persona.md never asks for, so nothing
    would ever fill it in. Checked against the Slovak declaration rather than the
    union of all of them: `<NAME_INS>` would be just as unfillable in a Polish
    handover phrase, even though Slovak declares it."""
    declared = set(declared_tokens("sk"))
    used = set(re.findall(r"<[A-Z][A-Z0-9_]*>", slovak_handover_phrase()))
    assert used <= declared, f"escalation.md uses undeclared {sorted(used - declared)}"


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
