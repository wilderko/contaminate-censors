"""Adapter unit tests (Nostr crypto, Meta Graph, Matrix bridge, SocialCrabs X)."""

from __future__ import annotations

import secrets

from notme.adapters.nostr import (
    bip340_verify,
    nip04_decrypt,
    nip04_encrypt,
    privkey_to_xonly_hex,
    sign_nostr_event,
)
from notme.adapters.postiz_loader import PostizCredentialLoader


def test_nostr_schnorr_sign_and_nip04_roundtrip() -> None:
    alice_sk = secrets.token_bytes(32)
    bob_sk = secrets.token_bytes(32)
    alice_pk = privkey_to_xonly_hex(alice_sk)
    bob_pk = privkey_to_xonly_hex(bob_sk)

    ev = sign_nostr_event(alice_sk, kind=1, content="Ahoj z NOT ME!", tags=[["p", bob_pk]])
    assert ev["pubkey"] == alice_pk
    assert len(ev["id"]) == 64
    assert len(ev["sig"]) == 128
    assert bip340_verify(bytes.fromhex(ev["id"]), bytes.fromhex(alice_pk), bytes.fromhex(ev["sig"]))

    secret_msg = "Toto je testovacia NIP-04 správa s diakritikou: ľščťžýáíé!"
    ct = nip04_encrypt(alice_sk, bob_pk, secret_msg)
    assert "?iv=" in ct
    assert nip04_decrypt(bob_sk, alice_pk, ct) == secret_msg


def test_postiz_nostr_jwt_extract() -> None:
    import base64
    import json

    fake_nsec = "nsec1" + "q" * 58
    payload = base64.urlsafe_b64encode(json.dumps({"password": fake_nsec}).encode()).decode().rstrip("=")
    fake_jwt = f"eyJhbGciOiJIUzI1NiJ9.{payload}.sig"
    assert PostizCredentialLoader.extract_nostr_nsec(fake_jwt) == fake_nsec


def test_wordpress_comments_normalize_skips_own_author(db, standard) -> None:
    from notme.adapters.wordpress_comments import WordPressCommentsAdapter
    from notme.config import AccountConfig

    acc = AccountConfig(
        id="wp-blog",
        name="blog.example",
        group="personal",
        platform="wordpress_comments",
        settings={"own_authors": ["Jana", "jana@example.com"]},
    )
    ad = WordPressCommentsAdapter(acc, db, standard)
    msgs = ad._normalize_items(
        [
            {
                "id": "101",
                "post_id": "55",
                "parent_id": "0",
                "author_name": "Jana",
                "author_email": "jana@example.com",
                "text": "Moja vlastná odpoveď",
                "permalink": "https://blog.example/sk/test/#comment-101",
            },
            {
                "id": "102",
                "post_id": "55",
                "parent_id": "0",
                "author_name": "Čitateľ",
                "author_email": "reader@example.com",
                "text": "<p>Funguje ešte <b>AlphaBank</b> služba?</p>",
                "permalink": "https://blog.example/sk/test/#comment-102",
                "post_title": "AlphaBank vs BetaBank",
            },
        ]
    )
    assert len(msgs) == 1
    assert msgs[0].external_id == "wp-cmt-102"
    assert msgs[0].text == "Funguje ešte AlphaBank služba?"
    assert msgs[0].parent_post_text == "AlphaBank vs BetaBank"


def test_llm_router_diem_failover_and_cooldown(db) -> None:
    from notme.config import LLMSettings
    from notme.llm.base import BaseLLMProvider, LLMError, LLMResponse
    from notme.llm.router import LLMRouter

    class FailingVenice(BaseLLMProvider):
        name = "venice-gemini-neon"
        model = "gemini-4-neon"
        calls = 0
        fail = True

        def is_available(self) -> bool:
            return True

        def complete_json(self, system_prompt, user_prompt, *, temperature=0.3, max_tokens=1600):
            self.calls += 1
            if self.fail:
                raise LLMError("Provider venice-gemini-neon request failed: 402 Insufficient DIEM balance")
            return LLMResponse(content="{}", provider=self.name, model=self.model, parsed={"ok": True})

    class HealthyOllama(BaseLLMProvider):
        name = "ollama-cloud"
        model = "deepseek-v4-pro:0813"
        calls = 0

        def is_available(self) -> bool:
            return True

        def complete_json(self, system_prompt, user_prompt, *, temperature=0.3, max_tokens=1600):
            self.calls += 1
            return LLMResponse(content="{}", provider=self.name, model=self.model, parsed={"ok": True})

    alerts: list[tuple[str, str, str, str]] = []
    router = LLMRouter(LLMSettings(), db, on_failover=lambda a, b, c, d: alerts.append((a, b, c, d)))
    p1, p2 = FailingVenice(), HealthyOllama()
    router.providers = [p1, p2]

    # 1. DIEM exhausted -> falls over to Ollama AND notifies operator ONCE
    r1 = router.complete_json("sys", "usr")
    assert r1.provider == "ollama-cloud"
    assert p1.calls == 1 and p2.calls == 1
    assert len(alerts) == 1
    assert "venice-gemini-neon" in alerts[0][0]
    assert "ollama-cloud" in alerts[0][1]

    # 2. Subsequent call skips cooled-down Venice AND does NOT spam another alert
    r2 = router.complete_json("sys", "usr2")
    assert r2.provider == "ollama-cloud"
    assert p1.calls == 1 and p2.calls == 2
    assert len(alerts) == 1

    # 3. After cooldown expires & Venice recovers, failover state resets cleanly
    router._cooldown_until.clear()
    p1.fail = False
    r3 = router.complete_json("sys", "usr3")
    assert r3.provider == "venice-gemini-neon"
    assert db.get_state("llm_failover_active:venice-gemini-neon") == ""

    # 4. If DIEM runs out again on a future day, operator IS notified again
    p1.fail = True
    r4 = router.complete_json("sys", "usr4")
    assert r4.provider == "ollama-cloud"
    assert len(alerts) == 2


def test_matrix_adapter_auto_joins_invites_and_skips_old_backfill(monkeypatch, db, standard) -> None:
    import time
    from notme.adapters.matrix_bridge import MatrixBridgeAdapter
    from notme.config import AccountConfig

    monkeypatch.setenv("MATRIX_ACCESS_TOKEN", "test-tok")
    acc = AccountConfig(
        id="matrix-meta",
        name="Messenger & IG DM",
        group="personal",
        platform="matrix_meta",
        settings={"homeserver_url": "http://127.0.0.1:6167", "user_id": "@notme:notme.local"},
    )
    ad = MatrixBridgeAdapter(acc, db, standard)

    now_ms = int(time.time() * 1000)
    old_ms = now_ms - 86400 * 5 * 1000
    joined_urls: list[str] = []

    class FakeResp:
        def __init__(self, status_code=200, data=None):
            self.status_code = status_code
            self._data = data or {}

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, **kw):
            return FakeResp(
                200,
                {
                    "next_batch": "s42",
                    "rooms": {
                        "invite": {"!newportal:notme.local": {}},
                        "join": {
                            "!portal1:notme.local": {
                                "state": {
                                    "events": [
                                        {"type": "m.room.name", "content": {"name": "Alice"}},
                                        {"type": "m.room.member", "state_key": "@meta_fb_123:notme.local", "content": {"displayname": "Alice"}},
                                    ]
                                },
                                "timeline": {
                                    "events": [
                                        {
                                            "type": "m.room.message",
                                            "event_id": "$old1",
                                            "sender": "@meta_fb_123:notme.local",
                                            "origin_server_ts": old_ms,
                                            "content": {"msgtype": "m.text", "body": "Old message from 5 days ago"},
                                        },
                                        {
                                            "type": "m.room.message",
                                            "event_id": "$new1",
                                            "sender": "@meta_fb_123:notme.local",
                                            "origin_server_ts": now_ms,
                                            "content": {"msgtype": "m.text", "body": "Fresh Messenger DM"},
                                        },
                                    ]
                                },
                            }
                        },
                    },
                },
            )

        def post(self, url, **kw):
            joined_urls.append(url)
            return FakeResp(200, {"room_id": "!newportal:notme.local"})

    monkeypatch.setattr("notme.adapters.matrix_bridge.httpx.Client", FakeClient)
    msgs = ad.poll()
    assert len(joined_urls) == 1
    assert "%21newportal%3Anotme.local/join" in joined_urls[0]
    assert len(msgs) == 1
    assert msgs[0].external_id == "$new1"
    assert msgs[0].text == "Fresh Messenger DM"
    assert msgs[0].platform == "facebook_messenger"


def test_matrix_adapter_ignores_own_ghost_mxid_owner_displayname_live_replies_and_edits(
    monkeypatch, db, standard
) -> None:
    import time
    from notme.adapters.matrix_bridge import MatrixBridgeAdapter
    from notme.config import AccountConfig

    monkeypatch.setenv("MATRIX_ACCESS_TOKEN", "test-tok")
    acc = AccountConfig(
        id="matrix-meta",
        name="Messenger & IG DM",
        group="personal",
        platform="matrix_meta",
        settings={
            "homeserver_url": "http://127.0.0.1:6167",
            "user_id": "@notme:notme.local",
            "ignore_senders": [
                "@metabot:notme.local",
                "@facebook_99999:notme.local",
            ],
            "owner_names": ["Jana Nováková"],
        },
    )
    ad = MatrixBridgeAdapter(acc, db, standard)
    now_ms = int(time.time() * 1000)

    class FakeResp:
        def __init__(self, status_code=200, data=None):
            self.status_code = status_code
            self._data = data or {}

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    profiles = {
        "@facebook_99999:notme.local": {"displayname": "Jana Novakova"},
        "@meta_ig_88888:notme.local": {"displayname": "Jana Novakova"},
        "@facebook_11111:notme.local": {"displayname": "Peter Kováč"},
        "@meta_ig_22222:notme.local": {"displayname": "Mária Test"},
    }

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, **kw):
            if "/profile/" in url:
                from urllib.parse import unquote
                uid = unquote(url.split("/profile/", 1)[1].split("/displayname", 1)[0])
                if uid in profiles:
                    return FakeResp(200, profiles[uid])
                return FakeResp(404, {})
            return FakeResp(
                200,
                {
                    "next_batch": "s99",
                    "rooms": {
                        "join": {
                            # Room 1: Live Messenger chat where owner ALREADY replied last via FB ghost MXID -> MUST emit 0!
                            "!room_answered:notme.local": {
                                "state": {"events": []},
                                "timeline": {
                                    "events": [
                                        {
                                            "type": "m.room.message",
                                            "event_id": "$p1",
                                            "sender": "@facebook_11111:notme.local",
                                            "origin_server_ts": now_ms - 5000,
                                            "content": {"msgtype": "m.text", "body": "Ahoj, kedy vyjde nová verzia?"},
                                        },
                                        {
                                            "type": "m.room.message",
                                            "event_id": "$o1",
                                            "sender": "@facebook_99999:notme.local",
                                            "origin_server_ts": now_ms - 1000,
                                            "content": {"msgtype": "m.text", "body": "Stahuj novu verziu!"},
                                        },
                                    ]
                                },
                            },
                            # Room 2: Owner sent IG DM from UNLISTED IG ghost MXID whose displayname is "Jana Novakova" -> MUST emit 0!
                            "!room_ig_self:notme.local": {
                                "state": {"events": []},
                                "timeline": {
                                    "events": [
                                        {
                                            "type": "m.room.message",
                                            "event_id": "$o_ig",
                                            "sender": "@meta_ig_88888:notme.local",
                                            "origin_server_ts": now_ms,
                                            "content": {"msgtype": "m.text", "body": "Moja vlastná IG správa"},
                                        }
                                    ]
                                },
                            },
                            # Room 3: Peer sends 2 consecutive bubbles + 1 m.replace edit -> MUST emit ONE combined message with real name!
                            "!room_peer_ig:notme.local": {
                                "state": {"events": []},
                                "timeline": {
                                    "events": [
                                        {
                                            "type": "m.room.message",
                                            "event_id": "$m1",
                                            "sender": "@meta_ig_22222:notme.local",
                                            "origin_server_ts": now_ms - 3000,
                                            "content": {"msgtype": "m.text", "body": "Ahoj"},
                                        },
                                        {
                                            "type": "m.room.message",
                                            "event_id": "$m1_edit",
                                            "sender": "@meta_ig_22222:notme.local",
                                            "origin_server_ts": now_ms - 2500,
                                            "content": {
                                                "msgtype": "m.text",
                                                "body": "* Ahoj!",
                                                "m.relates_to": {"rel_type": "m.replace", "event_id": "$m1"},
                                            },
                                        },
                                        {
                                            "type": "m.room.message",
                                            "event_id": "$m2",
                                            "sender": "@meta_ig_22222:notme.local",
                                            "origin_server_ts": now_ms - 1000,
                                            "content": {"msgtype": "m.text", "body": "Mám otázku k rezidencii."},
                                        },
                                    ]
                                },
                            },
                        }
                    },
                },
            )

    monkeypatch.setattr("notme.adapters.matrix_bridge.httpx.Client", FakeClient)
    msgs = ad.poll()
    assert len(msgs) == 1
    assert msgs[0].external_id == "$m2"
    assert msgs[0].author_name == "Mária Test"
    assert msgs[0].platform == "instagram_dm"
    assert msgs[0].text == "Ahoj\nMám otázku k rezidencii."


def test_matrix_adapter_drains_large_pending_invite_backlog(monkeypatch, db, standard) -> None:
    from notme.adapters.matrix_bridge import MatrixBridgeAdapter
    from notme.config import AccountConfig

    monkeypatch.setenv("MATRIX_ACCESS_TOKEN", "test-tok")
    acc = AccountConfig(
        id="matrix-meta",
        name="Messenger & IG DM",
        group="personal",
        platform="matrix_meta",
        settings={
            "homeserver_url": "http://127.0.0.1:6167",
            "user_id": "@notme:notme.local",
            "max_auto_joins_per_poll": 2,
        },
    )
    ad = MatrixBridgeAdapter(acc, db, standard)

    pending_invites = {f"!room{i}:notme.local": {} for i in range(5)}
    joined: list[str] = []

    class FakeResp:
        def __init__(self, status_code=200, data=None):
            self.status_code = status_code
            self._data = data or {}

        def raise_for_status(self):
            pass

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None, **kw):
            params = params or {}
            if "since" in params:
                # Incremental sync omits previously pending invites!
                return FakeResp(200, {"next_batch": "s2", "rooms": {"invite": {}, "join": {}}})
            # Initial sync or invite-only sweep returns all remaining unjoined invites
            return FakeResp(200, {"next_batch": "s1", "rooms": {"invite": dict(pending_invites), "join": {}}})

        def post(self, url, **kw):
            from urllib.parse import unquote
            rid = unquote(url.split("/rooms/", 1)[1].split("/join", 1)[0])
            pending_invites.pop(rid, None)
            joined.append(rid)
            return FakeResp(200, {"room_id": rid})

    monkeypatch.setattr("notme.adapters.matrix_bridge.httpx.Client", FakeClient)

    # Poll 1 (initial): joins 2, marks more pending
    ad.poll()
    assert len(joined) == 2
    assert len(pending_invites) == 3

    # Poll 2 (incremental with `since`): invite sweep drains 2 more
    ad.poll()
    assert len(joined) == 4
    assert len(pending_invites) == 1

    # Poll 3 (incremental with `since`): invite sweep drains final 1 and clears backlog flag
    ad.poll()
    assert len(joined) == 5
    assert len(pending_invites) == 0
    assert db.get_state("matrix_invites_more:matrix-meta", "") == ""


def test_x_cookie_api_parses_mentions_and_dms(monkeypatch, db, standard) -> None:
    import time
    from email.utils import format_datetime
    from datetime import datetime, timezone
    from notme.adapters.x_cookie_api import XCookieAPIAdapter
    from notme.config import AccountConfig

    monkeypatch.setenv("X_AUTH_TEST", "auth123")
    monkeypatch.setenv("X_CT0_TEST", "ct0123")
    acc = AccountConfig(
        id="x-personal",
        name="Jana (@jana)",
        group="personal",
        platform="x_cookie_api",
        handle="jana",
        settings={"auth_token_env": "X_AUTH_TEST", "ct0_env": "X_CT0_TEST", "user_id": "999"},
    )
    ad = XCookieAPIAdapter(acc, db, standard)
    now_str = format_datetime(datetime.now(timezone.utc))
    now_ms = int(time.time() * 1000)

    class FakeResp:
        def __init__(self, data):
            self.status_code = 200
            self._data = data

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, **kw):
            if "mentions.json" in url:
                return FakeResp(
                    {
                        "globalObjects": {
                            "users": {"100": {"screen_name": "alice", "name": "Alice"}},
                            "tweets": {
                                "555": {
                                    "user_id_str": "100",
                                    "created_at": now_str,
                                    "full_text": "@jana skvelý článok o Bolívii!",
                                    "conversation_id_str": "500",
                                }
                            },
                        }
                    }
                )
            return FakeResp(
                {
                    "inbox_initial_state": {
                        "users": {"200": {"screen_name": "bob", "name": "Bob"}, "999": {"screen_name": "jana", "name": "Jana"}},
                        "entries": [
                            {
                                "message": {
                                    "id": "dm1",
                                    "conversation_id": "200-999",
                                    "time": str(now_ms),
                                    "message_data": {"id": "dm1", "sender_id": "200", "text": "Ahoj, chcem pentest"},
                                }
                            }
                        ],
                    }
                }
            )

    monkeypatch.setattr("notme.adapters.x_cookie_api.httpx.Client", FakeClient)
    msgs = ad.poll()
    assert len(msgs) == 2
    kinds = {m.kind.value for m in msgs}
    assert kinds == {"comment", "dm"}


def test_linkedin_person_invitation_classifier() -> None:
    from notme.adapters.linkedin_cdp import _is_person_connection_invitation

    # 1. Valid person connection request (2026 Invitation Manager DOM)
    person_card = {
        "component_key": "urn:li:invitation:7537444037927211008",
        "card_text": (
            "Jana Nováková wants to connect\n\n"
            "Founder | Tech Newsletter & Event Speaker\n\n"
            "3 mutual connections\n\nIgnore\nAccept"
        ),
        "accept_text": "Accept",
        "accept_aria": "Accept Jana Nováková’s invitation",
        "ignore_text": "Ignore",
        "ignore_aria": "Ignore an invitation to connect from Jana Nováková",
        "links": [
            {"href": "https://www.linkedin.com/in/jana-novakova/", "text": ""},
            {"href": "https://www.linkedin.com/in/jana-novakova/en/", "text": "Jana Nováková"},
        ],
    }
    ok, name, profile_url, slug, headline = _is_person_connection_invitation(person_card)
    assert ok is True
    assert name == "Jana Nováková"
    assert profile_url == "https://www.linkedin.com/in/jana-novakova"
    assert slug == "jana-novakova"
    assert "Newsletter" in headline  # Person whose headline mentions Newsletter/Event is STILL accepted!

    # 2. Company Page invitation MUST be rejected
    page_invite = {
        "component_key": "urn:li:invitation:111",
        "card_text": "Peter Kováč invited you to follow Acme Corp\nIgnore\nAccept",
        "accept_text": "Accept",
        "accept_aria": "Accept invitation to follow Acme Corp",
        "ignore_text": "Ignore",
        "ignore_aria": "Ignore invitation to follow Acme Corp",
        "links": [
            {"href": "https://www.linkedin.com/in/peter-kovac/", "text": "Peter Kováč"},
            {"href": "https://www.linkedin.com/company/acme-corp/", "text": "Acme Corp"},
        ],
    }
    assert _is_person_connection_invitation(page_invite)[0] is False

    # 3. Event / Newsletter invitation MUST be rejected
    newsletter_invite = {
        "component_key": "urn:li:invitation:222",
        "card_text": "Peter Kováč invited you to subscribe to Security Weekly\nIgnore\nAccept",
        "accept_text": "Accept",
        "accept_aria": "Accept Security Weekly invitation",
        "ignore_text": "Ignore",
        "ignore_aria": "Ignore Security Weekly invitation",
        "links": [
            {"href": "https://www.linkedin.com/in/peter-kovac/", "text": "Peter Kováč"},
            {"href": "https://www.linkedin.com/newsletters/security-weekly-123/", "text": "Security Weekly"},
        ],
    }
    assert _is_person_connection_invitation(newsletter_invite)[0] is False

    # 4. "Suggestions for you" Connect card (no Ignore / no Accept) MUST be rejected
    suggestion_card = {
        "component_key": "",
        "card_text": "Marek Test\nEngineer\nConnect",
        "accept_text": "Connect",
        "accept_aria": "Invite Marek Test to connect",
        "ignore_text": "",
        "ignore_aria": "",
        "links": [{"href": "https://www.linkedin.com/in/marek-test/", "text": "Marek Test"}],
    }
    assert _is_person_connection_invitation(suggestion_card)[0] is False


def test_linkedin_auto_accept_respects_blocked_users_caps_and_audit(db, standard) -> None:
    from notme.adapters.linkedin_cdp import LinkedInCDPAdapter
    from notme.config import AccountConfig

    acc = AccountConfig(
        id="linkedin-test",
        name="Test LinkedIn",
        group="personal",
        platform="linkedin_cdp",
        settings={
            "auto_accept_connections": True,
            "max_accept_connections_per_poll": 2,
            "max_accept_connections_per_day": 5,
            "accept_connections_delay_min_seconds": 0,
            "accept_connections_delay_max_seconds": 0,
        },
    )
    ad = LinkedInCDPAdapter(acc, db, standard)

    # Mark one sender as previously blocked -> MUST be skipped
    db.record_blocked_user(
        account_id="linkedin-test",
        platform="linkedin_cdp",
        author_id="https://www.linkedin.com/in/blocked-troll",
        author_handle="Blocked Troll",
        author_name="Blocked Troll",
        reason="Abuse",
        executed=True,
    )

    remaining_cards = [
        {
            "component_key": "urn:li:invitation:1001",
            "card_text": "Blocked Troll wants to connect\nSpammer\nIgnore\nAccept",
            "accept_text": "Accept",
            "accept_aria": "Accept Blocked Troll’s invitation",
            "ignore_text": "Ignore",
            "ignore_aria": "Ignore an invitation to connect from Blocked Troll",
            "links": [{"href": "https://www.linkedin.com/in/blocked-troll/", "text": "Blocked Troll"}],
        },
        {
            "component_key": "urn:li:invitation:1002",
            "card_text": "Alice invited you to follow Foo Page\nIgnore\nAccept",
            "accept_text": "Accept",
            "accept_aria": "Accept Foo Page",
            "ignore_text": "Ignore",
            "ignore_aria": "Ignore Foo Page",
            "links": [
                {"href": "https://www.linkedin.com/in/alice/", "text": "Alice"},
                {"href": "https://www.linkedin.com/company/foo/", "text": "Foo Page"},
            ],
        },
        {
            "component_key": "urn:li:invitation:1003",
            "card_text": "Jana Nováková wants to connect\nAI Engineer\nIgnore\nAccept",
            "accept_text": "Accept",
            "accept_aria": "Accept Jana Nováková’s invitation",
            "ignore_text": "Ignore",
            "ignore_aria": "Ignore an invitation to connect from Jana Nováková",
            "links": [{"href": "https://www.linkedin.com/in/jana-novakova/", "text": "Jana Nováková"}],
        },
        {
            "component_key": "urn:li:invitation:1004",
            "card_text": "Peter Kováč wants to connect\nSecurity Researcher\nIgnore\nAccept",
            "accept_text": "Accept",
            "accept_aria": "Accept Peter Kováč’s invitation",
            "ignore_text": "Ignore",
            "ignore_aria": "Ignore an invitation to connect from Peter Kováč",
            "links": [{"href": "https://www.linkedin.com/in/peter-kovac/", "text": "Peter Kováč"}],
        },
        {
            "component_key": "urn:li:invitation:1005",
            "card_text": "Milan Tretí wants to connect\nDevOps\nIgnore\nAccept",
            "accept_text": "Accept",
            "accept_aria": "Accept Milan Tretí’s invitation",
            "ignore_text": "Ignore",
            "ignore_aria": "Ignore an invitation to connect from Milan Tretí",
            "links": [{"href": "https://www.linkedin.com/in/milan-treti/", "text": "Milan Tretí"}],
        },
    ]
    clicked_keys: list[str] = []

    class FakeBtn:
        def __init__(self, key: str):
            self.key = key

        @property
        def first(self):
            return self

        def count(self) -> int:
            return 1 if any(c["component_key"] == self.key for c in remaining_cards) else 0

        def click(self, timeout: int = 8000) -> None:
            clicked_keys.append(self.key)
            remaining_cards[:] = [c for c in remaining_cards if c["component_key"] != self.key]

    class FakeCardLocator:
        def __init__(self, key: str):
            self.key = key

        def get_by_role(self, role: str, name: str = "", exact: bool = False):
            return FakeBtn(self.key)

    class EmptyLocator:
        def count(self) -> int:
            return 0

    class FakePage:
        url = "https://www.linkedin.com/mynetwork/invitation-manager/received/"

        def goto(self, url: str, **kw) -> None:
            self.url = url

        def wait_for_timeout(self, ms: int) -> None:
            pass

        def evaluate(self, script: str):
            return list(remaining_cards)

        def locator(self, sel: str):
            if sel.startswith('[componentkey="') and sel.endswith('"]'):
                key = sel[len('[componentkey="'):-2]
                return FakeCardLocator(key)
            return EmptyLocator()

        def get_by_role(self, role: str, name: str = "", exact: bool = False):
            return EmptyLocator()

    page = FakePage()
    # Poll 1: skips blocked user + company invite, accepts 2 (per-poll cap = 2)
    accepted_1 = ad._accept_connection_invitations(page)
    assert accepted_1 == 2
    assert clicked_keys == ["urn:li:invitation:1003", "urn:li:invitation:1004"]

    # Poll 2: accepts remaining 3rd person (1005)
    accepted_2 = ad._accept_connection_invitations(page)
    assert accepted_2 == 1
    assert clicked_keys == ["urn:li:invitation:1003", "urn:li:invitation:1004", "urn:li:invitation:1005"]

    # Audit log contains accepted + skipped_blocked entries
    audit_events = [row["event_type"] for row in db.list_audit_log(limit=20)]
    assert audit_events.count("linkedin_connection_accepted") == 3
    assert "linkedin_connection_skipped_blocked" in audit_events

    # Daily cap reached -> refuses further accepts
    db.record_rate_event("linkedin-test", "connection_accept", thread_id="extra1")
    db.record_rate_event("linkedin-test", "connection_accept", thread_id="extra2")
    remaining_cards.append(
        {
            "component_key": "urn:li:invitation:1006",
            "card_text": "Zuzana Štvrtá wants to connect\nDesigner\nIgnore\nAccept",
            "accept_text": "Accept",
            "accept_aria": "Accept Zuzana Štvrtá’s invitation",
            "ignore_text": "Ignore",
            "ignore_aria": "Ignore an invitation to connect from Zuzana Štvrtá",
            "links": [{"href": "https://www.linkedin.com/in/zuzana-stvrta/", "text": "Zuzana Štvrtá"}],
        }
    )
    assert ad._accept_connection_invitations(page) == 0


def test_linkedin_auto_accept_aborts_on_security_challenge(db, standard) -> None:
    from notme.adapters.linkedin_cdp import LinkedInCDPAdapter
    from notme.config import AccountConfig

    acc = AccountConfig(
        id="linkedin-sec",
        name="Test LinkedIn",
        group="personal",
        platform="linkedin_cdp",
        settings={"auto_accept_connections": True},
    )
    ad = LinkedInCDPAdapter(acc, db, standard)

    class ChallengePage:
        url = "https://www.linkedin.com/checkpoint/challenge/123"

        def goto(self, url: str, **kw) -> None:
            pass

        def wait_for_timeout(self, ms: int) -> None:
            pass

        def evaluate(self, script: str):
            raise AssertionError("evaluate must not run on a checkpoint/challenge page")

    assert ad._accept_connection_invitations(ChallengePage()) == 0


def test_linkedin_dm_self_message_detection_diacritics_urn_continuation_and_deleted() -> None:
    from notme.adapters.linkedin_cdp import _classify_dm_events

    raw_events = [
        # Continuation message from OTHER user at start of slice (no header/href)
        {
            "has_listitem": True,
            "is_other_class": True,
            "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:ACoAAAOWNER1,2-msg0)",
            "sender": "",
            "sender_href": "",
            "timestamp": "",
            "body": "Predchádzajúca správa od klienta",
        },
        # Message from OTHER user with header + distinct profile URN
        {
            "has_listitem": True,
            "is_other_class": True,
            "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:ACoAAAOWNER1,2-msg1)",
            "sender": "Peter Kováč",
            "sender_href": "https://www.linkedin.com/in/ACoAAAOTHER2",
            "timestamp": "DEC 1",
            "body": "Ahoj, chcel by som sa dohodnúť na spolupráci.",
        },
        # Owner message where LinkedIn omits diacritics ("Jana Novakova" vs config "Jana Nováková")
        {
            "has_listitem": True,
            "is_other_class": False,
            "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:ACoAAAOWNER1,2-msg2)",
            "sender": "Jana Novakova",
            "sender_href": "https://www.linkedin.com/in/ACoAAAOWNER1",
            "timestamp": "7:44 PM",
            "body": "Jasné, kľudne sa do toho pusti.",
        },
        # Owner continuation message (no header, no href, no --other class)
        {
            "has_listitem": True,
            "is_other_class": False,
            "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:ACoAAAOWNER1,2-msg3)",
            "sender": "",
            "sender_href": "",
            "timestamp": "",
            "body": "Daj vedieť detaily.",
        },
    ]

    turns, ended_deleted = _classify_dm_events(
        raw_events, owner_name="Jana Nováková", owner_handle="jananovakova"
    )
    assert ended_deleted is False
    assert len(turns) == 4
    assert turns[0][0].is_from_owner is False
    assert turns[1][0].is_from_owner is False
    assert turns[2][0].is_from_owner is True
    assert turns[3][0].is_from_owner is True
    assert turns[3][1] == "urn:li:msg_message:(urn:li:fsd_profile:ACoAAAOWNER1,2-msg3)"

    # Even if LinkedIn drops --other class in the future, profile URN + diacritic-folded name still distinguish sender
    future_dom = [
        {
            "has_listitem": True,
            "is_other_class": False,
            "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:ACoAAAOWNER1,2-msg4)",
            "sender": "Peter Kováč",
            "sender_href": "https://www.linkedin.com/in/ACoAAAOTHER2",
            "timestamp": "10:00 AM",
            "body": "Mám prvého klienta!",
        }
    ]
    turns_future, _ = _classify_dm_events(future_dom, owner_name="Jana Nováková")
    assert len(turns_future) == 1
    assert turns_future[0][0].is_from_owner is False

    # Trailing deleted-message placeholder marks ended_with_deleted=True so poll skips thread
    deleted_tail = raw_events[:2] + [
        {
            "has_listitem": True,
            "is_other_class": False,
            "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:ACoAAAOWNER1,2-msg5)",
            "sender": "Jana Novakova",
            "sender_href": "https://www.linkedin.com/in/ACoAAAOWNER1",
            "timestamp": "12:00 PM",
            "body": "This message has been deleted.",
        }
    ]
    turns_del, ended_del = _classify_dm_events(deleted_tail, owner_name="Jana Nováková")
    assert ended_del is True
    assert all("deleted" not in t.text.lower() for t, _ in turns_del)


def test_db_thread_has_message_text_blocks_self_reply_echo(db) -> None:
    from notme.models import (
        ChannelTier,
        InboundMessage,
        ItemStatus,
        MessageKind,
        TriageAction,
        TriageCategory,
        TriageResult,
    )

    msg = InboundMessage(
        account_id="li-1",
        account_name="LinkedIn",
        account_group="personal",
        platform="linkedin_cdp",
        tier=ChannelTier.TIER_2_READ,
        kind=MessageKind.DM,
        external_id="li-dm-abc",
        thread_id="https://www.linkedin.com/messaging/thread/t1/",
        author_id="u1",
        author_handle="Peter",
        author_name="Peter",
        text="Ahoj, máš čas?",
    )
    triage = TriageResult(
        action=TriageAction.REVIEW_QUEUE,
        category=TriageCategory.BUSINESS_LEAD,
        priority=1,
        language="sk",
        draft_reply="Jasné, napíš detaily.",
    )
    db.insert_item(msg, triage, ItemStatus.SENT_APPROVED, sent_reply="Jasné, napíš detaily.")

    assert db.thread_has_message_text("li-1", msg.thread_id, "Ahoj, máš čas?") is True
    assert db.thread_has_message_text("li-1", msg.thread_id, "Jasné,  napíš\ndetaily.") is True
    assert db.thread_has_message_text("li-1", msg.thread_id, "Úplne nová správa od klienta") is False


def test_wordpress_comments_skips_own_author_ignoring_diacritics(db, standard) -> None:
    from notme.adapters.wordpress_comments import WordPressCommentsAdapter
    from notme.config import AccountConfig

    acc = AccountConfig(
        id="wp-blog",
        name="blog.example",
        group="personal",
        platform="wordpress_comments",
        settings={"own_authors": ["Jana Nováková"]},
    )
    ad = WordPressCommentsAdapter(acc, db, standard)
    msgs = ad._normalize_items(
        [
            {
                "id": "201",
                "post_id": "55",
                "parent_id": "0",
                "author_name": "Jana Novakova",
                "author_email": "",
                "text": "Vlastná odpoveď bez diakritiky",
                "permalink": "https://blog.example/post/#comment-201",
            },
            {
                "id": "202",
                "post_id": "55",
                "parent_id": "0",
                "author_name": "Čitateľ",
                "author_email": "",
                "text": "Super článok!",
                "permalink": "https://blog.example/post/#comment-202",
            },
        ]
    )
    assert len(msgs) == 1
    assert msgs[0].external_id == "wp-cmt-202"


def test_facebook_cdp_notification_filtering_and_comment_threading(db, standard) -> None:
    from notme.adapters import build_adapter
    from notme.adapters.facebook_cdp import (
        FacebookProfileCDPAdapter,
        _extract_notification_targets,
        _parse_relative_age_hours,
    )
    from notme.config import AccountConfig

    # 1. Relative timestamp parsing
    assert _parse_relative_age_hours("Just now") == 0.0
    assert abs((_parse_relative_age_hours("30m") or 0) - 0.5) < 0.01
    assert _parse_relative_age_hours("3h, 3 hours ago, view comment") == 3.0
    assert _parse_relative_age_hours("about an hour ago") == 1.0
    assert _parse_relative_age_hours("2d") == 48.0

    # 2. Notification target filtering: keeps own profile comment notifications, skips reactions/friends/groups/inbox
    raw_notifs = [
        {
            "href": "https://www.facebook.com/friends/requests/?profile_id=123&notif_t=friend",
            "text": "Alex sent you a friend request. 10m",
        },
        {
            "href": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?notif_t=feedback_reaction_generic",
            "text": "Bob and 10 others reacted to your post. 5m",
        },
        {
            "href": "https://www.facebook.com/groups/999/posts/888/?comment_id=777&notif_t=feed_comment",
            "text": "Bob commented on a post in Some Group. 5m",
        },
        {
            "href": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=1001&reply_comment_id=1002&notif_t=feed_comment&ref=notif",
            "text": "Alice and 3 others commented on your post. 5m",
        },
        {
            "href": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=1003&notif_t=feed_comment&ref=notif",
            "text": "Charlie commented on your post. 2m",
        },
        {
            "href": "https://www.facebook.com/jananovakova/posts/pfbid0BBB?comment_id=2001&notif_t=feed_comment",
            "text": "Dana commented on the post that you shared. 9m",
        },
    ]
    targets = _extract_notification_targets(raw_notifs, profile_handle="jananovakova", max_posts=8)
    assert len(targets) == 2
    assert targets[0]["post_url"] == "https://www.facebook.com/jananovakova/posts/pfbid0AAA"
    assert targets[0]["post_token"] == "pfbid0AAA"
    assert targets[1]["post_url"] == "https://www.facebook.com/jananovakova/posts/pfbid0BBB"

    # 3. Adapter instantiation via registry + comment filtering rules
    acc = AccountConfig(
        id="fb-jana",
        name="Jana Nováková (FB Profile)",
        group="personal",
        platform="facebook_cdp",
        handle="jananovakova",
        settings={
            "owner_name": "Jana Nováková",
            "owner_uid": "555000111",
            "max_comment_age_hours": 24,
        },
    )
    ad = build_adapter(acc, db, standard)
    assert isinstance(ad, FacebookProfileCDPAdapter)

    raw_comments = [
        # Stray background-feed comment from DIFFERENT post -> MUST be ignored!
        {
            "aria": "Comment by Stray User 1 hour ago",
            "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0OTHER?comment_id=9999",
            "age_text": "1h",
            "author_name": "Stray User",
            "author_url": "https://www.facebook.com/stray.user",
            "body": "Comment on unrelated post",
        },
        # Thread 1: Top-level comment by Alice (3h) + peer reply by Bob to Alice (1h) -> only Alice emitted!
        {
            "aria": "Comment by Alice Tester 3 hours ago",
            "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=1001",
            "age_text": "3h",
            "author_name": "Alice Tester",
            "author_url": "https://www.facebook.com/alice.tester",
            "body": "Zaujímavý pohľad na súkromie!",
        },
        {
            "aria": "Reply by Bob Peer to Alice Tester's comment 1 hour ago",
            "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=1001&reply_comment_id=1002",
            "age_text": "1h",
            "author_name": "Bob Peer",
            "author_url": "https://www.facebook.com/profile.php?id=777111",
            "body": "Alice Tester nesúhlasím s tebou.",
        },
        # Thread 2: Already answered by owner (diacritic-folded match), THEN user replied back to owner -> ONLY follow-up emitted!
        {
            "aria": "Comment by Charlie Fan 4 hours ago",
            "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=2001",
            "age_text": "4h",
            "author_name": "Charlie Fan",
            "author_url": "https://www.facebook.com/charlie.fan",
            "body": "Ako to funguje?",
        },
        {
            "aria": "Reply by Jana Novakova to Charlie Fan's comment 2 hours ago",
            "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=2001&reply_comment_id=2002",
            "age_text": "2h",
            "author_name": "Jana Novakova",
            "author_url": "https://www.facebook.com/jananovakova",
            "body": "Pozri notme.chat.",
        },
        {
            "aria": "Reply by Charlie Fan to Jana Novakova's reply 20 minutes ago",
            "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=2001&reply_comment_id=2003",
            "age_text": "20m",
            "author_name": "Charlie Fan",
            "author_url": "https://www.facebook.com/charlie.fan",
            "body": "Super, vďaka! A podporuje to aj Nostr?",
        },
        # Thread 3: Ancient comment (3 days old) -> skipped by 24h age guardrail
        {
            "aria": "Comment by Old Reader 3 days ago",
            "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=3001",
            "age_text": "3d",
            "author_name": "Old Reader",
            "author_url": "https://www.facebook.com/old.reader",
            "body": "Starý komentár",
        },
    ]

    msgs = ad._build_messages_from_post_comments(
        post_url="https://www.facebook.com/jananovakova/posts/pfbid0AAA",
        post_token="pfbid0AAA",
        post_text="Manifest NOT ME o súkromí.",
        raw_comments=raw_comments,
        owner_names=ad._owner_names(),
        owner_handle="jananovakova",
        owner_uid="555000111",
        max_age_hours=24.0,
        reply_to_peer_replies=False,
    )
    assert [m.external_id for m in msgs] == ["fb-cdp-1001", "fb-cdp-2003"]
    assert msgs[0].author_name == "Alice Tester"
    assert msgs[0].parent_post_text == "Manifest NOT ME o súkromí."
    assert msgs[0].meta["comment_id"] == "1001"
    assert msgs[0].meta["reply_comment_id"] == ""
    assert msgs[1].author_name == "Charlie Fan"
    assert msgs[1].meta["comment_id"] == "2001"
    assert msgs[1].meta["reply_comment_id"] == "2003"
    assert len(msgs[1].thread_history) == 2
    assert msgs[1].thread_history[1].is_from_owner is True


def test_x_cookie_api_auto_accepts_untrusted_dm_request_and_formats_349(monkeypatch, db, standard) -> None:
    from notme.adapters.x_cookie_api import XCookieAPIAdapter
    from notme.config import AccountConfig
    from notme.models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly

    monkeypatch.setenv("X_AUTH_DM", "auth-dm")
    monkeypatch.setenv("X_CT0_DM", "ct0-dm")
    acc = AccountConfig(
        id="x-personal",
        name="Jana (@jana)",
        group="personal",
        platform="x_cookie_api",
        handle="jana",
        settings={"auth_token_env": "X_AUTH_DM", "ct0_env": "X_CT0_DM", "user_id": "100"},
    )
    ad = XCookieAPIAdapter(acc, db, standard)
    msg = InboundMessage(
        account_id="x-personal",
        account_name="Jana",
        account_group="personal",
        platform="x_cookie_api",
        tier=ChannelTier.TIER_2_READ,
        kind=MessageKind.DM,
        external_id="x-dm-999",
        thread_id="100-200",
        author_id="200",
        author_handle="peer",
        author_name="Peer",
        text="Hello!",
        meta={"conversation_id": "100-200", "user_id": "200", "username": "peer"},
    )
    payload = OutboundTextOnly(text="Hi there!")

    calls: list[str] = []
    mode = {"fail_after_accept": False}

    class FakeResp:
        def __init__(self, status_code: int, data=None, text: str = ""):
            self.status_code = status_code
            self._data = data
            self.text = text

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, **kw):
            calls.append(url)
            if url.endswith("/accept.json"):
                return FakeResp(204)
            if url.endswith("/dm/new2.json"):
                if mode["fail_after_accept"]:
                    return FakeResp(403, {"errors": [{"code": 349, "message": "You cannot send messages to this user."}]})
                # First attempt before accept -> 403; retry after accept -> 200!
                if not any(u.endswith("/accept.json") for u in calls):
                    return FakeResp(403, {"errors": [{"code": 349, "message": "You cannot send messages to this user."}]})
                return FakeResp(200, {"entries": []})
            return FakeResp(404)

    monkeypatch.setattr("notme.adapters.x_cookie_api.httpx.Client", FakeClient)

    # Case 1: Initial 403 on untrusted DM -> auto-accepts conversation -> retry succeeds!
    assert ad.send_reply(msg, payload) is True
    assert len(calls) == 3
    assert calls[0].endswith("/dm/new2.json")
    assert calls[1].endswith("/100-200/accept.json")
    assert calls[2].endswith("/dm/new2.json")

    # Case 2: Recipient still refuses DM (349) after accept -> clear actionable error in last_error!
    calls.clear()
    mode["fail_after_accept"] = True
    assert ad.send_reply(msg, payload) is False
    assert "[349]" in ad.last_error
    assert "You cannot send messages to this user." in ad.last_error


def test_x_cookie_api_detects_xchat_e2ee_on_349(monkeypatch, db, standard) -> None:
    from notme.adapters.x_cookie_api import XCookieAPIAdapter
    from notme.config import AccountConfig
    from notme.models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly

    monkeypatch.setenv("X_AUTH_E2EE", "auth-e2ee")
    monkeypatch.setenv("X_CT0_E2EE", "ct0-e2ee")
    acc = AccountConfig(
        id="x-e2ee",
        name="Jana (@jana)",
        group="personal",
        platform="x_cookie_api",
        handle="jana",
        settings={"auth_token_env": "X_AUTH_E2EE", "ct0_env": "X_CT0_E2EE", "user_id": "100"},
    )
    ad = XCookieAPIAdapter(acc, db, standard)
    msg = InboundMessage(
        account_id="x-e2ee",
        account_name="Jana",
        account_group="personal",
        platform="x_cookie_api",
        tier=ChannelTier.TIER_2_READ,
        kind=MessageKind.DM,
        external_id="x-dm-1001",
        thread_id="100-200",
        author_id="200",
        author_handle="peer",
        author_name="Peer",
        text="Ahoj",
        meta={"conversation_id": "100-200", "user_id": "200", "username": "peer", "trusted": True},
    )
    payload = OutboundTextOnly(text="Čau!")
    state = {"self_keys": True, "peer_keys": True}

    class FakeResp:
        def __init__(self, status_code: int, data=None):
            self.status_code = status_code
            self._data = data or {}
            self.text = ""

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, **kw):
            if url.endswith("/dm/new2.json"):
                return FakeResp(403, {"errors": [{"code": 349, "message": "You cannot send messages to this user."}]})
            return FakeResp(204)

        def get(self, url, **kw):
            assert "GetPublicKeysQuery" in url
            return FakeResp(
                200,
                {
                    "data": {
                        "user_results_by_rest_ids": [
                            {
                                "rest_id": "100",
                                "result": {
                                    "chat_permissions": {"can_dm": True, "can_dm_on_xchat": state["self_keys"]},
                                    "get_public_keys": {
                                        "public_keys_with_token_map": [{"k": 1}] if state["self_keys"] else []
                                    },
                                },
                            },
                            {
                                "rest_id": "200",
                                "result": {
                                    "chat_permissions": {"can_dm": True, "can_dm_on_xchat": state["peer_keys"]},
                                    "get_public_keys": {
                                        "public_keys_with_token_map": [{"k": 1}] if state["peer_keys"] else []
                                    },
                                },
                            },
                        ]
                    }
                },
            )

    monkeypatch.setattr("notme.adapters.x_cookie_api.httpx.Client", FakeClient)

    # 1) Own account has XChat E2EE PIN enabled -> accurate ONLY_ENCRYPTED_MESSAGES_ALLOWED message
    assert ad.send_reply(msg, payload) is False
    assert "ONLY_ENCRYPTED_MESSAGES_ALLOWED" in ad.last_error
    assert "XChat E2EE (PIN)" in ad.last_error

    # 2) Only recipient has XChat E2EE enabled -> explains recipient requires XChat E2EE
    state["self_keys"] = False
    assert ad.send_reply(msg, payload) is False
    assert "druhá strana používa XChat E2EE" in ad.last_error


def test_cdp_adapters_fail_fast_when_proxy_unreachable(monkeypatch, db, standard) -> None:
    from notme.adapters.facebook_cdp import FacebookProfileCDPAdapter
    from notme.adapters.linkedin_cdp import LinkedInCDPAdapter
    from notme.config import AccountConfig
    from notme.models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly

    fb_acc = AccountConfig(
        id="fb-proxy-test",
        name="Jana",
        group="personal",
        platform="facebook_cdp",
        settings={"cdp_url": "http://127.0.0.1:9222", "proxy_url": "socks5://192.0.2.2:1080"},
    )
    li_acc = AccountConfig(
        id="li-proxy-test",
        name="Jana",
        group="personal",
        platform="linkedin_cdp",
        settings={"cdp_url": "http://127.0.0.1:9222", "proxy_url": "socks5://192.0.2.2:1080"},
    )
    fb_ad = FacebookProfileCDPAdapter(fb_acc, db, standard)
    li_ad = LinkedInCDPAdapter(li_acc, db, standard)

    def _boom():
        raise AssertionError("_open_page should not be called when proxy is unreachable")

    monkeypatch.setattr(fb_ad, "_open_page", _boom)
    monkeypatch.setattr(li_ad, "_open_page", _boom)
    monkeypatch.setattr("notme.adapters.facebook_cdp.check_proxy_reachable", lambda _u: (False, "timed out"))
    monkeypatch.setattr("notme.adapters.linkedin_cdp.check_proxy_reachable", lambda _u: (False, "timed out"))

    assert fb_ad.poll() == []
    assert "ERR_PROXY_CONNECTION_FAILED" in fb_ad.last_error
    assert li_ad.poll() == []
    assert "ERR_PROXY_CONNECTION_FAILED" in li_ad.last_error

    fb_msg = InboundMessage(
        account_id="fb-proxy-test",
        account_name="Jana",
        account_group="personal",
        platform="facebook_cdp",
        tier=ChannelTier.TIER_2_READ,
        kind=MessageKind.COMMENT,
        external_id="fb-cdp-1",
        thread_id="https://www.facebook.com/jana/posts/1#c-1",
        author_id="alice",
        author_handle="Alice",
        author_name="Alice",
        text="Test",
        permalink="https://www.facebook.com/jana/posts/1?comment_id=1",
        meta={"post_url": "https://www.facebook.com/jana/posts/1", "comment_id": "1"},
    )
    li_msg = InboundMessage(
        account_id="li-proxy-test",
        account_name="Jana",
        account_group="personal",
        platform="linkedin_cdp",
        tier=ChannelTier.TIER_2_READ,
        kind=MessageKind.DM,
        external_id="li-dm-1",
        thread_id="thread-1",
        author_id="alice",
        author_handle="Alice",
        author_name="Alice",
        text="Test",
        permalink="https://www.linkedin.com/messaging/thread/1/",
        meta={"profile_url": "https://www.linkedin.com/in/alice/"},
    )
    payload = OutboundTextOnly(text="Odpoveď")

    assert fb_ad.send_reply(fb_msg, payload) is False
    assert "Facebook CDP proxy je momentálne offline" in fb_ad.last_error
    assert fb_ad.block_user(fb_msg) is False
    assert "Facebook CDP proxy je momentálne offline" in fb_ad.last_error

    assert li_ad.send_reply(li_msg, payload) is False
    assert "LinkedIn CDP proxy je momentálne offline" in li_ad.last_error
    assert li_ad.block_user(li_msg) is False
    assert "LinkedIn CDP proxy je momentálne offline" in li_ad.last_error


def test_linkedin_2026_sdui_comment_notification_filtering_and_threading(db, standard) -> None:
    from notme.adapters.linkedin_cdp import (
        LinkedInCDPAdapter,
        _clean_linkedin_author_name,
        _extract_linkedin_comment_targets,
        _parse_linkedin_age_hours,
    )
    from notme.config import AccountConfig

    assert _clean_linkedin_author_name("Alice Tester  1st\nAlice Tester • 1st\nEngineer") == "Alice Tester"
    assert _clean_linkedin_author_name("Jana Novakova Author\nCEO") == "Jana Novakova"
    assert _parse_linkedin_age_hours("Alice Tester 13h • Edited") == 13.0
    assert _parse_linkedin_age_hours("Bob 2d") == 48.0
    assert _parse_linkedin_age_hours("Charlie now") == 0.0

    raw_cards = [
        # Reaction-only -> skipped!
        {
            "text": "Adam and 54 others reacted to your post. Offline translator...",
            "hrefs": ["https://www.linkedin.com/posts/jananovakova_test-share-7001/"],
        },
        # Liked comment -> skipped!
        {
            "text": "Bob liked your comment. Great point!",
            "hrefs": [
                "https://www.linkedin.com/feed/update/urn:li:activity:7002/?commentUrn=urn%3Ali%3Acomment%3A8001&replyUrn=8002"
            ],
        },
        # Real comment notification -> kept!
        {
            "text": "Alice Tester commented on your post. Super článok o súkromí!",
            "hrefs": [
                "https://www.linkedin.com/in/alice-tester/",
                "https://www.linkedin.com/feed/update/urn:li:activity:7002/?commentUrn=urn%3Ali%3Acomment%3A8001&dashCommentUrn=urn%3Ali%3Afsd_comment%3A%288001%2Curn%3Ali%3Aactivity%3A7002%29",
            ],
        },
        # Second comment on another post -> kept!
        {
            "text": "Charlie commented on your post. Funguje to aj na Linuxe?",
            "hrefs": [
                "https://www.linkedin.com/feed/update/urn:li:activity:7003/?commentUrn=urn%3Ali%3Acomment%3A8010"
            ],
        },
    ]
    targets = _extract_linkedin_comment_targets(raw_cards, max_posts=8)
    assert len(targets) == 2
    assert targets[0]["activity_urn"] == "urn:li:activity:7002"
    assert targets[0]["comment_id"] == "8001"
    assert targets[1]["activity_urn"] == "urn:li:activity:7003"
    assert targets[1]["comment_id"] == "8010"

    acc = AccountConfig(
        id="li-jana",
        name="Jana Nováková (LinkedIn)",
        group="personal",
        platform="linkedin_cdp",
        handle="jananovakova",
        settings={"owner_name": "Jana Nováková", "max_comment_age_hours": 48},
    )
    ad = LinkedInCDPAdapter(acc, db, standard)

    raw_comments = [
        # Thread 1: Alice commented (13h) AND owner ALREADY replied (9h, indented +40px) -> MUST skip!
        {
            "component_key": "replaceableComment_urn:li:comment:(activity:7002,8001)",
            "author_name": "Alice Tester  1st\nAlice Tester • 1st",
            "author_url": "https://www.linkedin.com/in/alice-tester/",
            "header_text": "Alice Tester 1st Engineer 13h",
            "body": "Ako riešite zálohovanie kľúčov?",
            "body_x": 442,
        },
        {
            "component_key": "replaceableComment_urn:li:comment:(activity:7002,8002)",
            "author_name": "Jana Novakova Author",
            "author_url": "https://www.linkedin.com/in/jananovakova/",
            "header_text": "Jana Novakova Author CEO 9h",
            "body": "Alice Tester všetko je v dokumentácii.",
            "body_x": 482,
        },
        # Thread 2: Unanswered fresh comment by Charlie (6h) -> MUST emit!
        {
            "component_key": "replaceableComment_urn:li:comment:(activity:7002,8003)",
            "author_name": "Charlie Dev • 2nd",
            "author_url": "https://www.linkedin.com/in/charlie-dev/",
            "header_text": "Charlie Dev 2nd Security Engineer 6h",
            "body": "Funguje tento nástroj aj úplne offline na Linuxe?",
            "body_x": 442,
        },
        # Thread 3: Old unanswered comment (5d > 48h) -> skipped by age guardrail!
        {
            "component_key": "replaceableComment_urn:li:comment:(activity:7002,8004)",
            "author_name": "Dana Old",
            "author_url": "https://www.linkedin.com/in/dana-old/",
            "header_text": "Dana Old 5d",
            "body": "Starší komentár spred týždňa",
            "body_x": 442,
        },
    ]
    msgs = ad._build_messages_from_post_comments(
        post_url="https://www.linkedin.com/feed/update/urn:li:activity:7002/",
        activity_urn="urn:li:activity:7002",
        post_text="Predstavujem offline prekladač.",
        raw_comments=raw_comments,
        owner_name="Jana Nováková",
        owner_handle="jananovakova",
        max_age_hours=48.0,
        reply_to_peer_replies=False,
    )
    assert [m.external_id for m in msgs] == ["li-cmt-8003"]
    assert msgs[0].author_name == "Charlie Dev"
    assert msgs[0].parent_post_text == "Predstavujem offline prekladač."
    assert msgs[0].meta["comment_id"] == "8003"
    assert msgs[0].meta["root_comment_id"] == "8003"
    assert "commentUrn=urn%3Ali%3Acomment%3A8003" in msgs[0].meta["focus_url"]


def test_x_cookie_api_xchat_cdp_helpers_and_fallback_on_349(monkeypatch, db, standard) -> None:
    from notme.adapters.x_cookie_api import (
        XCookieAPIAdapter,
        _classify_xchat_messages,
        _is_xchat_preview_skip,
        _is_xchat_self_conv,
        _normalize_xchat_conv_id,
        _parse_xchat_age_hours,
    )
    from notme.config import AccountConfig
    from notme.models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly

    assert _normalize_xchat_conv_id("100:200") == ("100-200", "100:200")
    assert _normalize_xchat_conv_id("100-200") == ("100-200", "100:200")
    assert _is_xchat_self_conv("100:100") is True
    assert _is_xchat_self_conv("100:200") is False
    assert _parse_xchat_age_hours("Alice 14h Hello") == 14.0
    assert _parse_xchat_age_hours("Bob 2d Hey") == 48.0
    assert _is_xchat_preview_skip("Alice 1h You: ahoj") is True
    assert _is_xchat_preview_skip("Bob 1h You accepted this message request") is True
    assert _is_xchat_preview_skip("Alice 5m Ahoj ako sa máš?") is False

    turns = _classify_xchat_messages(
        [
            {"id": "u1", "text": "čau", "rel_center": 6, "row_justify_start": True, "row_justify_end": False, "bubble_is_own": False},
            {"id": "u2", "text": "ahoj", "rel_center": 94, "row_justify_start": False, "row_justify_end": True, "bubble_is_own": True},
            # Edited peer message has status line ("Edited") but is left-aligned (justify-start) -> MUST be peer!
            {"id": "u3", "text": "edited peer reply", "rel_center": 28, "has_status": True, "row_justify_start": True, "row_justify_end": False, "bubble_is_own": False},
        ],
        peer_name="Alice",
        owner_name="Jana",
    )
    assert len(turns) == 3
    assert turns[0][0].is_from_owner is False and turns[0][0].sender == "Alice"
    assert turns[1][0].is_from_owner is True and turns[1][0].sender == "Jana"
    assert turns[2][0].is_from_owner is False and turns[2][0].sender == "Alice"

    # Verify automatic fallback to _send_dm_via_xchat_cdp when 1.1/dm/new2.json fails with 349 (XChat E2EE)
    monkeypatch.setenv("X_AUTH_FB", "auth-fb")
    monkeypatch.setenv("X_CT0_FB", "ct0-fb")
    acc = AccountConfig(
        id="x-cdp-fallback",
        name="Jana (@jana)",
        group="personal",
        platform="x_cookie_api",
        handle="jana",
        settings={
            "auth_token_env": "X_AUTH_FB",
            "ct0_env": "X_CT0_FB",
            "user_id": "100",
            "xchat_cdp_url": "http://127.0.0.1:9222",
        },
    )
    ad = XCookieAPIAdapter(acc, db, standard)
    msg = InboundMessage(
        account_id="x-cdp-fallback",
        account_name="Jana",
        account_group="personal",
        platform="x_cookie_api",
        tier=ChannelTier.TIER_2_READ,
        kind=MessageKind.DM,
        external_id="x-dm-2001",
        thread_id="100-200",
        author_id="200",
        author_handle="peer",
        author_name="Peer",
        text="čau",
        meta={"conversation_id": "100-200", "user_id": "200", "trusted": True},
    )

    class FakeResp:
        def __init__(self, status_code: int, data=None):
            self.status_code = status_code
            self._data = data or {}
            self.text = ""

        def json(self):
            return self._data

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, **kw):
            return FakeResp(403, {"errors": [{"code": 349, "message": "You cannot send messages to this user."}]})

        def get(self, url, **kw):
            return FakeResp(
                200,
                {
                    "data": {
                        "user_results_by_rest_ids": [
                            {
                                "rest_id": "100",
                                "result": {
                                    "chat_permissions": {"can_dm": True, "can_dm_on_xchat": True},
                                    "get_public_keys": {"public_keys_with_token_map": [{"k": 1}]},
                                },
                            }
                        ]
                    }
                },
            )

    cdp_sent: list[tuple[str, str]] = []
    monkeypatch.setattr("notme.adapters.x_cookie_api.httpx.Client", FakeClient)
    monkeypatch.setattr(ad, "_send_dm_via_xchat_cdp", lambda cid, p: (cdp_sent.append((cid, p.text)) or True))

    assert ad.send_reply(msg, OutboundTextOnly(text="Ahoj cez XChat!")) is True
    assert cdp_sent == [("100-200", "Ahoj cez XChat!")]


def test_linkedin_low_traffic_pacing_sleep_window_and_subtask_cadence(monkeypatch, db, standard) -> None:
    from datetime import datetime, timedelta, timezone
    from notme.adapters.linkedin_cdp import LinkedInCDPAdapter
    from notme.config import AccountConfig, RuntimeSettings

    acc = AccountConfig(
        id="li-pace",
        name="Jana",
        group="personal",
        platform="linkedin_cdp",
        settings={
            "poll_interval_seconds": 900,
            "poll_jitter_ratio": 0.0,
            "comments_poll_interval_seconds": 1800,
            "invitations_poll_interval_seconds": 3600,
            "auto_accept_connections": True,
            "inter_page_delay_min_seconds": 0,
            "inter_page_delay_max_seconds": 0,
        },
    )
    ad = LinkedInCDPAdapter(acc, db, standard)
    ad.runtime_settings = RuntimeSettings(
        timezone="Europe/Bratislava",
        sleep_start_hour=23,
        sleep_end_hour=7,
    )

    # 10:00 UTC == 11:00 Europe/Bratislava (winter, awake)
    clock = {"now": datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)}
    monkeypatch.setattr(ad, "_now_utc", lambda: clock["now"])

    calls: list[str] = []

    class DummyPage:
        def wait_for_timeout(self, ms: int) -> None:
            pass

        def close(self) -> None:
            pass

    class DummyPW:
        def stop(self) -> None:
            pass

    monkeypatch.setattr(ad, "_open_page", lambda: (calls.append("open") or (DummyPW(), None, DummyPage())))
    monkeypatch.setattr(ad, "_poll_dms", lambda page: (calls.append("dms") or []))
    monkeypatch.setattr(ad, "_poll_comment_notifications", lambda page, force=False: (calls.append("comments") or []))
    monkeypatch.setattr(ad, "_accept_connection_invitations", lambda page: (calls.append("invites") or 0))

    # 1) Initial poll runs DMs + comments + invitations
    ad.poll()
    assert calls == ["open", "dms", "comments", "invites"]
    assert ad.last_poll_skipped is False

    # 2) 3 minutes later -> skipped completely WITHOUT opening Chrome!
    calls.clear()
    clock["now"] += timedelta(minutes=3)
    ad.poll()
    assert calls == []
    assert ad.last_poll_skipped is True
    assert "next poll due" in ad.last_skip_reason

    # 3) 16 minutes after initial poll -> DMs ONLY (comments & invites not due yet!)
    calls.clear()
    clock["now"] = datetime(2026, 12, 24, 10, 16, tzinfo=timezone.utc)
    ad.poll()
    assert calls == ["open", "dms"]

    # 4) 32 minutes after initial poll -> DMs + comments (invites still not due!)
    calls.clear()
    clock["now"] = datetime(2026, 12, 24, 10, 32, tzinfo=timezone.utc)
    ad.poll()
    assert calls == ["open", "dms", "comments"]

    # 5) 62 minutes after initial poll -> DMs + comments + invitations
    calls.clear()
    clock["now"] = datetime(2026, 12, 24, 11, 2, tzinfo=timezone.utc)
    ad.poll()
    assert calls == ["open", "dms", "comments", "invites"]

    # 6) During quiet sleep hours (01:30 UTC == 02:30 Europe/Bratislava) -> skipped WITHOUT opening Chrome!
    calls.clear()
    clock["now"] = datetime(2026, 12, 25, 1, 30, tzinfo=timezone.utc)
    ad.poll()
    assert calls == []
    assert ad.last_poll_skipped is True
    assert ad.last_skip_reason == "paused during sleep hours"

    # 7) Manual forced poll bypasses sleep window and pacing!
    calls.clear()
    ad.poll_forced()
    assert calls == ["open", "dms", "comments", "invites"]
    assert ad.last_poll_skipped is False


def test_linkedin_challenge_and_429_abort_immediately_with_exponential_backoff(monkeypatch, db, standard) -> None:
    from datetime import datetime, timedelta, timezone
    from notme.adapters.linkedin_cdp import LinkedInCDPAdapter
    from notme.config import AccountConfig

    acc = AccountConfig(
        id="li-429",
        name="Jana",
        group="personal",
        platform="linkedin_cdp",
        settings={
            "poll_interval_seconds": 900,
            "poll_jitter_ratio": 0.0,
            "challenge_cooldown_seconds": 3600,
            "max_challenge_cooldown_seconds": 86400,
            "auto_accept_connections": True,
            "inter_page_delay_min_seconds": 0,
            "inter_page_delay_max_seconds": 0,
        },
    )
    ad = LinkedInCDPAdapter(acc, db, standard)
    clock = {"now": datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)}
    monkeypatch.setattr(ad, "_now_utc", lambda: clock["now"])

    status_box = {"status": 429}
    opens = {"count": 0}
    subtasks: list[str] = []

    class FakeResp:
        def __init__(self, status: int):
            self.status = status

    class FakePage:
        url = "https://www.linkedin.com/messaging/"

        def goto(self, url: str, **kw):
            self.url = url
            return FakeResp(status_box["status"])

        def wait_for_timeout(self, ms: int) -> None:
            pass

        def evaluate(self, script: str, *args):
            return []

        def locator(self, sel: str):
            class _Empty:
                def count(self) -> int:
                    return 0
            return _Empty()

        def close(self) -> None:
            pass

    class DummyPW:
        def stop(self) -> None:
            pass

    def _open():
        opens["count"] += 1
        return DummyPW(), None, FakePage()

    monkeypatch.setattr(ad, "_open_page", _open)
    monkeypatch.setattr(ad, "_poll_comment_notifications", lambda page, force=False: (subtasks.append("comments") or []))
    monkeypatch.setattr(ad, "_accept_connection_invitations", lambda page: (subtasks.append("invites") or 0))

    # 1) HTTP 429 on /messaging/ -> aborts IMMEDIATELY (does NOT touch comments or invitations!)
    ad.poll()
    assert opens["count"] == 1
    assert subtasks == []
    assert "429" in ad.last_error

    # 2) 10 minutes later -> cooldown active -> does NOT open Chrome at all, still exposes error for healthcheck!
    clock["now"] += timedelta(minutes=10)
    ad.poll()
    assert opens["count"] == 1
    assert "cooldown active" in ad.last_error

    # 3) After 61 minutes (1st cooldown expired), LinkedIn returns 999 -> 2nd strike doubles cooldown to 2h!
    clock["now"] += timedelta(minutes=51)
    status_box["status"] = 999
    ad.poll()
    assert opens["count"] == 2
    assert "999" in ad.last_error

    # 90 minutes later (within doubled 120-min cooldown) -> still paused!
    clock["now"] += timedelta(minutes=90)
    ad.poll()
    assert opens["count"] == 2
    assert "cooldown active" in ad.last_error

    # 4) User unblocks account and runs manual forced poll -> succeeds and clears backoff!
    status_box["status"] = 200
    ad.poll_forced()
    assert opens["count"] == 3
    assert ad.last_error == ""
    assert subtasks == ["comments", "invites"]
    assert ad._active_challenge_backoff(clock["now"].timestamp()) is None


def test_linkedin_dm_sidebar_seen_cache_avoids_redundant_clicks(db, standard) -> None:
    from notme.adapters.linkedin_cdp import LinkedInCDPAdapter
    from notme.config import AccountConfig

    acc = AccountConfig(
        id="li-dm-cache",
        name="Jana Nováková",
        group="personal",
        platform="linkedin_cdp",
        handle="jananovakova",
        settings={
            "owner_name": "Jana Nováková",
            "max_dm_threads": 10,
            "max_dm_clicks_per_poll": 2,
            "inter_page_delay_min_seconds": 0,
            "inter_page_delay_max_seconds": 0,
        },
    )
    ad = LinkedInCDPAdapter(acc, db, standard)

    sidebar_cards = [
        {
            "index": 0,
            "raw_text": "Alice\n10:01 AM\nAhoj Alice tu",
            "sender": "Alice",
            "snippet": "Ahoj Alice tu",
            "time_text": "10:01 AM",
            "unread_count": 1,
            "is_active": True,
        },
        {
            "index": 1,
            "raw_text": "Bob\n10:00 AM\nAhoj Bob tu",
            "sender": "Bob",
            "snippet": "Ahoj Bob tu",
            "time_text": "10:00 AM",
            "unread_count": 1,
            "is_active": False,
        },
        {
            "index": 2,
            "raw_text": "Charlie\n9:55 AM\nAhoj Charlie tu",
            "sender": "Charlie",
            "snippet": "Ahoj Charlie tu",
            "time_text": "9:55 AM",
            "unread_count": 0,
            "is_active": False,
        },
        {
            "index": 3,
            "raw_text": "Dana\n9:50 AM\nAhoj Dana tu",
            "sender": "Dana",
            "snippet": "Ahoj Dana tu",
            "time_text": "9:50 AM",
            "unread_count": 0,
            "is_active": False,
        },
    ]

    thread_events = {
        0: [
            {
                "has_listitem": True,
                "is_other_class": True,
                "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:OWNER,alice-1)",
                "sender": "Alice",
                "sender_href": "https://www.linkedin.com/in/alice",
                "timestamp": "10:01 AM",
                "body": "Ahoj Alice tu",
            }
        ],
        1: [
            {
                "has_listitem": True,
                "is_other_class": True,
                "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:OWNER,bob-1)",
                "sender": "Bob",
                "sender_href": "https://www.linkedin.com/in/bob",
                "timestamp": "10:00 AM",
                "body": "Ahoj Bob tu",
            }
        ],
        2: [
            {
                "has_listitem": True,
                "is_other_class": True,
                "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:OWNER,charlie-1)",
                "sender": "Charlie",
                "sender_href": "https://www.linkedin.com/in/charlie",
                "timestamp": "9:55 AM",
                "body": "Ahoj Charlie tu",
            }
        ],
        3: [
            {
                "has_listitem": True,
                "is_other_class": True,
                "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:OWNER,dana-1)",
                "sender": "Dana",
                "sender_href": "https://www.linkedin.com/in/dana",
                "timestamp": "9:50 AM",
                "body": "Ahoj Dana tu",
            }
        ],
    }

    clicks: list[int] = []

    class FakeDMPage:
        url = "https://www.linkedin.com/messaging/thread/0/"
        active_idx = 0

        def goto(self, url: str, **kw):
            self.active_idx = 0
            self.url = "https://www.linkedin.com/messaging/thread/0/"
            return None

        def wait_for_timeout(self, ms: int) -> None:
            pass

        def evaluate(self, script: str, *args):
            if "msg-conversation-listitem" in script:
                return [dict(c) for c in sidebar_cards]
            if "msg-s-message-list__event" in script:
                return list(thread_events[self.active_idx])
            return []

        def locator(self, sel: str):
            page_ref = self

            class _Items:
                def count(self) -> int:
                    return 0

                @property
                def first(self):
                    return self

                def nth(self, idx: int):
                    class _Card:
                        def click(self, timeout: int = 4000) -> None:
                            clicks.append(idx)
                            page_ref.active_idx = idx
                            page_ref.url = f"https://www.linkedin.com/messaging/thread/{idx}/"
                            sidebar_cards[idx]["unread_count"] = 0

                    return _Card()

            return _Items()

    page = FakeDMPage()

    # Poll 1: Card 0 read without clicking (already active!); cards 1 & 2 clicked (cap=2); card 3 deferred!
    msgs1 = ad._poll_dms(page)
    assert [m.author_name for m in msgs1] == ["Alice", "Bob", "Charlie"]
    assert clicks == [1, 2]

    # Poll 2: Cards 0, 1, 2 skipped with ZERO clicks; only deferred card 3 is clicked!
    clicks.clear()
    msgs2 = ad._poll_dms(page)
    assert [m.author_name for m in msgs2] == ["Dana"]
    assert clicks == [3]

    # Poll 3: Inbox unchanged -> ZERO clicks total!
    clicks.clear()
    msgs3 = ad._poll_dms(page)
    assert msgs3 == []
    assert clicks == []

    # Poll 4: Bob sends a new message -> ONLY Bob's card (idx 1) is clicked!
    sidebar_cards[1]["snippet"] = "Nová správa od Boba"
    sidebar_cards[1]["raw_text"] = "Bob\n10:20 AM\nNová správa od Boba"
    sidebar_cards[1]["time_text"] = "10:20 AM"
    sidebar_cards[1]["unread_count"] = 1
    thread_events[1].append(
        {
            "has_listitem": True,
            "is_other_class": True,
            "event_urn": "urn:li:msg_message:(urn:li:fsd_profile:OWNER,bob-2)",
            "sender": "Bob",
            "sender_href": "https://www.linkedin.com/in/bob",
            "timestamp": "10:20 AM",
            "body": "Nová správa od Boba",
        }
    )
    clicks.clear()
    msgs4 = ad._poll_dms(page)
    assert [m.text for m in msgs4] == ["Nová správa od Boba"]
    assert clicks == [1]


def test_linkedin_comment_notifications_cache_age_filter_and_post_dedup(db, standard) -> None:
    from notme.adapters.linkedin_cdp import (
        LinkedInCDPAdapter,
        _extract_notification_age_hours,
        _notification_target_signature,
    )
    from notme.config import AccountConfig

    # 1) Trailing age parser ignores mid-sentence tokens like "5d ago" and parses actual trailing "10m"
    assert abs((_extract_notification_age_hours("Alice commented on your post: tried 5d ago! 10m") or 0) - (10 / 60)) < 0.01
    assert _extract_notification_age_hours("Bob commented on your post. Old note 5d") == 120.0
    assert _extract_notification_age_hours("Charlie commented on your post. Fresh", "2h") == 2.0

    # 2) Notification signature is invariant to relative age drift ("5m" -> "13h") but changes on grouped count bump
    t_5m = {
        "activity_urn": "urn:li:activity:7002",
        "post_url": "https://www.linkedin.com/feed/update/urn:li:activity:7002/",
        "comment_id": "8001",
        "reply_id": "",
        "notif_text": "Alice and 2 others commented on your post. Super článok! 5m",
    }
    t_13h = {**t_5m, "notif_text": "Alice and 2 others commented on your post. Super článok! 13h"}
    t_more = {**t_5m, "notif_text": "Alice and 3 others commented on your post. Super článok! 2m"}
    assert _notification_target_signature(t_5m) == _notification_target_signature(t_13h)
    assert _notification_target_signature(t_5m) != _notification_target_signature(t_more)

    # 3) Full _poll_comment_notifications caching, old-card skipping, and same-post deduplication
    acc = AccountConfig(
        id="li-cmt-cache",
        name="Jana Nováková",
        group="personal",
        platform="linkedin_cdp",
        handle="jananovakova",
        settings={
            "owner_name": "Jana Nováková",
            "max_comment_age_hours": 48.0,
            "max_post_navigations_per_poll": 3,
            "mentions_poll_interval_seconds": 7200,
            "inter_page_delay_min_seconds": 0,
            "inter_page_delay_max_seconds": 0,
        },
    )
    ad = LinkedInCDPAdapter(acc, db, standard)

    notif_cards = [
        # Two unseen notifications on the SAME post 7002 -> must navigate to 7002 ONLY ONCE!
        {
            "text": "Alice commented on your post. Prvý komentár! 5m",
            "age_text": "5m",
            "hrefs": ["https://www.linkedin.com/feed/update/urn:li:activity:7002/?commentUrn=urn%3Ali%3Acomment%3A8001"],
        },
        {
            "text": "Bob commented on your post. Druhý komentár! 4m",
            "age_text": "4m",
            "hrefs": ["https://www.linkedin.com/feed/update/urn:li:activity:7002/?commentUrn=urn%3Ali%3Acomment%3A8002"],
        },
        # Old notification (5d > 48h) -> MUST be skipped BEFORE page.goto()!
        {
            "text": "Old User commented on your post. Starý komentár 5d",
            "age_text": "5d",
            "hrefs": ["https://www.linkedin.com/feed/update/urn:li:activity:7099/?commentUrn=urn%3Ali%3Acomment%3A8099"],
        },
    ]
    post_comments = [
        {
            "component_key": "replaceableComment_urn:li:comment:(activity:7002,8001)",
            "author_name": "Alice",
            "author_url": "https://www.linkedin.com/in/alice/",
            "header_text": "Alice 1st 5m",
            "body": "Prvý komentár!",
            "body_x": 440,
        },
        {
            "component_key": "replaceableComment_urn:li:comment:(activity:7002,8002)",
            "author_name": "Bob",
            "author_url": "https://www.linkedin.com/in/bob/",
            "header_text": "Bob 1st 4m",
            "body": "Druhý komentár!",
            "body_x": 440,
        },
    ]

    navigated_urls: list[str] = []

    class FakeNotifPage:
        url = ""

        def goto(self, url: str, **kw):
            self.url = url
            navigated_urls.append(url)
            return None

        def wait_for_timeout(self, ms: int) -> None:
            pass

        def locator(self, sel: str):
            class _Empty:
                def count(self) -> int:
                    return 0
            return _Empty()

        def evaluate(self, script: str, *args):
            if "/feed/update/" in script and "anchors" in script:
                return [dict(c) for c in notif_cards]
            if "replaceableComment_" in script:
                return {"post_text": "Test post", "comments": list(post_comments)}
            return []

    page = FakeNotifPage()

    # Poll 1: visits notifications + post 7002 ONCE (NOT twice, and NEVER visits old post 7099!)
    msgs1 = ad._poll_comment_notifications(page)
    assert [m.external_id for m in msgs1] == ["li-cmt-8001", "li-cmt-8002"]
    post_navs_1 = [u for u in navigated_urls if "/feed/update/" in u]
    assert len(post_navs_1) == 1
    assert "7002" in post_navs_1[0]

    # Poll 2: relative timestamps age ("5m" -> "2h"), NO new comments -> ZERO post navigations!
    navigated_urls.clear()
    notif_cards[0]["text"] = "Alice commented on your post. Prvý komentár! 2h"
    notif_cards[0]["age_text"] = "2h"
    notif_cards[1]["text"] = "Bob commented on your post. Druhý komentár! 2h"
    notif_cards[1]["age_text"] = "2h"
    msgs2 = ad._poll_comment_notifications(page)
    assert msgs2 == []
    assert [u for u in navigated_urls if "/feed/update/" in u] == []

    # Poll 3: new grouped notification arrives -> visits 7002 ONCE and picks up comment 8003!
    navigated_urls.clear()
    notif_cards[0]["text"] = "Alice and 2 others commented on your post. 1m"
    notif_cards[0]["age_text"] = "1m"
    post_comments.append(
        {
            "component_key": "replaceableComment_urn:li:comment:(activity:7002,8003)",
            "author_name": "Charlie",
            "author_url": "https://www.linkedin.com/in/charlie/",
            "header_text": "Charlie 2nd 1m",
            "body": "Úplne nový komentár!",
            "body_x": 440,
        }
    )
    msgs3 = ad._poll_comment_notifications(page)
    assert "li-cmt-8003" in [m.external_id for m in msgs3]
    assert len([u for u in navigated_urls if "/feed/update/" in u]) == 1

    # Poll 4: empty my_posts_all notifications -> general /notifications/ fallback runs ONCE, then rate-limited!
    notif_cards.clear()
    navigated_urls.clear()
    ad._poll_comment_notifications(page)
    assert navigated_urls == [
        "https://www.linkedin.com/notifications/?filter=my_posts_all",
        "https://www.linkedin.com/notifications/",
    ]
    navigated_urls.clear()
    ad._poll_comment_notifications(page)
    assert navigated_urls == [
        "https://www.linkedin.com/notifications/?filter=my_posts_all",
    ]


def test_facebook_cdp_low_traffic_pacing_sleep_window_and_429_backoff(monkeypatch, db, standard) -> None:
    from datetime import datetime, timedelta, timezone
    from notme.adapters.facebook_cdp import FacebookProfileCDPAdapter
    from notme.config import AccountConfig, RuntimeSettings

    acc = AccountConfig(
        id="fb-pace",
        name="Jana Nováková",
        group="personal",
        platform="facebook_cdp",
        handle="jananovakova",
        settings={
            "owner_name": "Jana Nováková",
            "owner_uid": "555000111",
            "poll_interval_seconds": 900,
            "poll_jitter_ratio": 0.0,
            "challenge_cooldown_seconds": 3600,
            "max_challenge_cooldown_seconds": 86400,
            "inter_page_delay_min_seconds": 0,
            "inter_page_delay_max_seconds": 0,
        },
    )
    ad = FacebookProfileCDPAdapter(acc, db, standard)
    ad.runtime_settings = RuntimeSettings(
        timezone="Europe/Bratislava",
        sleep_start_hour=23,
        sleep_end_hour=7,
    )

    clock = {"now": datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)}
    monkeypatch.setattr(ad, "_now_utc", lambda: clock["now"])

    status_box = {"status": 200}
    opens = {"count": 0}

    class FakeResp:
        def __init__(self, status: int):
            self.status = status

    class FakeFBPage:
        url = "https://www.facebook.com/notifications/"

        def goto(self, url: str, **kw):
            self.url = url
            return FakeResp(status_box["status"])

        def wait_for_timeout(self, ms: int) -> None:
            pass

        def evaluate(self, script: str, *args):
            return []

        def locator(self, sel: str):
            class _Empty:
                def count(self) -> int:
                    return 0
            return _Empty()

        def close(self) -> None:
            pass

    class DummyPW:
        def stop(self) -> None:
            pass

    def _open():
        opens["count"] += 1
        return DummyPW(), None, None, FakeFBPage()

    monkeypatch.setattr(ad, "_open_page", _open)

    # 1) Initial poll runs normally
    ad.poll()
    assert opens["count"] == 1
    assert ad.last_poll_skipped is False
    assert ad.last_error == ""

    # 2) 3 minutes later -> skipped WITHOUT opening Chrome!
    clock["now"] += timedelta(minutes=3)
    ad.poll()
    assert opens["count"] == 1
    assert ad.last_poll_skipped is True
    assert "next poll due" in ad.last_skip_reason

    # 3) 16 minutes after initial poll -> runs again
    clock["now"] = datetime(2026, 12, 24, 10, 16, tzinfo=timezone.utc)
    ad.poll()
    assert opens["count"] == 2
    assert ad.last_poll_skipped is False

    # 4) Quiet sleep hours (01:30 UTC == 02:30 Europe/Bratislava) -> skipped WITHOUT opening Chrome!
    clock["now"] = datetime(2026, 12, 25, 1, 30, tzinfo=timezone.utc)
    ad.poll()
    assert opens["count"] == 2
    assert ad.last_poll_skipped is True
    assert ad.last_skip_reason == "paused during sleep hours"

    # 5) HTTP 429 on forced poll triggers exponential backoff cooldown
    status_box["status"] = 429
    ad.poll_forced()
    assert opens["count"] == 3
    assert "429" in ad.last_error

    # Next daytime automatic poll 10m later stays paused during cooldown (still reports error!)
    clock["now"] = datetime(2026, 12, 25, 1, 40, tzinfo=timezone.utc)
    ad.poll()
    assert opens["count"] == 3
    assert "cooldown active" in ad.last_error

    # After 1st 60m cooldown expires -> 2nd strike doubles cooldown to 120m!
    clock["now"] = datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc)
    ad.poll()
    assert opens["count"] == 4
    assert "429" in ad.last_error

    clock["now"] = datetime(2026, 12, 25, 10, 30, tzinfo=timezone.utc)
    ad.poll()
    assert opens["count"] == 4
    assert "cooldown active" in ad.last_error

    # 6) Manual forced poll after recovery succeeds and clears backoff!
    status_box["status"] = 200
    ad.poll_forced()
    assert opens["count"] == 5
    assert ad.last_error == ""
    assert ad._active_challenge_backoff(clock["now"].timestamp()) is None


def test_facebook_cdp_notification_cache_age_filter_and_nav_cap(db, standard) -> None:
    from notme.adapters.facebook_cdp import (
        FacebookProfileCDPAdapter,
        _extract_fb_notification_age_hours,
        _notification_target_signature,
    )
    from notme.config import AccountConfig

    # 1) Trailing age parser ignores mid-sentence tokens ("5d ago") and reads actual trailing timestamp
    assert abs((_extract_fb_notification_age_hours("Alice commented on your post: tried 5d ago! 10m") or 0) - (10 / 60)) < 0.01
    assert _extract_fb_notification_age_hours("Bob commented on your post. 3d") == 72.0
    assert _extract_fb_notification_age_hours("Peter komentoval váš príspevok. pred 3 dňami") == 72.0
    assert _extract_fb_notification_age_hours("Dana commented on your post", "2 hours ago") == 2.0

    # 2) Signature is invariant to relative age drift across EN/SK formats, changes on grouped count bump
    t_5m = {
        "post_token": "pfbid0AAA",
        "post_url": "https://www.facebook.com/jananovakova/posts/pfbid0AAA",
        "comment_id": "1001",
        "reply_comment_id": "",
        "notif_text": "Alice and 3 others commented on your post. 5m",
    }
    t_2h = {**t_5m, "notif_text": "Alice and 3 others commented on your post · 2 hours ago"}
    t_yest = {**t_5m, "notif_text": "Alice and 3 others commented on your post. Yesterday"}
    t_more = {**t_5m, "notif_text": "Alice and 4 others commented on your post. Just now"}
    assert _notification_target_signature(t_5m) == _notification_target_signature(t_2h)
    assert _notification_target_signature(t_5m) == _notification_target_signature(t_yest)
    assert _notification_target_signature(t_5m) != _notification_target_signature(t_more)

    t_sk_1 = {**t_5m, "notif_text": "Peter komentoval váš príspevok. pred 15 minútami"}
    t_sk_2 = {**t_5m, "notif_text": "Peter komentoval váš príspevok. pred 2 hodinami"}
    assert _notification_target_signature(t_sk_1) == _notification_target_signature(t_sk_2)

    # 3) Full _poll_notifications: old-card pre-filter, max_post_navigations_per_poll cap, and seen cache
    acc = AccountConfig(
        id="fb-notif-cache",
        name="Jana Nováková",
        group="personal",
        platform="facebook_cdp",
        handle="jananovakova",
        settings={
            "owner_name": "Jana Nováková",
            "owner_uid": "555000111",
            "max_comment_age_hours": 24.0,
            "max_post_navigations_per_poll": 1,
            "inter_page_delay_min_seconds": 0,
            "inter_page_delay_max_seconds": 0,
        },
    )
    ad = FacebookProfileCDPAdapter(acc, db, standard)

    raw_notifs = [
        {
            "href": "https://www.facebook.com/jananovakova/posts/pfbid0OLD?comment_id=9001&notif_t=feed_comment",
            "text": "Old Reader commented on your post. 3d",
            "age_text": "3d",
        },
        {
            "href": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=1001&notif_t=feed_comment",
            "text": "Alice and 3 others commented on your post. 5m",
            "age_text": "5m",
        },
        {
            "href": "https://www.facebook.com/jananovakova/posts/pfbid0BBB?comment_id=2001&notif_t=feed_comment",
            "text": "Bob commented on your post. 8m",
            "age_text": "8m",
        },
    ]

    comments_by_token = {
        "pfbid0AAA": [
            {
                "aria": "Comment by Alice 5m",
                "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=1001",
                "age_text": "5m",
                "author_name": "Alice",
                "author_url": "https://www.facebook.com/alice",
                "body": "Skvelý príspevok!",
            }
        ],
        "pfbid0BBB": [
            {
                "aria": "Comment by Bob 8m",
                "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0BBB?comment_id=2001",
                "age_text": "8m",
                "author_name": "Bob",
                "author_url": "https://www.facebook.com/bob",
                "body": "Ako to nastaviť?",
            }
        ],
    }

    navigated_urls: list[str] = []

    class FakeFBNotifPage:
        url = ""

        def goto(self, url: str, **kw):
            self.url = url
            navigated_urls.append(url)
            return None

        def wait_for_timeout(self, ms: int) -> None:
            pass

        def locator(self, sel: str):
            class _Empty:
                def count(self) -> int:
                    return 0
            return _Empty()

        def evaluate(self, script: str, *args):
            if "notif_t=" in script:
                return [dict(x) for x in raw_notifs]
            token = args[0] if args else ""
            return {"post_text": f"Post {token}", "comments": list(comments_by_token.get(token, []))}

    page = FakeFBNotifPage()

    # Poll 1: skips pfbid0OLD (3d > 24h) before navigating, opens pfbid0AAA ONLY (cap=1), defers pfbid0BBB!
    msgs1 = ad._poll_notifications(page, owner_uid="555000111")
    assert [m.external_id for m in msgs1] == ["fb-cdp-1001"]
    post_navs_1 = [u for u in navigated_urls if "/posts/" in u]
    assert len(post_navs_1) == 1
    assert "pfbid0AAA" in post_navs_1[0]

    # Poll 2: pfbid0AAA aged ("5m" -> "2 hours ago") -> skipped! Deferred pfbid0BBB is opened ONCE!
    navigated_urls.clear()
    raw_notifs[1]["text"] = "Alice and 3 others commented on your post. 2 hours ago"
    raw_notifs[1]["age_text"] = "2 hours ago"
    msgs2 = ad._poll_notifications(page, owner_uid="555000111")
    assert [m.external_id for m in msgs2] == ["fb-cdp-2001"]
    post_navs_2 = [u for u in navigated_urls if "/posts/" in u]
    assert len(post_navs_2) == 1
    assert "pfbid0BBB" in post_navs_2[0]

    # Poll 3: all notifications already seen -> ZERO post navigations!
    navigated_urls.clear()
    msgs3 = ad._poll_notifications(page, owner_uid="555000111")
    assert msgs3 == []
    assert [u for u in navigated_urls if "/posts/" in u] == []

    # Poll 4: new comment bumps grouped count ("3 others" -> "4 others") -> visits pfbid0AAA ONCE!
    navigated_urls.clear()
    raw_notifs[1]["text"] = "Alice and 4 others commented on your post. 1m"
    raw_notifs[1]["age_text"] = "1m"
    comments_by_token["pfbid0AAA"].append(
        {
            "aria": "Comment by Charlie 1m",
            "permalink": "https://www.facebook.com/jananovakova/posts/pfbid0AAA?comment_id=1002",
            "age_text": "1m",
            "author_name": "Charlie",
            "author_url": "https://www.facebook.com/charlie",
            "body": "Ďalšia otázka!",
        }
    )
    msgs4 = ad._poll_notifications(page, owner_uid="555000111")
    assert "fb-cdp-1002" in [m.external_id for m in msgs4]
    assert len([u for u in navigated_urls if "/posts/" in u]) == 1










