"""X (Twitter) adapter using local SocialCrabs Playwright browser instances."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly, ThreadTurn
from ..standard import NotMeStandard
from .base import BaseChannelAdapter

log = logging.getLogger(__name__)


class SocialCrabsXAdapter(BaseChannelAdapter):
    """Reads mentions/replies + DMs and sends text-only replies/blocks via SocialCrabs HTTP API."""

    def _base_url(self) -> str:
        return str(self.account.settings.get("base_url") or "http://127.0.0.1:3847").rstrip("/")

    def _api_key(self) -> str:
        env_var = str(self.account.settings.get("api_key_env") or "SOCIALCRABS_API_KEY")
        return os.environ.get(env_var, "").strip()

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        key = self._api_key()
        if key:
            headers["x-api-key"] = key
        return headers

    def poll(self) -> list[InboundMessage]:
        self._clear_error()
        own_handle = self.account.handle.lstrip("@").lower()
        messages: list[InboundMessage] = []

        with httpx.Client(timeout=45.0) as client:
            # 1. Public mentions & replies
            try:
                resp = client.get(f"{self._base_url()}/api/twitter/mentions", headers=self._headers())
                if resp.status_code == 200:
                    payload = resp.json()
                    for item in payload.get("items") or payload.get("data") or []:
                        author = str(item.get("authorHandle") or item.get("username") or "").lstrip("@")
                        if own_handle and author.lower() == own_handle:
                            continue
                        ext_id = str(item.get("id") or item.get("url") or "").strip()
                        text = str(item.get("text") or "").strip()
                        if not ext_id or not text or self.db.item_exists(self.account.id, ext_id):
                            continue
                        messages.append(
                            InboundMessage(
                                account_id=self.account.id,
                                account_name=self.account.name,
                                account_group=self.account.group,
                                platform=self.account.platform,
                                tier=ChannelTier.TIER_2_READ,
                                kind=MessageKind.COMMENT,
                                external_id=ext_id,
                                thread_id=str(item.get("threadId") or ext_id),
                                author_id=author or ext_id,
                                author_handle=author,
                                author_name=str(item.get("authorName") or author),
                                text=text,
                                parent_post_url=str(item.get("parentUrl") or ""),
                                parent_post_text=str(item.get("parentText") or ""),
                                permalink=str(item.get("url") or ""),
                                timestamp=str(item.get("timestamp") or ""),
                                meta={"tweet_url": str(item.get("url") or "")},
                            )
                        )
                else:
                    self._record_error(f"SocialCrabs X mentions HTTP {resp.status_code}")
            except Exception as exc:
                self._record_error(f"SocialCrabs X mentions poll failed: {exc}")
                log.warning("SocialCrabs X mentions poll failed (%s): %s", self.account.id, exc)

            # 2. X Direct Messages (non-E2EE Tier 2)
            if self.account.settings.get("poll_dms", True):
                try:
                    resp = client.get(f"{self._base_url()}/api/twitter/dms", headers=self._headers())
                    if resp.status_code == 200:
                        payload = resp.json()
                        for item in payload.get("items") or payload.get("data") or []:
                            author = str(item.get("authorHandle") or item.get("username") or "").lstrip("@")
                            if own_handle and author.lower() == own_handle:
                                continue
                            ext_id = str(item.get("id") or "").strip()
                            text = str(item.get("text") or "").strip()
                            if not ext_id or not text or self.db.item_exists(self.account.id, ext_id):
                                continue
                            history = [
                                ThreadTurn(
                                    sender=str(h.get("sender") or ""),
                                    text=str(h.get("text") or ""),
                                    is_from_owner=bool(h.get("isFromMe")),
                                    timestamp=str(h.get("timestamp") or ""),
                                )
                                for h in (item.get("history") or [])
                            ]
                            messages.append(
                                InboundMessage(
                                    account_id=self.account.id,
                                    account_name=self.account.name,
                                    account_group=self.account.group,
                                    platform=self.account.platform,
                                    tier=ChannelTier.TIER_2_READ,
                                    kind=MessageKind.DM,
                                    external_id=ext_id,
                                    thread_id=str(item.get("threadId") or item.get("threadUrl") or author),
                                    author_id=author or ext_id,
                                    author_handle=author,
                                    author_name=str(item.get("authorName") or author),
                                    text=text,
                                    permalink=str(item.get("threadUrl") or "https://x.com/messages"),
                                    timestamp=str(item.get("timestamp") or ""),
                                    thread_history=history,
                                    meta={
                                        "thread_url": str(item.get("threadUrl") or ""),
                                        "username": author,
                                    },
                                )
                            )
                    else:
                        self._record_error(f"SocialCrabs X DMs HTTP {resp.status_code}")
                except Exception as exc:
                    self._record_error(f"SocialCrabs X DMs poll failed: {exc}")
                    log.warning("SocialCrabs X DMs poll failed (%s): %s", self.account.id, exc)

        return messages

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        try:
            with httpx.Client(timeout=60.0) as client:
                if msg.kind == MessageKind.DM:
                    body = {
                        "username": msg.meta.get("username") or msg.author_handle,
                        "threadUrl": msg.meta.get("thread_url") or "",
                        "message": payload.text,
                        "text": payload.text,
                    }
                    resp = client.post(f"{self._base_url()}/api/twitter/dm", headers=self._headers(), json=body)
                else:
                    tweet_url = msg.meta.get("tweet_url") or msg.permalink
                    if not tweet_url:
                        return False
                    body = {
                        "url": tweet_url,
                        "tweetUrl": tweet_url,
                        "text": payload.text,
                        "comment": payload.text,
                    }
                    resp = client.post(f"{self._base_url()}/api/twitter/reply", headers=self._headers(), json=body)
                resp.raise_for_status()
                res_json = resp.json()
                return bool(res_json.get("success", True))
        except Exception as exc:
            log.warning("SocialCrabs X reply failed (%s): %s", self.account.id, exc)
            return False

    def block_user(self, msg: InboundMessage) -> bool:
        username = (msg.author_handle or msg.meta.get("username") or "").lstrip("@")
        if not username:
            return False
        try:
            with httpx.Client(timeout=45.0) as client:
                resp = client.post(
                    f"{self._base_url()}/api/twitter/block",
                    headers=self._headers(),
                    json={"username": username},
                )
                resp.raise_for_status()
                return bool(resp.json().get("success", True))
        except Exception as exc:
            log.warning("SocialCrabs X block failed (%s -> @%s): %s", self.account.id, username, exc)
            return False

    def health(self) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=5.0) as client:
                r = client.get(f"{self._base_url()}/health")
                return {
                    "account_id": self.account.id,
                    "platform": self.account.platform,
                    "ok": r.status_code == 200,
                    "endpoint": self._base_url(),
                }
        except Exception as exc:
            return {
                "account_id": self.account.id,
                "platform": self.account.platform,
                "ok": False,
                "detail": str(exc),
            }
