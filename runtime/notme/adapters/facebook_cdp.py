"""Personal Facebook Profile adapter over Chrome DevTools Protocol (CDP).

Meta Graph API only supports Facebook Pages — NOT personal Facebook profiles.
This adapter reuses an authenticated residential-IP Chrome CDP session
(local or WireGuard-tunneled) to:
- Poll recent comments and replies on the owner's personal profile posts via
  Facebook Notifications (`https://www.facebook.com/notifications/`)
- Use polite low-traffic polling: per-account pacing with random jitter,
  quiet-hours pause, persistent seen-notification caching (avoids redundant
  post page loads), per-poll navigation caps, and immediate abort + exponential
  cooldown on security challenges or HTTP 429 rate limits
- Extract parent post text and full comment thread history for RAG/LLM triage
- Reply text-only (`OutboundTextOnly`, structural `no-media` guardrail) directly
  under the target comment
- Hide abusive comments on guardrail block actions
- Immediately abort on any login page, security checkpoint, or CAPTCHA (never
  attempts bypass!)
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
from urllib.parse import parse_qs, urlencode, urlparse
from zoneinfo import ZoneInfo

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly, ThreadTurn
from ..standard import NotMeStandard
from .base import BaseChannelAdapter, check_proxy_reachable

log = logging.getLogger(__name__)

_NOTIFICATIONS_URL = "https://www.facebook.com/notifications/"

_DEFAULT_POLL_INTERVAL_SECONDS = 900
_DEFAULT_POLL_JITTER_RATIO = 0.25
_DEFAULT_CHALLENGE_COOLDOWN_SECONDS = 14400
_DEFAULT_MAX_CHALLENGE_COOLDOWN_SECONDS = 86400
_MAX_SEEN_CACHE_ENTRIES = 300
_RATE_LIMIT_HTTP_STATUSES = frozenset({429})

_COMMENT_NOTIF_TYPES = frozenset(
    {
        "feed_comment",
        "comment_mention",
        "reply_comment",
        "comment_reply",
        "photo_comment",
        "video_comment",
        "story_comment",
        "profile_comment",
        "album_comment",
        "share_comment",
        "tagged_with_story",
    }
)
_EXCLUDED_NOTIF_PREFIXES = (
    "feedback_reaction",
    "friend",
    "approve_from_another_device",
    "bizsuite_",
    "page_follow",
    "birthday",
    "poke",
    "group_post_mention",
)
_COMMENT_NOTIF_TEXT_RE = re.compile(
    r"(commented\s+on|replied\s+to|mentioned\s+you\s+in\s+a\s+comment"
    r"|okomentoval|komentoval|odpovedal|odpověděl|zmienil.*koment)",
    re.I,
)
_OWN_POST_NOTIF_TEXT_RE = re.compile(
    r"(your\s+(post|photo|video|reel|comment|reply|status|link|story)"
    r"|that\s+you\s+shared|you\s+shared"
    r"|váš\s+(príspevok|komentár|fotk|vide)|tvoj\s+(príspevok|komentár)"
    r"|vaši\s+(fotk|příspěv)|tvůj\s+(příspěvek|komentář)|ktorý\s+ste\s+zdieľal)",
    re.I,
)
_REPLY_ARIA_RE = re.compile(
    r"^(?:Reply\s+by|Odpoveď\s+od|Odpověď\s+od)\s+(.+?)\s+(?:to|na)\s+(.+?)(?:['’]s\s+(?:comment|reply)|\s+(?:comment|reply|komentár|odpoveď|komentář|odpověď))",
    re.I,
)
_COMMENT_ARIA_RE = re.compile(
    r"^(?:Comment\s+by|Reply\s+by|Komentár\s+od|Odpoveď\s+od|Komentář\s+od|Odpověď\s+od)\s+",
    re.I,
)
_REPLY_BTN_RE = re.compile(
    r"^(reply|odpovedať|odpovědět|antworten|répondre|responder|rispondi|odpowiedz)$",
    re.I,
)
_HIDE_BTN_RE = re.compile(
    r"^(hide|skryť|skrýt|verbergen|masquer|ocultar|nascondi|ukryj)$",
    re.I,
)
_GROUPED_NOTIF_RE = re.compile(
    r"\b(others|other|ďalš|dalš|andere|autres|otros|altri|innych)\b",
    re.I,
)
_FB_UNREAD_BOILERPLATE_RE = re.compile(
    r"\b(unread\s+notification|unread|neprecitane|neprectene)\b",
    re.I,
)
_FB_AGE_PHRASE_STRIP_RE = re.compile(
    r"(?:^|[\s•·.,])(?:"
    r"just\s+now|moments\s+ago|about\s+an?\s+(?:hour|minute)\s+ago|an?\s+(?:hour|minute)\s+ago|yesterday"
    r"|pred\s+chvil\w*|prave\s+(?:teraz|ted)|vcera"
    r"|pred\s+\d+\s*(?:sekund\w*|minut\w*|hodin\w*|hod\.?|dn\w*|den|tyzdn\w*|tydn\w*|mesiac\w*|mesic\w*|rok\w*)"
    r"|\d+\s*(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)\s+ago"
    r"|\d+\s*(?:sec|min|hod|hr)\.?(?=$|[\s•·.,])"
    r"|\d+(?:s|m|h|d|w|y)(?=$|[\s•·.,])"
    r")(?=$|[\s•·.,])",
    re.I,
)
_FB_TRAILING_AGE_RE = re.compile(
    r"(?:^|[\s•·.,])("
    r"just\s+now|moments\s+ago|about\s+an?\s+(?:hour|minute)\s+ago|an?\s+(?:hour|minute)\s+ago|yesterday"
    r"|pred\s+chvil\w*|prave\s+(?:teraz|ted)|vcera"
    r"|pred\s+\d+\s*(?:sekund\w*|minut\w*|hodin\w*|hod\.?|dn\w*|den|tyzdn\w*|tydn\w*|mesiac\w*|mesic\w*|rok\w*)"
    r"|\d+\s*(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)\s+ago"
    r"|\d+\s*(?:s|sec|m|min|h|hod|hr|d|w|y)"
    r")\.?\s*$",
    re.I,
)
_SECURITY_CHALLENGE_URL_MARKERS = (
    "/login",
    "/checkpoint",
    "/two_step_verification",
    "/recover/",
    "challenge",
)
_SECURITY_CHALLENGE_SELECTORS = (
    'input[name="email"][type="text"]',
    'input[name="pass"][type="password"]',
    'iframe[title*="captcha" i]',
    'iframe[src*="captcha" i]',
    'h1:has-text("Confirm your identity")',
    'h1:has-text("We suspended your account")',
    'h1:has-text("You\'re Temporarily Blocked")',
    'h2:has-text("You\'re Temporarily Blocked")',
    'h2:has-text("We limit how often")',
    'span:has-text("Enter login code")',
    'span:has-text("Check your notifications on another device")',
)

_EXTRACT_NOTIF_LINKS_JS = """() => {
    const links = Array.from(document.querySelectorAll('a[href]'));
    const ageRe = /^(?:just\\s+now|moments\\s+ago|yesterday|včera|about\\s+an?\\s+(?:hour|minute)\\s+ago|an?\\s+(?:hour|minute)\\s+ago|pred\\s+\\d+\\s*\\S+|\\d+\\s*(?:s|sec|m|min|h|hod|hr|d|w|y|seconds?|minutes?|hours?|days?|weeks?|months?|years?)(\\s+ago)?)\\.?$/i;
    const out = [];
    for (const a of links) {
        const href = (a.getAttribute('href') || '').trim();
        const text = (a.innerText || '').trim().replace(/\\s+/g, ' ');
        if (!href || !text || text.length < 10) continue;
        if (
            href.includes('comment_id=') ||
            href.includes('notif_t=') ||
            href.includes('/posts/') ||
            href.includes('story_fbid=') ||
            href.includes('permalink.php')
        ) {
            let ageText = '';
            const nodes = Array.from(a.querySelectorAll('abbr, time, span'));
            for (let i = nodes.length - 1; i >= 0; i--) {
                const t = (nodes[i].innerText || '').trim();
                if (t.length > 0 && t.length <= 32 && ageRe.test(t)) {
                    ageText = t;
                    break;
                }
            }
            out.push({
                href: href.slice(0, 600),
                text: text.slice(0, 320),
                aria: (a.getAttribute('aria-label') || '').slice(0, 160),
                age_text: ageText,
            });
        }
    }
    return out.slice(0, 80);
}"""

_EXTRACT_POST_COMMENTS_JS = """(postToken) => {
    const dialogs = Array.from(document.querySelectorAll('[role="dialog"]')).filter(d => {
        const r = d.getBoundingClientRect();
        return r.width > 200 && r.height > 200;
    });
    let root = document;
    if (dialogs.length > 0) {
        let best = null;
        if (postToken) {
            best = dialogs.find(d => Array.from(d.querySelectorAll('a[href]')).some(a => (a.getAttribute('href') || '').includes(postToken)));
        }
        if (!best) {
            best = dialogs.find(d => d.querySelectorAll('div[role="article"]').length > 0) || dialogs[dialogs.length - 1];
        }
        if (best) root = best;
    }

    const msgNodes = Array.from(
        root.querySelectorAll('[data-ad-preview="message"], [data-ad-comet-preview="message"], [data-ad-rendering-role="story_message"]')
    );
    let postText = '';
    for (const el of msgNodes) {
        const t = (el.innerText || '').trim();
        if (t.length > postText.length) postText = t;
    }

    const articles = Array.from(root.querySelectorAll('div[role="article"]'));
    const comments = [];
    for (const art of articles) {
        const aria = (art.getAttribute('aria-label') || '').trim();
        const links = Array.from(art.querySelectorAll('a[href]')).map(a => ({
            href: (a.getAttribute('href') || '').trim(),
            text: (a.innerText || '').trim(),
            aria: (a.getAttribute('aria-label') || '').trim(),
        }));

        const permalinkObj = links.find(l =>
            l.href.includes('comment_id=') &&
            (l.href.includes('/posts/') || l.href.includes('permalink.php') || l.href.includes('story_fbid=') || l.href.includes('/photo') || l.href.includes('/videos/') || l.href.includes('/reel/'))
        );
        if (!permalinkObj) continue;

        const authorLink = links.find(l =>
            l.text &&
            l.text.length >= 2 &&
            l.href !== permalinkObj.href &&
            !l.aria.toLowerCase().includes('view comment') &&
            (l.href.includes('facebook.com/') || l.href.startsWith('/'))
        );

        const dirAutoTexts = [];
        for (const d of Array.from(art.querySelectorAll('div[dir="auto"]'))) {
            // Skip nested sub-articles if any exist inside parent wrapper
            if (d.closest('div[role="article"]') !== art) continue;
            const txt = (d.innerText || '').trim();
            if (!txt) continue;
            if (authorLink && txt === authorLink.text) continue;
            if (/^(like|reply|hide|edited|follow|follow back|see more|view more|author|top fan|páči sa mi|odpovedať|skryť|upravené)$/i.test(txt)) continue;
            dirAutoTexts.push(txt);
        }

        const body = dirAutoTexts.join('\\n').trim();
        comments.push({
            aria,
            permalink: permalinkObj.href,
            age_text: permalinkObj.text || permalinkObj.aria || '',
            author_name: authorLink ? authorLink.text : '',
            author_url: authorLink ? authorLink.href : '',
            body,
        });
    }

    return {
        post_text: postText.slice(0, 1500),
        comments,
    };
}"""


def _fold_text(text: str) -> str:
    """Case-fold and strip combining diacritics for resilient name matching."""
    nfkd = unicodedata.normalize("NFKD", (text or "").strip())
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped).casefold()


def _fingerprint(*parts: str) -> str:
    joined = "|".join(p.strip() for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:24]


def _extract_post_token(url: str) -> str:
    """Extract stable post identifier (`pfbid...`, numeric post ID, or `story_fbid`)."""
    raw = (url or "").strip()
    if not raw:
        return ""
    m = re.search(r"(pfbid[A-Za-z0-9]+)", raw)
    if m:
        return m.group(1)
    parsed = urlparse(raw)
    qs = parse_qs(parsed.query)
    for key in ("story_fbid", "fbid", "v"):
        vals = qs.get(key)
        if vals and vals[0].strip():
            return vals[0].strip()
    m_num = re.search(r"/(?:posts|videos|reel|photos)/([0-9]+)", parsed.path or "")
    if m_num:
        return m_num.group(1)
    return ""


def _clean_facebook_post_url(href: str) -> tuple[str, str, str]:
    """Return `(clean_post_url, comment_id, reply_comment_id)` with tracking params stripped."""
    raw = (href or "").strip()
    if not raw:
        return "", "", ""
    if raw.startswith("/"):
        raw = f"https://www.facebook.com{raw}"
    parsed = urlparse(raw)
    host = (parsed.netloc or "").lower()
    if not host.endswith("facebook.com"):
        return "", "", ""

    qs = parse_qs(parsed.query)
    comment_id = (qs.get("comment_id") or [""])[0].strip()
    reply_comment_id = (qs.get("reply_comment_id") or [""])[0].strip()

    # Keep only structural post query params (permalink.php / photo)
    keep_params: dict[str, str] = {}
    for k in ("story_fbid", "id", "fbid", "set", "v"):
        vals = qs.get(k)
        if vals and vals[0].strip():
            keep_params[k] = vals[0].strip()

    base = f"https://www.facebook.com{parsed.path}"
    if keep_params:
        clean_post_url = f"{base}?{urlencode(keep_params)}"
    else:
        clean_post_url = base.rstrip("/") or "https://www.facebook.com"
    return clean_post_url, comment_id, reply_comment_id


def _build_comment_permalink(clean_post_url: str, comment_id: str, reply_comment_id: str = "") -> str:
    if not clean_post_url:
        return ""
    params: dict[str, str] = {}
    if comment_id:
        params["comment_id"] = comment_id
    if reply_comment_id:
        params["reply_comment_id"] = reply_comment_id
    if not params:
        return clean_post_url
    sep = "&" if "?" in clean_post_url else "?"
    return f"{clean_post_url}{sep}{urlencode(params)}"


def _parse_relative_age_hours(text: str) -> float | None:
    """Parse Facebook relative timestamp (`5m`, `3h`, `2 hours ago`, `1d`, `2w`) into hours."""
    raw = _fold_text(text)
    if not raw:
        return None
    if any(tok in raw for tok in ("just now", "moments ago", "pred chvil", "prave teraz", "prave ted")):
        return 0.0
    if "about an hour" in raw or "an hour ago" in raw or "1 hour ago" in raw:
        return 1.0
    if "a minute ago" in raw or "1 minute ago" in raw:
        return 1.0 / 60.0
    if "yesterday" in raw or "vcera" in raw:
        return 24.0

    # Compact tokens: "5m", "3h", "2d", "1w", "1y" (or "3h, 3 hours ago, view comment")
    m_compact = re.search(r"\b(\d+)\s*(s|sec|m|min|h|hod|hr|d|w|y)\b", raw)
    if m_compact:
        val = float(m_compact.group(1))
        unit = m_compact.group(2)
        if unit in ("s", "sec"):
            return val / 3600.0
        if unit in ("m", "min"):
            return val / 60.0
        if unit in ("h", "hod", "hr"):
            return val
        if unit == "d":
            return val * 24.0
        if unit == "w":
            return val * 24.0 * 7.0
        if unit == "y":
            return val * 24.0 * 365.0

    m_word = re.search(
        r"\b(\d+)\s*(second|minute|hour|day|week|month|year|sekund|minut|hodin|dn|den|tyzdn|tydn|mesiac|mesic|rok)",
        raw,
    )
    if m_word:
        val = float(m_word.group(1))
        u = m_word.group(2)
        if u.startswith(("second", "sekund")):
            return val / 3600.0
        if u.startswith(("minute", "minut")):
            return val / 60.0
        if u.startswith(("hour", "hodin")):
            return val
        if u.startswith(("day", "dn", "den")):
            return val * 24.0
        if u.startswith(("week", "tyzdn", "tydn")):
            return val * 24.0 * 7.0
        if u.startswith(("month", "mesiac", "mesic")):
            return val * 24.0 * 30.0
        if u.startswith(("year", "rok")):
            return val * 24.0 * 365.0
    return None


def _is_owner_name(name: str, owner_names: set[str]) -> bool:
    folded = _fold_text(name)
    if not folded or not owner_names:
        return False
    for own in owner_names:
        if not own:
            continue
        if folded == own or own in folded or (len(folded.split()) >= 2 and folded in own):
            return True
    return False


def _extract_profile_id_from_url(url: str) -> tuple[str, str]:
    """Return `(canonical_profile_url, slug_or_uid)` for a Facebook user profile href."""
    raw = (url or "").strip()
    if not raw:
        return "", ""
    if raw.startswith("/"):
        raw = f"https://www.facebook.com{raw}"
    parsed = urlparse(raw)
    if not (parsed.netloc or "").lower().endswith("facebook.com"):
        return "", ""
    qs = parse_qs(parsed.query)
    if parsed.path.rstrip("/") == "/profile.php":
        uid = (qs.get("id") or [""])[0].strip()
        if uid:
            return f"https://www.facebook.com/profile.php?id={uid}", uid
        return "", ""
    parts = [p for p in (parsed.path or "").split("/") if p]
    if not parts:
        return "", ""
    first = parts[0].strip()
    if first.lower() in ("posts", "groups", "pages", "photo", "photo.php", "permalink.php", "watch", "reel", "events", "notifications", "messages"):
        return "", ""
    return f"https://www.facebook.com/{first}", first


def _is_owner_comment(
    author_name: str,
    author_url: str,
    *,
    owner_names: set[str],
    owner_handle: str,
    owner_uid: str,
) -> bool:
    if _is_owner_name(author_name, owner_names):
        return True
    _, slug_or_uid = _extract_profile_id_from_url(author_url)
    low = slug_or_uid.casefold()
    if low:
        if owner_handle and low == owner_handle.casefold():
            return True
        if owner_uid and low == owner_uid.casefold():
            return True
    return False


def _rate_limit_status(resp: Any) -> int | None:
    """Return HTTP status code if navigation response indicates rate limiting (429)."""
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


def _normalize_fb_notif_text_for_sig(text: str) -> str:
    """Normalize a Facebook notification card text by stripping volatile relative timestamps."""
    folded = _fold_text(text)
    folded = _FB_UNREAD_BOILERPLATE_RE.sub(" ", folded)
    folded = _FB_AGE_PHRASE_STRIP_RE.sub(" ", folded)
    return re.sub(r"[\s•·]+", " ", folded).strip(" .·•")


def _notification_target_signature(target: dict[str, str]) -> str:
    """Return a stable, age-independent fingerprint for a Facebook notification target."""
    return _fingerprint(
        target.get("post_token") or target.get("post_url") or "",
        target.get("comment_id") or "",
        target.get("reply_comment_id") or "",
        _normalize_fb_notif_text_for_sig(target.get("notif_text") or ""),
    )


def _extract_fb_notification_age_hours(notif_text: str, age_text: str = "") -> float | None:
    """Extract relative age from a notification's dedicated timestamp element or trailing age token only."""
    if age_text:
        parsed = _parse_relative_age_hours(age_text)
        if parsed is not None:
            return parsed
    folded = _fold_text(notif_text)
    if not folded:
        return None
    m = _FB_TRAILING_AGE_RE.search(folded)
    if not m:
        return None
    return _parse_relative_age_hours(m.group(1))


def _extract_notification_targets(
    raw_links: list[dict[str, Any]],
    *,
    profile_handle: str = "",
    include_groups: bool = False,
    max_posts: int = 8,
) -> list[dict[str, str]]:
    """Filter raw `/notifications/` links into deduplicated comment-bearing post targets."""
    clean_handle = (profile_handle or "").strip().lstrip("@").casefold()
    targets: list[dict[str, str]] = []
    seen_posts: set[str] = set()

    for item in raw_links:
        href = str(item.get("href") or "").strip()
        text = str(item.get("text") or "").strip()
        age_text = str(item.get("age_text") or "").strip()
        if not href:
            continue
        parsed = urlparse(href if href.startswith("http") else f"https://www.facebook.com{href}")
        path_low = (parsed.path or "").lower()
        qs = parse_qs(parsed.query)
        notif_t = (qs.get("notif_t") or [""])[0].strip().lower()
        has_comment_id = bool((qs.get("comment_id") or [""])[0].strip())

        if any(notif_t.startswith(pref) for pref in _EXCLUDED_NOTIF_PREFIXES):
            continue
        if not include_groups and "/groups/" in path_low:
            continue
        if "/latest/inbox/" in path_low or "/friends/" in path_low:
            continue

        is_comment_notif = (
            notif_t in _COMMENT_NOTIF_TYPES
            or has_comment_id
            or bool(_COMMENT_NOTIF_TEXT_RE.search(text))
        )
        if not is_comment_notif:
            continue

        # Restrict to owner's profile posts (or replies to owner's comments)
        on_owner_profile = bool(clean_handle and f"/{clean_handle}/" in path_low)
        mentions_own_post = bool(_OWN_POST_NOTIF_TEXT_RE.search(text))
        if clean_handle and not (on_owner_profile or mentions_own_post):
            continue

        clean_post_url, cid, rcid = _clean_facebook_post_url(href)
        if not clean_post_url or clean_post_url in seen_posts:
            continue
        seen_posts.add(clean_post_url)
        targets.append(
            {
                "post_url": clean_post_url,
                "focus_url": _build_comment_permalink(clean_post_url, cid, rcid),
                "post_token": _extract_post_token(clean_post_url),
                "comment_id": cid,
                "reply_comment_id": rcid,
                "notif_text": text[:240],
                "age_text": age_text[:32],
            }
        )
        if len(targets) >= max_posts:
            break
    return targets


class FacebookProfileCDPAdapter(BaseChannelAdapter):
    """Monitors personal Facebook profile comments via Chrome CDP and replies text-only."""

    def _now_utc(self) -> datetime:
        return datetime.now(timezone.utc)

    def _state_key(self, suffix: str) -> str:
        return f"facebook_cdp:{self.account.id}:{suffix}"

    def _cdp_url(self) -> str:
        return str(self.account.settings.get("cdp_url") or "http://127.0.0.1:9222").rstrip("/")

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
        d_min = self._float_setting("inter_page_delay_min_seconds", 3.5, minimum=0.0, maximum=30.0)
        d_max = self._float_setting("inter_page_delay_max_seconds", 7.5, minimum=d_min, maximum=60.0)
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
        hour = (now or self._now_utc()).astimezone(tz).hour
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
            "reason": str(reason or "Facebook challenge or rate limit")[:200],
        }
        self._save_json_state("backoff", payload)
        return payload

    def _clear_challenge_backoff(self) -> None:
        if self.db.get_state(self._state_key("backoff"), ""):
            self.db.set_state(self._state_key("backoff"), "")

    def _profile_handle(self) -> str:
        return str(self.account.settings.get("profile_handle") or self.account.handle or "").strip().lstrip("@")

    def _owner_names(self) -> set[str]:
        raw = self.account.settings.get("owner_names") or []
        if isinstance(raw, str):
            raw = [raw]
        candidates = list(raw)
        for field in (self.account.settings.get("owner_name"), self.account.name):
            if field and str(field).strip():
                candidates.append(str(field).strip())
        out: set[str] = set()
        for c in candidates:
            # Strip parenthetical suffixes like "(Facebook)" from display names
            cleaned = re.sub(r"\s*\([^)]*\)\s*", " ", str(c)).strip()
            folded = _fold_text(cleaned)
            if folded:
                out.add(folded)
        return out

    def _owner_uid(self, ctx: Any = None) -> str:
        configured = str(self.account.settings.get("owner_uid") or "").strip()
        if configured:
            return configured
        if ctx is not None:
            try:
                for ck in ctx.cookies("https://www.facebook.com"):
                    if ck.get("name") == "c_user" and ck.get("value"):
                        return str(ck["value"]).strip()
            except Exception:
                pass
        return ""

    def _open_page(self):
        from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()
        try:
            browser = pw.chromium.connect_over_cdp(self._cdp_url(), timeout=15000)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.new_page()
            return pw, browser, ctx, page
        except Exception:
            pw.stop()
            raise

    @staticmethod
    def _has_security_challenge(page: Any) -> bool:
        url = (page.url or "").lower()
        if any(tok in url for tok in _SECURITY_CHALLENGE_URL_MARKERS):
            return True
        for sel in _SECURITY_CHALLENGE_SELECTORS:
            try:
                if page.locator(sel).count() > 0:
                    return True
            except Exception:
                pass
        return False

    def _check_nav_response_or_challenge(self, page: Any, resp: Any, context: str) -> bool:
        """Abort and persist exponential backoff when HTTP 429 or a security challenge is seen."""
        rl_status = _rate_limit_status(resp)
        if rl_status is not None:
            reason = f"Facebook HTTP {rl_status} rate limit detected ({context})"
            self._record_challenge_backoff(reason)
            self._record_error(reason)
            log.error("%s — pausing Facebook polling automatically", reason)
            return True
        if self._has_security_challenge(page):
            reason = f"Facebook security challenge or logged-out page detected ({context})"
            self._record_challenge_backoff(reason)
            self._record_error(reason)
            log.error("%s — pausing Facebook polling automatically", reason)
            return True
        return False

    def poll_forced(self) -> list[InboundMessage]:
        """Run an immediate Facebook poll bypassing pacing, sleep window, and cooldown."""
        return self.poll(force=True)

    def poll(self, *, force: bool = False) -> list[InboundMessage]:
        self._clear_error()
        now_dt = self._now_utc()
        now_ts = now_dt.timestamp()

        if not force:
            backoff = self._active_challenge_backoff(now_ts)
            if backoff is not None:
                rem_min = max(1, int((float(backoff["until"]) - now_ts) / 60.0))
                reason = str(backoff.get("reason") or "Facebook challenge/rate-limit")
                self._record_error(
                    f"{reason} (cooldown active for {rem_min}m until {backoff.get('until_iso', '')})"
                )
                log.info(
                    "Facebook CDP poll paused for %s during challenge/rate-limit cooldown (%dm left)",
                    self.account.id,
                    rem_min,
                )
                return []

            if self._is_in_sleep_window(now_dt):
                self._mark_skipped("paused during sleep hours")
                log.debug("Facebook CDP poll skipped (%s): quiet sleep window active", self.account.id)
                return []

            interval = self._poll_interval_seconds()
            if interval > 0:
                rem = self._seconds_until_due("next_poll_at", now_ts)
                if rem > 0:
                    self._mark_skipped(f"next poll due in {int(rem)}s")
                    log.debug(
                        "Facebook CDP poll skipped (%s): throttled (%ds remaining)",
                        self.account.id,
                        int(rem),
                    )
                    return []

        proxy_url = str(self.account.settings.get("proxy_url") or "").strip()
        if proxy_url:
            ok_proxy, proxy_err = check_proxy_reachable(proxy_url)
            if not ok_proxy:
                self._record_error(f"net::ERR_PROXY_CONNECTION_FAILED: {proxy_err}")
                log.info("Facebook CDP poll skipped (%s): %s", self.account.id, proxy_err)
                return []
        try:
            pw, _browser, ctx, page = self._open_page()
        except Exception as exc:
            self._record_error(f"Facebook CDP unreachable: {exc}")
            log.warning("Facebook CDP unreachable (%s): %s", self._cdp_url(), exc)
            return []

        messages: list[InboundMessage] = []
        touched_facebook = False
        try:
            owner_uid = self._owner_uid(ctx)
            if not owner_uid:
                reason = "Facebook session logged out (missing c_user cookie)"
                self._record_challenge_backoff(reason)
                self._record_error(reason)
                log.error("Facebook CDP %s missing c_user cookie — login required", self.account.id)
                return []

            touched_facebook = True
            messages.extend(self._poll_notifications(page, owner_uid=owner_uid))
        except Exception as exc:
            err_text = f"Facebook poll failed: {exc}"
            self._record_error(err_text)
            log.warning("Facebook CDP poll failed for %s: %s", self.account.id, exc)
            err_upper = err_text.upper()
            if (
                "ERR_PROXY_CONNECTION_FAILED" not in err_upper
                and "ERR_SOCKS_CONNECTION_FAILED" not in err_upper
                and "ERR_TUNNEL_CONNECTION_FAILED" not in err_upper
            ):
                self._schedule_next("next_poll_at", self._poll_interval_seconds(), self._now_utc().timestamp())
            return messages
        finally:
            try:
                page.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass

        if touched_facebook:
            end_ts = self._now_utc().timestamp()
            if not self.last_error:
                self._clear_challenge_backoff()
                self._schedule_next("next_poll_at", self._poll_interval_seconds(), end_ts)
            elif not self._active_challenge_backoff(end_ts):
                self._schedule_next("next_poll_at", self._poll_interval_seconds(), end_ts)
        return messages

    def _poll_notifications(self, page: Any, *, owner_uid: str) -> list[InboundMessage]:
        """Scan `/notifications/` and navigate ONLY to unseen, fresh comment-bearing posts."""
        messages: list[InboundMessage] = []
        now_ts = self._now_utc().timestamp()

        resp = page.goto(_NOTIFICATIONS_URL, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
        page.wait_for_timeout(random.randint(3000, 4500))
        if self._check_nav_response_or_challenge(page, resp, "notifications"):
            return []

        raw_links = page.evaluate(_EXTRACT_NOTIF_LINKS_JS) or []
        max_posts = self._int_setting("max_notification_posts", 8, minimum=1, maximum=25)
        max_post_navs = self._int_setting("max_post_navigations_per_poll", 3, minimum=1, maximum=10)
        targets = _extract_notification_targets(
            raw_links,
            profile_handle=self._profile_handle(),
            include_groups=bool(self.account.settings.get("include_groups", False)),
            max_posts=max_posts,
        )
        if not targets:
            return []

        owner_names = self._owner_names()
        owner_handle = self._profile_handle()
        max_age_hours = float(self.account.settings.get("max_comment_age_hours", 24.0))
        max_comments_per_post = self._int_setting("max_comments_per_post", 20, minimum=1, maximum=50)
        reply_to_peer_replies = bool(self.account.settings.get("reply_to_nested_peer_replies", False))

        seen_notifs = self._load_json_state("notif_seen")
        seen_dirty = False
        navs_done = 0

        for target in targets:
            notif_sig = _notification_target_signature(target)
            if notif_sig in seen_notifs:
                seen_notifs[notif_sig] = now_ts
                seen_dirty = True
                continue

            card_age_hours = _extract_fb_notification_age_hours(
                target.get("notif_text", ""),
                target.get("age_text", ""),
            )
            if max_age_hours > 0 and card_age_hours is not None and card_age_hours > max_age_hours:
                seen_notifs[notif_sig] = now_ts
                seen_dirty = True
                continue

            target_cid = target.get("reply_comment_id") or target.get("comment_id") or ""
            is_grouped = bool(_GROUPED_NOTIF_RE.search(target.get("notif_text", "")))
            if target_cid and not is_grouped and self.db.item_exists(self.account.id, f"fb-cdp-{target_cid}"):
                seen_notifs[notif_sig] = now_ts
                seen_dirty = True
                continue

            if navs_done >= max_post_navs:
                break

            if navs_done > 0:
                pause_ms = self._inter_page_delay_ms()
                if pause_ms > 0:
                    page.wait_for_timeout(pause_ms)

            nav_url = target["focus_url"] or target["post_url"]
            post_resp = page.goto(nav_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
            navs_done += 1
            page.wait_for_timeout(random.randint(3000, 4500))
            if self._check_nav_response_or_challenge(page, post_resp, "post_comments"):
                break

            extracted = page.evaluate(_EXTRACT_POST_COMMENTS_JS, target["post_token"]) or {}
            post_text = str(extracted.get("post_text") or "").strip()[:1000]
            raw_comments = (extracted.get("comments") or [])[:max_comments_per_post]

            messages.extend(
                self._build_messages_from_post_comments(
                    post_url=target["post_url"],
                    post_token=target["post_token"],
                    post_text=post_text,
                    raw_comments=raw_comments,
                    owner_names=owner_names,
                    owner_handle=owner_handle,
                    owner_uid=owner_uid,
                    max_age_hours=max_age_hours,
                    reply_to_peer_replies=reply_to_peer_replies,
                )
            )
            seen_notifs[notif_sig] = now_ts
            seen_dirty = True

        if seen_dirty:
            self._save_json_state("notif_seen", self._prune_seen_map(seen_notifs))
        return messages

    def _build_messages_from_post_comments(
        self,
        *,
        post_url: str,
        post_token: str,
        post_text: str,
        raw_comments: list[dict[str, Any]],
        owner_names: set[str],
        owner_handle: str,
        owner_uid: str,
        max_age_hours: float,
        reply_to_peer_replies: bool,
    ) -> list[InboundMessage]:
        """Convert scraped Facebook comment DOM records into deduplicated `InboundMessage` objects."""
        parsed_entries: list[dict[str, Any]] = []
        seen_cids: set[str] = set()

        for raw in raw_comments:
            permalink_raw = str(raw.get("permalink") or "").strip()
            body = str(raw.get("body") or "").strip()
            aria = str(raw.get("aria") or "").strip()
            if not permalink_raw or not body:
                continue

            cmt_post_url, root_cid, reply_cid = _clean_facebook_post_url(permalink_raw)
            if not root_cid:
                continue
            # Filter out stray background-feed comments from a different post
            cmt_post_token = _extract_post_token(cmt_post_url)
            if post_token and cmt_post_token and cmt_post_token != post_token:
                continue

            cid = reply_cid or root_cid
            if cid in seen_cids:
                continue
            seen_cids.add(cid)

            author_name = str(raw.get("author_name") or "").strip()
            author_url_raw = str(raw.get("author_url") or "").strip()
            author_profile_url, author_slug = _extract_profile_id_from_url(author_url_raw)
            if not author_name and aria:
                m_aria = re.sub(_COMMENT_ARIA_RE, "", aria).strip()
                author_name = m_aria.split(" to ")[0].split(" na ")[0].strip()[:80]
            author_name = author_name or author_slug or "Facebook User"

            is_reply = bool(reply_cid) or bool(re.match(r"^(reply\s+by|odpoveď\s+od|odpověď\s+od)\s+", aria, re.I))
            reply_to_name = ""
            m_rep = _REPLY_ARIA_RE.match(aria)
            if m_rep:
                reply_to_name = m_rep.group(2).strip()

            is_owner = _is_owner_comment(
                author_name,
                author_profile_url or author_url_raw,
                owner_names=owner_names,
                owner_handle=owner_handle,
                owner_uid=owner_uid,
            )

            age_text = str(raw.get("age_text") or "").strip() or aria
            age_hours = _parse_relative_age_hours(age_text)

            parsed_entries.append(
                {
                    "cid": cid,
                    "root_cid": root_cid,
                    "reply_cid": reply_cid,
                    "is_reply": is_reply,
                    "reply_to_name": reply_to_name,
                    "author_name": author_name,
                    "author_id": author_slug or author_profile_url or author_name,
                    "author_url": author_profile_url or author_url_raw,
                    "body": body,
                    "is_owner": is_owner,
                    "age_hours": age_hours,
                    "age_text": age_text,
                    "post_url": cmt_post_url or post_url,
                    "permalink": _build_comment_permalink(cmt_post_url or post_url, root_cid, reply_cid),
                }
            )

        # Group by root comment_id to build conversation thread history & detect already-answered comments
        threads: dict[str, list[dict[str, Any]]] = {}
        for entry in parsed_entries:
            threads.setdefault(entry["root_cid"], []).append(entry)

        out: list[InboundMessage] = []
        for root_cid, items in threads.items():
            # Keep top-level comment first if present, preserving DOM order for replies
            items.sort(key=lambda x: (1 if x["is_reply"] else 0))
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

                # Skip comments/replies that the owner ALREADY answered later in this thread
                if idx < last_owner_idx:
                    history.append(turn)
                    continue

                # Age guardrail (skip old comments so initial runs never spam historical posts)
                if max_age_hours > 0 and it["age_hours"] is not None and it["age_hours"] > max_age_hours:
                    history.append(turn)
                    continue

                # For nested replies, avoid interrupting unrelated peer-to-peer sub-arguments
                if it["is_reply"] and not reply_to_peer_replies:
                    reply_targets_owner = _is_owner_name(it["reply_to_name"], owner_names)
                    prev_was_owner = bool(history and history[-1].is_from_owner)
                    mentions_owner = _is_owner_name(it["body"], owner_names) or (
                        bool(owner_handle) and f"@{owner_handle.casefold()}" in it["body"].casefold()
                    )
                    if not (reply_targets_owner or prev_was_owner or mentions_owner):
                        history.append(turn)
                        continue

                ext_id = f"fb-cdp-{it['cid']}"
                thread_id = f"{it['post_url']}#c-{root_cid}"
                if self.db.item_exists(self.account.id, ext_id) or self.db.thread_has_message_text(
                    self.account.id, thread_id, it["body"]
                ):
                    history.append(turn)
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
                        thread_id=thread_id,
                        author_id=it["author_id"],
                        author_handle=it["author_name"],
                        author_name=it["author_name"],
                        text=it["body"],
                        parent_post_id=post_token or it["post_url"],
                        parent_post_text=post_text,
                        parent_post_url=it["post_url"],
                        permalink=it["permalink"],
                        timestamp=it["age_text"],
                        thread_history=list(history[-10:]),
                        meta={
                            "post_url": it["post_url"],
                            "comment_id": root_cid,
                            "reply_comment_id": it["reply_cid"],
                            "target_comment_id": it["cid"],
                            "author_url": it["author_url"],
                            "author_name": it["author_name"],
                        },
                    )
                )
                history.append(turn)
        return out

    @staticmethod
    def _locate_comment_article(page: Any, *, comment_id: str, reply_comment_id: str = "") -> Any:
        if reply_comment_id:
            loc = page.locator('div[role="article"]').filter(
                has=page.locator(f'a[href*="reply_comment_id={reply_comment_id}"]')
            ).first
            if loc.count() > 0:
                return loc
        if comment_id:
            # Prefer the exact top-level article (matching comment_id without reply_comment_id)
            candidates = page.locator('div[role="article"]').filter(
                has=page.locator(f'a[href*="comment_id={comment_id}"]')
            )
            count = min(candidates.count(), 20)
            for idx in range(count):
                art = candidates.nth(idx)
                try:
                    if art.locator('a[href*="reply_comment_id="]').count() == 0:
                        return art
                except Exception:
                    continue
            if count > 0:
                return candidates.first
        return None

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        self.last_error = ""
        target_url = str(msg.permalink or msg.meta.get("post_url") or msg.parent_post_url or "").strip()
        if not target_url:
            self.last_error = "Chýba URL Facebook príspevku/komentára pre odpoveď"
            return False

        comment_id = str(msg.meta.get("comment_id") or "").strip()
        reply_comment_id = str(msg.meta.get("reply_comment_id") or "").strip()

        proxy_url = str(self.account.settings.get("proxy_url") or "").strip()
        if proxy_url:
            ok_proxy, proxy_err = check_proxy_reachable(proxy_url)
            if not ok_proxy:
                self._record_error(
                    f"Facebook CDP proxy je momentálne offline ({proxy_err}) — "
                    f"skontroluj rezidenčný tunel / VPN"
                )
                log.warning("Facebook CDP send_reply skipped (%s): %s", self.account.id, proxy_err)
                return False

        try:
            pw, _browser, _ctx, page = self._open_page()
        except Exception as exc:
            self.last_error = f"Facebook CDP spojenie zlyhalo: {exc}"
            log.warning("Facebook CDP send_reply connection failed: %s", exc)
            return False

        try:
            resp = page.goto(target_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
            page.wait_for_timeout(4000)
            if self._check_nav_response_or_challenge(page, resp, "send_reply"):
                self.last_error = "Facebook zobrazil bezpečnostnú kontrolu alebo rate limit (checkpoint/429)"
                return False

            art = self._locate_comment_article(page, comment_id=comment_id, reply_comment_id=reply_comment_id)
            if art is None:
                self.last_error = f"Nepodarilo sa nájsť Facebook komentár ({reply_comment_id or comment_id})"
                log.warning("Facebook CDP send_reply failed: comment article not found on %s", target_url)
                return False

            reply_btn = art.locator('[role="button"]').filter(has_text=_REPLY_BTN_RE).first
            if reply_btn.count() == 0:
                self.last_error = "Nenašlo sa tlačidlo Reply pri Facebook komentári"
                return False

            reply_btn.click(timeout=10000)
            page.wait_for_timeout(1500)

            # Facebook focuses the inline reply composer ("Reply to <Author>") immediately after clicking Reply
            reply_box = page.locator(
                'div[role="textbox"][contenteditable="true"][aria-label*="Reply" i], '
                'div[role="textbox"][contenteditable="true"][aria-label*="Odpoved" i], '
                'div[role="textbox"][contenteditable="true"][aria-label*="Odpověd" i]'
            ).first
            try:
                reply_box.wait_for(state="visible", timeout=15000)
            except Exception:
                # Fallback: any focused contenteditable textbox
                reply_box = page.locator('div[role="textbox"][contenteditable="true"]').first
                reply_box.wait_for(state="visible", timeout=10000)

            existing = ""
            try:
                existing = (reply_box.inner_text(timeout=2000) or "").strip()
            except Exception:
                pass

            reply_box.click(timeout=8000)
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
            page.keyboard.press("Enter")
            page.wait_for_timeout(3000)

            if self._check_nav_response_or_challenge(page, None, "send_reply_post"):
                self.last_error = "Facebook zobrazil bezpečnostnú kontrolu po odoslaní odpovede"
                return False
            self._clear_challenge_backoff()
            return True
        except Exception as exc:
            self.last_error = f"Facebook odoslanie odpovede zlyhalo: {exc}"
            log.warning("Facebook CDP send_reply failed: %s", exc)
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
        """Best-effort hide the offending comment on the owner's Facebook profile."""
        self._clear_error()
        target_url = str(msg.permalink or msg.meta.get("post_url") or msg.parent_post_url or "").strip()
        comment_id = str(msg.meta.get("comment_id") or "").strip()
        reply_comment_id = str(msg.meta.get("reply_comment_id") or "").strip()
        if not target_url or not (comment_id or reply_comment_id):
            return False

        proxy_url = str(self.account.settings.get("proxy_url") or "").strip()
        if proxy_url:
            ok_proxy, proxy_err = check_proxy_reachable(proxy_url)
            if not ok_proxy:
                self._record_error(
                    f"Facebook CDP proxy je momentálne offline ({proxy_err}) — "
                    f"skontroluj rezidenčný tunel / VPN"
                )
                log.warning("Facebook CDP block_user skipped (%s): %s", self.account.id, proxy_err)
                return False

        try:
            pw, _browser, _ctx, page = self._open_page()
        except Exception as exc:
            log.warning("Facebook CDP block_user connection failed: %s", exc)
            return False
        try:
            resp = page.goto(target_url, wait_until="domcontentloaded", timeout=self._page_timeout_ms())
            page.wait_for_timeout(3500)
            if self._check_nav_response_or_challenge(page, resp, "block_user"):
                return False
            art = self._locate_comment_article(page, comment_id=comment_id, reply_comment_id=reply_comment_id)
            if art is None:
                return False
            hide_btn = art.locator('[role="button"]').filter(has_text=_HIDE_BTN_RE).first
            if hide_btn.count() == 0:
                return False
            hide_btn.click(timeout=8000)
            page.wait_for_timeout(1500)
            return True
        except Exception as exc:
            log.warning("Facebook CDP block_user failed: %s", exc)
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
