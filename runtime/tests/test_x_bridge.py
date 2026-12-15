"""Unit tests for the zero-browser X HTTP bridge (`notme.x_bridge`) and native X reply adapter."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from notme.adapters.x_cookie_api import XCookieAPIAdapter
from notme.config import AccountConfig
from notme.db import NotMeDB
from notme.models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly
from notme.standard import NotMeStandard
from notme.x_bridge.client import (
    XHttpClient,
    XHttpError,
    extract_tweet_id,
    make_post_dedup_key,
    x_weighted_length,
)
from notme.x_bridge.server import create_bridge_app


def _write_session(path: Path, auth_token: str = "tok_test", ct0: str = "ct0_test") -> Path:
    path.write_text(
        json.dumps(
            {
                "cookies": [
                    {"name": "auth_token", "value": auth_token, "domain": ".x.com"},
                    {"name": "ct0", "value": ct0, "domain": ".x.com"},
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


def test_x_weighted_length_urls_and_unicode() -> None:
    assert x_weighted_length("Hello world") == 11
    # Long URL counts as 23 chars
    assert x_weighted_length("Check https://example.com/very/long/path/with/many/segments?a=1&b=2") == 6 + 23
    # Emoji (astral code point) counts as 2
    assert x_weighted_length("Hi 😀") == 5


def test_extract_tweet_id() -> None:
    assert extract_tweet_id("2131566396899299683") == "2131566396899299683"
    assert extract_tweet_id("https://x.com/alice/status/2131566396899299683?s=20") == "2131566396899299683"
    assert extract_tweet_id("https://twitter.com/bob/statuses/1234567890") == "1234567890"
    with pytest.raises(XHttpError):
        extract_tweet_id("https://x.com/home")


def test_create_tweet_short_vs_long_dispatch(tmp_path: Path) -> None:
    sess = _write_session(tmp_path / "twitter.json")
    client = XHttpClient(session_file=sess, account_handle="alice")

    calls: list[tuple[str, dict[str, Any]]] = []

    def _fake_post(self: httpx.Client, url: str, **kwargs: Any) -> httpx.Response:
        calls.append((url, kwargs.get("json") or {}))
        if "createTweetNoteTweetMutation" in url:
            body = {"data": {"notetweet_create": {"tweet_results": {"rest_id": "999000222"}}}}
        else:
            body = {"data": {"create_tweet": {"tweet_results": {"result": {"rest_id": "999000111"}}}}}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    with patch.object(httpx.Client, "post", _fake_post):
        short_res = client.create_tweet("Short hello post")
        assert short_res["tweetId"] == "999000111"
        assert short_res["opName"] == "CreateTweet"
        assert short_res["postUrl"] == "https://x.com/alice/status/999000111"

        long_res = client.create_tweet("Long message " * 30)
        assert long_res["tweetId"] == "999000222"
        assert long_res["opName"] == "createTweetNoteTweetMutation"
        assert long_res["postUrl"] == "https://x.com/alice/status/999000222"

    assert "/CreateTweet" in calls[0][0]
    assert "/createTweetNoteTweetMutation" in calls[1][0]


def test_create_tweet_auto_refreshes_query_id_on_404(tmp_path: Path) -> None:
    sess = _write_session(tmp_path / "twitter.json")
    client = XHttpClient(session_file=sess, account_handle="alice")

    attempts = {"n": 0}

    def _fake_post(self: httpx.Client, url: str, **kwargs: Any) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return httpx.Response(404, text="Not Found", request=httpx.Request("POST", url))
        assert "NEW_QID_123" in url
        return httpx.Response(
            200,
            json={"data": {"create_tweet": {"tweet_results": {"rest_id": "777888999"}}}},
            request=httpx.Request("POST", url),
        )

    def _fake_refresh() -> dict[str, str]:
        client._query_ids["CreateTweet"] = "NEW_QID_123"
        return {"CreateTweet": "NEW_QID_123"}

    with patch.object(httpx.Client, "post", _fake_post), patch.object(client, "refresh_query_ids", _fake_refresh):
        res = client.create_tweet("Retry after rotation")
    assert res["tweetId"] == "777888999"
    assert attempts["n"] == 2


def test_create_tweet_detects_cloudflare_waf_block(tmp_path: Path) -> None:
    sess = _write_session(tmp_path / "twitter.json")
    client = XHttpClient(session_file=sess, account_handle="alice")

    def _waf_post(self: httpx.Client, url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(
            403,
            headers={"server": "cloudflare"},
            text="<html><title>Attention Required! | Cloudflare</title>You have been blocked</html>",
            request=httpx.Request("POST", url),
        )

    with patch.object(httpx.Client, "post", _waf_post):
        with pytest.raises(XHttpError) as exc_info:
            client.create_tweet("Check web.config machineKey")
    assert exc_info.value.waf_blocked is True
    assert exc_info.value.status_code == 403


def test_upload_media_blocks_path_traversal_and_ssrf(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("top-secret", encoding="utf-8")
    sess = _write_session(tmp_path / "twitter.json")

    client = XHttpClient(
        session_file=sess,
        account_handle="alice",
        allowed_local_dirs=[uploads],
        url_to_dir_map={"https://media.example.test/uploads/": uploads},
    )

    with pytest.raises(XHttpError):
        client._read_media_bytes(str(secret_file))

    with pytest.raises(XHttpError):
        client._read_media_bytes("https://media.example.test/uploads/../secret.txt")

    with pytest.raises(XHttpError):
        client._read_media_bytes("http://127.0.0.1:8080/internal")

    with pytest.raises(XHttpError):
        client._read_media_bytes("file:///etc/passwd")


def test_upload_media_chunked_video_and_status_polling(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    mp4 = uploads / "clip.mp4"
    mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100)
    sess = _write_session(tmp_path / "twitter.json")

    client = XHttpClient(
        session_file=sess,
        account_handle="alice",
        url_to_dir_map={"https://media.example.test/uploads/": uploads},
    )

    steps: list[str] = []

    def _fake_post(self: httpx.Client, url: str, **kwargs: Any) -> httpx.Response:
        cmd = (kwargs.get("data") or {}).get("command")
        steps.append(str(cmd))
        if cmd == "INIT":
            assert kwargs["data"]["media_type"] == "video/mp4"
            assert kwargs["data"]["media_category"] == "tweet_video"
            return httpx.Response(202, json={"media_id_string": "555111"}, request=httpx.Request("POST", url))
        if cmd == "APPEND":
            return httpx.Response(204, request=httpx.Request("POST", url))
        if cmd == "FINALIZE":
            return httpx.Response(
                200,
                json={"media_id_string": "555111", "processing_info": {"state": "pending", "check_after_secs": 0}},
                request=httpx.Request("POST", url),
            )
        raise AssertionError(f"Unexpected cmd {cmd}")

    def _fake_get(self: httpx.Client, url: str, **kwargs: Any) -> httpx.Response:
        steps.append("STATUS")
        return httpx.Response(
            200,
            json={"media_id_string": "555111", "processing_info": {"state": "succeeded"}},
            request=httpx.Request("GET", url),
        )

    with patch.object(httpx.Client, "post", _fake_post), patch.object(httpx.Client, "get", _fake_get), patch("time.sleep"):
        mid = client.upload_media("https://media.example.test/uploads/clip.mp4")

    assert mid == "555111"
    assert steps == ["INIT", "APPEND", "FINALIZE", "STATUS"]


def test_bridge_server_auth_dedup_and_delete_guards(tmp_path: Path) -> None:
    sess = _write_session(tmp_path / "twitter.json")
    client = XHttpClient(session_file=sess, account_handle="alice")
    app = create_bridge_app(
        client,
        api_key="super-secret-key",
        dedup_cache_path=tmp_path / "dedup.json",
        dedup_seconds=600,
    )
    tc = TestClient(app)

    # /health works without key
    assert tc.get("/health").json()["ok"] is True
    # /api/* rejects missing/wrong key
    assert tc.get("/api/session/twitter").status_code == 401
    assert tc.get("/api/session/twitter", headers={"X-API-Key": "wrong"}).status_code == 401

    # Post tweet twice -> second call is deduplicated and does NOT call create_tweet again
    mock_create = MagicMock(return_value={"tweetId": "111222333", "postUrl": "https://x.com/alice/status/111222333"})
    with patch.object(client, "create_tweet", mock_create):
        r1 = tc.post(
            "/api/twitter/tweet",
            headers={"X-API-Key": "super-secret-key"},
            json={"text": "Hello idempotent world"},
        )
        r2 = tc.post(
            "/api/twitter/tweet",
            headers={"X-API-Key": "super-secret-key"},
            json={"text": "Hello   idempotent\nworld"},
        )
    assert r1.status_code == 200 and r1.json()["success"] is True
    assert r2.status_code == 200 and r2.json()["deduplicated"] is True
    assert r2.json()["data"]["postUrl"] == "https://x.com/alice/status/111222333"
    assert mock_create.call_count == 1

    # Delete dryRun + expectText mismatch refusal
    with patch.object(
        client,
        "inspect_tweet",
        return_value={"exists": True, "tweetId": "111222333", "author": "alice", "text": "Actual text", "textMatches": False},
    ):
        r_bad = tc.post(
            "/api/twitter/delete",
            headers={"X-API-Key": "super-secret-key"},
            json={"url": "https://x.com/alice/status/111222333", "expectText": "Wrong text"},
        )
    assert r_bad.json()["success"] is False
    assert "did not match" in r_bad.json()["error"]


def test_x_cookie_adapter_native_public_reply(tmp_path: Path) -> None:
    sess = _write_session(tmp_path / "twitter.json")
    db = NotMeDB(tmp_path / "test.db")
    acc = AccountConfig(
        id="x-test",
        name="Test X",
        platform="x",
        group="personal",
        handle="@alice",
        adapter="x_cookie_api",
        settings={"session_file": str(sess)},
    )
    adapter = XCookieAPIAdapter(acc, db, NotMeStandard())
    msg = InboundMessage(
        account_id="x-test",
        account_name="Test X",
        account_group="personal",
        platform="x",
        tier=ChannelTier.TIER_2_READ,
        kind=MessageKind.COMMENT,
        external_id="x-tw-444555666",
        thread_id="444555666",
        author_id="99",
        author_handle="bob",
        author_name="Bob",
        text="@alice hello!",
        permalink="https://x.com/bob/status/444555666",
        meta={"tweet_id": "444555666", "tweet_url": "https://x.com/bob/status/444555666"},
    )

    with patch("notme.adapters.x_cookie_api.XHttpClient.create_tweet", return_value={"tweetId": "777", "postUrl": "https://x.com/alice/status/777"}) as m:
        ok = adapter.send_reply(msg, OutboundTextOnly(text="Hi Bob!"))
    assert ok is True
    m.assert_called_once_with("Hi Bob!", reply_to_id="444555666")
    assert make_post_dedup_key("a b") == make_post_dedup_key("a   b")


def test_create_tweet_retries_transient_344_and_226_across_edges(tmp_path: Path) -> None:
    sess = _write_session(tmp_path / "twitter.json")
    client = XHttpClient(session_file=sess, account_handle="alice")
    seen_urls: list[str] = []

    def _flaky_post(self: httpx.Client, url: str, **kwargs: Any) -> httpx.Response:
        seen_urls.append(url)
        if len(seen_urls) == 1:
            return httpx.Response(200, json={"errors": [{"code": 344, "message": "daily limit"}]}, request=httpx.Request("POST", url))
        if len(seen_urls) == 2:
            return httpx.Response(200, json={"errors": [{"code": 226, "message": "automated"}]}, request=httpx.Request("POST", url))
        return httpx.Response(
            200,
            json={"data": {"create_tweet": {"tweet_results": {"rest_id": "888999000"}}}},
            request=httpx.Request("POST", url),
        )

    with patch.object(httpx.Client, "post", _flaky_post), patch("time.sleep"):
        res = client.create_tweet("Transient shard test")
    assert res["tweetId"] == "888999000"
    assert len(seen_urls) == 3
    assert "x.com/i/api/graphql" in seen_urls[0]
    assert "api.x.com/graphql" in seen_urls[1]
