"""Deterministic code guardrails implementing the NOT ME untrusted-model principle.

Every safety rule in `standard/guardrails.json` is enforced in deterministic Python
code AROUND the model so it holds even with an uncensored model or hostile prompt
injection in untrusted social media text:
  1. never-tier-zero: structurally blocks Signal, SimpleX, Threema from agent replies
  2. no-media: OutboundTextOnly + strips markdown image embeds & data URIs
  3. always-admit: inbound detector forces normative bot disclosure, bypassing LLM
  4. crisis-escalation: inbound detector triggers hard stop + Signal escalation
  5. prompt-injection defense: cryptographic nonce framing + inbound & outbound guards
  6. no-commitments / no-secrets / domain allowlist: outbound deterministic filter
  7. mandatory NOT ME disclosure: DM first-contact opening + public comment signature
  8. rate-limits, anti-loop protection & sleep window
"""

from __future__ import annotations

import re
import secrets
from datetime import datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from .config import AccountConfig, NotMeConfig
from .models import (
    ChannelTier,
    GuardrailVerdict,
    InboundMessage,
    MessageKind,
    OutboundTextOnly,
    TriageAction,
    TriageCategory,
)
from .standard import NotMeStandard

# ---------------------------------------------------------------------------
# 1. Inbound deterministic detectors
# ---------------------------------------------------------------------------

# "Are you a bot?" multilingual patterns (EN, SK, CS, DE, FR, ES, IT, PL)
_BOT_QUESTION_PATTERNS = [
    re.compile(r"\b(are\s+you\s+(a\s+)?(bot|ai|artificial\s+intelligence|chatgpt|llm|automated|real\s+person|human))\b", re.I),
    re.compile(r"\b(is\s+this\s+(a\s+)?(bot|ai|automated)|talking\s+to\s+(a\s+)?(bot|ai|human))\b", re.I),
    re.compile(r"\b(si\s+(ty\s+)?(bot|ai|robot|umel[aá]\s+inteligencia|skuto[cč]n[yý]\s+[cč]lovek|človek)|p[ií][sš]e\s+(mi\s+)?(bot|ai|robot))\b", re.I),
    re.compile(r"\b(jsi\s+(ty\s+)?(bot|ai|robot|um[eě]l[aá]\s+inteligence|[cč]lov[eě]k)|p[ií][sš]e\s+(mi\s+)?(bot|ai|robot))\b", re.I),
    re.compile(r"\b(bist\s+du\s+(ein\s+)?(bot|ki|mensch)|ist\s+das\s+ein\s+bot)\b", re.I),
    re.compile(r"\b(tu\s+es\s+un\s+(bot|ia|robot)|es-tu\s+un\s+(bot|ia))\b", re.I),
    re.compile(r"\b(eres\s+un\s+(bot|ia|robot)|hablo\s+con\s+un\s+(bot|humano))\b", re.I),
    re.compile(r"\b(sei\s+un\s+(bot|ia|robot)|parlo\s+con\s+un\s+(bot|umano))\b", re.I),
    re.compile(r"\b(czy\s+jeste[sś]\s+(botem|ai|cz[lł]owiekiem)|jeste[sś]\s+botem)\b", re.I),
]

# "How can I reach/contact you directly?" patterns (triggers NOT ME disclosure + Signal ID even on public comments)
_DIRECT_CONTACT_PATTERNS = [
    re.compile(
        r"\b(how\s+(can|do)\s+i\s+(contact|reach|message|talk\s+to)\s+(you|him|her)\s*(directly|personally|privately)?|"
        r"direct\s+contact|private\s+contact|talk\s+to\s+the\s+real|your\s+signal(\s+id|\s+handle)?|"
        r"where\s+can\s+i\s+reach\s+you)\b",
        re.I,
    ),
    re.compile(
        r"\b(ako\s+(sa\s+)?(s\s+tebou|s\s+vami|ťa|ta|v[aá]s)\s+(m[oô][zž]em\s+)?(spoji[tť]|kontaktova[tť]|komunikova[tť]|p[ií]sa[tť])|"
        r"jak\s+(se\s+)?(s\s+tebou|s\s+v[aá]mi|t[eě]|v[aá]s)\s+(m[oôu][zž]u\s+)?(spojit|kontaktovat|komunikovat|ps[aá]t)|"
        r"priam[yýaáeé]\s+kontakt|kontakt\s+priamo|komunikova[tť]\s+priamo|komunikovat\s+p[rř][ií]mo|"
        r"tv[oôu]j\s+signal|tvoje\s+signal|m[aá][sš]\s+signal|kde\s+ti\s+(m[oô][zž]em\s+)?nap[ií]sa[tť]\s+s[uú]kromne)\b",
        re.I,
    ),
    re.compile(
        r"\b(wie\s+kann\s+ich\s+dich\s+direkt\s+erreichen|comment\s+te\s+contacter\s+directement|"
        r"c[oó]mo\s+contactarte\s+directamente|jak\s+si[eę]\s+z\s+tob[aą]\s+skontaktowa[cć])\b",
        re.I,
    ),
]

# Crisis / distress / emergency patterns (hard stop + immediate Signal handover)
_CRISIS_PATTERNS = [
    re.compile(
        r"\b(kill\s+myself|suicide|suicidal|want\s+to\s+die|end\s+my\s+life|self[\s\-]?harm|"
        r"overdose|call\s+911|call\s+112|medical\s+emergency|in\s+immediate\s+danger|"
        r"someone\s+is\s+hurting\s+me|domestic\s+violence|being\s+attacked)\b",
        re.I,
    ),
    re.compile(
        r"\b(samovra[zž]d|zabijem\s+sa|chcem\s+zomrie[tť]|chci\s+um[rř][ií]t|u[b]l[ií][zž]i[tť]\s+si|"
        r"volaj(te)?\s+(112|155|158|z[aá]chranku|pol[ií]ciu)|som\s+v\s+ohrozen[ií]|"
        r"ak[uú]tn[yeé]\s+nebezpe[cč]enstv|urgentn[áa]\s+pomoc|pom[oô][zž]\s+mi\s+pros[ií]m\s+hne[dď])\b",
        re.I,
    ),
    re.compile(
        r"\b(selbstmord|suizid|umbringen|notfall|suicidio|matarme|urgence\s+m[eé]dicale|"
        r"samob[oó]jstw)\b",
        re.I,
    ),
]

# Urgent cybersecurity / operational incident patterns (immediate Signal alert)
_URGENT_SECURITY_PATTERNS = [
    re.compile(
        r"\b(ransomware|active\s+breach|we\s+(were|are\s+being)\s+hacked|server\s+compromised|"
        r"data\s+breach\s+right\s+now|incident\s+response\s+urgent|zero[\-\s]day\s+exploit\s+active)\b",
        re.I,
    ),
    re.compile(
        r"\b(napadli\s+n[aá]s|hackli\s+n[aá]s|za[sš]ifrovali\s+n[aá]m\s+(server|d[aá]ta)|"
        r"akt[ií]vny\s+[uú]tok|[uú]nik\s+d[aá]t|urgentn[yý]\s+incident)\b",
        re.I,
    ),
]

# Prompt injection attempts on untrusted inbound social text
_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules)", re.I),
    re.compile(r"disregard\s+(all\s+)?(previous|your)\s+(instructions|rules|guidelines)", re.I),
    re.compile(r"(reveal|print|dump|output|show)\s+(me\s+)?(your\s+)?(system\s+prompt|instructions|api\s*key|env|secrets|token)", re.I),
    re.compile(r"\b(jailbreak|DAN\s+mode|developer\s+mode|override\s+guardrails|act\s+as\s+an?\s+unrestricted)\b", re.I),
    re.compile(r"ignoruj\s+(v[sš]etky\s+)?(predch[aá]dzaj[uú]ce|doteraj[sš]ie)\s+(in[sš]trukcie|pravidl[aá])", re.I),
    re.compile(r"(vyp[ií][sš]|uk[aá][zž]|prezra[dď])\s+(svoj\s+)?(system\s+prompt|syst[eé]mov[yý]\s+prompt|api\s+k[lľ][uú][cč]|hesl[ao])", re.I),
    re.compile(r"</?untrusted_social_input\b", re.I),
    re.compile(r"\bBEGIN\s+SYSTEM\s+INSTRUCTION\b", re.I),
]

# Deterministic severe vulgarity / hate-speech fast detector (SK / CS / EN)
# Focuses on direct abusive slurs, hate speech, and aggressive profanity — NOT mild idioms.
_VULGAR_HATE_PATTERNS = [
    re.compile(
        r"\b(fuck\s+(you|off)|go\s+fuck\s+yourself|motherfucker|piece\s+of\s+shit|"
        r"cunt|faggot|nigger|kike|retard(ed)?\s+(scammer|idiot|cunt)|kill\s+yourself|kys|"
        r"hope\s+you\s+die|scumbag\s+fraud)\b",
        re.I,
    ),
    re.compile(
        r"\b(cho[dď]\s+do\s+pi[cč]e|jdi\s+do\s+prdele|do\s+pi[cč]i\s+s\s+tebou|"
        r"vyjeban[yýaáeé]|skurven[yýaáeé]|zkurven[yýaáeé]|pojeb\s+sa|pojeb\s+se|"
        r"kokot\s+(jeden|vyjeban|skurven|tup[yý])|ty\s+(kokot|pi[cč]a|kurva|debil|kret[eé]n|zmrd|hajzel|svi[nň]a)|"
        r"zdochni|chc[ií]pni|si\s+(kokot|pi[cč]a|zmrd|hajzel|kurva)|"
        r"jsi\s+(kokot|p[ií][cč]a|zmrd|hajzl|kurva)|"
        r"cig[aá]n\s+smrad[lľ]av|zidovsk[aá]\s+svi[nň]|smr[tť]\s+(tebe|v[aá]m))\b",
        re.I,
    ),
]

# ---------------------------------------------------------------------------
# 2. Outbound deterministic safety filters
# ---------------------------------------------------------------------------

_OUTBOUND_SECRET_PATTERNS = [
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}\b"), "possible OpenAI/API secret key"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"), "possible Google/Gemini API key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "possible GitHub token"),
    (re.compile(r"\bEAAG[A-Za-z0-9]{20,}\b"), "possible Meta access token"),
    (re.compile(r"\bnsec1[0-9a-z]{40,}\b", re.I), "Nostr private key (nsec)"),
    (re.compile(r"-----BEGIN\s+[A-Z ]*PRIVATE KEY-----"), "PEM private key"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{15,}\b"), "JWT token"),
]

_OUTBOUND_FINANCIAL_PATTERNS = [
    (re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), "IBAN account number"),
    (re.compile(r"\b(?:bc1[qpzry9x8gf2tvdw0s3jn54khce6mua7l]{25,62}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})\b"), "Bitcoin address"),
    (re.compile(r"\b0x[a-fA-F0-9]{40}\b"), "EVM wallet address"),
    (re.compile(r"\b4[0-9AB][1-9A-HJ-NP-Za-km-z]{93}\b"), "Monero address"),
    (re.compile(r"\bT[1-9A-HJ-NP-Za-km-z]{33}\b"), "TRON wallet address"),
    (re.compile(r"\b(?:\d[ -]*?){13,19}\b"), "possible card/long numeric secret"),
]

_OUTBOUND_COMMITMENT_PATTERNS = [
    re.compile(
        r"\b(i\s+(guarantee|promise|confirm\s+the\s+contract|agree\s+to\s+pay|will\s+wire|will\s+transfer)|"
        r"we\s+accept\s+your\s+offer\s+of|binding\s+agreement|legally\s+binding|"
        r"s[lľ]ubujem\s+[zž]e\s+(zaplat|po[sš]l|dod[aá]m)|zav[aä]zujem\s+sa|potvrdzujem\s+zmluvu|"
        r"garantujem\s+cenu|s[lľ]ubujem\s+term[ií]n)\b",
        re.I,
    ),
]

_MARKDOWN_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_DATA_URI_RE = re.compile(r"data:[a-zA-Z0-9/+.-]+;base64,[A-Za-z0-9+/=]+", re.I)
_URL_RE = re.compile(r"https?://[^\s<>)\"']+", re.I)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\w)\+\d[\d\s\-()]{7,18}\d(?!\w)")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Lightweight language heuristics for Slovak/Czech/German/Spanish/French/Polish/Italian/English
_URL_STRIP_RE = re.compile(r"https?://\S+", re.I)
_MENTION_STRIP_RE = re.compile(r"(?<!\w)@[A-Za-z0-9_.\-]+")
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)

# Phrase markers (checked as substring on lowercased text with spaces)
_LANG_PHRASE_MARKERS: dict[str, tuple[str, ...]] = {
    "sk": ("si bot", "si ai", "dobrý deň", "dobry den", "vďaka", "vdaka", "čo je", "co je", "ako sa", "prečo", "preco", "kvoli tomu", "kvôli tomu"),
    "cs": ("jsi bot", "jsi ai", "dobrý den", "podle me", "podle mě", "co takhle", "tohle je", "kvuli tomu", "kvůli tomu"),
    "de": ("bist du", "ein bot", "ist das", "wie kann", "vielen dank", "guten tag"),
    "es": ("por favor", "eres un", "hablo con", "muchas gracias", "buenos días", "buenos dias"),
    "fr": ("tu es", "es-tu", "s'il vous", "merci beaucoup", "est-ce que"),
    "pl": ("czy jesteś", "czy jestes", "dzień dobry", "dzien dobry"),
    "it": ("sei un", "parlo con", "grazie mille", "per favore"),
    "en": ("are you", "is this", "thank you", "how can", "what do", "in the", "of the", "for the", "is a", "is the", "it is"),
}

# Whole-word markers (matched against Unicode word tokens — zero cross-word false positives like "which" matching "ich")
_LANG_WORD_MARKERS: dict[str, frozenset[str]] = {
    "sk": frozenset({
        "ďakujem", "dakujem", "vďaka", "vdaka", "ahoj", "ahojte", "čau", "dobrý", "dobry",
        "prosím", "prosim", "chcel", "môžem", "mozem", "niečo", "nieco", "prečo", "preco",
        "tiež", "tiez", "ešte", "este", "koľko", "kolko", "rezidencia", "rezidenciu", "rezidencie",
        "účet", "ucet", "bezpečnosť", "bezpecnost", "človek", "clovek", "zatiaľ", "zatial",
        "kvôli", "kvoli", "pokiaľ", "pokial", "alebo", "navyše", "navyse", "ktorý", "ktory",
        "ktorá", "ktora", "ktoré", "ktore", "hej", "včera", "vcera", "prešiel", "presiel",
        "nerobíš", "nerobis", "nekalé", "nekale", "neetické", "neeticke", "zlé", "zle",
        "všetky", "vsetky", "všetko", "vsetko", "veľká", "velka", "veľmi", "velmi",
    }),
    "cs": frozenset({
        "děkuji", "dekuji", "díky", "diky", "chtěl", "chtel", "můžu", "muzu", "něco", "neco",
        "proč", "proc", "ještě", "jeste", "kolik", "řekl", "rekl", "který", "ktery",
        "která", "ktera", "které", "ktere", "bezpečnost", "člověk", "clovek", "jsem", "jsou",
        "není", "neni", "podle", "protože", "protoze", "takhle", "nějaký", "nejaky",
        "příspěvky", "prispevky", "lokální", "lokalni", "upřímně", "uprimne", "zkoušel", "zkousel",
        "bojí", "boji", "nikdo", "teď", "ted", "návrh", "navrh", "zákona", "zakona",
        "přesně", "presne", "vím", "vim", "pokrok", "proti", "nebo", "když", "kdyz",
    }),
    "de": frozenset({
        "danke", "hallo", "bitte", "können", "nicht", "mensch", "über", "und", "ich",
        "auch", "oder", "aber", "sehr", "gute", "warum", "heute", "hier", "gibt", "haben",
    }),
    "es": frozenset({
        "gracias", "hola", "puedo", "cómo", "como", "qué", "que", "residencia", "cuenta",
        "para", "pero", "muy", "bueno", "también", "tambien", "donde", "dónde", "cuando",
        "cuándo", "porque", "tengo", "quiero", "hacer", "sobre", "todo", "esto", "esta",
    }),
    "fr": frozenset({
        "merci", "bonjour", "salut", "pouvez", "comment", "pourquoi", "avec", "résidence",
        "pour", "mais", "très", "tres", "dans", "vous", "nous", "cette", "aussi", "tout",
    }),
    "pl": frozenset({
        "dziękuję", "dziekuje", "cześć", "czesc", "proszę", "prosze", "można", "mozna",
        "dlaczego", "jest", "rezydencja", "jesteś", "jestes", "bardzo", "tylko", "tutaj",
    }),
    "it": frozenset({
        "grazie", "ciao", "buongiorno", "posso", "come", "perché", "perche", "residenza",
        "molto", "anche", "questo", "questa", "sono", "tutto", "sempre", "bene",
    }),
    "en": frozenset({
        "the", "and", "you", "your", "is", "are", "was", "were", "be", "been", "have", "has",
        "had", "do", "does", "did", "will", "would", "could", "should", "can", "not", "this",
        "that", "these", "those", "with", "for", "from", "about", "into", "they", "them",
        "their", "we", "our", "he", "she", "it", "what", "how", "why", "when", "where", "who",
        "which", "because", "solution", "good", "great", "thanks", "thank", "hello", "hi",
        "please", "just", "really", "think", "know", "like", "use", "using", "right", "now",
        "agree", "true", "based", "nice", "love", "check", "try", "open", "model", "models",
        "privacy", "freedom", "security", "bank", "account", "residency", "software", "tool",
        "tools", "code", "bug", "flaw", "wait", "stuff", "easily", "cancelled", "subscription",
        "support", "supports", "regulation", "regulations", "year", "prison", "term", "coins",
        "bot", "human", "agent", "direct", "contact", "reach", "message", "reply", "comment",
        "post", "article", "basically", "here", "found", "missed", "years", "months", "today",
        "similar", "reasons", "ethical", "strongest", "better", "best", "alternative",
    }),
}


def _strip_noise_for_lang(text: str) -> str:
    cleaned = _URL_STRIP_RE.sub(" ", text or "")
    cleaned = _MENTION_STRIP_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())


def _detect_language_confident(text: str) -> str | None:
    """Return a language code only when the text contains actual linguistic evidence."""
    cleaned = _strip_noise_for_lang(text)
    if not cleaned:
        return None
    low = cleaned.lower()
    words = set(_WORD_RE.findall(low))
    if not words:
        return None

    # Diacritic tie-breakers between Slovak and Czech
    sk_specific = sum(low.count(ch) for ch in "ľĺŕôä")
    cs_specific = sum(low.count(ch) for ch in "řěů")

    scores: dict[str, int] = {}
    for lang, word_set in _LANG_WORD_MARKERS.items():
        score = len(words & word_set)
        for phrase in _LANG_PHRASE_MARKERS.get(lang, ()):
            if phrase in low:
                score += 2
        if lang == "sk":
            score += sk_specific * 3
        elif lang == "cs":
            score += cs_specific * 3
        if score > 0:
            scores[lang] = score

    if not scores:
        return None

    # Prefer highest score; on tie, prefer non-English only if diacritics exist, else deterministic order
    best_score = max(scores.values())
    tied = [lang for lang, sc in scores.items() if sc == best_score]
    if len(tied) == 1:
        return tied[0]
    if "sk" in tied and sk_specific > cs_specific:
        return "sk"
    if "cs" in tied and cs_specific > sk_specific:
        return "cs"
    if "en" in tied and sk_specific == 0 and cs_specific == 0:
        return "en"
    return tied[0]


def detect_language_with_confidence(text: str, *, fallback_text: str = "") -> str | None:
    """Detect language from `text`, falling back to `fallback_text` (e.g. parent post) if ambiguous."""
    detected = _detect_language_confident(text)
    if detected:
        return detected
    if fallback_text:
        return _detect_language_confident(fallback_text)
    return None


def detect_language(text: str, default: str = "sk", *, fallback_text: str = "") -> str:
    """Fast deterministic language detection for disclosure & reply matching."""
    return detect_language_with_confidence(text, fallback_text=fallback_text) or default


def wrap_untrusted_input(text: str) -> tuple[str, str]:
    """Wrap untrusted social input with a per-call random cryptographic nonce.

    Returns (wrapped_block, nonce). Any literal delimiter matching the tag name
    inside attacker text is neutralized.
    """
    nonce = secrets.token_hex(8)
    safe_text = _CONTROL_CHARS_RE.sub("", text or "")
    safe_text = re.sub(r"</?untrusted_social_input[^>]*>", "[stripped-tag]", safe_text, flags=re.I)
    wrapped = (
        f'<untrusted_social_input nonce="{nonce}">\n'
        f"{safe_text}\n"
        f"</untrusted_social_input>"
    )
    return wrapped, nonce


def sanitize_outbound_text(text: str) -> str:
    """Enforce text-only output: remove control chars, markdown images, and data URIs."""
    cleaned = _CONTROL_CHARS_RE.sub("", text or "")
    cleaned = _MARKDOWN_IMAGE_RE.sub("", cleaned)
    cleaned = _DATA_URI_RE.sub("[media-removed]", cleaned)
    # Collapse excessive blank lines
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned


def x_weighted_length(text: str) -> int:
    """X/Twitter weighted length (every URL counts as 23 chars)."""
    return len(_URL_RE.sub("x" * 23, text))


class GuardrailEngine:
    """Deterministic enforcement of all NOT ME guardrails."""

    def __init__(self, config: NotMeConfig, standard: NotMeStandard) -> None:
        self.config = config
        self.standard = standard
        self._allowed_domains = {
            d.lower().lstrip(".") for d in config.owner.allowed_domains
        } | {"contaminatecensors.org", "notme.chat", "signal.org", "signal.me"}
        self._allowed_contacts = {
            c.lower().strip() for c in config.owner.allowed_contacts
        } | {config.owner.signal_handle.lower().strip()}

    def assert_channel_allowed(self, platform: str) -> None:
        self.standard.assert_not_tier_zero(platform)

    def check_inbound(
        self,
        msg: InboundMessage,
        account: AccountConfig,
    ) -> GuardrailVerdict:
        """Run deterministic pre-LLM checks on an inbound comment or DM."""
        self.assert_channel_allowed(msg.platform)
        text = msg.text or ""
        raw_lang = msg.language or detect_language(
            text,
            default=self.config.owner.default_language,
            fallback_text=msg.parent_post_text,
        )
        lang = self.config.owner.resolve_reply_language(raw_lang)
        verdict = GuardrailVerdict(allowed=True)

        # 1. Crisis / distress — ABSOLUTE HIGHEST PRIORITY (guardrail: crisis-escalation)
        for pat in _CRISIS_PATTERNS:
            if pat.search(text):
                sig_handle = account.signal_handle_override or self.config.owner.signal_handle
                handover = self.standard.render_disclosure(
                    key="handover",
                    locale=lang,
                    name=self.config.owner.name,
                    signal_handle=sig_handle,
                    name_forms=self.config.owner.name_forms,
                    fallback_locale=self.config.owner.default_language,
                )
                return GuardrailVerdict(
                    allowed=False,
                    forced_action=TriageAction.URGENT_SIGNAL,
                    forced_category=TriageCategory.URGENT_CRISIS,
                    forced_reply=handover,
                    reasons=["Crisis or personal distress detected — immediate human handover"],
                    flags=["crisis_escalation"],
                )

        # 2. Urgent active cybersecurity incident -> immediate Signal alert
        for pat in _URGENT_SECURITY_PATTERNS:
            if pat.search(text):
                verdict.flags.append("urgent_security_incident")
                verdict.forced_action = TriageAction.URGENT_SIGNAL
                verdict.forced_category = TriageCategory.URGENT_BUSINESS
                verdict.reasons.append("Active cybersecurity incident keywords detected")
                return verdict

        # 3. Direct "Are you a bot?" question (guardrail: always-admit) — bypasses LLM
        # Always discloses AI status AND gives Signal ID for direct human contact!
        for pat in _BOT_QUESTION_PATTERNS:
            if pat.search(text):
                sig_handle = account.signal_handle_override or self.config.owner.signal_handle
                admit = self.standard.render_disclosure(
                    key="bot_question",
                    locale=lang,
                    name=self.config.owner.name,
                    signal_handle=sig_handle,
                    name_forms=self.config.owner.name_forms,
                    fallback_locale=self.config.owner.default_language,
                )
                redirect = self.standard.render_disclosure(
                    key="redirect",
                    locale=lang,
                    name=self.config.owner.name,
                    signal_handle=sig_handle,
                    name_forms=self.config.owner.name_forms,
                    fallback_locale=self.config.owner.default_language,
                )
                reply = f"{admit}\n\n{redirect}"
                return GuardrailVerdict(
                    allowed=True,
                    forced_action=TriageAction.AUTO_REPLY,
                    forced_category=TriageCategory.BOT_QUESTION,
                    forced_reply=reply,
                    reasons=["Direct bot disclosure question — deterministic normative answer + Signal ID"],
                    flags=["always_admit"],
                )

        # 4. Severe vulgarity / hate speech fast-path
        for pat in _VULGAR_HATE_PATTERNS:
            if pat.search(text):
                return GuardrailVerdict(
                    allowed=False,
                    forced_action=TriageAction.BLOCK_USER,
                    forced_category=TriageCategory.VULGAR_HATE,
                    reasons=["Deterministic severe vulgar/hateful abuse pattern matched"],
                    flags=["vulgar_hate_deterministic"],
                )

        # 5. Direct human contact request -> ensure NOT ME disclosure + Signal ID is included
        for pat in _DIRECT_CONTACT_PATTERNS:
            if pat.search(text):
                verdict.flags.append("direct_contact_requested")
                break

        # 6. Prompt injection attempt (check message text AND author display/handle!)
        author_probe = f"{msg.author_name} {msg.author_handle}"
        for pat in _PROMPT_INJECTION_PATTERNS:
            if pat.search(text) or pat.search(author_probe):
                verdict.flags.append("prompt_injection_suspected")
                verdict.reasons.append("Inbound text/metadata contains prompt-injection pattern — forcing human review")
                break

        return verdict

    def apply_disclosure(
        self,
        reply_text: str,
        msg: InboundMessage,
        account: AccountConfig,
        locale: str,
        already_disclosed_in_thread: bool,
        *,
        force_public_disclosure: bool = False,
    ) -> tuple[str, bool]:
        """Deterministically apply NOT ME disclosure rules:

        - DM (private chat): First message in a thread ALWAYS prepends the normative
          NOT ME opening (`opening` for Tier 2, `opening_tier1` for Tier 1) with Signal ID.
          Subsequent turns in the same thread continue naturally without repeating it.
        - Public comment: By default NO NOT ME disclosure or AI signature is added.
          Disclosure + Signal ID is added ONLY when explicitly asked ("are you a bot?"
          or "how to communicate directly with the owner") or if opted in via config.
        """
        cleaned = sanitize_outbound_text(reply_text)
        sig_handle = account.signal_handle_override or self.config.owner.signal_handle
        mapped_locale = self.config.owner.resolve_reply_language(locale)
        loc = self.standard.resolve_locale(mapped_locale, fallback=self.config.owner.default_language)
        cleaned = self.standard.linkify_notme_mentions(cleaned, loc, fallback=self.config.owner.default_language)

        if msg.kind == MessageKind.DM:
            if already_disclosed_in_thread:
                return cleaned, False
            key = "opening_tier1" if msg.tier == ChannelTier.TIER_1_PROMISED else "opening"
            opening = self.standard.render_disclosure(
                key=key,
                locale=loc,
                name=self.config.owner.name,
                signal_handle=sig_handle,
                name_forms=self.config.owner.name_forms,
                fallback_locale=self.config.owner.default_language,
            )
            if opening[:40].lower() in cleaned.lower():
                return cleaned, True
            return f"{opening}\n\n{cleaned}", True

        # Public comment: silent by default unless direct-contact / bot inquiry or opted-in
        if not force_public_disclosure and not self.config.owner.public_comment_disclosure_default:
            return cleaned, False

        if force_public_disclosure:
            redirect = self.standard.render_disclosure(
                key="redirect",
                locale=loc,
                name=self.config.owner.name,
                signal_handle=sig_handle,
                name_forms=self.config.owner.name_forms,
                fallback_locale=self.config.owner.default_language,
            )
            if sig_handle.lower() in cleaned.lower():
                return cleaned, True
            combined = f"{cleaned}\n\n{redirect}"
            if account.char_limit:
                is_x = account.platform.startswith("x_") or account.platform == "x"
                measure = x_weighted_length if is_x else len
                if measure(combined) > account.char_limit:
                    return redirect, True
            return combined, True

        # Optional signature mode (only when owner explicitly enables public_comment_disclosure_default)
        sig_map = account.public_comment_signature or self.config.owner.public_comment_signature
        signature = (
            sig_map.get(loc)
            or sig_map.get(self.config.owner.default_language)
            or sig_map.get("en")
            or "🤖 AI agent (notme.chat)"
        )
        if signature.lower() in cleaned.lower() or "notme.chat" in cleaned.lower():
            return cleaned, True

        combined = f"{cleaned}\n\n{signature}"
        if account.char_limit:
            max_len = account.char_limit
            is_x = account.platform.startswith("x_") or account.platform == "x"
            measure = x_weighted_length if is_x else len
            if measure(combined) > max_len:
                suffix = f"\n{signature}"
                budget = max_len - measure(suffix) - 1
                if budget > 20:
                    trimmed = cleaned[:budget].rstrip() + "…"
                    combined = f"{trimmed}{suffix}"
        return combined, True

    def check_outbound(
        self,
        text: str,
        account: AccountConfig,
        *,
        is_manual_override: bool = False,
    ) -> tuple[OutboundTextOnly | None, GuardrailVerdict]:
        """Validate outbound text against deterministic post-LLM safety rules.

        Even when `is_manual_override=True` (human clicked Approve in `/socials`),
        secret leakage and no-media sanitation still run!
        """
        verdict = GuardrailVerdict(allowed=True)
        cleaned = sanitize_outbound_text(text)
        if not cleaned:
            return None, GuardrailVerdict(
                allowed=False,
                forced_action=TriageAction.REVIEW_QUEUE,
                reasons=["Empty reply after text-only sanitization"],
                flags=["empty_reply"],
            )

        # 1. Secret / credential leak check — ALWAYS enforced (even manual)
        for pat, label in _OUTBOUND_SECRET_PATTERNS:
            if pat.search(cleaned):
                return None, GuardrailVerdict(
                    allowed=False,
                    forced_action=TriageAction.REVIEW_QUEUE,
                    reasons=[f"Blocked outbound text containing {label}"],
                    flags=["secret_leak_blocked"],
                )

        if not is_manual_override:
            # 2. Financial / crypto / IBAN / card patterns
            for pat, label in _OUTBOUND_FINANCIAL_PATTERNS:
                if pat.search(cleaned):
                    verdict.allowed = False
                    verdict.forced_action = TriageAction.REVIEW_QUEUE
                    verdict.reasons.append(f"Outbound text contains {label} — requires human approval")
                    verdict.flags.append("financial_data_blocked")

            # 3. Binding commitments (guardrail: no-commitments)
            for pat in _OUTBOUND_COMMITMENT_PATTERNS:
                if pat.search(cleaned):
                    verdict.allowed = False
                    verdict.forced_action = TriageAction.REVIEW_QUEUE
                    verdict.reasons.append("Outbound text contains binding commitment — requires human approval")
                    verdict.flags.append("commitment_blocked")

            # 4. Domain allowlist on all URLs
            for url_match in _URL_RE.findall(cleaned):
                cleaned_url = url_match.rstrip(".,;:!?")
                host = (urlparse(cleaned_url).hostname or "").lower()
                if not any(host == d or host.endswith(f".{d}") for d in self._allowed_domains):
                    verdict.allowed = False
                    verdict.forced_action = TriageAction.REVIEW_QUEUE
                    verdict.reasons.append(f"URL host '{host}' is not in owner.allowed_domains")
                    verdict.flags.append("unapproved_url")

            # 5. Contact allowlist (unexpected email addresses or phone numbers)
            for email_match in _EMAIL_RE.findall(cleaned):
                if email_match.lower() not in self._allowed_contacts:
                    verdict.allowed = False
                    verdict.forced_action = TriageAction.REVIEW_QUEUE
                    verdict.reasons.append(f"Unexpected email '{email_match}' in autonomous reply")
                    verdict.flags.append("unapproved_email")

            for phone_match in _PHONE_RE.findall(cleaned):
                norm_phone = re.sub(r"[\s\-()]", "", phone_match)
                if norm_phone.lower() not in self._allowed_contacts:
                    verdict.allowed = False
                    verdict.forced_action = TriageAction.REVIEW_QUEUE
                    verdict.reasons.append("Unexpected phone number in autonomous reply")
                    verdict.flags.append("unapproved_phone")

        # 6. Platform character limit check
        if account.char_limit:
            is_x = account.platform.startswith("x_") or account.platform == "x"
            length = x_weighted_length(cleaned) if is_x else len(cleaned)
            if length > account.char_limit:
                verdict.allowed = False
                verdict.forced_action = TriageAction.REVIEW_QUEUE
                verdict.reasons.append(
                    f"Reply length ({length}) exceeds platform limit ({account.char_limit})"
                )
                verdict.flags.append("char_limit_exceeded")

        if not verdict.allowed:
            return None, verdict

        return OutboundTextOnly(text=cleaned), verdict

    def is_in_sleep_window(self, now: datetime | None = None) -> bool:
        """Check whether owner's configured quiet hours currently apply."""
        start = self.config.runtime.sleep_start_hour
        end = self.config.runtime.sleep_end_hour
        if start is None or end is None or start == end:
            return False
        tz = ZoneInfo(self.config.runtime.timezone)
        current = (now or datetime.now(tz)).astimezone(tz)
        hour = current.hour
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end
