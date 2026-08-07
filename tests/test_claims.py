import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLAIMS = json.loads((ROOT / "standard" / "claims.json").read_text(encoding="utf-8"))

TEXT_FILES = ["MANIFESTO.md", "MANIFESTO.sk.md", "README.md"]
SECTIONS = [
    "What happened",
    "What we are not going to do",
    "The rule",
    "Why this works",
    "What it costs",
    "What we are not building",
    "Where this comes from",
    "How to join",
]


def existing_text_files():
    return [ROOT / name for name in TEXT_FILES if (ROOT / name).exists()]


def test_manifesto_exists():
    assert (ROOT / "MANIFESTO.md").exists()


def test_manifesto_has_every_required_section():
    body = (ROOT / "MANIFESTO.md").read_text(encoding="utf-8")
    found = re.findall(r"^##\s+\d*\.?\s*(.+?)\s*$", body, re.M)
    for section in SECTIONS:
        assert section in found, f"missing section: {section}"


def test_manifesto_states_the_canonical_evidentiary_claim():
    body = (ROOT / "MANIFESTO.md").read_text(encoding="utf-8")
    assert CLAIMS["canonical"]["evidentiary_value"]["en"] in body


def test_manifesto_states_the_canonical_adoption_claim():
    body = (ROOT / "MANIFESTO.md").read_text(encoding="utf-8")
    assert CLAIMS["canonical"]["adoption_not_volume"]["en"] in body


def test_no_forbidden_liability_phrase_anywhere():
    scanned = existing_text_files()
    assert scanned, "no manifesto text files found to scan — lint would pass vacuously"
    assert ROOT / "MANIFESTO.md" in scanned, "MANIFESTO.md must be among the files this lint scans"
    for path in scanned:
        body = path.read_text(encoding="utf-8").lower()
        for locale in ("en", "sk"):
            for phrase in CLAIMS["forbidden_phrases"][locale]:
                assert phrase.lower() not in body, f"{path.name} contains forbidden claim: {phrase}"


def test_manifesto_cites_its_chat_control_facts():
    body = (ROOT / "MANIFESTO.md").read_text(encoding="utf-8")
    assert "9 July 2026" in body
    assert "361" in body and "314" in body
    assert "fightchatcontrol.eu" in body or "stateofsurveillance.org" in body


def test_manifesto_records_the_instagram_encryption_removal():
    """A platform that had end-to-end encryption and whose owner removed it on
    8 May 2026 because too few people had switched it on is the strongest single
    argument the document has for why Tier 1 is not a resting place. Pinned so an
    edit cannot quietly drop it."""
    body = (ROOT / "MANIFESTO.md").read_text(encoding="utf-8")
    assert "8 May 2026" in body
    assert "Instagram DM" in body


def test_manifesto_states_the_encryption_carve_out_as_pending_not_as_law():
    """Parliament adopted the end-to-end encryption exclusion at second reading on
    9 July 2026, by 369 votes. That is a negotiating position: the amendments go
    to the Council, whose own position of 2 July reinstated the derogation
    unchanged, and the very article this manifesto cites is headlined "aims to
    exclude". Section 1 argues procedure scrupulously on a vote that went against
    us; arguing it loosely on a vote that went our way is the first thing a
    hostile reader looks for. So the Council step must be named, the claim must
    not be dressed as law, and Chat Control 2.0 must appear in the same breath."""
    body = (ROOT / "MANIFESTO.md").read_text(encoding="utf-8")
    assert "369" in body
    assert "Council" in body
    assert "not law" in body
    assert "Chat Control 2.0" in body


def test_neither_manifesto_calls_telegram_end_to_end_encrypted():
    """Telegram's default cloud chats are not end-to-end encrypted — only Secret
    Chats are, and those are opt-in, per-conversation and mobile-only. Listing it
    beside WhatsApp and Signal in a carve-out defined by end-to-end encryption is
    the most recognisable privacy-literacy error there is, and by this standard's
    own Tier 2 definition Telegram's cloud chats are readable: section 4 would
    contradict section 3 two screens apart."""
    for name in ("MANIFESTO.md", "MANIFESTO.sk.md"):
        body = (ROOT / name).read_text(encoding="utf-8")
        assert "Telegram" not in body, f"{name} names Telegram as encrypted"


def test_slovak_manifesto_records_the_same_facts():
    body = (ROOT / "MANIFESTO.sk.md").read_text(encoding="utf-8")
    assert "8. mája 2026" in body
    assert "Instagram DM" in body
    assert "369" in body
    assert "Rady" in body
    assert "nie zákon" in body
    assert "Chat Control 2.0" in body


def test_manifesto_names_tier_zero_messengers_as_off_limits():
    body = (ROOT / "MANIFESTO.md").read_text(encoding="utf-8")
    for messenger in ("Signal", "SimpleX", "Threema"):
        assert messenger in body


SK_SECTIONS = [
    "Čo sa stalo",
    "Čo robiť nebudeme",
    "Pravidlo",
    "Prečo to funguje",
    "Čo to stojí",
    "Čo nestaviame",
    "Odkiaľ to je",
    "Ako sa pridať",
]


def test_slovak_manifesto_exists():
    assert (ROOT / "MANIFESTO.sk.md").exists()


def test_slovak_manifesto_has_every_required_section():
    body = (ROOT / "MANIFESTO.sk.md").read_text(encoding="utf-8")
    found = re.findall(r"^##\s+\d*\.?\s*(.+?)\s*$", body, re.M)
    for section in SK_SECTIONS:
        assert section in found, f"missing section: {section}"


def test_manifestos_have_the_same_section_count():
    en = re.findall(r"^##\s", (ROOT / "MANIFESTO.md").read_text(encoding="utf-8"), re.M)
    sk = re.findall(r"^##\s", (ROOT / "MANIFESTO.sk.md").read_text(encoding="utf-8"), re.M)
    assert len(en) == len(sk)


def manifesto_headings(name):
    body = (ROOT / name).read_text(encoding="utf-8")
    return re.findall(r"^##\s+\d*\.?\s*(.+?)\s*$", body, re.M)


def test_manifestos_have_the_same_sections_in_the_same_order():
    """SECTIONS[i] and SK_SECTIONS[i] are counterparts, so the two files must agree
    position by position. Counting sections or checking membership is not enough:
    both pass on shuffled headings."""
    en = manifesto_headings("MANIFESTO.md")
    sk = manifesto_headings("MANIFESTO.sk.md")
    assert len(en) == len(SECTIONS), f"MANIFESTO.md has {len(en)} sections: {en}"
    assert len(sk) == len(SK_SECTIONS), f"MANIFESTO.sk.md has {len(sk)} sections: {sk}"
    for index, (expected_en, expected_sk) in enumerate(zip(SECTIONS, SK_SECTIONS)):
        assert en[index] == expected_en, (
            f"MANIFESTO.md section {index + 1} is {en[index]!r}, expected {expected_en!r}"
        )
        assert sk[index] == expected_sk, (
            f"MANIFESTO.sk.md section {index + 1} is {sk[index]!r}, expected "
            f"{expected_sk!r} — the Slovak counterpart of {expected_en!r}"
        )


def test_slovak_manifesto_states_the_canonical_claims():
    body = (ROOT / "MANIFESTO.sk.md").read_text(encoding="utf-8")
    assert CLAIMS["canonical"]["evidentiary_value"]["sk"] in body
    assert CLAIMS["canonical"]["adoption_not_volume"]["sk"] in body


def test_slovak_manifesto_cites_its_facts():
    body = (ROOT / "MANIFESTO.sk.md").read_text(encoding="utf-8")
    assert "9. júla 2026" in body
    assert "361" in body and "314" in body
