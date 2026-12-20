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
from urllib.parse import urlparse

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly, ThreadTurn
from ..standard import NotMeStandard
from .base import BaseChannelAdapter, check_proxy_reachable

log = logging.getLogger(__name__)

_MESSAGING_URL = "https://www.linkedin.com/messaging/"
_NOTIFICATIONS_URL = "https://www.linkedin.com/notifications/"
_INVITATIONS_URL = "https://www.linkedin.com/mynetwork/invitation-manager/received/"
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
        """Scan LinkedIn notifications for comments on owner's posts."""
        out: list[InboundMessage] = []
        max_notifs = int(self.account.settings.get("max_comment_notifications", 12))
        page.goto(_NOTIFICATIONS_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
        page.wait_for_timeout(3000)
        if self._has_security_challenge(page):
            self._record_error("LinkedIn security challenge or logged-out page detected")
            return []

        cards = page.locator("article.nt-card, div.nt-card")
        count = min(cards.count(), max_notifs)
        comment_re = re.compile(r"(commented\s+on|replied\s+to|komentoval|odpovedal|mentioned\s+you)", re.I)

        for i in range(count):
            card = cards.nth(i)
            try:
                txt = card.inner_text(timeout=2000).strip()
            except Exception:
                continue
            if not txt or not comment_re.search(txt):
                continue

            href = ""
            try:
                a = card.locator("a[href*='/feed/update/'], a[href*='/posts/']").first
                if a.count() > 0:
                    href = a.get_attribute("href") or ""
                    if href.startswith("/"):
                        href = f"https://www.linkedin.com{href}"
            except Exception:
                pass

            lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
            headline = lines[0] if lines else txt[:140]
            comment_snippet = " ".join(lines[1:3]) if len(lines) > 1 else headline
            author_name = headline.split(" commented")[0].split(" replied")[0].split(" mentioned")[0].strip()[:80]
            if _is_owner_name(author_name, self._owner_name()):
                continue
            ext_id = f"li-cmt-{_fingerprint(href or headline, comment_snippet[:140])}"
            if self.db.item_exists(self.account.id, ext_id):
                continue

            out.append(
                InboundMessage(
                    account_id=self.account.id,
                    account_name=self.account.name,
                    account_group=self.account.group,
                    platform=self.account.platform,
                    tier=ChannelTier.TIER_2_READ,
                    kind=MessageKind.COMMENT,
                    external_id=ext_id,
                    thread_id=href or ext_id,
                    author_id=author_name or ext_id,
                    author_handle=author_name,
                    author_name=author_name,
                    text=comment_snippet,
                    parent_post_url=href,
                    permalink=href or _NOTIFICATIONS_URL,
                    meta={"post_url": href, "notification_headline": headline},
                )
            )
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

            # Comment reply on a post permalink
            post_url = str(msg.meta.get("post_url") or msg.parent_post_url or "")
            if not post_url:
                self.last_error = "Chýba URL príspevku pre LinkedIn komentár"
                return False
            page.goto(post_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
            if self._has_security_challenge(page):
                self.last_error = "LinkedIn zobrazil bezpečnostnú kontrolu (checkpoint/CAPTCHA)"
                return False
            comment_box = page.locator('div.ql-editor[contenteditable="true"], div[role="textbox"][aria-label*="comment" i]').first
            comment_box.wait_for(state="visible", timeout=30000)
            comment_box.click(timeout=10000)
            page.wait_for_timeout(400)
            lines = payload.text.split("\n")
            for idx, line in enumerate(lines):
                if line:
                    page.keyboard.insert_text(line)
                if idx < len(lines) - 1:
                    page.keyboard.press("Shift+Enter")
            page.wait_for_timeout(random.randint(1000, 2000))
            submit = page.locator('button.comments-comment-box__submit-button, button:has-text("Post"), button:has-text("Comment")').first
            submit.wait_for(state="visible", timeout=8000)
            submit.click(timeout=10000)
            page.wait_for_timeout(2000)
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
        profile_url = str(msg.meta.get("profile_url") or "")
        if not profile_url or "/in/" not in profile_url:
            log.info("LinkedIn block_user skipped: no profile_url for %s", msg.author_name)
            return False
        if profile_url.startswith("/"):
            profile_url = f"https://www.linkedin.com{profile_url}"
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
