"""Meta Graph API adapters for Facebook Pages and Instagram Business comments."""

from __future__ import annotations

import logging
import os
import unicodedata
from typing import Any

import httpx

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly, ThreadTurn
from ..standard import NotMeStandard
from .base import BaseChannelAdapter
from .postiz_loader import PostizCredentialLoader

log = logging.getLogger(__name__)
GRAPH_API_BASE = "https://graph.facebook.com/v20.0"


class _BaseMetaGraphAdapter(BaseChannelAdapter):
    def __init__(
        self,
        account: AccountConfig,
        db: NotMeDB,
        standard: NotMeStandard,
        postiz: PostizCredentialLoader | None = None,
    ) -> None:
        super().__init__(account, db, standard)
        self.postiz = postiz

    def _resolve_token_and_id(self) -> tuple[str, str]:
        token_env = str(self.account.settings.get("access_token_env") or "").strip()
        token = os.environ.get(token_env, "").strip() if token_env else ""
        internal_id = str(self.account.settings.get("page_id") or self.account.settings.get("ig_user_id") or "").strip()
        integration_id = str(self.account.settings.get("postiz_integration_id") or "").strip()
        if (not token or not internal_id) and integration_id and self.postiz:
            creds = self.postiz.get(integration_id)
            if creds:
                token = token or creds.token
                internal_id = internal_id or creds.internal_id
        return token, internal_id


class FacebookPageAdapter(_BaseMetaGraphAdapter):
    """Monitors Facebook Page post comments, replies text-only, and hides/blocks abusers."""

    def poll(self) -> list[InboundMessage]:
        self._clear_error()
        token, page_id = self._resolve_token_and_id()
        if not token or not page_id:
            self._record_error("Missing Facebook Page access token or page_id")
            log.warning("FacebookPageAdapter %s missing token or page_id", self.account.id)
            return []

        posts_limit = int(self.account.settings.get("posts_limit", 12))
        comments_limit = int(self.account.settings.get("comments_limit", 25))
        fields = (
            "id,message,permalink_url,"
            f"comments.order(reverse_chronological).limit({comments_limit})"
            "{id,message,from,created_time,permalink_url,"
            "comments.limit(10){id,message,from,created_time,permalink_url}}"
        )
        messages: list[InboundMessage] = []
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.get(
                    f"{GRAPH_API_BASE}/{page_id}/posts",
                    params={"fields": fields, "limit": posts_limit, "access_token": token},
                )
                resp.raise_for_status()
                posts = resp.json().get("data") or []
        except Exception as exc:
            self._record_error(f"FB Graph API poll failed: {exc}")
            log.warning("FB poll failed for %s: %s", self.account.id, self.last_error)
            return []

        for post in posts:
            post_id = str(post.get("id") or "")
            post_text = str(post.get("message") or "")[:1000]
            post_url = str(post.get("permalink_url") or "")
            for comment in (post.get("comments") or {}).get("data") or []:
                self._collect_comment(
                    messages,
                    page_id=page_id,
                    post_id=post_id,
                    post_text=post_text,
                    post_url=post_url,
                    comment=comment,
                    thread_id=str(comment.get("id") or post_id),
                    history=[],
                )
                # Also inspect nested replies on that comment thread
                parent_author = (comment.get("from") or {}).get("name") or "User"
                parent_is_owner = str((comment.get("from") or {}).get("id") or "") == page_id
                base_hist = [
                    ThreadTurn(
                        sender=parent_author,
                        text=str(comment.get("message") or ""),
                        is_from_owner=parent_is_owner,
                        timestamp=str(comment.get("created_time") or ""),
                    )
                ]
                for sub in (comment.get("comments") or {}).get("data") or []:
                    self._collect_comment(
                        messages,
                        page_id=page_id,
                        post_id=post_id,
                        post_text=post_text,
                        post_url=post_url,
                        comment=sub,
                        thread_id=str(comment.get("id") or post_id),
                        history=list(base_hist),
                    )
                    base_hist.append(
                        ThreadTurn(
                            sender=(sub.get("from") or {}).get("name") or "User",
                            text=str(sub.get("message") or ""),
                            is_from_owner=str((sub.get("from") or {}).get("id") or "") == page_id,
                            timestamp=str(sub.get("created_time") or ""),
                        )
                    )
        return messages

    def _collect_comment(
        self,
        out: list[InboundMessage],
        *,
        page_id: str,
        post_id: str,
        post_text: str,
        post_url: str,
        comment: dict[str, Any],
        thread_id: str,
        history: list[ThreadTurn],
    ) -> None:
        cid = str(comment.get("id") or "").strip()
        body = str(comment.get("message") or "").strip()
        if not cid or not body:
            return
        sender = comment.get("from") or {}
        author_id = str(sender.get("id") or f"fb-anon-{cid}")
        author_name = str(sender.get("name") or "Facebook User")
        own_ids = {page_id} | {str(x).strip() for x in (self.account.settings.get("own_author_ids") or []) if str(x).strip()}
        own_names = {
            "".join(ch for ch in unicodedata.normalize("NFKD", str(x).strip()) if not unicodedata.combining(ch)).lower()
            for x in (self.account.settings.get("owner_names") or [])
            if str(x).strip()
        }
        folded_author = "".join(
            ch for ch in unicodedata.normalize("NFKD", author_name.strip()) if not unicodedata.combining(ch)
        ).lower()
        if author_id in own_ids or (own_names and folded_author in own_names):
            return  # Never reply to our own page or personal comments
        if self.db.item_exists(self.account.id, cid):
            return
        out.append(
            InboundMessage(
                account_id=self.account.id,
                account_name=self.account.name,
                account_group=self.account.group,
                platform=self.account.platform,
                tier=ChannelTier.TIER_2_READ,
                kind=MessageKind.COMMENT,
                external_id=cid,
                thread_id=thread_id,
                author_id=author_id,
                author_handle=author_name,
                author_name=author_name,
                text=body,
                parent_post_id=post_id,
                parent_post_text=post_text,
                parent_post_url=post_url,
                permalink=str(comment.get("permalink_url") or post_url),
                timestamp=str(comment.get("created_time") or ""),
                thread_history=history,
                meta={"comment_id": cid, "page_id": page_id},
            )
        )

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        token, _ = self._resolve_token_and_id()
        if not token:
            return False
        comment_id = msg.meta.get("comment_id") or msg.external_id
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    f"{GRAPH_API_BASE}/{comment_id}/comments",
                    data={"message": payload.text, "access_token": token},
                )
                resp.raise_for_status()
                return True
        except Exception as exc:
            log.warning("FB reply failed (%s -> %s): %s", self.account.id, comment_id, exc)
            return False

    def block_user(self, msg: InboundMessage) -> bool:
        token, page_id = self._resolve_token_and_id()
        if not token or not page_id:
            return False
        comment_id = msg.meta.get("comment_id") or msg.external_id
        hidden_ok = False
        blocked_ok = False
        with httpx.Client(timeout=20.0) as client:
            try:
                r1 = client.post(
                    f"{GRAPH_API_BASE}/{comment_id}",
                    data={"is_hidden": "true", "access_token": token},
                )
                hidden_ok = r1.status_code < 300
            except Exception as exc:
                log.warning("FB hide comment failed (%s): %s", comment_id, exc)
            if msg.author_id and not msg.author_id.startswith("fb-anon-"):
                try:
                    r2 = client.post(
                        f"{GRAPH_API_BASE}/{page_id}/blocked",
                        data={"user": msg.author_id, "access_token": token},
                    )
                    blocked_ok = r2.status_code < 300
                except Exception as exc:
                    log.warning("FB page block user failed (%s): %s", msg.author_id, exc)
        return hidden_ok or blocked_ok

    def health(self) -> dict[str, Any]:
        token, page_id = self._resolve_token_and_id()
        return {
            "account_id": self.account.id,
            "platform": self.account.platform,
            "ok": bool(token and page_id),
            "page_id": page_id,
        }


class InstagramGraphAdapter(_BaseMetaGraphAdapter):
    """Monitors Instagram Business post comments, replies text-only, and hides abusive comments."""

    def poll(self) -> list[InboundMessage]:
        self._clear_error()
        token, ig_id = self._resolve_token_and_id()
        if not token or not ig_id:
            self._record_error("Missing Instagram access token or ig_user_id")
            log.warning("InstagramGraphAdapter %s missing token or ig_user_id", self.account.id)
            return []

        media_limit = int(self.account.settings.get("media_limit", 12))
        comments_limit = int(self.account.settings.get("comments_limit", 25))
        own_handle = self.account.handle.lstrip("@").lower()
        fields = (
            "id,caption,permalink,"
            f"comments.limit({comments_limit})"
            "{id,text,username,from,timestamp,replies.limit(10){id,text,username,from,timestamp}}"
        )
        messages: list[InboundMessage] = []
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.get(
                    f"{GRAPH_API_BASE}/{ig_id}/media",
                    params={"fields": fields, "limit": media_limit, "access_token": token},
                )
                resp.raise_for_status()
                media_items = resp.json().get("data") or []
        except Exception as exc:
            self._record_error(f"IG Graph API poll failed: {exc}")
            log.warning("IG poll failed for %s: %s", self.account.id, self.last_error)
            return []

        for media in media_items:
            media_id = str(media.get("id") or "")
            caption = str(media.get("caption") or "")[:1000]
            permalink = str(media.get("permalink") or "")
            for comment in (media.get("comments") or {}).get("data") or []:
                self._collect_ig_comment(
                    messages,
                    ig_id=ig_id,
                    own_handle=own_handle,
                    media_id=media_id,
                    caption=caption,
                    permalink=permalink,
                    comment=comment,
                    thread_id=str(comment.get("id") or media_id),
                    history=[],
                )
                parent_user = str(comment.get("username") or (comment.get("from") or {}).get("username") or "")
                hist = [
                    ThreadTurn(
                        sender=parent_user or "IG User",
                        text=str(comment.get("text") or ""),
                        is_from_owner=(parent_user.lower() == own_handle and bool(own_handle)),
                        timestamp=str(comment.get("timestamp") or ""),
                    )
                ]
                for rep in (comment.get("replies") or {}).get("data") or []:
                    self._collect_ig_comment(
                        messages,
                        ig_id=ig_id,
                        own_handle=own_handle,
                        media_id=media_id,
                        caption=caption,
                        permalink=permalink,
                        comment=rep,
                        thread_id=str(comment.get("id") or media_id),
                        history=list(hist),
                    )
        return messages

    def _collect_ig_comment(
        self,
        out: list[InboundMessage],
        *,
        ig_id: str,
        own_handle: str,
        media_id: str,
        caption: str,
        permalink: str,
        comment: dict[str, Any],
        thread_id: str,
        history: list[ThreadTurn],
    ) -> None:
        cid = str(comment.get("id") or "").strip()
        body = str(comment.get("text") or "").strip()
        if not cid or not body:
            return
        sender = comment.get("from") or {}
        username = str(comment.get("username") or sender.get("username") or "").lstrip("@")
        author_id = str(sender.get("id") or username or f"ig-{cid}")
        if (own_handle and username.lower() == own_handle) or author_id == ig_id:
            return
        if self.db.item_exists(self.account.id, cid):
            return
        out.append(
            InboundMessage(
                account_id=self.account.id,
                account_name=self.account.name,
                account_group=self.account.group,
                platform=self.account.platform,
                tier=ChannelTier.TIER_2_READ,
                kind=MessageKind.COMMENT,
                external_id=cid,
                thread_id=thread_id,
                author_id=author_id,
                author_handle=username,
                author_name=username or "Instagram User",
                text=body,
                parent_post_id=media_id,
                parent_post_text=caption,
                parent_post_url=permalink,
                permalink=permalink,
                timestamp=str(comment.get("timestamp") or ""),
                thread_history=history,
                meta={"comment_id": cid, "ig_id": ig_id},
            )
        )

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        token, _ = self._resolve_token_and_id()
        if not token:
            return False
        comment_id = msg.meta.get("comment_id") or msg.external_id
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    f"{GRAPH_API_BASE}/{comment_id}/replies",
                    data={"message": payload.text, "access_token": token},
                )
                resp.raise_for_status()
                return True
        except Exception as exc:
            log.warning("IG reply failed (%s -> %s): %s", self.account.id, comment_id, exc)
            return False

    def block_user(self, msg: InboundMessage) -> bool:
        # Meta IG Graph API allows hiding abusive comments (account-level IG blocking is not exposed in Graph API)
        token, _ = self._resolve_token_and_id()
        if not token:
            return False
        comment_id = msg.meta.get("comment_id") or msg.external_id
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    f"{GRAPH_API_BASE}/{comment_id}",
                    data={"hide": "true", "access_token": token},
                )
                resp.raise_for_status()
                return True
        except Exception as exc:
            log.warning("IG hide comment failed (%s): %s", comment_id, exc)
            return False

    def health(self) -> dict[str, Any]:
        token, ig_id = self._resolve_token_and_id()
        return {
            "account_id": self.account.id,
            "platform": self.account.platform,
            "ok": bool(token and ig_id),
            "ig_user_id": ig_id,
        }
