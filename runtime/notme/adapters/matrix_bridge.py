"""Matrix / mautrix-meta adapter for Personal Facebook Messenger & Instagram DMs.

Communicates with a local-only Matrix homeserver (e.g. Conduit on 127.0.0.1:6167)
running mautrix-meta via standard Matrix Client-Server API over httpx.
Strictly sends `msgtype: "m.text"` (structural `no-media` guardrail).
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
import unicodedata
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly, ThreadTurn
from ..standard import NotMeStandard
from .base import BaseChannelAdapter

log = logging.getLogger(__name__)

_INVITE_ONLY_SYNC_FILTER = json.dumps(
    {
        "presence": {"types": []},
        "account_data": {"types": []},
        "room": {
            "account_data": {"types": []},
            "ephemeral": {"types": []},
            "state": {"types": []},
            "timeline": {"limit": 0},
            "include_leave": False,
        },
    },
    separators=(",", ":"),
)


def _fold_name(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").strip())
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return " ".join(stripped.lower().split())


class MatrixBridgeAdapter(BaseChannelAdapter):
    """Polls and replies to bridged non-E2EE DMs (FB Messenger + IG DM via mautrix-meta)."""

    def __init__(self, account: AccountConfig, db: NotMeDB, standard: NotMeStandard) -> None:
        super().__init__(account, db, standard)
        self._profile_cache: dict[str, str] = {}

    def _homeserver(self) -> str:
        return str(self.account.settings.get("homeserver_url") or "http://127.0.0.1:6167").rstrip("/")

    def _access_token(self) -> str:
        env_var = str(self.account.settings.get("access_token_env") or "MATRIX_ACCESS_TOKEN")
        return os.environ.get(env_var, "").strip()

    def _own_user_id(self) -> str:
        return str(self.account.settings.get("user_id") or "").strip()

    def _ignore_senders(self) -> set[str]:
        ignored = {s.strip().lower() for s in self.account.settings.get("ignore_senders", []) if s and str(s).strip()}
        own = self._own_user_id().lower()
        if own:
            ignored.add(own)
        return ignored

    def _owner_names_folded(self) -> set[str]:
        raw = self.account.settings.get("owner_names") or []
        if isinstance(raw, str):
            raw = [raw]
        single = str(self.account.settings.get("owner_name") or "").strip()
        if single:
            raw = [*raw, single]
        return {_fold_name(str(x)) for x in raw if str(x).strip()}

    def _is_owner_sender(
        self,
        sender: str,
        display_name: str,
        ignored_lower: set[str],
        owner_names_folded: set[str],
    ) -> bool:
        s_low = (sender or "").strip().lower()
        if not s_low:
            return False
        if s_low in ignored_lower:
            return True
        if (
            s_low.startswith("@metabot:")
            or s_low.startswith("@instagrambot:")
            or s_low.startswith("@conduit:")
            or s_low.startswith("@tuwunel:")
        ):
            return True
        if owner_names_folded and display_name and _fold_name(display_name) in owner_names_folded:
            return True
        return False

    def _resolve_display_name(
        self,
        client: httpx.Client,
        sender: str,
        member_names: dict[str, str],
    ) -> str:
        if sender in member_names and member_names[sender] and member_names[sender] != sender:
            self._profile_cache[sender] = member_names[sender]
            return member_names[sender]
        cached = self._profile_cache.get(sender)
        if cached:
            return cached
        state_key = f"matrix_profile:{sender}"
        db_cached = self.db.get_state(state_key, "")
        if db_cached:
            self._profile_cache[sender] = db_cached
            return db_cached
        try:
            r = client.get(
                f"{self._homeserver()}/_matrix/client/v3/profile/{quote(sender, safe='')}/displayname",
                headers=self._headers(),
            )
            if r.status_code == 200:
                dname = str((r.json() or {}).get("displayname") or "").strip()
                if dname:
                    self._profile_cache[sender] = dname
                    self.db.set_state(state_key, dname)
                    return dname
        except Exception:
            pass
        return member_names.get(sender) or sender

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._access_token()}",
            "Content-Type": "application/json",
        }

    def poll(self) -> list[InboundMessage]:
        self._clear_error()
        token = self._access_token()
        if not token:
            self._record_error("Missing MATRIX_ACCESS_TOKEN")
            log.debug("MatrixBridgeAdapter %s skipped: MATRIX_ACCESS_TOKEN not configured", self.account.id)
            return []

        cursor_key = f"matrix_since:{self.account.id}"
        since = self.db.get_state(cursor_key, "")
        params: dict[str, str] = {"timeout": "0"}
        if since:
            params["since"] = since

        ignored = self._ignore_senders()
        owner_names_folded = self._owner_names_folded()
        messages: list[InboundMessage] = []

        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.get(
                    f"{self._homeserver()}/_matrix/client/v3/sync",
                    headers=self._headers(),
                    params=params,
                )
                resp.raise_for_status()
                data = resp.json()

                next_batch = str(data.get("next_batch") or "")

                # Auto-join invited rooms from local bridge ghosts (e.g. mautrix-meta Messenger & IG portals)
                # Bounded per poll cycle so large initial backlogs join smoothly without stalling.
                max_joins_per_poll = max(1, int(self.account.settings.get("max_auto_joins_per_poll", 50)))
                invited_rooms = (data.get("rooms") or {}).get("invite") or {}
                joined_ids: set[str] = set()
                more_invites_key = f"matrix_invites_more:{self.account.id}"
                sweep_at_key = f"matrix_invite_sweep_at:{self.account.id}"

                if invited_rooms:
                    joined_now = self._join_invited_rooms(client, list(invited_rooms.keys()), max_joins_per_poll, joined_ids)
                    if joined_now:
                        log.info("MatrixBridgeAdapter %s auto-joined %d portal room(s)", self.account.id, joined_now)
                    if len(invited_rooms) > max_joins_per_poll:
                        self.db.set_state(more_invites_key, "1")

                # Incremental /sync?since=... only delivers NEW invites created after `since`.
                # Periodically (or while draining a large backlog > max_joins_per_poll), run a
                # lightweight invite-only sync without `since` so earlier invites are never stranded.
                if since:
                    self._maybe_sweep_pending_invites(
                        client,
                        max_joins_per_poll=max_joins_per_poll,
                        already_joined=joined_ids,
                        more_invites_key=more_invites_key,
                        sweep_at_key=sweep_at_key,
                    )

                # Skip old historical backlog (>24h) on initial sync OR newly joined bridge portals
                cutoff_ms = int((datetime.now(timezone.utc).timestamp() - 86400) * 1000)
                rooms = (data.get("rooms") or {}).get("join") or {}
                for room_id, room_data in rooms.items():
                    # Skip bridge management rooms and Tuwunel/Conduit admin rooms
                    room_name = ""
                    member_names: dict[str, str] = {}
                    for ev in (room_data.get("state") or {}).get("events") or []:
                        ev_type = ev.get("type")
                        if ev_type == "m.room.name":
                            room_name = str((ev.get("content") or {}).get("name") or "")
                        elif ev_type == "m.room.member":
                            uid = str(ev.get("state_key") or "")
                            dname = str((ev.get("content") or {}).get("displayname") or uid)
                            member_names[uid] = dname

                    low_room = room_name.lower()
                    if ("bot" in low_room and "mautrix" in low_room) or "admin room" in low_room:
                        continue
                    if any(u.startswith("@conduit:") or u.startswith("@tuwunel:") for u in member_names):
                        continue

                    timeline_events = (room_data.get("timeline") or {}).get("events") or []
                    history: list[ThreadTurn] = []
                    # Track only trailing peer messages AFTER the last owner reply in this room batch.
                    # If the owner already replied in a live chat, prior messages do NOT need an AI reply!
                    pending_peer: list[dict[str, Any]] = []

                    for ev in timeline_events:
                        if ev.get("type") != "m.room.message":
                            continue
                        content = ev.get("content") or {}
                        if content.get("msgtype") != "m.text":
                            continue
                        # Skip Matrix message-edit replacement events (prevents '* ...[edit fallback cut]' spam)
                        rel = content.get("m.relates_to")
                        if isinstance(rel, dict) and rel.get("rel_type") == "m.replace":
                            continue

                        sender = str(ev.get("sender") or "")
                        body = str(content.get("body") or "").strip()
                        event_id = str(ev.get("event_id") or "")
                        ts_ms = int(ev.get("origin_server_ts") or 0)
                        if not body or not event_id:
                            continue

                        display_name = self._resolve_display_name(client, sender, member_names)
                        ts_iso = (
                            datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).isoformat()
                            if ts_ms
                            else ""
                        )

                        is_owner = self._is_owner_sender(sender, display_name, ignored, owner_names_folded)
                        if not is_owner and self.db.thread_has_message_text(self.account.id, room_id, body):
                            # Echo of an already-processed / already-sent message in this thread
                            history.append(
                                ThreadTurn(sender=display_name, text=body, is_from_owner=True, timestamp=ts_iso)
                            )
                            pending_peer.clear()
                            continue

                        if is_owner:
                            history.append(
                                ThreadTurn(sender=display_name, text=body, is_from_owner=True, timestamp=ts_iso)
                            )
                            # Owner already replied after anything earlier in this sync batch!
                            pending_peer.clear()
                            continue

                        # Skip historical backfill older than 24h (so initial portal sync doesn't flood old chats)
                        if ts_ms and ts_ms < cutoff_ms:
                            history.append(
                                ThreadTurn(sender=display_name, text=body, is_from_owner=False, timestamp=ts_iso)
                            )
                            continue

                        if not self.db.item_exists(self.account.id, event_id):
                            pending_peer.append(
                                {
                                    "sender": sender,
                                    "display_name": display_name,
                                    "body": body,
                                    "event_id": event_id,
                                    "ts_iso": ts_iso,
                                    "history_before": list(history[-10:]),
                                }
                            )
                        history.append(
                            ThreadTurn(sender=display_name, text=body, is_from_owner=False, timestamp=ts_iso)
                        )

                    if not pending_peer:
                        continue

                    # Combine consecutive trailing bubbles from the last peer into ONE clean InboundMessage
                    last = pending_peer[-1]
                    last_sender = last["sender"]
                    same_sender_burst = [m for m in pending_peer if m["sender"] == last_sender]
                    combined_text = "\n".join(m["body"] for m in same_sender_burst)
                    first_history = same_sender_burst[0]["history_before"]

                    # Detect IG vs FB Messenger from mautrix bridge sender mxid prefix
                    s_low = last_sender.lower()
                    tier = ChannelTier.TIER_2_READ
                    sub_platform = self.account.platform
                    if "meta_ig_" in s_low or s_low.startswith("@instagram_") or "instagram" in low_room:
                        sub_platform = "instagram_dm"
                        tier = ChannelTier.TIER_2_READ
                    elif "meta_fb_" in s_low or s_low.startswith("@facebook_") or "messenger" in low_room:
                        sub_platform = "facebook_messenger"
                        tier = ChannelTier.TIER_1_PROMISED

                    messages.append(
                        InboundMessage(
                            account_id=self.account.id,
                            account_name=self.account.name,
                            account_group=self.account.group,
                            platform=sub_platform,
                            tier=tier,
                            kind=MessageKind.DM,
                            external_id=last["event_id"],
                            thread_id=room_id,
                            author_id=last_sender,
                            author_handle=last_sender,
                            author_name=last["display_name"],
                            text=combined_text,
                            timestamp=last["ts_iso"],
                            thread_history=first_history,
                            meta={"room_id": room_id, "event_id": last["event_id"], "room_name": room_name},
                        )
                    )
        except Exception as exc:
            self._record_error(f"Matrix sync failed: {exc}")
            log.warning("Matrix sync failed for %s: %s", self.account.id, exc)
            return []

        if next_batch:
            self.db.set_state(cursor_key, next_batch)
        return messages

    def _join_invited_rooms(
        self,
        client: httpx.Client,
        room_ids: list[str],
        limit: int,
        joined_ids: set[str],
    ) -> int:
        joined_now = 0
        for inv_room_id in room_ids:
            if joined_now >= limit:
                break
            if inv_room_id in joined_ids:
                continue
            try:
                r_join = client.post(
                    f"{self._homeserver()}/_matrix/client/v3/rooms/{quote(inv_room_id, safe='')}/join",
                    headers=self._headers(),
                    json={},
                )
                if r_join.status_code < 300:
                    joined_ids.add(inv_room_id)
                    joined_now += 1
            except Exception as exc:
                log.debug("Matrix auto-join failed for %s: %s", inv_room_id, exc)
        return joined_now

    def _maybe_sweep_pending_invites(
        self,
        client: httpx.Client,
        *,
        max_joins_per_poll: int,
        already_joined: set[str],
        more_invites_key: str,
        sweep_at_key: str,
    ) -> int:
        sweep_interval = max(60, int(self.account.settings.get("invite_sweep_interval_seconds", 600)))
        has_more = self.db.get_state(more_invites_key, "") == "1"
        last_sweep_raw = self.db.get_state(sweep_at_key, "")
        now_ts = time.time()
        try:
            last_sweep = float(last_sweep_raw) if last_sweep_raw else 0.0
        except ValueError:
            last_sweep = 0.0
        if not has_more and (now_ts - last_sweep) < sweep_interval:
            return 0
        remaining_budget = max(0, max_joins_per_poll - len(already_joined))
        if remaining_budget <= 0:
            self.db.set_state(more_invites_key, "1")
            return 0
        try:
            resp = client.get(
                f"{self._homeserver()}/_matrix/client/v3/sync",
                headers=self._headers(),
                params={"timeout": "0", "filter": _INVITE_ONLY_SYNC_FILTER},
            )
            resp.raise_for_status()
            sweep_data = resp.json() or {}
        except Exception as exc:
            log.debug("Matrix invite sweep failed for %s: %s", self.account.id, exc)
            return 0
        pending = [
            rid
            for rid in ((sweep_data.get("rooms") or {}).get("invite") or {}).keys()
            if rid not in already_joined
        ]
        joined_now = self._join_invited_rooms(client, pending, remaining_budget, already_joined)
        if joined_now:
            log.info(
                "MatrixBridgeAdapter %s drained %d pending portal invite(s) (%d remaining)",
                self.account.id,
                joined_now,
                max(0, len(pending) - joined_now),
            )
        if len(pending) > joined_now:
            self.db.set_state(more_invites_key, "1")
        else:
            self.db.set_state(more_invites_key, "")
            self.db.set_state(sweep_at_key, str(int(now_ts)))
        return joined_now

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        token = self._access_token()
        room_id = str(msg.meta.get("room_id") or msg.thread_id)
        if not token or not room_id:
            return False
        txn_id = secrets.token_hex(12)
        url = (
            f"{self._homeserver()}/_matrix/client/v3/rooms/"
            f"{quote(room_id, safe='')}/send/m.room.message/{txn_id}"
        )
        # STRUCTURAL NO-MEDIA: strictly m.text only
        body = {"msgtype": "m.text", "body": payload.text}
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.put(url, headers=self._headers(), json=body)
                resp.raise_for_status()
                return True
        except Exception as exc:
            log.warning("Matrix send_reply failed (%s): %s", room_id, exc)
            return False

    def block_user(self, msg: InboundMessage) -> bool:
        """Ban/leave the bridged room & ignore user in Matrix."""
        token = self._access_token()
        room_id = str(msg.meta.get("room_id") or msg.thread_id)
        if not token or not room_id:
            return False
        try:
            with httpx.Client(timeout=20.0) as client:
                # Best-effort Matrix room ban + leave so no further messages are received
                client.post(
                    f"{self._homeserver()}/_matrix/client/v3/rooms/{quote(room_id, safe='')}/ban",
                    headers=self._headers(),
                    json={"user_id": msg.author_id, "reason": "Abusive/vulgar behavior"},
                )
                r_leave = client.post(
                    f"{self._homeserver()}/_matrix/client/v3/rooms/{quote(room_id, safe='')}/leave",
                    headers=self._headers(),
                    json={},
                )
                return r_leave.status_code < 300
        except Exception as exc:
            log.warning("Matrix block/leave failed (%s): %s", room_id, exc)
            return False

    def health(self) -> dict[str, Any]:
        token = self._access_token()
        if not token:
            return {
                "account_id": self.account.id,
                "platform": self.account.platform,
                "ok": False,
                "detail": "MATRIX_ACCESS_TOKEN not configured (pending mautrix-meta login)",
            }
        try:
            with httpx.Client(timeout=5.0) as client:
                r = client.get(f"{self._homeserver()}/_matrix/client/v3/account/whoami", headers=self._headers())
                return {
                    "account_id": self.account.id,
                    "platform": self.account.platform,
                    "ok": r.status_code == 200,
                    "whoami": r.json().get("user_id") if r.status_code == 200 else None,
                }
        except Exception as exc:
            return {
                "account_id": self.account.id,
                "platform": self.account.platform,
                "ok": False,
                "detail": str(exc),
            }
