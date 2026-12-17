"""WordPress comments adapter for any self-hosted or remote WordPress site.

Supports two clean backends:
1. `rest_api` (default for open-source remote sites): WordPress REST API with Application Password.
2. `wp_cli` (zero exposed REST credentials for self-hosted servers via a least-privilege wrapper).
"""

from __future__ import annotations

import base64
import json
import logging
import os
import subprocess
import unicodedata
from typing import Any

import httpx

from ..config import AccountConfig
from ..db import NotMeDB
from ..knowledge.indexer import strip_html
from ..models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly
from ..standard import NotMeStandard
from .base import BaseChannelAdapter

log = logging.getLogger(__name__)


class WordPressCommentsAdapter(BaseChannelAdapter):
    """Monitors approved & pending WordPress comments, replies text-only, and blocks abusers."""

    def _mode(self) -> str:
        return str(self.account.settings.get("mode") or "rest_api").strip().lower()

    def _base_url(self) -> str:
        return str(self.account.settings.get("base_url") or "").rstrip("/")

    @staticmethod
    def _fold(value: str) -> str:
        nfkd = unicodedata.normalize("NFKD", (value or "").strip())
        return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).casefold()

    def _own_authors(self) -> set[str]:
        raw = self.account.settings.get("own_authors") or []
        return {self._fold(str(a)) for a in raw if str(a).strip()}

    def _rest_headers(self) -> dict[str, str]:
        user = os.environ.get(str(self.account.settings.get("wp_user_env") or "WP_USER"), "").strip()
        pw = os.environ.get(str(self.account.settings.get("wp_password_env") or "WP_APP_PASSWORD"), "").strip()
        headers = {"Content-Type": "application/json"}
        if user and pw:
            tok = base64.b64encode(f"{user}:{pw}".encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {tok}"
        return headers

    def _wrapper_cmd(self) -> list[str]:
        wrapper = str(self.account.settings.get("wp_cli_wrapper") or "/usr/local/bin/notme-wp-comments")
        run_as = str(self.account.settings.get("run_as_user") or "").strip()
        if run_as:
            return ["sudo", "-n", "-u", run_as, "--", wrapper]
        return [wrapper]

    def poll(self) -> list[InboundMessage]:
        self._clear_error()
        if self._mode() == "wp_cli":
            return self._poll_wp_cli()
        return self._poll_rest_api()

    def _poll_wp_cli(self) -> list[InboundMessage]:
        try:
            proc = subprocess.run(
                self._wrapper_cmd() + ["list"],
                capture_output=True,
                text=True,
                timeout=25,
            )
            if proc.returncode != 0:
                self._record_error(f"WP CLI exit {proc.returncode}: {proc.stderr[:180]}")
                log.warning("WP CLI comments list failed (%s): %s", self.account.id, proc.stderr[:300])
                return []
            raw_items = json.loads(proc.stdout or "[]")
        except Exception as exc:
            self._record_error(f"WP CLI poll error: {exc}")
            log.warning("WP CLI comments poll error (%s): %s", self.account.id, exc)
            return []

        return self._normalize_items(raw_items)

    def _poll_rest_api(self) -> list[InboundMessage]:
        base = self._base_url()
        if not base:
            self._record_error("Missing WordPress base_url")
            return []
        headers = self._rest_headers()
        statuses = "hold,approve" if "Authorization" in headers else "approve"
        try:
            with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                resp = client.get(
                    f"{base}/wp-json/wp/v2/comments",
                    headers=headers,
                    params={"per_page": 30, "status": statuses, "orderby": "date", "order": "desc"},
                )
                resp.raise_for_status()
                items = resp.json()
        except Exception as exc:
            self._record_error(f"WP REST poll failed: {exc}")
            log.warning("WP REST comments poll failed (%s): %s", self.account.id, exc)
            return []

        normalized_input = []
        for it in items if isinstance(items, list) else []:
            normalized_input.append(
                {
                    "id": str(it.get("id") or ""),
                    "post_id": str(it.get("post") or ""),
                    "parent_id": str(it.get("parent") or "0"),
                    "author_name": str(it.get("author_name") or "Blog Reader"),
                    "author_email": str(it.get("author_email") or ""),
                    "text": strip_html((it.get("content") or {}).get("rendered", "")),
                    "permalink": str(it.get("link") or ""),
                    "post_title": "",
                    "post_url": "",
                    "timestamp": str(it.get("date_gmt") or it.get("date") or ""),
                    "status": str(it.get("status") or ""),
                }
            )
        return self._normalize_items(normalized_input)

    def _normalize_items(self, raw_items: list[dict[str, Any]]) -> list[InboundMessage]:
        own = self._own_authors()
        messages: list[InboundMessage] = []
        for it in raw_items:
            cid = str(it.get("id") or "").strip()
            text = strip_html(str(it.get("text") or "")).strip()
            if not cid or not text:
                continue
            author_name = str(it.get("author_name") or "Blog Reader").strip()
            author_email = str(it.get("author_email") or "").strip().lower()
            if (self._fold(author_name) in own) or (author_email and self._fold(author_email) in own):
                continue
            ext_id = f"wp-cmt-{cid}"
            if self.db.item_exists(self.account.id, ext_id):
                continue

            post_id = str(it.get("post_id") or "")
            parent_id = str(it.get("parent_id") or "0")
            thread_id = f"post:{post_id}:parent:{parent_id if parent_id != '0' else cid}"
            messages.append(
                InboundMessage(
                    account_id=self.account.id,
                    account_name=self.account.name,
                    account_group=self.account.group,
                    platform=self.account.platform,
                    tier=ChannelTier.TIER_2_READ,
                    kind=MessageKind.COMMENT,
                    external_id=ext_id,
                    thread_id=thread_id,
                    author_id=author_email or author_name or ext_id,
                    author_handle=author_name,
                    author_name=author_name,
                    text=text,
                    parent_post_id=post_id,
                    parent_post_text=str(it.get("post_title") or ""),
                    parent_post_url=str(it.get("post_url") or ""),
                    permalink=str(it.get("permalink") or it.get("post_url") or self._base_url()),
                    timestamp=str(it.get("timestamp") or ""),
                    meta={
                        "comment_id": cid,
                        "post_id": post_id,
                        "wp_status": str(it.get("status") or ""),
                    },
                )
            )
        return messages

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        cid = str(msg.meta.get("comment_id") or "").strip()
        post_id = str(msg.meta.get("post_id") or msg.parent_post_id or "").strip()
        if not cid or not post_id or not cid.isdigit() or not post_id.isdigit():
            return False

        if self._mode() == "wp_cli":
            try:
                proc = subprocess.run(
                    self._wrapper_cmd() + ["reply", cid, post_id],
                    input=payload.text,
                    capture_output=True,
                    text=True,
                    timeout=25,
                )
                return proc.returncode == 0
            except Exception as exc:
                log.warning("WP CLI reply failed (%s): %s", cid, exc)
                return False

        base = self._base_url()
        if not base:
            return False
        try:
            with httpx.Client(timeout=20.0) as client:
                headers = self._rest_headers()
                # Approve pending parent comment first when replying
                if msg.meta.get("wp_status") in ("hold", "0"):
                    client.post(f"{base}/wp-json/wp/v2/comments/{cid}", headers=headers, json={"status": "approve"})
                resp = client.post(
                    f"{base}/wp-json/wp/v2/comments",
                    headers=headers,
                    json={"post": int(post_id), "parent": int(cid), "content": payload.text},
                )
                resp.raise_for_status()
                return True
        except Exception as exc:
            log.warning("WP REST reply failed (%s): %s", cid, exc)
            return False

    def block_user(self, msg: InboundMessage) -> bool:
        cid = str(msg.meta.get("comment_id") or "").strip()
        if not cid or not cid.isdigit():
            return False

        if self._mode() == "wp_cli":
            try:
                proc = subprocess.run(
                    self._wrapper_cmd() + ["block", cid],
                    capture_output=True,
                    text=True,
                    timeout=25,
                )
                return proc.returncode == 0
            except Exception as exc:
                log.warning("WP CLI block failed (%s): %s", cid, exc)
                return False

        base = self._base_url()
        if not base:
            return False
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    f"{base}/wp-json/wp/v2/comments/{cid}",
                    headers=self._rest_headers(),
                    json={"status": "spam"},
                )
                resp.raise_for_status()
                return True
        except Exception as exc:
            log.warning("WP REST spam/block failed (%s): %s", cid, exc)
            return False

    def health(self) -> dict[str, Any]:
        return {
            "account_id": self.account.id,
            "platform": self.account.platform,
            "ok": True,
            "mode": self._mode(),
            "site": self._base_url() or "local-wp-cli",
        }
