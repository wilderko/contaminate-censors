"""Zero-browser X (Twitter) adapter using native X HTTP session API (`auth_token` + `ct0`).

Replaces heavy headless Chromium polling with lightweight `httpx` requests (~20 MB RAM,
<400 ms latency, zero browser crashes):
- Mentions / replies: `GET https://x.com/i/api/2/notifications/mentions.json`
- Direct Messages:    `GET https://x.com/i/api/1.1/dm/inbox_initial_state.json`
- Send DM reply:      `POST https://x.com/i/api/1.1/dm/new2.json` (text-only)
- Block user:         `POST https://x.com/i/api/1.1/blocks/create.json`
- Public reply:       Native X HTTP API with optional SocialCrabs fallback URL.
"""

from __future__ import annotations

import json
import logging
import os
import random
import re
import uuid
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly, ThreadTurn
from ..standard import NotMeStandard
from ..x_bridge.client import XHttpClient
from .base import BaseChannelAdapter, check_proxy_reachable

log = logging.getLogger(__name__)

# Standard public X web-app bearer token embedded in x.com frontend bundle
_X_WEB_BEARER = (
    "Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs"
    "%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"
)
_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_XCHAT_GET_PUBLIC_KEYS_URL = "https://x.com/i/api/graphql/HIwyQ-9IDLYpr4GBCvbU2w/GetPublicKeysQuery"
_XCHAT_AGE_RE = re.compile(r"(?:^|\s)(\d+)\s*(s|m|h|d|w|y)(?:\s|$)", re.I)
_XCHAT_SKIP_PREVIEW_RE = re.compile(
    r"(?:^|\s)(?:you:|vy:|ty:|you\s+accepted\s+this\s+message\s+request|you\s+sent\b)",
    re.I,
)

_EXTRACT_XCHAT_INBOX_JS = """() => {
    function qAll(root, sel) {
        let out = Array.from(root.querySelectorAll(sel));
        for (const el of root.querySelectorAll('*')) {
            if (el.shadowRoot) out.push(...qAll(el.shadowRoot, sel));
        }
        return out;
    }
    const items = qAll(document, '[data-testid^="dm-conversation-item-"]');
    return items.slice(0, 25).map(el => {
        const tid = el.getAttribute('data-testid') || '';
        const convId = tid.replace(/^dm-conversation-item-/, '').trim();
        const rawText = (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 320);
        return {conv_id: convId, raw_text: rawText};
    });
}"""

_EXTRACT_XCHAT_MESSAGES_JS = """() => {
    function qAll(root, sel) {
        let out = Array.from(root.querySelectorAll(sel));
        for (const el of root.querySelectorAll('*')) {
            if (el.shadowRoot) out.push(...qAll(el.shadowRoot, sel));
        }
        return out;
    }
    const panel = qAll(document, '[data-testid="dm-conversation-panel"]')[0];
    const panelRect = panel ? panel.getBoundingClientRect() : {left: 0, width: 1000};
    const nameEl = qAll(document, '[data-testid="dm-conversation-username"]')[0];
    const peerName = nameEl ? (nameEl.innerText || '').trim() : '';
    const rows = qAll(document, '[data-dm-message-row]').slice(-15);
    return {
        peer_name: peerName,
        rows: rows.map(r => {
            const id = (r.getAttribute('data-dm-message-row') || '').trim();
            const txtEl = id ? r.querySelector(`[data-testid="message-text-${id}"]`) : null;
            const text = txtEl ? (txtEl.innerText || '').trim() : '';
            const bRect = (txtEl || r).getBoundingClientRect();
            const relCenter = Math.round(((bRect.left + bRect.width / 2 - panelRect.left) / Math.max(1, panelRect.width)) * 100);
            const rowClasses = (r.className || '').toString().split(/\\s+/);
            const txtClasses = txtEl ? (txtEl.className || '').toString().split(/\\s+/) : [];
            const rowJustifyEnd = rowClasses.includes('justify-end');
            const rowJustifyStart = rowClasses.includes('justify-start');
            const bubbleIsOwn = txtClasses.includes('bg-chat-accent');
            return {
                id,
                text,
                rel_center: relCenter,
                row_justify_end: rowJustifyEnd,
                row_justify_start: rowJustifyStart,
                bubble_is_own: bubbleIsOwn,
            };
        }),
    };
}"""


def _normalize_xchat_conv_id(conv_id: str) -> tuple[str, str]:
    """Return `(hyphen_conv_id, colon_conv_id)` for a 1:1 X DM conversation ID."""
    raw = (conv_id or "").strip()
    if ":" in raw:
        return raw.replace(":", "-"), raw
    if "-" in raw:
        parts = raw.split("-")
        if len(parts) == 2 and all(p.isdigit() for p in parts):
            return raw, f"{parts[0]}:{parts[1]}"
    return raw, raw


def _is_xchat_self_conv(conv_id: str) -> bool:
    parts = [p for p in re.split(r"[:\-]", (conv_id or "").strip()) if p]
    return len(parts) == 2 and parts[0] == parts[1]


def _parse_xchat_age_hours(text: str) -> float | None:
    raw = (text or "").strip()
    if not raw:
        return None
    if re.search(r"(?:^|\s)(?:now|just\s+now)(?:\s|$)", raw, re.I):
        return 0.0
    m = _XCHAT_AGE_RE.search(raw)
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
    if unit == "y":
        return val * 24.0 * 365.0
    return None


def _is_xchat_preview_skip(preview_text: str) -> bool:
    return bool(_XCHAT_SKIP_PREVIEW_RE.search(preview_text or ""))


def _classify_xchat_messages(
    raw_rows: list[dict[str, Any]],
    *,
    peer_name: str,
    owner_name: str,
) -> list[tuple[ThreadTurn, str]]:
    """Classify scraped XChat Shadow DOM message rows into `(ThreadTurn, message_uuid)`.

    Note: Do NOT use `message-status-line` for ownership — XChat renders `Edited` inside
    `message-status-line` on peer messages as well. Use row flex alignment (`justify-end` vs
    `justify-start`), sent bubble class (`bg-chat-accent`), and horizontal center fallback.
    """
    turns: list[tuple[ThreadTurn, str]] = []
    for row in raw_rows:
        msg_id = str(row.get("id") or "").strip()
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        if row.get("row_justify_end") or row.get("bubble_is_own"):
            is_owner = True
        elif row.get("row_justify_start"):
            is_owner = False
        else:
            is_owner = int(row.get("rel_center") or 0) > 50
        sender = (owner_name or "You") if is_owner else (peer_name or "X User")
        turns.append(
            (
                ThreadTurn(
                    sender=sender,
                    text=text,
                    is_from_owner=is_owner,
                    timestamp="",
                ),
                msg_id,
            )
        )
    return turns


class XCookieAPIAdapter(BaseChannelAdapter):
    """Lightweight zero-browser X adapter for mentions, DMs, replies, and blocking."""

    def _load_cookies(self) -> dict[str, str]:
        # 1. Explicit env vars (for standalone open-source deployments)
        auth_env = str(self.account.settings.get("auth_token_env") or "").strip()
        ct0_env = str(self.account.settings.get("ct0_env") or "").strip()
        auth_tok = os.environ.get(auth_env, "").strip() if auth_env else ""
        ct0 = os.environ.get(ct0_env, "").strip() if ct0_env else ""
        if auth_tok and ct0:
            return {"auth_token": auth_tok, "ct0": ct0}

        # 2. Read-only Playwright/SocialCrabs session JSON file (auto-refreshed by external timer)
        session_file = str(self.account.settings.get("session_file") or "").strip()
        if session_file:
            p = Path(session_file)
            if p.is_file():
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    cookies: dict[str, str] = {}
                    for c in data.get("cookies") or []:
                        dom = str(c.get("domain") or "")
                        if "x.com" in dom or "twitter.com" in dom:
                            name = str(c.get("name") or "")
                            val = str(c.get("value") or "")
                            if name and val:
                                cookies[name] = val
                    if cookies.get("auth_token") and cookies.get("ct0"):
                        return cookies
                except Exception as exc:
                    log.warning("Failed reading X session file for %s: %s", self.account.id, exc)
        return {}

    def _headers(self, cookies: dict[str, str], referer: str = "https://x.com/home") -> dict[str, str]:
        return {
            "authorization": _X_WEB_BEARER,
            "x-csrf-token": cookies.get("ct0", ""),
            "x-twitter-auth-type": "OAuth2Session",
            "x-twitter-active-user": "yes",
            "origin": "https://x.com",
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-origin",
            "user-agent": _USER_AGENT,
            "referer": referer,
        }

    def poll(self) -> list[InboundMessage]:
        self._clear_error()
        cookies = self._load_cookies()
        if not cookies:
            self._record_error("Missing X auth_token/ct0 cookies")
            log.warning("XCookieAPIAdapter %s missing auth_token/ct0 cookies", self.account.id)
            return []

        messages: list[InboundMessage] = []
        max_age_hours = int(self.account.settings.get("max_initial_age_hours", 48))
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)

        with httpx.Client(cookies=cookies, timeout=20.0) as client:
            messages.extend(self._poll_mentions(client, cookies, cutoff))
            if self.account.settings.get("poll_dms", True):
                messages.extend(self._poll_dms(client, cookies, cutoff))

        if (
            self.account.settings.get("poll_dms", True)
            and self._xchat_cdp_url()
            and self.account.settings.get("poll_xchat_cdp_dms", True)
        ):
            messages.extend(self._poll_dms_cdp(cookies, max_age_hours))

        return messages

    def _xchat_cdp_url(self) -> str:
        return str(
            self.account.settings.get("xchat_cdp_url")
            or self.account.settings.get("cdp_url")
            or ""
        ).strip().rstrip("/")

    def _xchat_timeout_ms(self) -> int:
        raw = self.account.settings.get("xchat_page_timeout_ms", 45000)
        try:
            return max(10000, int(raw))
        except (TypeError, ValueError):
            return 45000

    def _open_xchat_page(self):
        from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()
        try:
            browser = pw.chromium.connect_over_cdp(self._xchat_cdp_url(), timeout=15000)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.new_page()
            return pw, browser, page
        except Exception:
            pw.stop()
            raise

    @staticmethod
    def _xchat_needs_auth_or_pin(page: Any) -> bool:
        url = (page.url or "").lower()
        return any(tok in url for tok in ("/i/chat/pin", "/i/flow/login", "/login", "/account/access"))

    def _poll_dms_cdp(self, cookies: dict[str, str], max_age_hours: int) -> list[InboundMessage]:
        """Poll decrypted E2EE XChat DMs via an authenticated Chrome CDP session (with PIN unlocked)."""
        cdp_url = self._xchat_cdp_url()
        if not cdp_url:
            return []

        proxy_url = str(self.account.settings.get("proxy_url") or "").strip()
        if proxy_url:
            ok_proxy, proxy_err = check_proxy_reachable(proxy_url)
            if not ok_proxy:
                # Non-fatal: HTTP mentions/legacy DMs continue 24/7 while client proxy sleeps
                log.info("XChat CDP DM poll skipped (%s): %s", self.account.id, proxy_err)
                return []

        try:
            pw, _browser, page = self._open_xchat_page()
        except Exception as exc:
            log.warning("XChat CDP unreachable (%s): %s", cdp_url, exc)
            return []

        out: list[InboundMessage] = []
        own_uid = self._resolve_own_uid(cookies)
        owner_name = str(self.account.settings.get("owner_name") or self.account.name or "You")
        max_threads = max(1, min(int(self.account.settings.get("max_xchat_threads", 10)), 25))

        try:
            page.goto("https://x.com/i/chat", wait_until="domcontentloaded", timeout=self._xchat_timeout_ms())
            page.wait_for_timeout(4500)
            if self._xchat_needs_auth_or_pin(page):
                self._record_error("XChat CDP requires login or XChat PIN unlock")
                log.warning("XChat CDP poll aborted (%s): login or PIN recovery detected (%s)", self.account.id, page.url)
                return []

            raw_items = page.evaluate(_EXTRACT_XCHAT_INBOX_JS) or []
            candidates: list[tuple[str, str, str]] = []
            for item in raw_items[:max_threads]:
                raw_cid = str(item.get("conv_id") or "").strip()
                preview = str(item.get("raw_text") or "").strip()
                if not raw_cid or _is_xchat_self_conv(raw_cid):
                    continue
                if _is_xchat_preview_skip(preview):
                    continue
                age_h = _parse_xchat_age_hours(preview)
                if max_age_hours > 0 and age_h is not None and age_h > float(max_age_hours):
                    continue
                hyphen_id, colon_id = _normalize_xchat_conv_id(raw_cid)
                candidates.append((hyphen_id, colon_id, preview))

            for hyphen_id, colon_id, _preview in candidates:
                try:
                    row_loc = page.locator(f'[data-testid="dm-conversation-item-{colon_id}"]').first
                    if row_loc.count() > 0:
                        row_loc.click(timeout=5000)
                        page.wait_for_timeout(2000)
                    else:
                        page.goto(f"https://x.com/i/chat/{hyphen_id}", wait_until="domcontentloaded", timeout=self._xchat_timeout_ms())
                        page.wait_for_timeout(3500)
                    if self._xchat_needs_auth_or_pin(page):
                        self._record_error("XChat CDP requires login or XChat PIN unlock")
                        return out

                    conv_data = page.evaluate(_EXTRACT_XCHAT_MESSAGES_JS) or {}
                except Exception as exc:
                    log.debug("XChat CDP conversation read failed (%s): %s", colon_id, exc)
                    continue

                peer_name = str(conv_data.get("peer_name") or "").strip() or hyphen_id
                turns_with_id = _classify_xchat_messages(
                    conv_data.get("rows") or [],
                    peer_name=peer_name,
                    owner_name=owner_name,
                )
                if not turns_with_id:
                    continue
                last_turn, last_msg_id = turns_with_id[-1]
                if last_turn.is_from_owner:
                    continue

                ext_id = f"x-xchat-{last_msg_id}" if last_msg_id else f"x-xchat-{hyphen_id}-{abs(hash(last_turn.text))}"
                if (
                    self.db.item_exists(self.account.id, ext_id)
                    or (last_msg_id and self.db.item_exists(self.account.id, f"x-dm-{last_msg_id}"))
                    or self.db.thread_has_message_text(self.account.id, hyphen_id, last_turn.text)
                    or self.db.thread_has_message_text(self.account.id, colon_id, last_turn.text)
                ):
                    continue

                peer_uid = ""
                parts = [p for p in hyphen_id.split("-") if p.isdigit()]
                other = [p for p in parts if p != own_uid]
                if other:
                    peer_uid = other[0]

                history = [t for t, _ in turns_with_id[:-1][-10:]]
                out.append(
                    InboundMessage(
                        account_id=self.account.id,
                        account_name=self.account.name,
                        account_group=self.account.group,
                        platform=self.account.platform,
                        tier=ChannelTier.TIER_2_READ,
                        kind=MessageKind.DM,
                        external_id=ext_id,
                        thread_id=hyphen_id,
                        author_id=peer_uid or peer_name,
                        author_handle=peer_name,
                        author_name=peer_name,
                        text=last_turn.text,
                        permalink=f"https://x.com/i/chat/{hyphen_id}",
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        thread_history=history,
                        meta={
                            "conversation_id": hyphen_id,
                            "xchat_conversation_id": colon_id,
                            "user_id": peer_uid,
                            "username": peer_name,
                            "source": "xchat_cdp",
                            "trusted": True,
                        },
                    )
                )
        except Exception as exc:
            log.warning("XChat CDP poll failed (%s): %s", self.account.id, exc)
        finally:
            try:
                page.close()
            except Exception:
                pass
            try:
                pw.stop()
            except Exception:
                pass
        return out

    def _send_dm_via_xchat_cdp(self, conv_id: str, payload: OutboundTextOnly) -> bool:
        """Send an E2EE XChat DM via the authenticated Chrome CDP session (PIN unlocked)."""
        cdp_url = self._xchat_cdp_url()
        if not cdp_url:
            return False

        proxy_url = str(self.account.settings.get("proxy_url") or "").strip()
        if proxy_url:
            ok_proxy, proxy_err = check_proxy_reachable(proxy_url)
            if not ok_proxy:
                self.last_error = f"XChat CDP proxy je momentálne offline ({proxy_err})"
                return False

        hyphen_id, _colon_id = _normalize_xchat_conv_id(conv_id)
        target_url = f"https://x.com/i/chat/{hyphen_id}"

        try:
            pw, _browser, page = self._open_xchat_page()
        except Exception as exc:
            self.last_error = f"XChat CDP spojenie zlyhalo: {exc}"
            log.warning("XChat CDP send connection failed (%s): %s", cdp_url, exc)
            return False

        try:
            page.goto(target_url, wait_until="domcontentloaded", timeout=self._xchat_timeout_ms())
            page.wait_for_timeout(4000)
            if self._xchat_needs_auth_or_pin(page):
                self.last_error = "XChat v serverovom Chrome vyžaduje prihlásenie alebo odomknutie XChat PIN-u"
                log.warning("XChat CDP send aborted (%s): auth/PIN screen detected (%s)", self.account.id, page.url)
                return False

            # If conversation is an unaccepted Message Request, accept it first
            composer = page.locator('textarea[data-testid="dm-composer-textarea"]').first
            if composer.count() == 0:
                accept_btn = page.locator('button:has-text("Accept")').first
                if accept_btn.count() > 0:
                    try:
                        accept_btn.click(timeout=5000)
                        page.wait_for_timeout(1500)
                    except Exception:
                        pass

            try:
                composer.wait_for(state="visible", timeout=15000)
            except Exception:
                if self._xchat_needs_auth_or_pin(page):
                    self.last_error = "XChat v serverovom Chrome vyžaduje odomknutie XChat PIN-u"
                else:
                    self.last_error = "XChat pole na odpoveď sa nenačítalo do 15 s"
                return False

            composer.click(timeout=8000)
            page.wait_for_timeout(300)
            lines = payload.text.split("\n")
            for idx, line in enumerate(lines):
                if line:
                    page.keyboard.insert_text(line)
                if idx < len(lines) - 1:
                    page.keyboard.press("Shift+Enter")
            page.wait_for_timeout(random.randint(600, 1200))

            send_btn = page.locator('button[data-testid="dm-composer-send-button"]').first
            try:
                send_btn.wait_for(state="visible", timeout=8000)
            except Exception:
                self.last_error = "XChat tlačidlo Send sa nenašlo"
                return False

            for _ in range(15):
                if send_btn.is_enabled():
                    break
                page.wait_for_timeout(200)
            send_btn.click(timeout=10000)
            page.wait_for_timeout(2200)

            try:
                remaining = (composer.input_value(timeout=2000) or "").strip()
                if remaining:
                    self.last_error = "XChat správu neodoslal (text ostal v poli na odpoveď)"
                    return False
            except Exception:
                pass
            return True
        except Exception as exc:
            self.last_error = f"XChat CDP odoslanie zlyhalo: {exc}"
            log.warning("XChat CDP send failed (%s -> %s): %s", self.account.id, hyphen_id, exc)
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

    def _poll_mentions(
        self, client: httpx.Client, cookies: dict[str, str], cutoff: datetime
    ) -> list[InboundMessage]:
        out: list[InboundMessage] = []
        own_handle = self.account.handle.lstrip("@").lower()
        own_uid = str(self.account.settings.get("user_id") or "").strip()
        try:
            resp = client.get(
                "https://x.com/i/api/2/notifications/mentions.json",
                headers=self._headers(cookies, referer="https://x.com/notifications/mentions"),
                params={"count": "20", "tweet_mode": "extended"},
            )
            if resp.status_code != 200:
                self._record_error(f"X mentions HTTP {resp.status_code}")
                log.warning("X mentions HTTP %d for %s", resp.status_code, self.account.id)
                return []
            data = resp.json()
        except Exception as exc:
            self._record_error(f"X mentions poll failed: {exc}")
            log.warning("X mentions poll failed (%s): %s", self.account.id, exc)
            return []

        global_objs = data.get("globalObjects") or {}
        tweets: dict[str, Any] = global_objs.get("tweets") or {}
        users: dict[str, Any] = global_objs.get("users") or {}

        for tid, tw in tweets.items():
            if not isinstance(tw, dict):
                continue
            uid = str(tw.get("user_id_str") or "")
            user = users.get(uid) or {}
            handle = str(user.get("screen_name") or "").lstrip("@")
            name = str(user.get("name") or handle)
            if (own_handle and handle.lower() == own_handle) or (own_uid and uid == own_uid):
                continue

            created_raw = str(tw.get("created_at") or "")
            ts_iso = ""
            if created_raw:
                try:
                    dt = parsedate_to_datetime(created_raw).astimezone(timezone.utc)
                    if dt < cutoff:
                        continue
                    ts_iso = dt.isoformat()
                except Exception:
                    pass

            text = str(tw.get("full_text") or tw.get("text") or "").strip()
            if not text:
                continue
            ext_id = f"x-tw-{tid}"
            if self.db.item_exists(self.account.id, ext_id):
                continue

            parent_id = str(tw.get("in_reply_to_status_id_str") or "")
            parent_tw = tweets.get(parent_id) or {}
            parent_text = str(parent_tw.get("full_text") or parent_tw.get("text") or "")[:500]
            permalink = f"https://x.com/{handle}/status/{tid}" if handle else f"https://x.com/i/web/status/{tid}"

            out.append(
                InboundMessage(
                    account_id=self.account.id,
                    account_name=self.account.name,
                    account_group=self.account.group,
                    platform=self.account.platform,
                    tier=ChannelTier.TIER_2_READ,
                    kind=MessageKind.COMMENT,
                    external_id=ext_id,
                    thread_id=str(tw.get("conversation_id_str") or tid),
                    author_id=uid or handle or tid,
                    author_handle=handle,
                    author_name=name,
                    text=text,
                    parent_post_id=parent_id,
                    parent_post_text=parent_text,
                    permalink=permalink,
                    timestamp=ts_iso,
                    meta={"tweet_id": str(tid), "tweet_url": permalink, "user_id": uid, "username": handle},
                )
            )
        return out

    def _poll_dms(
        self, client: httpx.Client, cookies: dict[str, str], cutoff: datetime
    ) -> list[InboundMessage]:
        out: list[InboundMessage] = []
        own_handle = self.account.handle.lstrip("@").lower()
        own_uid = str(self.account.settings.get("user_id") or "").strip()

        try:
            resp = client.get(
                "https://x.com/i/api/1.1/dm/inbox_initial_state.json",
                headers=self._headers(cookies, referer="https://x.com/messages"),
                params={
                    "include_profile_interstitial_type": "1",
                    "dm_secret_conversations_enabled": "false",
                    "cards_platform": "Web-12",
                    "nsfw_filtering_enabled": "false",
                },
            )
            if resp.status_code != 200:
                self._record_error(f"X DM inbox HTTP {resp.status_code}")
                log.warning("X DM inbox HTTP %d for %s", resp.status_code, self.account.id)
                return []
            inbox = (resp.json().get("inbox_initial_state") or {})
        except Exception as exc:
            self._record_error(f"X DM inbox poll failed: {exc}")
            log.warning("X DM inbox poll failed (%s): %s", self.account.id, exc)
            return []

        users: dict[str, Any] = inbox.get("users") or {}
        conversations: dict[str, Any] = inbox.get("conversations") or {}
        if not own_uid and own_handle:
            for uid, u in users.items():
                if str((u or {}).get("screen_name") or "").lower() == own_handle:
                    own_uid = str(uid)
                    break

        entries = inbox.get("entries") or []
        by_conv: dict[str, list[dict[str, Any]]] = {}
        for entry in entries:
            msg_wrap = (entry or {}).get("message")
            if not isinstance(msg_wrap, dict):
                continue
            conv_id = str(msg_wrap.get("conversation_id") or "")
            mdata = msg_wrap.get("message_data") or {}
            if not conv_id or not isinstance(mdata, dict):
                continue
            text = str(mdata.get("text") or "").strip()
            if not text:
                continue
            by_conv.setdefault(conv_id, []).append(
                {
                    "id": str(msg_wrap.get("id") or mdata.get("id") or ""),
                    "sender_id": str(mdata.get("sender_id") or ""),
                    "text": text,
                    "time_ms": int(msg_wrap.get("time") or mdata.get("time") or 0),
                }
            )

        cutoff_ms = int(cutoff.timestamp() * 1000)
        for conv_id, msgs in by_conv.items():
            msgs.sort(key=lambda m: m["time_ms"])
            latest = msgs[-1]
            if not latest["id"]:
                continue
            if own_uid and latest["sender_id"] == own_uid:
                continue  # Last message is ours — nothing to reply to
            if latest["time_ms"] and latest["time_ms"] < cutoff_ms:
                continue

            ext_id = f"x-dm-{latest['id']}"
            if self.db.item_exists(self.account.id, ext_id):
                continue

            sender_uid = latest["sender_id"]
            sender_u = users.get(sender_uid) or {}
            handle = str(sender_u.get("screen_name") or sender_uid).lstrip("@")
            name = str(sender_u.get("name") or handle)
            if (own_handle and handle.lower() == own_handle) or (own_uid and sender_uid == own_uid):
                continue

            history = []
            for turn in msgs[:-1][-10:]:
                tu = users.get(turn["sender_id"]) or {}
                t_iso = (
                    datetime.fromtimestamp(turn["time_ms"] / 1000.0, tz=timezone.utc).isoformat()
                    if turn["time_ms"]
                    else ""
                )
                history.append(
                    ThreadTurn(
                        sender=str(tu.get("name") or tu.get("screen_name") or turn["sender_id"]),
                        text=turn["text"],
                        is_from_owner=(bool(own_uid) and turn["sender_id"] == own_uid),
                        timestamp=t_iso,
                    )
                )

            ts_iso = (
                datetime.fromtimestamp(latest["time_ms"] / 1000.0, tz=timezone.utc).isoformat()
                if latest["time_ms"]
                else ""
            )
            out.append(
                InboundMessage(
                    account_id=self.account.id,
                    account_name=self.account.name,
                    account_group=self.account.group,
                    platform=self.account.platform,
                    tier=ChannelTier.TIER_2_READ,
                    kind=MessageKind.DM,
                    external_id=ext_id,
                    thread_id=conv_id,
                    author_id=sender_uid or handle,
                    author_handle=handle,
                    author_name=name,
                    text=latest["text"],
                    permalink=f"https://x.com/messages/{conv_id}",
                    timestamp=ts_iso,
                    thread_history=history,
                    meta={
                        "conversation_id": conv_id,
                        "user_id": sender_uid,
                        "username": handle,
                        "trusted": bool((conversations.get(conv_id) or {}).get("trusted", True)),
                    },
                )
            )
        return out

    @staticmethod
    def _parse_x_error(resp: httpx.Response) -> tuple[list[int], str]:
        codes: list[int] = []
        parts: list[str] = []
        try:
            data = resp.json()
            errors = data.get("errors") or []
            if isinstance(errors, list):
                for err in errors:
                    if not isinstance(err, dict):
                        continue
                    code_raw = err.get("code")
                    msg_raw = str(err.get("message") or "").strip()
                    if str(code_raw).isdigit():
                        codes.append(int(code_raw))
                        parts.append(f"[{code_raw}] {msg_raw}")
                    elif msg_raw:
                        parts.append(msg_raw)
        except Exception:
            pass
        detail = "; ".join(parts) if parts else (resp.text or "").strip()[:240]
        return codes, detail

    def _accept_dm_request(
        self, client: httpx.Client, cookies: dict[str, str], conv_id: str
    ) -> bool:
        """Accept an untrusted X Message Request conversation so replies are permitted."""
        try:
            resp = client.post(
                f"https://x.com/i/api/1.1/dm/conversation/{conv_id}/accept.json",
                headers=self._headers(cookies, referer=f"https://x.com/messages/{conv_id}"),
            )
            if resp.status_code in (200, 204):
                log.info("Accepted X DM message request conversation %s for %s", conv_id, self.account.id)
                return True
            log.debug("X DM accept returned HTTP %d for %s: %s", resp.status_code, conv_id, resp.text[:200])
            return False
        except Exception as exc:
            log.debug("X DM accept failed for %s: %s", conv_id, exc)
            return False

    def _resolve_own_uid(self, cookies: dict[str, str]) -> str:
        uid = str(self.account.settings.get("user_id") or "").strip()
        if uid.isdigit():
            return uid
        twid = unquote(str(cookies.get("twid") or ""))
        m = re.search(r"(\d{4,})", twid)
        return m.group(1) if m else ""

    def _detect_xchat_e2ee_blocker(
        self,
        client: httpx.Client,
        cookies: dict[str, str],
        own_uid: str,
        recipient_uid: str,
    ) -> str:
        """Check whether [349] is caused by XChat E2EE (PIN) rather than recipient privacy.

        Returns `'self'` when the sender account has XChat E2EE keys enrolled,
        `'recipient'` when the peer requires encrypted XChat (`can_dm: true` + public key),
        or `''` otherwise.
        """
        ids = [u for u in (own_uid, recipient_uid) if u and u.isdigit()]
        if not ids:
            return ""
        try:
            resp = client.get(
                _XCHAT_GET_PUBLIC_KEYS_URL,
                headers=self._headers(cookies, referer="https://x.com/i/chat"),
                params={"variables": json.dumps({"ids": ids, "include_juicebox_tokens": False})},
            )
            if resp.status_code != 200:
                return ""
            entries = ((resp.json().get("data") or {}).get("user_results_by_rest_ids")) or []
        except Exception:
            return ""

        by_id: dict[str, dict[str, Any]] = {}
        for item in entries:
            if not isinstance(item, dict):
                continue
            rid = str(item.get("rest_id") or "").strip()
            res = item.get("result") or {}
            if rid and isinstance(res, dict):
                by_id[rid] = res

        def _has_xchat_keys(user_obj: dict[str, Any]) -> bool:
            pk = user_obj.get("get_public_keys") or {}
            pks = pk.get("public_keys_with_token_map") or []
            return bool(pks)

        if own_uid and own_uid in by_id and _has_xchat_keys(by_id[own_uid]):
            return "self"
        if recipient_uid and recipient_uid in by_id:
            rec = by_id[recipient_uid]
            perms = rec.get("chat_permissions") or {}
            if perms.get("can_dm") and perms.get("can_dm_on_xchat") and _has_xchat_keys(rec):
                return "recipient"
        return ""

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        self.last_error = ""
        cookies = self._load_cookies()
        if not cookies:
            self.last_error = "Chýbajú X session cookies (auth_token/ct0)"
            return False

        # 1. Direct Message reply:
        # Prefer XChat CDP directly when the message came from XChat CDP, or fall back to XChat CDP
        # automatically when legacy 1.1/dm/new2.json returns [349] because of XChat E2EE (PIN).
        if msg.kind == MessageKind.DM:
            conv_id = str(msg.meta.get("conversation_id") or msg.thread_id)
            if not conv_id:
                self.last_error = "Chýba conversation_id pre X DM"
                return False
            if self._xchat_cdp_url() and msg.meta.get("source") == "xchat_cdp":
                return self._send_dm_via_xchat_cdp(conv_id, payload)
            try:
                with httpx.Client(cookies=cookies, timeout=20.0) as client:
                    headers = self._headers(cookies, referer=f"https://x.com/messages/{conv_id}")
                    headers["content-type"] = "application/json"

                    accepted = False
                    if msg.meta.get("trusted") is False:
                        accepted = self._accept_dm_request(client, cookies, conv_id)

                    def _post_dm() -> httpx.Response:
                        body = {
                            "conversation_id": conv_id,
                            "text": payload.text,
                            "request_id": str(uuid.uuid4()),
                            "cards_platform": "Web-12",
                            "include_cards": 1,
                            "include_quote_count": True,
                            "dm_users": False,
                        }
                        return client.post(
                            "https://x.com/i/api/1.1/dm/new2.json",
                            headers=headers,
                            json=body,
                        )

                    resp = _post_dm()
                    if resp.status_code == 403 and not accepted:
                        # Untrusted Message Request (e.g. older queued item without meta['trusted']) ->
                        # accept conversation first and retry once!
                        if self._accept_dm_request(client, cookies, conv_id):
                            resp = _post_dm()

                    if 200 <= resp.status_code < 300:
                        return True

                    codes, detail = self._parse_x_error(resp)
                    if 349 in codes:
                        own_uid = self._resolve_own_uid(cookies)
                        recipient_uid = str(msg.meta.get("user_id") or "").strip()
                        if not recipient_uid.isdigit() and "-" in conv_id:
                            parts = [p for p in conv_id.split("-") if p.isdigit()]
                            other = [p for p in parts if p != own_uid]
                            if other:
                                recipient_uid = other[0]
                        e2ee_blocker = self._detect_xchat_e2ee_blocker(
                            client, cookies, own_uid, recipient_uid
                        )
                        if e2ee_blocker in ("self", "recipient") and self._xchat_cdp_url():
                            log.info(
                                "X legacy DM returned [349] (XChat E2EE=%s) for %s -> falling back to XChat CDP",
                                e2ee_blocker,
                                self.account.id,
                            )
                            return self._send_dm_via_xchat_cdp(conv_id, payload)
                        if e2ee_blocker == "self":
                            self.last_error = (
                                f"X.com vyžaduje šifrovaný XChat ({detail}) — tento účet má zapnutý "
                                f"XChat E2EE (PIN), preto X.com na serveri blokuje nešifrované "
                                f"odosielanie DM cez HTTP API (ONLY_ENCRYPTED_MESSAGES_ALLOWED). "
                                f"Odpovedz manuálne v aplikácii/prehliadači s odomknutým XChat PIN-om."
                            )
                        elif e2ee_blocker == "recipient":
                            self.last_error = (
                                f"X.com vyžaduje šifrovaný XChat ({detail}) — druhá strana používa "
                                f"XChat E2EE, preto nešifrované odosielanie cez legacy HTTP API nie je "
                                f"povolené. Odpovedz manuálne v XChat."
                            )
                        else:
                            self.last_error = (
                                f"X.com nepovolil odoslať DM tomuto používateľovi ({detail}) — "
                                f"druhá strana má pravdepodobne zakázané odpovede od ľudí, ktorých nesleduje, "
                                f"alebo uzavrela konverzáciu."
                            )
                    elif any(c in (226, 344) for c in codes):
                        self.last_error = (
                            f"Dočasný anti-spam / rate limit zo strany X.com ({detail}) — skús o chvíľu."
                        )
                    else:
                        self.last_error = f"X DM zlyhalo (HTTP {resp.status_code}): {detail}"
                    log.warning("X native DM send failed (%s -> %s): %s", self.account.id, conv_id, self.last_error)
                    return False
            except Exception as exc:
                self.last_error = f"X DM zlyhalo: {exc}"
                log.warning("X native DM send failed (%s -> %s): %s", self.account.id, conv_id, exc)
                return False

        # 2. Public reply:
        # When a local notme-x-bridge URL is configured, send ONCE via the bridge (which owns
        # the full session cookie jar, dedup lock, and queryId cache) — NEVER double-fire both
        # direct GraphQL and the bridge back-to-back, which triggers X anti-spam [226]/[344]!
        tweet_id = str(msg.meta.get("tweet_id") or "").strip()
        tweet_url = str(msg.meta.get("tweet_url") or msg.permalink or "").strip()
        target = tweet_id or tweet_url
        if not target:
            self.last_error = "Chýba tweet_id/URL pôvodného príspevku"
            return False

        sc_bridge = str(self.account.settings.get("socialcrabs_fallback_url") or "").rstrip("/")
        if sc_bridge:
            sc_key = os.environ.get(
                str(self.account.settings.get("socialcrabs_api_key_env") or "SOCIALCRABS_API_KEY"),
                "",
            ).strip()
            headers = {"Content-Type": "application/json"}
            if sc_key:
                headers["x-api-key"] = sc_key
            try:
                with httpx.Client(timeout=60.0) as client:
                    resp = client.post(
                        f"{sc_bridge}/api/twitter/reply",
                        headers=headers,
                        json={
                            "tweetId": tweet_id,
                            "url": tweet_url,
                            "tweetUrl": tweet_url,
                            "text": payload.text,
                            "comment": payload.text,
                        },
                    )
                    resp.raise_for_status()
                    body = resp.json()
                    if body.get("success", False):
                        return True
                    err_txt = str(body.get("error") or "X bridge vrátil neúspech")
                    if "[344]" in err_txt or "[226]" in err_txt:
                        err_txt = (
                            f"Dočasný anti-spam / rate limit priamo zo strany X.com "
                            f"(nie limit našej aplikácie — skús o chvíľu): {err_txt}"
                        )
                    self.last_error = err_txt
                    log.warning("X bridge reply rejected (%s -> %s): %s", self.account.id, target, self.last_error)
                    return False
            except Exception as exc:
                self.last_error = f"X bridge nedostupný: {exc}"
                log.warning("X reply bridge failed (%s): %s", self.account.id, exc)
                return False

        # Standalone mode (no bridge URL configured): direct zero-browser X GraphQL reply
        try:
            query_cache = str(self.account.settings.get("query_cache_path") or "").strip() or None
            x_client = XHttpClient(
                cookies=cookies,
                account_handle=self.account.handle,
                query_cache_path=query_cache,
            )
            x_client.create_tweet(payload.text, reply_to_id=target)
            return True
        except Exception as exc:
            self.last_error = str(exc)
            log.warning("X direct GraphQL reply failed (%s -> %s): %s", self.account.id, target, exc)
            return False

    def block_user(self, msg: InboundMessage) -> bool:
        """Block abusive user instantly via native X HTTP blocks/create.json (zero browser!)."""
        cookies = self._load_cookies()
        if not cookies:
            return False
        uid = str(msg.meta.get("user_id") or "").strip()
        handle = (msg.author_handle or str(msg.meta.get("username") or "")).lstrip("@")
        data: dict[str, str] = {}
        if uid.isdigit():
            data["user_id"] = uid
        elif handle:
            data["screen_name"] = handle
        else:
            return False
        try:
            with httpx.Client(cookies=cookies, timeout=20.0) as client:
                resp = client.post(
                    "https://x.com/i/api/1.1/blocks/create.json",
                    headers=self._headers(cookies, referer="https://x.com/home"),
                    data=data,
                )
                resp.raise_for_status()
                return True
        except Exception as exc:
            log.warning("X native block failed (%s -> %s): %s", self.account.id, handle or uid, exc)
            return False

    def health(self) -> dict[str, Any]:
        cookies = self._load_cookies()
        return {
            "account_id": self.account.id,
            "platform": self.account.platform,
            "ok": bool(cookies.get("auth_token") and cookies.get("ct0")),
            "mode": "zero-browser-http",
        }
