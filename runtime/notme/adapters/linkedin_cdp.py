"""LinkedIn adapter over Chrome DevTools Protocol (CDP).

Capabilities:
- Reuses an authenticated residential-IP Chrome CDP session (local or tunneled)
- Monitors BOTH LinkedIn DMs AND LinkedIn post comments/notifications
- Optionally auto-accepts incoming person connection invitations (skipping Pages/Events/Newsletters/Groups & blocked users)
- Polite low-traffic polling: per-account pacing with random jitter, independent comment/invitation cadences,
  quiet-hours pause, persistent seen-card caching (avoids redundant DM clicks and post page loads),
  and immediate abort + exponential cooldown on security challenges or HTTP 429/999 rate limits
- Full NOT ME disclosure, RAG lookup, learning feedback, and user blocking
- Immediately aborts on any security challenge / CAPTCHA (never attempts bypass!)
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
import random
import re
import unicodedata
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlparse
from zoneinfo import ZoneInfo

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly, ThreadTurn
from ..standard import NotMeStandard
from .base import BaseChannelAdapter, check_proxy_reachable

log = logging.getLogger(__name__)

_MESSAGING_URL = "https://www.linkedin.com/messaging/"
_NOTIFICATIONS_URL = "https://www.linkedin.com/notifications/"
_MY_POSTS_NOTIFICATIONS_URL = "https://www.linkedin.com/notifications/?filter=my_posts_all"
_INVITATIONS_URL = "https://www.linkedin.com/mynetwork/invitation-manager/received/"

_DEFAULT_POLL_INTERVAL_SECONDS = 900
_DEFAULT_POLL_JITTER_RATIO = 0.25
_DEFAULT_COMMENTS_POLL_INTERVAL_SECONDS = 1800
_DEFAULT_MENTIONS_POLL_INTERVAL_SECONDS = 7200
_DEFAULT_INVITATIONS_POLL_INTERVAL_SECONDS = 3600
_DEFAULT_CHALLENGE_COOLDOWN_SECONDS = 14400
_DEFAULT_MAX_CHALLENGE_COOLDOWN_SECONDS = 86400
_MAX_SEEN_CACHE_ENTRIES = 300
_RATE_LIMIT_HTTP_STATUSES = frozenset({429, 999})
_COMMENT_NOTIF_RE = re.compile(
    r"(commented\s+on|replied\s+to|mentioned\s+you"
    r"|komentoval|okomentoval|odpovedal|odpověděl|zmienil|zmínil)",
    re.I,
)
_REACTION_ONLY_NOTIF_RE = re.compile(
    r"(reacted\s+to|liked\s+your|loves\s+your|celebrates\s+your|supports\s+your"
    r"|reposted\s+your|páči\s+sa|zareagoval|olajkoval)",
    re.I,
)
_LI_ACTIVITY_URN_RE = re.compile(r"(urn:li:(?:activity|ugcPost|share):\d+)")
_LI_COMMENT_COMPKEY_RE = re.compile(r"replaceableComment_(urn:li:comment:\(([^,]+),(\d+)\))")
_LI_SUBMIT_TEXT_RE = re.compile(r"^(reply|comment|post|odpovedať|odpovědět|komentovať|komentovat|odoslať)$", re.I)
_LI_AUTHOR_BADGE_RE = re.compile(r"(\bauthor\b|\bautor\b|•\s*you\b)", re.I)
_LI_AGE_TOKEN_RE = re.compile(r"(?:^|\s)(\d+)\s*(s|m|h|d|w|mo|yr|y)(?:\s|•|$)", re.I)
_GROUPED_NOTIF_RE = re.compile(
    r"\b(others|other|ďalš|dalš|andere|autres|otros|altri|innych)\b",
    re.I,
)
_COMPACT_AGE_STRIP_RE = re.compile(
    r"(?:^|[\s•])(?:\d+(?:s|m|h|d|w|mo|yr|y)|now|just\s+now|prave\s+teraz)(?=$|[\s•.,])",
    re.I,
)
_TRAILING_AGE_RE = re.compile(
    r"(?:^|[\s•])(\d+)\s*(s|m|h|d|w|mo|yr|y)"
    r"(?:\s*(?:•|\.{3}|more\s+options|viac\s+mo[zž]nost[ií]))?\s*$",
    re.I,
)
_UNREAD_BOILERPLATE_RE = re.compile(
    r"\b(status\s+is\s+unread|unread\s+notification|neprecitane\s+upozornenie)\b",
    re.I,
)
_LI_REPLY_ARIA_SELECTOR = (
    'button[aria-label="Reply"], button[aria-label="Odpovedať"], '
    'button[aria-label="Odpovědět"], button[aria-label="Antworten"], '
    'button[aria-label="Répondre"], button[aria-label="Responder"]'
)

_EXTRACT_DM_SIDEBAR_CARDS_JS = """(maxThreads) => {
    const items = Array.from(document.querySelectorAll('li.msg-conversation-listitem')).slice(0, maxThreads);
    return items.map((card, idx) => {
        const rawText = (card.innerText || '').trim();
        const nameEl = card.querySelector(
            '.msg-conversation-listitem__participant-names, h3.msg-conversation-listitem__participant-names'
        );
        const snippetEl = card.querySelector(
            '.msg-conversation-card__message-snippet-body, .msg-conversation-card__message-snippet'
        );
        const timeEl = card.querySelector('time.msg-conversation-listitem__time-stamp, time');
        const badgeEl = card.querySelector(
            '.notification-badge__count, .msg-conversation-card__unread-count, .msg-conversation-listitem__unread-count'
        );
        const badgeText = badgeEl ? (badgeEl.innerText || '').trim() : '';
        const badgeNum = parseInt(badgeText.replace(/[^0-9]/g, ''), 10);
        const cls = (card.className || '').toString();
        const activeEl = card.querySelector(
            '.msg-conversations-container__convo-item-link--active, [aria-current="page"], [aria-current="true"]'
        );
        const isUnreadFlag =
            cls.includes('--unread') ||
            Boolean(card.querySelector('.msg-conversation-card--unread, .notification-badge--show')) ||
            /\\bunread\\b|neprečítan|nepřečten/i.test(card.getAttribute('aria-label') || '');
        const unreadCount = Number.isFinite(badgeNum) && badgeNum > 0 ? badgeNum : (isUnreadFlag ? 1 : 0);
        return {
            index: idx,
            raw_text: rawText.slice(0, 600),
            sender: nameEl ? (nameEl.innerText || '').trim() : '',
            snippet: snippetEl ? (snippetEl.innerText || '').trim() : '',
            time_text: timeEl ? (timeEl.innerText || '').trim() : '',
            unread_count: unreadCount,
            is_active: Boolean(activeEl) || cls.includes('--active'),
        };
    });
}"""

_EXTRACT_LI_NOTIF_CARDS_JS = """() => {
    const main = document.querySelector('main') || document.body;
    const anchors = Array.from(main.querySelectorAll('a[href*="/feed/update/"], a[href*="/posts/"]'));
    const cards = [];
    const seen = new Set();
    const ageRe = /^(?:\\d+\\s*(?:s|m|h|d|w|mo|yr|y)|now|just\\s+now|práve\\s+teraz)$/i;
    for (const a of anchors) {
        let el = a;
        let best = a;
        for (let d = 0; d < 8 && el && el.parentElement && el.parentElement !== main; d++) {
            const r = el.getBoundingClientRect();
            if (r.width > 280 && r.height > 36 && r.height < 460) best = el;
            el = el.parentElement;
        }
        if (seen.has(best)) continue;
        seen.add(best);
        const hrefs = Array.from(best.querySelectorAll('a[href]')).map(x => (x.getAttribute('href') || '').trim());
        let ageText = '';
        const ageNodes = Array.from(best.querySelectorAll('time, p, span'));
        for (let i = ageNodes.length - 1; i >= 0; i--) {
            const t = (ageNodes[i].innerText || '').trim();
            if (t.length > 0 && t.length <= 20 && ageRe.test(t)) {
                ageText = t;
                break;
            }
        }
        cards.push({
            text: (best.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 600),
            hrefs: [...new Set(hrefs)].slice(0, 8),
            age_text: ageText,
        });
    }
    return cards.slice(0, 40);
}"""

_EXTRACT_LI_POST_COMMENTS_JS = """() => {
    const main = document.querySelector('main') || document.body;
    let postText = '';
    for (const box of Array.from(main.querySelectorAll('[data-testid="expandable-text-box"]'))) {
        if (box.closest('[componentkey^="replaceableComment_"]')) continue;
        const t = (box.innerText || '').trim();
        if (t.length > postText.length) postText = t;
    }

    const nodes = Array.from(document.querySelectorAll('[componentkey^="replaceableComment_"]'));
    const comments = [];
    for (const el of nodes) {
        const key = (el.getAttribute('componentkey') || '').trim();
        const bodyEl =
            el.querySelector('[componentkey*="translatable-commentary"]') ||
            el.querySelector('[data-testid="expandable-text-box"]');
        const body = bodyEl ? (bodyEl.innerText || '').replace(/\\s*…\\s*more\\s*$/i, '').trim() : '';

        // Author link: first /in/ link OUTSIDE the comment body (excludes @mentions inside body)
        const inLinks = Array.from(el.querySelectorAll('a[href*="/in/"]')).filter(a => !bodyEl || !bodyEl.contains(a));
        const authorLink = inLinks.find(a => (a.innerText || '').trim().length > 0) || inLinks[0] || null;
        const authorUrl = authorLink ? (authorLink.getAttribute('href') || '').trim() : '';
        const authorRaw = authorLink ? (authorLink.innerText || '').trim() : '';

        const fullText = (el.innerText || '').trim();
        const bodyIdx = body ? fullText.indexOf(body.slice(0, 40)) : -1;
        const headerText = (bodyIdx > 0 ? fullText.slice(0, bodyIdx) : fullText.slice(0, 260)).replace(/\\s+/g, ' ').trim();
        const rect = (bodyEl || el).getBoundingClientRect();

        comments.push({
            component_key: key,
            author_name: authorRaw,
            author_url: authorUrl,
            header_text: headerText,
            body,
            body_x: Math.round(rect.x),
        });
    }
    return {
        post_text: postText.slice(0, 1500),
        comments,
    };
}"""
_OWN_PREFIXES = ("you:", "vy:", "ty:")
_DELETED_MESSAGE_TEXTS = frozenset(
    {
        "this message has been deleted.",
        "this message has been deleted",
        "tato sprava bola odstranena.",
        "tato sprava bola odstranena",
        "tato zprava byla smazana.",
        "tato zprava byla smazana",
        "diese nachricht wurde geloscht.",
        "diese nachricht wurde geloscht",
        "ce message a ete supprime.",
        "ce message a ete supprime",
        "este mensaje se ha eliminado.",
        "este mensaje se ha eliminado",
        "questo messaggio e stato eliminato.",
        "ta wiadomosc zostala usunieta.",
    }
)
_EXTRACT_DM_EVENTS_JS = """() => {
    const events = Array.from(document.querySelectorAll('li.msg-s-message-list__event')).slice(-15);
    return events.map(ev => {
        const item = ev.querySelector('.msg-s-event-listitem');
        const bodyEl = ev.querySelector('.msg-s-event-listitem__body, p.msg-s-event-listitem__body');
        const nameEl = ev.querySelector('.msg-s-message-group__name');
        const timeEl = ev.querySelector('time');
        const profileLink = Array.from(ev.querySelectorAll('a[href]')).find(
            a => (a.getAttribute('href') || '').includes('/in/')
        );
        const itemCls = item ? (item.className || '').toString() : '';
        return {
            has_listitem: Boolean(item),
            is_other_class: itemCls.includes('msg-s-event-listitem--other'),
            event_urn: item ? (item.getAttribute('data-event-urn') || '').trim() : '',
            sender: nameEl ? (nameEl.innerText || '').trim() : '',
            sender_href: profileLink ? (profileLink.getAttribute('href') || '').trim() : '',
            timestamp: timeEl ? (timeEl.innerText || '').trim() : '',
            body: bodyEl ? (bodyEl.innerText || '').trim() : '',
        };
    });
}"""
_AUTOPROMO_PATTERNS = (
    "LinkedIn Offer",
    "LinkedIn Member",
    "Hi LinkedIn Member",
    "Did you know that turning on Open to Work",
    "LinkedIn Premium",
)
_ACCEPT_BTN_TEXTS = frozenset(
    {"accept", "prijať", "přijmout", "akzeptieren", "accepter", "aceptar", "accetta", "zaakceptuj"}
)
_IGNORE_BTN_TEXTS = frozenset(
    {"ignore", "ignorovať", "ignorovat", "ignorieren", "ignorer", "ignorar", "ignora", "ignoruj"}
)
_NON_PERSON_HREF_PARTS = (
    "/company/",
    "/events/",
    "/newsletters/",
    "/groups/",
    "/school/",
    "/showcase/",
)
_NON_PERSON_INVITE_RE = re.compile(
    r"\b("
    r"invited\s+you\s+to\s+(follow|attend|subscribe|join|like)"
    r"|page\s+invitation|event\s+invitation|newsletter\s+invitation|group\s+invitation"
    r"|pozval[a]?\s+v[aá]s\s+(sledova|na\s+udalos|do\s+skupin|odobera)"
    r"|pozval[a]?\s+t[eě]\s+(sledova|na\s+ud[aá]los|do\s+skupin|odeb[ií]ra)"
    r")\b",
    re.I,
)
_ACCEPT_ARIA_NAME_RE = re.compile(
    r"^(?:accept|prijať|přijmout)\s+(.+?)(?:['’]s\s+invitation|\s+invitation|\s+pozvánk|\s*$)",
    re.I,
)
_SECURITY_CHALLENGE_URL_MARKERS = (
    "checkpoint",
    "challenge",
    "/login",
    "/authwall",
    "/uas/login",
    "/restriction",
    "/restricted",
)
_SECURITY_CHALLENGE_SELECTORS = (
    'input[name="captchaUserResponseToken"]',
    'iframe[title*="captcha" i]',
    'h1:has-text("Let\'s do a quick security check")',
    'h1:has-text("Please verify it\'s you")',
    'h1:has-text("Your account has been restricted")',
    'h1:has-text("We\'ve restricted your account")',
    'h1:has-text("Too many requests")',
    'h1:has-text("Request denied")',
)

_EXTRACT_INVITATION_CARDS_JS = """() => {
    const acceptRe = /^(accept|prijať|přijmout|akzeptieren|accepter|aceptar|accetta|zaakceptuj)$/i;
    const acceptAriaRe = /^(accept|prijať|přijmout)\\s+/i;
    const ignoreRe = /^(ignore|ignorovať|ignorovat|ignorieren|ignorer|ignorar|ignora|ignoruj)$/i;
    const isVisible = (el) => {
        if (!el || el.disabled) return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    };
    const buttons = Array.from(document.querySelectorAll('button')).filter(b => {
        if (!isVisible(b)) return false;
        const t = (b.innerText || '').trim();
        const a = (b.getAttribute('aria-label') || '').trim();
        return acceptRe.test(t) || acceptAriaRe.test(a);
    });
    const out = [];
    for (const btn of buttons) {
        const card = btn.closest('[role="listitem"], li.invitation-card, li, div[componentkey]');
        if (!card) continue;
        const cardButtons = Array.from(card.querySelectorAll('button')).map(b => ({
            text: (b.innerText || '').trim(),
            aria: (b.getAttribute('aria-label') || '').trim(),
        }));
        const ignoreBtn = cardButtons.find(
            b => ignoreRe.test(b.text) || /ignore|ignor/i.test(b.aria)
        );
        const links = Array.from(card.querySelectorAll('a[href]')).map(a => ({
            href: (a.getAttribute('href') || '').trim(),
            text: (a.innerText || '').trim().slice(0, 120),
        }));
        out.push({
            component_key: (card.getAttribute('componentkey') || '').trim(),
            card_text: (card.innerText || '').trim().slice(0, 800),
            accept_text: (btn.innerText || '').trim(),
            accept_aria: (btn.getAttribute('aria-label') || '').trim(),
            ignore_text: ignoreBtn ? ignoreBtn.text : '',
            ignore_aria: ignoreBtn ? ignoreBtn.aria : '',
            links,
        });
    }
    return out;
}"""


def _fingerprint(*parts: str) -> str:
    joined = "|".join(p.strip() for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:24]


def _fold_text(text: str) -> str:
    """Case-fold and strip combining diacritics for resilient name matching."""
    nfkd = unicodedata.normalize("NFKD", (text or "").strip())
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).casefold()


def _is_owner_name(sender: str, owner_name: str) -> bool:
    """Return True when `sender` matches `owner_name` ignoring case and diacritics."""
    s = _fold_text(sender)
    o = _fold_text(owner_name)
    if not s or not o:
        return False
    return s == o or o in s or (len(s.split()) >= 2 and s in o)


def _extract_mailbox_owner_id(urn: str) -> str:
    """Extract logged-in owner's `fsd_profile` ID from a LinkedIn `data-event-urn`."""
    m = re.search(r"urn:li:fsd_profile:([^,)\s]+)", urn or "")
    return m.group(1).strip() if m else ""


def _is_deleted_placeholder(text: str) -> bool:
    return _fold_text(text) in _DELETED_MESSAGE_TEXTS


def _classify_dm_events(
    raw_events: list[dict[str, Any]],
    *,
    owner_name: str,
    owner_handle: str = "",
) -> tuple[list[tuple[ThreadTurn, str]], bool]:
    """Classify scraped LinkedIn DM DOM events into `(turns_with_urn, ended_with_deleted)`.

    Uses three independent signals so the agent NEVER replies to the owner's own messages:
    1. Diacritic-folded owner display name match (`Jana Nováková` == `Jana Novakova`)
    2. Logged-in owner's LinkedIn profile URN / handle match on sender link
    3. LinkedIn's `.msg-s-event-listitem--other` DOM class (absent on owner messages, including continuations)
    """
    clean_handle = (owner_handle or "").strip().lstrip("@").casefold()
    mailbox_owner_id = ""
    for ev in raw_events:
        mid = _extract_mailbox_owner_id(str(ev.get("event_urn") or ""))
        if mid:
            mailbox_owner_id = mid
            break

    turns: list[tuple[ThreadTurn, str]] = []
    last_sender = ""
    last_sender_href = ""
    prev_is_other: bool | None = None
    last_non_empty_deleted = False

    for ev in raw_events:
        body = str(ev.get("body") or "").strip()
        if not body:
            continue

        has_listitem = bool(ev.get("has_listitem"))
        is_other_class = bool(ev.get("is_other_class"))
        cur_sender = str(ev.get("sender") or "").strip()
        cur_href = str(ev.get("sender_href") or "").strip()

        if cur_sender:
            last_sender = cur_sender
            last_sender_href = cur_href
        elif has_listitem and prev_is_other is not None and is_other_class != prev_is_other:
            # Direction flipped without a repeated header — do not carry over previous sender
            last_sender = ""
            last_sender_href = cur_href
        elif cur_href:
            last_sender_href = cur_href

        if has_listitem:
            prev_is_other = is_other_class

        if _is_deleted_placeholder(body):
            last_non_empty_deleted = True
            continue
        last_non_empty_deleted = False

        _, sender_slug = _normalize_linkedin_profile_url(last_sender_href)
        sender_slug_low = sender_slug.casefold()

        href_says_owner = bool(
            sender_slug_low
            and (
                (mailbox_owner_id and sender_slug_low == mailbox_owner_id.casefold())
                or (clean_handle and sender_slug_low == clean_handle)
            )
        )
        name_says_owner = _is_owner_name(last_sender, owner_name)

        if href_says_owner or name_says_owner:
            is_owner = True
        elif mailbox_owner_id and sender_slug_low and sender_slug_low != mailbox_owner_id.casefold():
            is_owner = False
        elif has_listitem:
            is_owner = not is_other_class
        else:
            is_owner = False

        turns.append(
            (
                ThreadTurn(
                    sender=last_sender or (owner_name if is_owner else "LinkedIn User"),
                    text=body,
                    is_from_owner=is_owner,
                    timestamp=str(ev.get("timestamp") or "").strip(),
                ),
                str(ev.get("event_urn") or "").strip(),
            )
        )

    return turns, last_non_empty_deleted


def _normalize_linkedin_profile_url(href: str) -> tuple[str, str]:
    """Return `(canonical_profile_url, slug)` for a `/in/<slug>` LinkedIn link, or `('', '')`."""
    raw = (href or "").strip()
    if not raw:
        return "", ""
    parsed = urlparse(raw)
    path = parsed.path or ""
    m = re.search(r"/in/([^/?#]+)", path, re.I)
    if not m:
        return "", ""
    slug = m.group(1).strip()
    if not slug:
        return "", ""
    return f"https://www.linkedin.com/in/{slug}", slug


def _is_person_connection_invitation(card: dict[str, Any]) -> tuple[bool, str, str, str, str]:
    """Validate whether a scraped LinkedIn card is an incoming person connection request.

    Returns `(is_valid, sender_name, profile_url, profile_slug, headline)`.
    Strictly rejects Suggestions ("Connect"), Company Page / Event / Newsletter / Group invites.
    """
    accept_text = str(card.get("accept_text") or "").strip()
    accept_aria = str(card.get("accept_aria") or "").strip()
    ignore_text = str(card.get("ignore_text") or "").strip()
    ignore_aria = str(card.get("ignore_aria") or "").strip()
    card_text = str(card.get("card_text") or "").strip()
    links = card.get("links") or []

    # Must have an Accept action AND a sibling Ignore action (excludes Suggestions "Connect" cards)
    has_accept = accept_text.lower() in _ACCEPT_BTN_TEXTS or bool(
        re.match(r"^(accept|prijať|přijmout)\s+", accept_aria, re.I)
    )
    has_ignore = ignore_text.lower() in _IGNORE_BTN_TEXTS or bool(
        re.search(r"\b(ignore|ignor)", ignore_aria, re.I)
    )
    if not (has_accept and has_ignore):
        return False, "", "", "", ""

    # Reject Page / Event / Newsletter / Group / School invitations by link target or wording
    profile_url = ""
    profile_slug = ""
    link_name = ""
    for link in links:
        href = str(link.get("href") or "").strip()
        href_lower = href.lower()
        if any(part in href_lower for part in _NON_PERSON_HREF_PARTS):
            return False, "", "", "", ""
        if "/in/" in href_lower:
            cand_url, cand_slug = _normalize_linkedin_profile_url(href)
            if cand_url and not profile_url:
                profile_url, profile_slug = cand_url, cand_slug
            txt = str(link.get("text") or "").strip()
            if txt and not link_name:
                link_name = txt.splitlines()[0].strip()

    if not profile_url:
        return False, "", "", "", ""

    combined_invite_text = "\n".join([card_text, accept_aria, ignore_aria])
    if _NON_PERSON_INVITE_RE.search(combined_invite_text):
        return False, "", "", "", ""

    sender_name = link_name
    if not sender_name and accept_aria:
        m = _ACCEPT_ARIA_NAME_RE.match(accept_aria)
        if m:
            sender_name = m.group(1).strip()
    lines = [ln.strip() for ln in card_text.splitlines() if ln.strip()]
    if not sender_name and lines:
        sender_name = re.sub(
            r"\s+(wants to connect|chce sa spojiť|chce se spojit).*$",
            "",
            lines[0],
            flags=re.I,
        ).strip()
    sender_name = (sender_name or profile_slug or "LinkedIn User")[:120]

    headline = ""
    for ln in lines[1:]:
        low = ln.lower()
        if low in _ACCEPT_BTN_TEXTS or low in _IGNORE_BTN_TEXTS:
            continue
        if "mutual connection" in low or "spoločn" in low:
            continue
        headline = ln[:200]
        break

    return True, sender_name, profile_url, profile_slug, headline


def _clean_linkedin_author_name(raw_name: str) -> str:
    """Clean LinkedIn SDUI author link text (stripping 1st/2nd/3rd+/You/Author badges)."""
    first_line = ""
    for ln in (raw_name or "").splitlines():
        s = ln.strip()
        if s:
            first_line = s
            break
    if not first_line:
        return ""
    cleaned = re.split(r"\s*•\s*", first_line, maxsplit=1)[0].strip()
    cleaned = re.sub(r"\s+(?:1st|2nd|3rd\+?|author|autor|you)\b.*$", "", cleaned, flags=re.I).strip()
    return cleaned[:120]


def _parse_linkedin_age_hours(text: str) -> float | None:
    """Parse LinkedIn compact relative timestamp (`13h`, `2d`, `1w`, `5m`, `now`) into hours."""
    raw = (text or "").strip()
    if not raw:
        return None
    if re.search(r"(?:^|\s|•)(?:now|just\s+now|práve\s+teraz)(?:\s|•|$)", raw, re.I):
        return 0.0
    m = _LI_AGE_TOKEN_RE.search(raw)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).lower()
    if unit == "s":
        return val / 3600.0
    if unit == "m":
        return val / 60.0
    if unit == "h":
        return val
    if unit == "d":
        return val * 24.0
    if unit == "w":
        return val * 24.0 * 7.0
    if unit == "mo":
        return val * 24.0 * 30.0
    if unit in ("y", "yr"):
        return val * 24.0 * 365.0
    return None


def _extract_digits_from_urn(raw: str) -> str:
    val = unquote((raw or "").strip())
    if not val:
        return ""
    if val.isdigit():
        return val
    # e.g. urn:li:comment:7540194916237414400 or urn:li:fsd_comment:(7540194916237414400,urn:li:activity:...)
    m_fsd = re.search(r"fsd_comment:\((\d+)", val)
    if m_fsd:
        return m_fsd.group(1)
    m_cmt = re.search(r"comment:(?:\([^,]+,)?(\d+)", val)
    if m_cmt:
        return m_cmt.group(1)
    m_last = re.search(r"(\d{10,})$", val)
    return m_last.group(1) if m_last else ""


def _parse_linkedin_notification_url(href: str) -> tuple[str, str, str, str, str]:
    """Return `(clean_post_url, focus_url, activity_urn, comment_id, reply_id)`."""
    raw = (href or "").strip()
    if not raw:
        return "", "", "", "", ""
    if raw.startswith("/"):
        raw = f"https://www.linkedin.com{raw}"
    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    if not host.endswith("linkedin.com"):
        return "", "", "", "", ""

    path = unquote(parsed.path or "")
    qs = parse_qs(parsed.query)

    m_act = _LI_ACTIVITY_URN_RE.search(path)
    activity_urn = m_act.group(1) if m_act else ""

    comment_id = _extract_digits_from_urn((qs.get("commentUrn") or [""])[0])
    if not comment_id:
        comment_id = _extract_digits_from_urn((qs.get("dashCommentUrn") or [""])[0])
    reply_id = _extract_digits_from_urn((qs.get("replyUrn") or [""])[0])
    if not reply_id:
        reply_id = _extract_digits_from_urn((qs.get("dashReplyUrn") or [""])[0])

    if activity_urn:
        clean_post_url = f"https://www.linkedin.com/feed/update/{activity_urn}/"
    elif "/posts/" in path or "/feed/update/" in path:
        clean_post_url = f"https://www.linkedin.com{parsed.path.rstrip('/')}/"
    else:
        return "", "", "", "", ""

    focus_params: dict[str, str] = {}
    if comment_id:
        focus_params["commentUrn"] = f"urn:li:comment:{comment_id}"
    if reply_id:
        focus_params["replyUrn"] = reply_id
    focus_url = f"{clean_post_url}?{urlencode(focus_params)}" if focus_params else clean_post_url
    return clean_post_url, focus_url, activity_urn, comment_id, reply_id


def _rate_limit_status(resp: Any) -> int | None:
    """Return HTTP status code if navigation response indicates LinkedIn rate limiting (429/999)."""
    if resp is None:
        return None
    status = getattr(resp, "status", None)
    if callable(status):
        try:
            status = status()
        except Exception:
            return None
    try:
        code = int(status)
    except (TypeError, ValueError):
        return None
    return code if code in _RATE_LIMIT_HTTP_STATUSES else None


def _normalize_notif_text_for_sig(text: str) -> str:
    """Normalize a LinkedIn notification card text by removing volatile relative age tokens."""
    folded = _fold_text(text)
    folded = _UNREAD_BOILERPLATE_RE.sub(" ", folded)
    folded = _COMPACT_AGE_STRIP_RE.sub(" ", folded)
    return re.sub(r"\s+", " ", folded).strip()


def _notification_target_signature(target: dict[str, str]) -> str:
    """Return a stable, age-independent fingerprint for a LinkedIn comment notification target."""
    return _fingerprint(
        target.get("activity_urn") or target.get("post_url") or "",
        target.get("comment_id") or "",
        target.get("reply_id") or "",
        _normalize_notif_text_for_sig(target.get("notif_text") or ""),
    )


def _extract_notification_age_hours(notif_text: str, age_text: str = "") -> float | None:
    """Extract relative age from a notification card's dedicated age element or trailing timestamp only."""
    if age_text:
        parsed = _parse_linkedin_age_hours(age_text)
        if parsed is not None:
            return parsed
    raw = (notif_text or "").strip()
    if not raw:
        return None
    m = _TRAILING_AGE_RE.search(raw)
    if not m:
        return None
    return _parse_linkedin_age_hours(f"{m.group(1)}{m.group(2)}")


def _dm_sidebar_card_signature(sender_name: str, snippet: str, time_text: str) -> str:
    """Return a stable fingerprint for a LinkedIn DM sidebar preview card."""
    return _fingerprint(_fold_text(sender_name), _fold_text(snippet), _fold_text(time_text))


def _extract_linkedin_comment_targets(
    raw_cards: list[dict[str, Any]],
    *,
    max_posts: int = 8,
) -> list[dict[str, str]]:
    """Filter scraped LinkedIn notification cards down to distinct comment/reply targets."""
    targets: list[dict[str, str]] = []
    seen_keys: set[str] = set()

    for card in raw_cards:
        text = str(card.get("text") or "").strip()
        hrefs = card.get("hrefs") or []
        age_text = str(card.get("age_text") or "").strip()
        if not text:
            continue

        is_comment_text = bool(_COMMENT_NOTIF_RE.search(text))
        is_reaction_only = bool(_REACTION_ONLY_NOTIF_RE.search(text)) and not is_comment_text
        if is_reaction_only or not is_comment_text:
            continue

        best_post = ("", "", "", "", "")
        for h in hrefs:
            parsed = _parse_linkedin_notification_url(str(h or ""))
            if parsed[0]:
                # Prefer a link carrying commentUrn/replyUrn over a bare /posts/ link
                if parsed[3] or not best_post[0]:
                    best_post = parsed
                    if parsed[3]:
                        break
        clean_post_url, focus_url, activity_urn, comment_id, reply_id = best_post
        if not clean_post_url:
            continue

        dedup_key = f"{activity_urn or clean_post_url}|{comment_id}"
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        targets.append(
            {
                "post_url": clean_post_url,
                "focus_url": focus_url,
                "activity_urn": activity_urn,
                "comment_id": comment_id,
                "reply_id": reply_id,
                "notif_text": text[:300],
                "age_text": age_text[:32],
            }
        )
        if len(targets) >= max_posts:
            break
    return targets


class LinkedInCDPAdapter(BaseChannelAdapter):
    """LinkedIn comments + DMs adapter connected to an existing Chrome CDP session."""

    def _now_utc(self) -> datetime:
        return datetime.now(timezone.utc)

    def _state_key(self, suffix: str) -> str:
        return f"linkedin_cdp:{self.account.id}:{suffix}"

    def _cdp_url(self) -> str:
        return str(self.account.settings.get("cdp_url") or "http://127.0.0.1:9222").rstrip("/")

    def _owner_name(self) -> str:
        return str(self.account.settings.get("owner_name") or self.account.name or "")

    def _page_timeout_ms(self) -> int:
        raw = self.account.settings.get("page_timeout_ms", 60000)
        try:
            return max(10000, int(raw))
        except (TypeError, ValueError):
            return 60000

    def _int_setting(self, key: str, default: int, *, minimum: int = 0, maximum: int = 86400) -> int:
        raw = self.account.settings.get(key, default)
        try:
            val = int(raw)
        except (TypeError, ValueError):
            val = default
        return max(minimum, min(val, maximum))

    def _float_setting(self, key: str, default: float, *, minimum: float = 0.0, maximum: float = 1000.0) -> float:
        raw = self.account.settings.get(key, default)
        try:
            val = float(raw)
        except (TypeError, ValueError):
            val = default
        return max(minimum, min(val, maximum))

    def _poll_interval_seconds(self) -> int:
        return self._int_setting("poll_interval_seconds", _DEFAULT_POLL_INTERVAL_SECONDS, minimum=0, maximum=86400)

    def _poll_jitter_ratio(self) -> float:
        return self._float_setting("poll_jitter_ratio", _DEFAULT_POLL_JITTER_RATIO, minimum=0.0, maximum=0.5)

    def _comments_poll_interval_seconds(self) -> int:
        return self._int_setting(
            "comments_poll_interval_seconds",
            _DEFAULT_COMMENTS_POLL_INTERVAL_SECONDS,
            minimum=0,
            maximum=86400,
        )

    def _mentions_poll_interval_seconds(self) -> int:
        return self._int_setting(
            "mentions_poll_interval_seconds",
            _DEFAULT_MENTIONS_POLL_INTERVAL_SECONDS,
            minimum=0,
            maximum=86400,
        )

    def _invitations_poll_interval_seconds(self) -> int:
        return self._int_setting(
            "invitations_poll_interval_seconds",
            _DEFAULT_INVITATIONS_POLL_INTERVAL_SECONDS,
            minimum=0,
            maximum=86400,
        )

    def _challenge_cooldown_seconds(self) -> int:
        return self._int_setting(
            "challenge_cooldown_seconds",
            _DEFAULT_CHALLENGE_COOLDOWN_SECONDS,
            minimum=60,
            maximum=86400,
        )

    def _max_challenge_cooldown_seconds(self) -> int:
        base = self._challenge_cooldown_seconds()
        return self._int_setting(
            "max_challenge_cooldown_seconds",
            _DEFAULT_MAX_CHALLENGE_COOLDOWN_SECONDS,
            minimum=base,
            maximum=604800,
        )

    def _inter_page_delay_ms(self) -> int:
        d_min = self._float_setting("inter_page_delay_min_seconds", 2.5, minimum=0.0, maximum=30.0)
        d_max = self._float_setting("inter_page_delay_max_seconds", 5.5, minimum=d_min, maximum=60.0)
        if d_max <= 0:
            return 0
        return int(random.uniform(d_min, d_max) * 1000)

    def _load_json_state(self, suffix: str) -> dict[str, Any]:
        raw = self.db.get_state(self._state_key(suffix), "")
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_json_state(self, suffix: str, payload: dict[str, Any]) -> None:
        self.db.set_state(self._state_key(suffix), json.dumps(payload, ensure_ascii=False))

    @staticmethod
    def _prune_seen_map(entries: dict[str, Any], max_entries: int = _MAX_SEEN_CACHE_ENTRIES) -> dict[str, Any]:
        if len(entries) <= max_entries:
            return entries

        def _entry_ts(val: Any) -> float:
            if isinstance(val, dict):
                try:
                    return float(val.get("ts") or 0.0)
                except (TypeError, ValueError):
                    return 0.0
            try:
                return float(val or 0.0)
            except (TypeError, ValueError):
                return 0.0

        ordered = sorted(entries.items(), key=lambda kv: _entry_ts(kv[1]), reverse=True)
        return dict(ordered[:max_entries])

    def _seconds_until_due(self, suffix: str, now_ts: float) -> float:
        raw = self.db.get_state(self._state_key(suffix), "")
        if not raw:
            return 0.0
        try:
            due_ts = float(raw)
        except ValueError:
            return 0.0
        return max(0.0, due_ts - now_ts)

    def _schedule_next(self, suffix: str, interval_seconds: int, now_ts: float) -> float:
        if interval_seconds <= 0:
            self.db.set_state(self._state_key(suffix), "")
            return now_ts
        jitter = self._poll_jitter_ratio()
        factor = random.uniform(1.0 - jitter, 1.0 + jitter) if jitter > 0 else 1.0
        delay = max(30.0, interval_seconds * factor)
        next_ts = now_ts + delay
        self.db.set_state(self._state_key(suffix), f"{next_ts:.3f}")
        return next_ts

    def _resolve_sleep_window(self) -> tuple[int | None, int | None, str]:
        rt = self.runtime_settings
        start = self.account.settings.get(
            "sleep_start_hour",
            getattr(rt, "sleep_start_hour", None) if rt is not None else None,
        )
        end = self.account.settings.get(
            "sleep_end_hour",
            getattr(rt, "sleep_end_hour", None) if rt is not None else None,
        )
        tz_name = str(
            self.account.settings.get(
                "timezone",
                getattr(rt, "timezone", "UTC") if rt is not None else "UTC",
            )
            or "UTC"
        )
        try:
            start_h = int(start) if start is not None else None
            end_h = int(end) if end is not None else None
        except (TypeError, ValueError):
            return None, None, tz_name
        return start_h, end_h, tz_name

    def _is_in_sleep_window(self, now: datetime | None = None) -> bool:
        if not self.account.settings.get("pause_during_sleep_hours", True):
            return False
        start, end, tz_name = self._resolve_sleep_window()
        if start is None or end is None or start == end:
            return False
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = timezone.utc
        current = (now or self._now_utc()).astimezone(tz)
        hour = current.hour
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def _active_challenge_backoff(self, now_ts: float) -> dict[str, Any] | None:
        state = self._load_json_state("backoff")
        if not state:
            return None
        try:
            until = float(state.get("until") or 0.0)
        except (TypeError, ValueError):
            return None
        if until <= now_ts:
            return None
        return state

    def _record_challenge_backoff(self, reason: str, now_ts: float | None = None) -> dict[str, Any]:
        ts = now_ts if now_ts is not None else self._now_utc().timestamp()
        prev = self._load_json_state("backoff")
        strikes = max(0, int(prev.get("strikes") or 0)) + 1
        base = self._challenge_cooldown_seconds()
        cap = self._max_challenge_cooldown_seconds()
        cooldown = min(cap, base * (2 ** min(strikes - 1, 4)))
        until_ts = ts + cooldown
        until_iso = datetime.fromtimestamp(until_ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        payload = {
            "until": until_ts,
            "until_iso": until_iso,
            "strikes": strikes,
            "cooldown_seconds": cooldown,
            "reason": str(reason or "LinkedIn challenge or rate limit")[:200],
        }
        self._save_json_state("backoff", payload)
        return payload

    def _clear_challenge_backoff(self) -> None:
        if self.db.get_state(self._state_key("backoff"), ""):
            self.db.set_state(self._state_key("backoff"), "")

    def _open_page(self):
        from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()
        try:
            browser = pw.chromium.connect_over_cdp(self._cdp_url(), timeout=15000)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.new_page()
            return pw, browser, page
        except Exception:
            pw.stop()
            raise

    @staticmethod
    def _has_security_challenge(page: Any) -> bool:
        url = (page.url or "").lower()
        if any(marker in url for marker in _SECURITY_CHALLENGE_URL_MARKERS):
            return True
        for sel in _SECURITY_CHALLENGE_SELECTORS:
            try:
                if page.locator(sel).count() > 0:
                    return True
            except Exception:
                pass
        return False

    def _check_nav_response_or_challenge(self, page: Any, resp: Any, context: str) -> bool:
        """Abort and persist exponential backoff when HTTP 429/999 or a security challenge is seen."""
        rl_status = _rate_limit_status(resp)
        if rl_status is not None:
            reason = f"LinkedIn HTTP {rl_status} rate limit detected ({context})"
            self._record_challenge_backoff(reason)
            self._record_error(reason)
            log.error("%s — pausing LinkedIn polling automatically", reason)
            return True
        if self._has_security_challenge(page):
            reason = f"LinkedIn security challenge or logged-out page detected ({context})"
            self._record_challenge_backoff(reason)
            self._record_error(reason)
            log.error("%s — pausing LinkedIn polling automatically", reason)
            return True
        return False

    def poll_forced(self) -> list[InboundMessage]:
        """Run an immediate LinkedIn poll bypassing pacing, sleep window, and cooldown."""
        return self.poll(force=True)

    def poll(self, *, force: bool = False) -> list[InboundMessage]:
        self._clear_error()
        now_dt = self._now_utc()
        now_ts = now_dt.timestamp()

        if not force:
            backoff = self._active_challenge_backoff(now_ts)
            if backoff is not None:
                rem_min = max(1, int((float(backoff["until"]) - now_ts) / 60.0))
                reason = str(backoff.get("reason") or "LinkedIn challenge/rate-limit")
                self._record_error(
                    f"{reason} (cooldown active for {rem_min}m until {backoff.get('until_iso', '')})"
                )
                log.info(
                    "LinkedIn CDP poll paused for %s during challenge/rate-limit cooldown (%dm left)",
                    self.account.id,
                    rem_min,
                )
                return []

            if self._is_in_sleep_window(now_dt):
                self._mark_skipped("paused during sleep hours")
                log.debug("LinkedIn CDP poll skipped (%s): quiet sleep window active", self.account.id)
                return []

            interval = self._poll_interval_seconds()
            if interval > 0:
                rem = self._seconds_until_due("next_poll_at", now_ts)
                if rem > 0:
                    self._mark_skipped(f"next poll due in {int(rem)}s")
                    log.debug(
                        "LinkedIn CDP poll skipped (%s): throttled (%ds remaining)",
                        self.account.id,
                        int(rem),
                    )
                    return []

        proxy_url = str(self.account.settings.get("proxy_url") or "").strip()
        if proxy_url:
            ok_proxy, proxy_err = check_proxy_reachable(proxy_url)
            if not ok_proxy:
                self._record_error(f"net::ERR_PROXY_CONNECTION_FAILED: {proxy_err}")
                log.info("LinkedIn CDP poll skipped (%s): %s", self.account.id, proxy_err)
                return []
        messages: list[InboundMessage] = []
        try:
            pw, _browser, page = self._open_page()
        except Exception as exc:
            self._record_error(f"LinkedIn CDP unreachable: {exc}")
            log.warning("LinkedIn CDP unreachable (%s): %s", self._cdp_url(), exc)
            return []

        touched_linkedin = False
        try:
            touched_linkedin = True
            messages.extend(self._poll_dms(page))

            if (
                not self.last_error
                and self.account.settings.get("poll_comments", True)
                and (force or self._seconds_until_due("next_comments_at", now_ts) <= 0)
            ):
                pause_ms = self._inter_page_delay_ms()
                if pause_ms > 0:
                    page.wait_for_timeout(pause_ms)
                messages.extend(self._poll_comment_notifications(page, force=force))
                if not self.last_error:
                    self._schedule_next("next_comments_at", self._comments_poll_interval_seconds(), now_ts)

            if (
                not self.last_error
                and self.account.settings.get("auto_accept_connections", False)
                and (force or self._seconds_until_due("next_invitations_at", now_ts) <= 0)
            ):
                pause_ms = self._inter_page_delay_ms()
                if pause_ms > 0:
                    page.wait_for_timeout(pause_ms)
                try:
                    self._accept_connection_invitations(page)
                    if not self.last_error:
                        self._schedule_next(
                            "next_invitations_at",
                            self._invitations_poll_interval_seconds(),
                            now_ts,
                        )
                except Exception as exc:
                    log.warning("LinkedIn auto-accept invitations failed: %s", exc)
        except Exception as exc:
            err_upper = str(exc).upper()
            if (
                "ERR_PROXY_CONNECTION_FAILED" not in err_upper
                and "ERR_SOCKS_CONNECTION_FAILED" not in err_upper
                and "ERR_TUNNEL_CONNECTION_FAILED" not in err_upper
            ):
                self._schedule_next("next_poll_at", self._poll_interval_seconds(), self._now_utc().timestamp())
            raise
        finally:
            try:
                page.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass

        if touched_linkedin:
            end_ts = self._now_utc().timestamp()
            if not self.last_error:
                self._clear_challenge_backoff()
                self._schedule_next("next_poll_at", self._poll_interval_seconds(), end_ts)
            elif not self._active_challenge_backoff(end_ts):
                # Non-challenge navigation error: still respect poll pacing so we never spin-loop LinkedIn
                self._schedule_next("next_poll_at", self._poll_interval_seconds(), end_ts)
        return messages

    def _poll_dms(self, page: Any) -> list[InboundMessage]:
        out: list[InboundMessage] = []
        max_threads = self._int_setting("max_dm_threads", 10, minimum=1, maximum=30)
        max_clicks = self._int_setting("max_dm_clicks_per_poll", 4, minimum=1, maximum=20)
        resp = page.goto(_MESSAGING_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
        page.wait_for_timeout(random.randint(2500, 3800))
        if self._check_nav_response_or_challenge(page, resp, "messaging"):
            return []

        try:
            cards = page.evaluate(_EXTRACT_DM_SIDEBAR_CARDS_JS, max_threads) or []
        except Exception as exc:
            log.warning("LinkedIn DM sidebar extraction failed: %s", exc)
            cards = []
        if not cards:
            return []

        items = page.locator("li.msg-conversation-listitem")
        owner_name = self._owner_name()
        folded_owner = _fold_text(owner_name)
        own_prefixes = list(_OWN_PREFIXES)
        if folded_owner:
            own_prefixes.append(f"{folded_owner}:")
            first_word = folded_owner.split()[0]
            if len(first_word) >= 2:
                own_prefixes.append(f"{first_word}:")

        now_ts = self._now_utc().timestamp()
        seen_cards = self._load_json_state("dm_seen")
        seen_dirty = False
        clicks_used = 0

        for card_info in cards:
            idx = int(card_info.get("index", 0))
            raw_text = str(card_info.get("raw_text") or "").strip()
            if not raw_text:
                continue
            if any(p.lower() in raw_text.lower() for p in _AUTOPROMO_PATTERNS):
                continue

            lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
            sender_name = str(card_info.get("sender") or "").strip() or (lines[0] if lines else "LinkedIn User")
            snippet = str(card_info.get("snippet") or "").strip() or (lines[-1] if len(lines) > 1 else "")
            time_text = str(card_info.get("time_text") or "").strip()
            if not time_text and len(lines) >= 3:
                time_text = lines[1]
            unread_count = max(0, int(card_info.get("unread_count") or 0))
            is_active = bool(card_info.get("is_active"))

            folded_snippet = _fold_text(snippet)
            if any(folded_snippet.startswith(pref) for pref in own_prefixes):
                continue
            if _is_deleted_placeholder(snippet):
                continue

            card_sig = _dm_sidebar_card_signature(sender_name, snippet, time_text)
            prev_seen = seen_cards.get(card_sig)
            if isinstance(prev_seen, dict):
                prev_unread = max(0, int(prev_seen.get("unread") or 0))
                if unread_count <= prev_unread:
                    # Sidebar preview is completely unchanged since last inspection -> 0 clicks!
                    if unread_count < prev_unread:
                        prev_seen["unread"] = unread_count
                    prev_seen["ts"] = now_ts
                    seen_dirty = True
                    continue

            turns_with_urn: list[tuple[ThreadTurn, str]] = []
            ended_with_deleted = False
            clicked = False

            if is_active and clicks_used == 0:
                turns_with_urn, ended_with_deleted = self._read_active_dm_turns(page, owner_name)

            if not turns_with_urn and not ended_with_deleted:
                if clicks_used >= max_clicks:
                    continue
                if clicks_used > 0:
                    pause_ms = self._inter_page_delay_ms()
                    if pause_ms > 0:
                        page.wait_for_timeout(pause_ms)
                try:
                    items.nth(idx).click(timeout=4000)
                    clicks_used += 1
                    clicked = True
                    page.wait_for_timeout(random.randint(1800, 3200))
                except Exception:
                    continue
                if self._check_nav_response_or_challenge(page, None, "messaging_thread"):
                    break
                turns_with_urn, ended_with_deleted = self._read_active_dm_turns(page, owner_name)

            if not turns_with_urn and not ended_with_deleted:
                continue

            seen_cards[card_sig] = {
                "ts": now_ts,
                "unread": 0 if clicked else unread_count,
            }
            seen_dirty = True

            if ended_with_deleted or not turns_with_urn:
                continue
            thread_url = page.url or _MESSAGING_URL
            last, last_urn = turns_with_urn[-1]
            if last.is_from_owner or _is_owner_name(last.sender, owner_name):
                continue

            ext_id = (
                f"li-dm-{_fingerprint(last_urn)}"
                if last_urn
                else f"li-dm-{_fingerprint(thread_url, _fold_text(last.sender), last.text[:120])}"
            )
            legacy_ext_id = f"li-dm-{_fingerprint(thread_url, last.sender, last.text[:120], last.timestamp)}"
            if (
                self.db.item_exists(self.account.id, ext_id)
                or self.db.item_exists(self.account.id, legacy_ext_id)
                or self.db.thread_has_message_text(self.account.id, thread_url, last.text)
            ):
                continue

            # Extract profile href of interlocutor if available
            profile_href = ""
            try:
                link = page.locator("a.msg-thread__link-to-profile").first
                if link.count() > 0:
                    profile_href = link.get_attribute("href") or ""
            except Exception:
                pass

            history = [t for t, _ in turns_with_urn[:-1][-10:]]
            out.append(
                InboundMessage(
                    account_id=self.account.id,
                    account_name=self.account.name,
                    account_group=self.account.group,
                    platform=self.account.platform,
                    tier=ChannelTier.TIER_2_READ,
                    kind=MessageKind.DM,
                    external_id=ext_id,
                    thread_id=thread_url,
                    author_id=profile_href or sender_name,
                    author_handle=sender_name,
                    author_name=sender_name,
                    text=last.text,
                    permalink=thread_url,
                    timestamp=last.timestamp,
                    thread_history=history,
                    meta={
                        "thread_url": thread_url,
                        "sender_name": sender_name,
                        "profile_url": profile_href,
                        "event_urn": last_urn,
                    },
                )
            )

        if seen_dirty:
            self._save_json_state("dm_seen", self._prune_seen_map(seen_cards))
        return out

    def _read_active_dm_turns(
        self, page: Any, owner_name: str
    ) -> tuple[list[tuple[ThreadTurn, str]], bool]:
        try:
            raw_events = page.evaluate(_EXTRACT_DM_EVENTS_JS) or []
        except Exception as exc:
            log.warning("LinkedIn DM DOM extraction failed: %s", exc)
            return [], False
        return _classify_dm_events(
            raw_events,
            owner_name=owner_name,
            owner_handle=self.account.handle,
        )

    def _poll_comment_notifications(self, page: Any, *, force: bool = False) -> list[InboundMessage]:
        """Scan LinkedIn 2026 SDUI notifications (`My posts`) and inspect ONLY unseen post threads."""
        out: list[InboundMessage] = []
        max_notifs = self._int_setting("max_comment_notifications", 8, minimum=1, maximum=25)
        max_post_navs = self._int_setting("max_post_navigations_per_poll", 3, minimum=1, maximum=10)
        max_comments_per_post = self._int_setting("max_comments_per_post", 20, minimum=1, maximum=50)
        max_age_hours = float(self.account.settings.get("max_comment_age_hours", 48.0))
        reply_to_peer_replies = bool(self.account.settings.get("reply_to_nested_peer_replies", False))

        now_ts = self._now_utc().timestamp()
        resp = page.goto(_MY_POSTS_NOTIFICATIONS_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
        page.wait_for_timeout(random.randint(3000, 4200))
        if self._check_nav_response_or_challenge(page, resp, "notifications_my_posts"):
            return []

        raw_cards = page.evaluate(_EXTRACT_LI_NOTIF_CARDS_JS) or []
        targets = _extract_linkedin_comment_targets(raw_cards, max_posts=max_notifs)
        if not targets:
            # Rate-limited fallback scan of general /notifications/ (e.g. mentions on others' posts)
            mentions_interval = self._mentions_poll_interval_seconds()
            if mentions_interval > 0 and (force or self._seconds_until_due("next_mentions_at", now_ts) <= 0):
                pause_ms = self._inter_page_delay_ms()
                if pause_ms > 0:
                    page.wait_for_timeout(pause_ms)
                resp_all = page.goto(_NOTIFICATIONS_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
                page.wait_for_timeout(random.randint(2500, 3800))
                if self._check_nav_response_or_challenge(page, resp_all, "notifications_all"):
                    return []
                self._schedule_next("next_mentions_at", mentions_interval, now_ts)
                raw_cards = page.evaluate(_EXTRACT_LI_NOTIF_CARDS_JS) or []
                targets = _extract_linkedin_comment_targets(raw_cards, max_posts=max_notifs)

        if not targets:
            return []

        owner_name = self._owner_name()
        owner_handle = (self.account.handle or "").strip().lstrip("@").casefold()
        seen_notifs = self._load_json_state("notif_seen")
        seen_dirty = False
        navs_done = 0
        fetched_cids_by_post: dict[str, set[str]] = {}

        for target in targets:
            notif_sig = _notification_target_signature(target)
            if notif_sig in seen_notifs:
                seen_notifs[notif_sig] = now_ts
                seen_dirty = True
                continue

            card_age_hours = _extract_notification_age_hours(
                target.get("notif_text", ""),
                target.get("age_text", ""),
            )
            if max_age_hours > 0 and card_age_hours is not None and card_age_hours > max_age_hours:
                seen_notifs[notif_sig] = now_ts
                seen_dirty = True
                continue

            target_cid = target.get("reply_id") or target.get("comment_id") or ""
            is_grouped = bool(_GROUPED_NOTIF_RE.search(target.get("notif_text", "")))
            if target_cid and not is_grouped and self.db.item_exists(self.account.id, f"li-cmt-{target_cid}"):
                seen_notifs[notif_sig] = now_ts
                seen_dirty = True
                continue

            post_key = target.get("activity_urn") or target.get("post_url") or ""
            if post_key and post_key in fetched_cids_by_post:
                if not target_cid or target_cid in fetched_cids_by_post[post_key]:
                    seen_notifs[notif_sig] = now_ts
                    seen_dirty = True
                    continue

            if navs_done >= max_post_navs:
                break

            if navs_done > 0:
                pause_ms = max(self._inter_page_delay_ms(), random.randint(3500, 7500))
                page.wait_for_timeout(pause_ms)

            nav_url = target["focus_url"] or target["post_url"]
            try:
                post_resp = page.goto(nav_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
                navs_done += 1
                page.wait_for_timeout(random.randint(3000, 4500))
            except Exception as exc:
                log.warning("LinkedIn post navigation failed (%s): %s", nav_url, exc)
                continue
            if self._check_nav_response_or_challenge(page, post_resp, "post_comments"):
                break

            # Expand truncated comments ("… more") gently so we read full comment text
            try:
                more_btns = page.locator('[componentkey^="replaceableComment_"] [data-testid="expandable-text-button"]')
                more_count = min(more_btns.count(), 6)
                for idx in range(more_count):
                    try:
                        more_btns.nth(idx).click(timeout=1500)
                        page.wait_for_timeout(random.randint(150, 350))
                    except Exception:
                        pass
                if more_count > 0:
                    page.wait_for_timeout(400)
            except Exception:
                pass

            try:
                extracted = page.evaluate(_EXTRACT_LI_POST_COMMENTS_JS) or {}
            except Exception as exc:
                log.warning("LinkedIn post comments extraction failed (%s): %s", nav_url, exc)
                continue

            post_text = str(extracted.get("post_text") or "").strip()[:1000]
            raw_comments = (extracted.get("comments") or [])[:max_comments_per_post]

            extracted_cids: set[str] = set()
            for rc in raw_comments:
                m_ck = _LI_COMMENT_COMPKEY_RE.search(str(rc.get("component_key") or ""))
                if m_ck:
                    extracted_cids.add(m_ck.group(3))
            if post_key:
                fetched_cids_by_post.setdefault(post_key, set()).update(extracted_cids)

            out.extend(
                self._build_messages_from_post_comments(
                    post_url=target["post_url"],
                    activity_urn=target["activity_urn"],
                    post_text=post_text,
                    raw_comments=raw_comments,
                    owner_name=owner_name,
                    owner_handle=owner_handle,
                    max_age_hours=max_age_hours,
                    reply_to_peer_replies=reply_to_peer_replies,
                )
            )
            seen_notifs[notif_sig] = now_ts
            seen_dirty = True

        if seen_dirty:
            self._save_json_state("notif_seen", self._prune_seen_map(seen_notifs))
        return out

    def _build_messages_from_post_comments(
        self,
        *,
        post_url: str,
        activity_urn: str,
        post_text: str,
        raw_comments: list[dict[str, Any]],
        owner_name: str,
        owner_handle: str,
        max_age_hours: float,
        reply_to_peer_replies: bool,
    ) -> list[InboundMessage]:
        """Convert scraped 2026 LinkedIn SDUI comment DOM records into deduplicated `InboundMessage` objects."""
        parsed: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        for raw in raw_comments:
            ck = str(raw.get("component_key") or "").strip()
            body = str(raw.get("body") or "").strip()
            if not ck or not body:
                continue
            m_ck = _LI_COMMENT_COMPKEY_RE.search(ck)
            if not m_ck:
                continue
            comment_urn = m_ck.group(1)
            thread_urn_part = m_ck.group(2)
            comment_id = m_ck.group(3)
            if comment_id in seen_ids:
                continue
            seen_ids.add(comment_id)

            author_url_raw = str(raw.get("author_url") or "").strip()
            author_profile_url, author_slug = _normalize_linkedin_profile_url(author_url_raw)
            author_name = _clean_linkedin_author_name(str(raw.get("author_name") or "")) or author_slug or "LinkedIn User"
            header_text = str(raw.get("header_text") or "").strip()

            is_author_badge = bool(_LI_AUTHOR_BADGE_RE.search(header_text))
            is_owner = (
                (bool(owner_handle) and bool(author_slug) and author_slug.casefold() == owner_handle.casefold())
                or is_author_badge
                or _is_owner_name(author_name, owner_name)
            )

            age_hours = _parse_linkedin_age_hours(header_text)
            m_age = _LI_AGE_TOKEN_RE.search(header_text)
            age_text = f"{m_age.group(1)}{m_age.group(2)}" if m_age else ""
            body_x = int(raw.get("body_x") or 0)

            parsed.append(
                {
                    "comment_id": comment_id,
                    "comment_urn": comment_urn,
                    "thread_urn_part": thread_urn_part,
                    "author_name": author_name,
                    "author_slug": author_slug,
                    "author_url": author_profile_url or author_url_raw,
                    "body": body,
                    "header_text": header_text,
                    "is_owner": is_owner,
                    "age_hours": age_hours,
                    "age_text": age_text,
                    "body_x": body_x,
                }
            )

        if not parsed:
            return []

        valid_xs = [c["body_x"] for c in parsed if c["body_x"] > 0]
        min_body_x = min(valid_xs) if valid_xs else 0

        # Group top-level comments and their indented replies into threads
        threads: list[list[dict[str, Any]]] = []
        for item in parsed:
            is_reply = bool(valid_xs and item["body_x"] > (min_body_x + 15) and threads)
            item["is_reply"] = is_reply
            if is_reply:
                threads[-1].append(item)
            else:
                threads.append([item])

        out: list[InboundMessage] = []
        for items in threads:
            root_cid = items[0]["comment_id"]
            last_owner_idx = -1
            for idx, it in enumerate(items):
                if it["is_owner"]:
                    last_owner_idx = idx

            history: list[ThreadTurn] = []
            for idx, it in enumerate(items):
                turn = ThreadTurn(
                    sender=it["author_name"],
                    text=it["body"],
                    is_from_owner=it["is_owner"],
                    timestamp=it["age_text"],
                )
                if it["is_owner"]:
                    history.append(turn)
                    continue

                # Owner already answered later in this comment thread -> skip!
                if idx < last_owner_idx:
                    history.append(turn)
                    continue

                # Age guardrail (avoid spamming old historical comments)
                if max_age_hours > 0 and it["age_hours"] is not None and it["age_hours"] > max_age_hours:
                    history.append(turn)
                    continue

                # Avoid interrupting peer-to-peer sub-arguments unless owner is involved/mentioned
                if it["is_reply"] and not reply_to_peer_replies:
                    prev_was_owner = bool(history and history[-1].is_from_owner)
                    mentions_owner = _is_owner_name(it["body"], owner_name)
                    if not (prev_was_owner or mentions_owner):
                        history.append(turn)
                        continue

                ext_id = f"li-cmt-{it['comment_id']}"
                thread_id = f"{post_url}#c-{root_cid}"
                if self.db.item_exists(self.account.id, ext_id) or self.db.thread_has_message_text(
                    self.account.id, thread_id, it["body"]
                ):
                    history.append(turn)
                    continue

                params = {"commentUrn": f"urn:li:comment:{root_cid}"}
                if it["is_reply"] and it["comment_id"] != root_cid:
                    params["replyUrn"] = it["comment_id"]
                focus_url = f"{post_url}?{urlencode(params)}" if post_url else _NOTIFICATIONS_URL

                out.append(
                    InboundMessage(
                        account_id=self.account.id,
                        account_name=self.account.name,
                        account_group=self.account.group,
                        platform=self.account.platform,
                        tier=ChannelTier.TIER_2_READ,
                        kind=MessageKind.COMMENT,
                        external_id=ext_id,
                        thread_id=thread_id,
                        author_id=it["author_slug"] or it["author_url"] or it["author_name"],
                        author_handle=it["author_name"],
                        author_name=it["author_name"],
                        text=it["body"],
                        parent_post_id=activity_urn or post_url,
                        parent_post_text=post_text,
                        parent_post_url=post_url,
                        permalink=focus_url,
                        timestamp=it["age_text"],
                        thread_history=list(history[-10:]),
                        meta={
                            "post_url": post_url,
                            "focus_url": focus_url,
                            "activity_urn": activity_urn,
                            "comment_urn": it["comment_urn"],
                            "comment_id": it["comment_id"],
                            "root_comment_id": root_cid,
                            "author_name": it["author_name"],
                            "profile_url": it["author_url"],
                        },
                    )
                )
                history.append(turn)
        return out

    def _is_invitation_sender_blocked(
        self, sender_name: str, profile_url: str, profile_slug: str
    ) -> bool:
        candidates = [c for c in (profile_url, f"/in/{profile_slug}" if profile_slug else "", f"/in/{profile_slug}/" if profile_slug else "", sender_name) if c]
        return any(self.db.is_user_blocked(self.account.id, cand) for cand in candidates)

    @staticmethod
    def _locate_accept_button(
        page: Any,
        *,
        component_key: str,
        accept_aria: str,
        accept_text: str,
        profile_slug: str,
    ) -> Any:
        # 1. Exact invitation card via validated componentkey (2026 LinkedIn DOM)
        if component_key and re.fullmatch(r"[A-Za-z0-9:_-]+", component_key):
            card = page.locator(f'[componentkey="{component_key}"]')
            if accept_aria:
                btn = card.get_by_role("button", name=accept_aria, exact=True).first
                if btn.count() > 0:
                    return btn
            if accept_text:
                btn = card.get_by_role("button", name=accept_text, exact=True).first
                if btn.count() > 0:
                    return btn

        # 2. Person-specific aria-label (e.g. "Accept Jane Doe’s invitation")
        if accept_aria:
            btn = page.get_by_role("button", name=accept_aria, exact=True).first
            if btn.count() > 0:
                return btn

        # 3. Fallback: card containing this person's validated /in/<slug> link
        if profile_slug and re.fullmatch(r"[A-Za-z0-9%._-]+", profile_slug):
            card = page.locator('[role="listitem"], li.invitation-card, li').filter(
                has=page.locator(f'a[href*="/in/{profile_slug}"]')
            ).first
            if card.count() > 0 and accept_text:
                btn = card.get_by_role("button", name=accept_text, exact=True).first
                if btn.count() > 0:
                    return btn
        return None

    def _accept_connection_invitations(self, page: Any) -> int:
        """Auto-accept incoming LinkedIn person connection requests within rate caps."""
        if not self.account.settings.get("auto_accept_connections", False):
            return 0

        max_per_poll = max(1, min(int(self.account.settings.get("max_accept_connections_per_poll", 3)), 20))
        max_per_day = max(1, min(int(self.account.settings.get("max_accept_connections_per_day", 20)), 200))
        delay_min = max(0.0, float(self.account.settings.get("accept_connections_delay_min_seconds", 3.0)))
        delay_max = max(delay_min, float(self.account.settings.get("accept_connections_delay_max_seconds", 7.0)))

        accepted_today = self.db.count_rate_events(
            self.account.id, "connection_accept", window_seconds=86400
        )
        remaining_today = max(0, max_per_day - accepted_today)
        if remaining_today <= 0:
            log.info(
                "LinkedIn auto-accept skipped for %s: daily cap (%d) reached",
                self.account.id,
                max_per_day,
            )
            return 0
        budget = min(max_per_poll, remaining_today)

        resp = page.goto(_INVITATIONS_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
        page.wait_for_timeout(random.randint(2500, 3800))
        if self._check_nav_response_or_challenge(page, resp, "invitations"):
            return 0

        accepted = 0
        attempted: set[str] = set()

        while accepted < budget:
            cards = page.evaluate(_EXTRACT_INVITATION_CARDS_JS) or []
            picked: tuple[dict[str, Any], str, str, str, str, str] | None = None
            for card in cards:
                ok, sender_name, profile_url, profile_slug, headline = _is_person_connection_invitation(card)
                if not ok:
                    continue
                comp_key = str(card.get("component_key") or "").strip()
                dedup_key = comp_key or profile_url or str(card.get("accept_aria") or "").strip() or sender_name
                if dedup_key in attempted:
                    continue
                attempted.add(dedup_key)
                if self._is_invitation_sender_blocked(sender_name, profile_url, profile_slug):
                    log.info(
                        "LinkedIn auto-accept skipped blocked user %s (%s)",
                        sender_name,
                        profile_url,
                    )
                    self.db.log_audit(
                        "guardrail",
                        "linkedin_connection_skipped_blocked",
                        account_id=self.account.id,
                        summary=f"Skipped LinkedIn connection request from blocked user {sender_name}",
                        details={"sender_name": sender_name, "profile_url": profile_url},
                    )
                    continue
                picked = (card, dedup_key, sender_name, profile_url, profile_slug, headline)
                break

            if picked is None:
                break

            card, dedup_key, sender_name, profile_url, profile_slug, headline = picked
            btn = self._locate_accept_button(
                page,
                component_key=str(card.get("component_key") or "").strip(),
                accept_aria=str(card.get("accept_aria") or "").strip(),
                accept_text=str(card.get("accept_text") or "").strip(),
                profile_slug=profile_slug,
            )
            if btn is None:
                log.warning(
                    "LinkedIn auto-accept could not locate Accept button for %s (%s)",
                    sender_name,
                    profile_url,
                )
                continue

            try:
                btn.click(timeout=8000)
            except Exception as exc:
                log.warning("LinkedIn auto-accept click failed for %s: %s", sender_name, exc)
                continue

            if delay_max > 0:
                page.wait_for_timeout(int(random.uniform(delay_min, delay_max) * 1000))

            if self._check_nav_response_or_challenge(page, None, "invitations_accept"):
                break

            accepted += 1
            self.db.record_rate_event(self.account.id, "connection_accept", thread_id=dedup_key)
            self.db.log_audit(
                "agent",
                "linkedin_connection_accepted",
                account_id=self.account.id,
                summary=f"Auto-accepted LinkedIn connection request from {sender_name}",
                details={
                    "sender_name": sender_name,
                    "profile_url": profile_url,
                    "invitation_key": str(card.get("component_key") or "").strip(),
                    "headline": headline,
                },
            )
            log.info(
                "Auto-accepted LinkedIn connection request from %s (%s) [%d/%d]",
                sender_name,
                profile_url,
                accepted,
                budget,
            )

        return accepted

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        self.last_error = ""
        proxy_url = str(self.account.settings.get("proxy_url") or "").strip()
        if proxy_url:
            ok_proxy, proxy_err = check_proxy_reachable(proxy_url)
            if not ok_proxy:
                self._record_error(
                    f"LinkedIn CDP proxy je momentálne offline ({proxy_err}) — "
                    f"skontroluj rezidenčný tunel / VPN"
                )
                log.warning("LinkedIn CDP send_reply skipped (%s): %s", self.account.id, proxy_err)
                return False
        try:
            pw, _browser, page = self._open_page()
        except Exception as exc:
            self.last_error = f"LinkedIn CDP spojenie zlyhalo: {exc}"
            log.warning("LinkedIn CDP send_reply connection failed: %s", exc)
            return False

        try:
            if msg.kind == MessageKind.DM:
                target_url = str(msg.meta.get("thread_url") or msg.permalink or _MESSAGING_URL)
                resp = page.goto(target_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
                if self._check_nav_response_or_challenge(page, resp, "send_dm"):
                    self.last_error = "LinkedIn zobrazil bezpečnostnú kontrolu alebo rate limit (checkpoint/429)"
                    return False

                composer_sel = (
                    'div.msg-form__contenteditable[role="textbox"], '
                    'div[contenteditable="true"][role="textbox"]'
                )
                box = page.locator(composer_sel).first
                try:
                    box.wait_for(state="visible", timeout=30000)
                except Exception:
                    if self._check_nav_response_or_challenge(page, None, "send_dm_composer"):
                        self.last_error = "LinkedIn zobrazil bezpečnostnú kontrolu (checkpoint/CAPTCHA)"
                        return False
                    self.last_error = "LinkedIn DM pole na odpoveď sa nenačítalo do 30 s"
                    log.warning("LinkedIn CDP send_reply failed: DM composer not found on %s", target_url)
                    return False

                box.click(timeout=10000)
                page.wait_for_timeout(500)
                lines = payload.text.split("\n")
                for idx, line in enumerate(lines):
                    if line:
                        page.keyboard.insert_text(line)
                    if idx < len(lines) - 1:
                        page.keyboard.press("Shift+Enter")
                page.wait_for_timeout(random.randint(1000, 2000))

                btn_sel = (
                    'button.msg-form__send-button, '
                    'button[type="submit"]:has-text("Send"), '
                    'button[aria-label="Send"]'
                )
                btn = page.locator(btn_sel).first
                try:
                    btn.wait_for(state="visible", timeout=8000)
                except Exception:
                    self.last_error = "LinkedIn tlačidlo Send sa nenašlo"
                    log.warning("LinkedIn CDP send_reply failed: Send button not found on %s", target_url)
                    return False

                for _ in range(15):
                    if btn.is_enabled():
                        break
                    page.wait_for_timeout(300)
                btn.click(timeout=10000)
                page.wait_for_timeout(2000)
                self._clear_challenge_backoff()
                return True

            # Comment reply on a post permalink (2026 LinkedIn SDUI inline reply with top-level fallback)
            focus_url = str(msg.meta.get("focus_url") or msg.permalink or msg.meta.get("post_url") or msg.parent_post_url or "").strip()
            if not focus_url:
                self.last_error = "Chýba URL príspevku pre LinkedIn komentár"
                return False
            resp = page.goto(focus_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
            page.wait_for_timeout(4000)
            if self._check_nav_response_or_challenge(page, resp, "send_comment"):
                self.last_error = "LinkedIn zobrazil bezpečnostnú kontrolu alebo rate limit (checkpoint/429)"
                return False

            target_cid = str(msg.meta.get("comment_id") or "").strip()
            root_cid = str(msg.meta.get("root_comment_id") or "").strip()
            opened_inline_reply = False

            for cid_cand in (target_cid, root_cid):
                if not cid_cand or not cid_cand.isdigit():
                    continue
                cmt_loc = page.locator(f'[componentkey^="replaceableComment_"][componentkey$=",{cid_cand})"]').first
                if cmt_loc.count() == 0:
                    continue
                rep_btn = cmt_loc.locator(_LI_REPLY_ARIA_SELECTOR).first
                if rep_btn.count() > 0:
                    rep_btn.click(timeout=10000)
                    page.wait_for_timeout(1200)
                    opened_inline_reply = True
                    break

            editors = page.locator('div[role="textbox"][contenteditable="true"]')
            if opened_inline_reply:
                # LinkedIn focuses the newly opened inline reply box (usually the last textbox on page)
                active_idx = page.evaluate("""() => {
                    const boxes = Array.from(document.querySelectorAll('div[role="textbox"][contenteditable="true"]'));
                    const act = document.activeElement;
                    const idx = boxes.findIndex(b => b === act || b.contains(act));
                    return idx >= 0 ? idx : Math.max(0, boxes.length - 1);
                }""")
                comment_box = editors.nth(int(active_idx))
            else:
                comment_box = page.locator(
                    'div[role="textbox"][contenteditable="true"][aria-label*="comment" i], '
                    'div.ql-editor[contenteditable="true"]'
                ).first

            comment_box.wait_for(state="visible", timeout=30000)
            existing = ""
            try:
                existing = (comment_box.inner_text(timeout=2000) or "").strip()
            except Exception:
                pass
            comment_box.click(timeout=10000)
            page.keyboard.press("End")
            page.wait_for_timeout(300)
            if existing:
                page.keyboard.insert_text(" ")

            lines = payload.text.split("\n")
            for idx, line in enumerate(lines):
                if line:
                    page.keyboard.insert_text(line)
                if idx < len(lines) - 1:
                    page.keyboard.press("Shift+Enter")
            page.wait_for_timeout(random.randint(900, 1700))

            # Locate the enabled submit button directly below the active editor (with visible non-empty text!)
            box_bb = comment_box.bounding_box()
            submit_clicked = False
            if box_bb:
                btn_candidates = page.locator("button").filter(has_text=_LI_SUBMIT_TEXT_RE)
                best_btn = None
                best_dist = 999999.0
                for idx in range(min(btn_candidates.count(), 25)):
                    cand = btn_candidates.nth(idx)
                    try:
                        if not cand.is_visible() or not cand.is_enabled():
                            continue
                        bb = cand.bounding_box()
                        if not bb:
                            continue
                        dy = bb["y"] - box_bb["y"]
                        if -20 <= dy <= 180 and abs(dy) < best_dist:
                            best_dist = abs(dy)
                            best_btn = cand
                    except Exception:
                        continue
                if best_btn is not None:
                    best_btn.click(timeout=10000)
                    submit_clicked = True

            if not submit_clicked:
                fallback_submit = page.locator(
                    'button.comments-comment-box__submit-button, button:has-text("Reply"), button:has-text("Comment"), button:has-text("Post")'
                ).last
                fallback_submit.wait_for(state="visible", timeout=8000)
                fallback_submit.click(timeout=10000)

            page.wait_for_timeout(2500)
            self._clear_challenge_backoff()
            return True
        except Exception as exc:
            self.last_error = f"LinkedIn odoslanie zlyhalo: {exc}"
            log.warning("LinkedIn CDP send_reply failed: %s", exc)
            return False
        finally:
            try:
                page.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass

    def block_user(self, msg: InboundMessage) -> bool:
        self._clear_error()
        profile_url = str(msg.meta.get("profile_url") or "")
        if not profile_url or "/in/" not in profile_url:
            log.info("LinkedIn block_user skipped: no profile_url for %s", msg.author_name)
            return False
        if profile_url.startswith("/"):
            profile_url = f"https://www.linkedin.com{profile_url}"
        proxy_url = str(self.account.settings.get("proxy_url") or "").strip()
        if proxy_url:
            ok_proxy, proxy_err = check_proxy_reachable(proxy_url)
            if not ok_proxy:
                self._record_error(
                    f"LinkedIn CDP proxy je momentálne offline ({proxy_err}) — "
                    f"skontroluj rezidenčný tunel / VPN"
                )
                log.warning("LinkedIn CDP block_user skipped (%s): %s", self.account.id, proxy_err)
                return False
        try:
            pw, _browser, page = self._open_page()
        except Exception as exc:
            log.warning("LinkedIn CDP block_user connection failed: %s", exc)
            return False
        try:
            resp = page.goto(profile_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
            page.wait_for_timeout(2500)
            if self._check_nav_response_or_challenge(page, resp, "block_user"):
                return False
            more = page.locator('button[aria-label*="More actions" i], button:has-text("More")').first
            more.click(timeout=5000)
            page.wait_for_timeout(1000)
            report_block = page.locator('div[role="button"]:has-text("Report / Block"), span:has-text("Report / Block")').first
            report_block.click(timeout=5000)
            page.wait_for_timeout(1000)
            block_opt = page.locator('button:has-text("Block"), li:has-text("Block")').first
            block_opt.click(timeout=5000)
            page.wait_for_timeout(1000)
            confirm = page.locator('button:has-text("Block")').last
            confirm.click(timeout=5000)
            page.wait_for_timeout(1500)
            return True
        except Exception as exc:
            log.warning("LinkedIn CDP block_user failed for %s: %s", profile_url, exc)
            return False
        finally:
            try:
                page.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass

    def health(self) -> dict[str, Any]:
        import httpx

        try:
            with httpx.Client(timeout=4.0) as client:
                r = client.get(f"{self._cdp_url()}/json/version")
                return {
                    "account_id": self.account.id,
                    "platform": self.account.platform,
                    "ok": r.status_code == 200,
                    "cdp": self._cdp_url(),
                }
        except Exception as exc:
            return {
                "account_id": self.account.id,
                "platform": self.account.platform,
                "ok": False,
                "detail": str(exc),
            }
