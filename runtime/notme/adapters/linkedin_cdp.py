"""LinkedIn adapter over Chrome DevTools Protocol (CDP).

Capabilities:
- Reuses an authenticated residential-IP Chrome CDP session (local or tunneled)
- Monitors BOTH LinkedIn DMs AND LinkedIn post comments/notifications
- Optionally auto-accepts incoming person connection invitations (skipping Pages/Events/Newsletters/Groups & blocked users)
- Full NOT ME disclosure, RAG lookup, learning feedback, and user blocking
- Immediately aborts on any security challenge / CAPTCHA (never attempts bypass!)
"""

from __future__ import annotations

import hashlib
import logging
import random
import re
import time
import unicodedata
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlparse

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
_LI_REPLY_ARIA_SELECTOR = (
    'button[aria-label="Reply"], button[aria-label="Odpovedať"], '
    'button[aria-label="Odpovědět"], button[aria-label="Antworten"], '
    'button[aria-label="Répondre"], button[aria-label="Responder"]'
)

_EXTRACT_LI_NOTIF_CARDS_JS = """() => {
    const main = document.querySelector('main') || document.body;
    const anchors = Array.from(main.querySelectorAll('a[href*="/feed/update/"], a[href*="/posts/"]'));
    const cards = [];
    const seen = new Set();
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
        cards.push({
            text: (best.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 600),
            hrefs: [...new Set(hrefs)].slice(0, 8),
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
_SECURITY_CHALLENGE_SELECTORS = (
    'input[name="captchaUserResponseToken"]',
    'iframe[title*="captcha" i]',
    'h1:has-text("Let\'s do a quick security check")',
    'h1:has-text("Please verify it\'s you")',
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
            }
        )
        if len(targets) >= max_posts:
            break
    return targets


class LinkedInCDPAdapter(BaseChannelAdapter):
    """LinkedIn comments + DMs adapter connected to an existing Chrome CDP session."""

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
        if "checkpoint" in url or "challenge" in url or "/login" in url:
            return True
        for sel in _SECURITY_CHALLENGE_SELECTORS:
            try:
                if page.locator(sel).count() > 0:
                    return True
            except Exception:
                pass
        return False

    def poll(self) -> list[InboundMessage]:
        self._clear_error()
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

        try:
            messages.extend(self._poll_dms(page))
            if self.account.settings.get("poll_comments", True):
                messages.extend(self._poll_comment_notifications(page))
            if self.account.settings.get("auto_accept_connections", False):
                try:
                    self._accept_connection_invitations(page)
                except Exception as exc:
                    log.warning("LinkedIn auto-accept invitations failed: %s", exc)
        finally:
            try:
                page.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass
        return messages

    def _poll_dms(self, page: Any) -> list[InboundMessage]:
        out: list[InboundMessage] = []
        max_threads = int(self.account.settings.get("max_dm_threads", 15))
        page.goto(_MESSAGING_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
        page.wait_for_timeout(3000)
        if self._has_security_challenge(page):
            self._record_error("LinkedIn security challenge or logged-out page detected")
            log.error("LinkedIn security challenge or logged-out page detected — aborting DM poll")
            return []

        items = page.locator("li.msg-conversation-listitem")
        count = min(items.count(), max_threads)
        owner_name = self._owner_name()
        folded_owner = _fold_text(owner_name)
        own_prefixes = list(_OWN_PREFIXES)
        if folded_owner:
            own_prefixes.append(f"{folded_owner}:")
            first_word = folded_owner.split()[0]
            if len(first_word) >= 2:
                own_prefixes.append(f"{first_word}:")

        for idx in range(count):
            card = items.nth(idx)
            try:
                raw_text = card.inner_text(timeout=3000).strip()
            except Exception:
                continue
            if not raw_text:
                continue
            if any(p.lower() in raw_text.lower() for p in _AUTOPROMO_PATTERNS):
                continue

            lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
            sender_name = lines[0] if lines else "LinkedIn User"
            snippet = lines[-1] if len(lines) > 1 else ""
            folded_snippet = _fold_text(snippet)
            if any(folded_snippet.startswith(pref) for pref in own_prefixes):
                continue
            if _is_deleted_placeholder(snippet):
                continue

            try:
                card.click(timeout=4000)
                page.wait_for_timeout(random.randint(1500, 2800))
            except Exception:
                continue

            thread_url = page.url or _MESSAGING_URL
            turns_with_urn, ended_with_deleted = self._read_active_dm_turns(page, owner_name)
            if ended_with_deleted or not turns_with_urn:
                continue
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

    def _poll_comment_notifications(self, page: Any) -> list[InboundMessage]:
        """Scan LinkedIn 2026 SDUI notifications (`My posts`) and inspect actual post comment threads."""
        out: list[InboundMessage] = []
        max_notifs = max(1, min(int(self.account.settings.get("max_comment_notifications", 8)), 25))
        max_comments_per_post = max(1, min(int(self.account.settings.get("max_comments_per_post", 20)), 50))
        max_age_hours = float(self.account.settings.get("max_comment_age_hours", 48.0))
        reply_to_peer_replies = bool(self.account.settings.get("reply_to_nested_peer_replies", False))

        page.goto(_MY_POSTS_NOTIFICATIONS_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
        page.wait_for_timeout(3500)
        if self._has_security_challenge(page):
            self._record_error("LinkedIn security challenge or logged-out page detected")
            return []

        raw_cards = page.evaluate(_EXTRACT_LI_NOTIF_CARDS_JS) or []
        targets = _extract_linkedin_comment_targets(raw_cards, max_posts=max_notifs)
        if not targets:
            # Fallback scan of general /notifications/ (e.g. mentions on others' posts)
            page.goto(_NOTIFICATIONS_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
            page.wait_for_timeout(3000)
            if self._has_security_challenge(page):
                self._record_error("LinkedIn security challenge or logged-out page detected")
                return []
            raw_cards = page.evaluate(_EXTRACT_LI_NOTIF_CARDS_JS) or []
            targets = _extract_linkedin_comment_targets(raw_cards, max_posts=max_notifs)

        owner_name = self._owner_name()
        owner_handle = (self.account.handle or "").strip().lstrip("@").casefold()

        for target in targets:
            nav_url = target["focus_url"] or target["post_url"]
            try:
                page.goto(nav_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
                page.wait_for_timeout(random.randint(3000, 4200))
            except Exception as exc:
                log.warning("LinkedIn post navigation failed (%s): %s", nav_url, exc)
                continue
            if self._has_security_challenge(page):
                self._record_error("LinkedIn security challenge or logged-out page detected")
                return out

            # Expand truncated comments ("… more") so we read full comment text
            try:
                more_btns = page.locator('[componentkey^="replaceableComment_"] [data-testid="expandable-text-button"]')
                for idx in range(min(more_btns.count(), 12)):
                    try:
                        more_btns.nth(idx).click(timeout=1500)
                    except Exception:
                        pass
                if more_btns.count() > 0:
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

        max_per_poll = max(1, min(int(self.account.settings.get("max_accept_connections_per_poll", 5)), 20))
        max_per_day = max(1, min(int(self.account.settings.get("max_accept_connections_per_day", 30)), 200))
        delay_min = max(0.0, float(self.account.settings.get("accept_connections_delay_min_seconds", 1.5)))
        delay_max = max(delay_min, float(self.account.settings.get("accept_connections_delay_max_seconds", 3.5)))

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

        page.goto(_INVITATIONS_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
        page.wait_for_timeout(3000)
        if self._has_security_challenge(page):
            self._record_error("LinkedIn security challenge detected on invitations page")
            log.error("LinkedIn security challenge detected on invitations page — aborting auto-accept")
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

            if self._has_security_challenge(page):
                log.error("LinkedIn security challenge appeared after accepting — stopping immediately")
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
                page.goto(target_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
                if self._has_security_challenge(page):
                    self.last_error = "LinkedIn zobrazil bezpečnostnú kontrolu (checkpoint/CAPTCHA)"
                    log.warning("LinkedIn CDP send_reply aborted: security challenge detected")
                    return False

                composer_sel = (
                    'div.msg-form__contenteditable[role="textbox"], '
                    'div[contenteditable="true"][role="textbox"]'
                )
                box = page.locator(composer_sel).first
                try:
                    box.wait_for(state="visible", timeout=30000)
                except Exception:
                    if self._has_security_challenge(page):
                        self.last_error = "LinkedIn zobrazil bezpečnostnú kontrolu (checkpoint/CAPTCHA)"
                        log.warning("LinkedIn CDP send_reply aborted: security challenge detected")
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
                return True

            # Comment reply on a post permalink (2026 LinkedIn SDUI inline reply with top-level fallback)
            focus_url = str(msg.meta.get("focus_url") or msg.permalink or msg.meta.get("post_url") or msg.parent_post_url or "").strip()
            if not focus_url:
                self.last_error = "Chýba URL príspevku pre LinkedIn komentár"
                return False
            page.goto(focus_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
            page.wait_for_timeout(4000)
            if self._has_security_challenge(page):
                self.last_error = "LinkedIn zobrazil bezpečnostnú kontrolu (checkpoint/CAPTCHA)"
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
            page.goto(profile_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
            page.wait_for_timeout(2500)
            if self._has_security_challenge(page):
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
