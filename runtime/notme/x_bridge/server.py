"""Drop-in SocialCrabs-compatible zero-browser HTTP bridge for X (Twitter).

Replaces heavy headless Chromium SocialCrabs instances with a tiny FastAPI daemon
powered by `XHttpClient`. Exposes the exact endpoints expected by Postiz
(`x.provider.ts`), health checks, and session keepalive timers:

- `GET  /health`
- `GET  /api/status`
- `GET  /api/session/twitter`
- `POST /api/session/keepalive/twitter`
- `POST /api/twitter/tweet`
- `POST /api/twitter/reply`
- `POST /api/twitter/inspect`
- `POST /api/twitter/delete`
- `POST /api/twitter/dm`
- `POST /api/twitter/block`
"""

from __future__ import annotations

import argparse
import asyncio
import hmac
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .client import XHttpClient, XHttpError, _atomic_write_json, make_post_dedup_key

log = logging.getLogger("notme.x_bridge")


class TweetRequest(BaseModel):
    text: str = ""
    media: list[str] = Field(default_factory=list)
    replyToId: str | None = None


class ReplyRequest(BaseModel):
    tweetId: str | None = None
    url: str | None = None
    tweetUrl: str | None = None
    text: str | None = None
    comment: str | None = None
    media: list[str] = Field(default_factory=list)


class InspectRequest(BaseModel):
    url: str | None = None
    tweetId: str | None = None
    expectText: str | None = None


class DeleteRequest(BaseModel):
    url: str | None = None
    tweetId: str | None = None
    expectText: str | None = None
    dryRun: bool = False


class DmRequest(BaseModel):
    conversationId: str | None = None
    recipientId: str | None = None
    text: str | None = None
    message: str | None = None


class BlockRequest(BaseModel):
    userId: str | None = None
    username: str | None = None
    screenName: str | None = None


class _IdempotencyCache:
    """Persistent atomic JSON cache preventing duplicate posts on client/Temporal retries."""

    def __init__(self, path: Path | None, ttl_seconds: int = 1800) -> None:
        self.path = path
        self.ttl = max(0, ttl_seconds)
        self._entries: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        if not self.path or not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._entries = raw
        except Exception as exc:
            log.warning("Could not load dedup cache %s: %s", self.path, exc)

    def _prune(self, now: float) -> None:
        keep_after = now - max(self.ttl, 86400)
        self._entries = {
            k: v for k, v in self._entries.items() if isinstance(v, dict) and float(v.get("ts", 0)) >= keep_after
        }

    def get(self, key: str) -> dict[str, Any] | None:
        if self.ttl <= 0:
            return None
        entry = self._entries.get(key)
        if not entry:
            return None
        if time.time() - float(entry.get("ts", 0)) <= self.ttl:
            return dict(entry)
        return None

    def put(self, key: str, value: dict[str, Any]) -> None:
        if self.ttl <= 0:
            return
        now = time.time()
        self._entries[key] = {**value, "ts": now}
        self._prune(now)
        if self.path:
            try:
                _atomic_write_json(self.path, self._entries, mode=0o600)
            except Exception as exc:
                log.warning("Could not persist dedup cache %s: %s", self.path, exc)


def create_bridge_app(
    client: XHttpClient,
    *,
    api_key: str,
    dedup_cache_path: Path | None = None,
    dedup_seconds: int = 1800,
    allow_no_auth: bool = False,
) -> FastAPI:
    """Create a FastAPI app wrapping XHttpClient with SocialCrabs-compatible endpoints."""
    if not api_key and not allow_no_auth:
        raise ValueError("api_key is required unless allow_no_auth=True")

    app = FastAPI(title="notme-x-bridge", docs_url=None, redoc_url=None, openapi_url=None)
    write_lock = asyncio.Lock()
    dedup = _IdempotencyCache(dedup_cache_path, ttl_seconds=dedup_seconds)

    def _check_auth(x_api_key: str | None) -> None:
        if allow_no_auth and not api_key:
            return
        if not x_api_key or not hmac.compare_digest(x_api_key, api_key):
            raise HTTPException(status_code=401, detail="Unauthorized")

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "ok": True,
            "mode": "http-cookie-api",
            "account": client.account_handle,
        }

    @app.get("/api/status")
    async def status(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> dict[str, Any]:
        _check_auth(x_api_key)
        return {
            "success": True,
            "mode": "http-cookie-api",
            "account": client.account_handle,
            "queryState": client.get_query_state(),
        }

    @app.get("/api/session/twitter")
    async def session_twitter(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> dict[str, Any]:
        _check_auth(x_api_key)
        res = await asyncio.to_thread(client.verify_session)
        return {"success": bool(res.get("loggedIn")), **res}

    @app.post("/api/session/keepalive/twitter")
    async def keepalive_twitter(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> dict[str, Any]:
        _check_auth(x_api_key)
        return await asyncio.to_thread(client.keepalive)

    @app.post("/api/twitter/tweet")
    async def post_tweet(
        req: TweetRequest,
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> dict[str, Any]:
        _check_auth(x_api_key)
        key = make_post_dedup_key(req.text, req.media, req.replyToId)
        async with write_lock:
            cached = dedup.get(key)
            if cached:
                log.warning(
                    "Duplicate tweet suppressed for @%s; returning cached %s",
                    client.account_handle,
                    cached.get("postUrl"),
                )
                return {
                    "success": True,
                    "deduplicated": True,
                    "url": cached.get("postUrl", ""),
                    "data": {
                        "postUrl": cached.get("postUrl", ""),
                        "tweetId": cached.get("tweetId", ""),
                    },
                }

            log.info(
                "Posting tweet for @%s (len=%d, media=%d)",
                client.account_handle,
                len(req.text or ""),
                len(req.media or []),
            )
            try:
                res = await asyncio.to_thread(
                    client.create_tweet,
                    req.text,
                    media=req.media,
                    reply_to_id=req.replyToId,
                )
            except XHttpError as exc:
                log.error("Error posting tweet for @%s: %s", client.account_handle, exc)
                return {
                    "success": False,
                    "error": str(exc),
                    "wafBlocked": exc.waf_blocked,
                    "xCodes": exc.x_codes,
                }
            except Exception as exc:
                log.exception("Unexpected error posting tweet for @%s", client.account_handle)
                return {"success": False, "error": str(exc)}

            dedup.put(key, {"tweetId": res["tweetId"], "postUrl": res["postUrl"]})
            log.info("Successfully posted tweet for @%s: %s", client.account_handle, res["postUrl"])
            return {
                "success": True,
                "url": res["postUrl"],
                "data": res,
            }

    @app.post("/api/twitter/reply")
    async def reply_tweet(
        req: ReplyRequest,
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> dict[str, Any]:
        _check_auth(x_api_key)
        target = req.tweetId or req.tweetUrl or req.url or ""
        text = req.text if req.text is not None else (req.comment or "")
        if not target:
            return {"success": False, "error": "Missing tweetId or url"}

        key = make_post_dedup_key(text, req.media, target)
        async with write_lock:
            cached = dedup.get(key)
            if cached:
                return {
                    "success": True,
                    "deduplicated": True,
                    "url": cached.get("postUrl", ""),
                    "data": {
                        "postUrl": cached.get("postUrl", ""),
                        "tweetId": cached.get("tweetId", ""),
                    },
                }
            try:
                res = await asyncio.to_thread(
                    client.create_tweet,
                    text,
                    media=req.media,
                    reply_to_id=target,
                )
            except XHttpError as exc:
                log.error("Error replying on @%s: %s", client.account_handle, exc)
                return {"success": False, "error": str(exc), "xCodes": exc.x_codes}
            except Exception as exc:
                log.exception("Unexpected error replying on @%s", client.account_handle)
                return {"success": False, "error": str(exc)}

            dedup.put(key, {"tweetId": res["tweetId"], "postUrl": res["postUrl"]})
            log.info("Successfully posted reply for @%s: %s", client.account_handle, res["postUrl"])
            return {"success": True, "url": res["postUrl"], "data": res}

    @app.post("/api/twitter/inspect")
    async def inspect_tweet(
        req: InspectRequest,
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> dict[str, Any]:
        _check_auth(x_api_key)
        target = req.tweetId or req.url or ""
        if not target:
            return {"success": False, "error": "Missing url or tweetId"}
        try:
            res = await asyncio.to_thread(client.inspect_tweet, target, expect_text=req.expectText)
            return {"success": True, "data": res}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    @app.post("/api/twitter/delete")
    async def delete_tweet(
        req: DeleteRequest,
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> dict[str, Any]:
        _check_auth(x_api_key)
        target = req.tweetId or req.url or ""
        if not target:
            return {"success": False, "error": "Missing url or tweetId"}
        async with write_lock:
            try:
                res = await asyncio.to_thread(
                    client.delete_tweet,
                    target,
                    expect_text=req.expectText,
                    dry_run=req.dryRun,
                )
                return {"success": True, "data": res}
            except Exception as exc:
                return {"success": False, "error": str(exc)}

    @app.post("/api/twitter/dm")
    async def send_dm(
        req: DmRequest,
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> dict[str, Any]:
        _check_auth(x_api_key)
        conv = req.conversationId or req.recipientId or ""
        text = req.text if req.text is not None else (req.message or "")
        async with write_lock:
            try:
                res = await asyncio.to_thread(client.send_dm, conv, text)
                return {"success": True, "data": res}
            except Exception as exc:
                return {"success": False, "error": str(exc)}

    @app.post("/api/twitter/block")
    async def block_user(
        req: BlockRequest,
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> dict[str, Any]:
        _check_auth(x_api_key)
        async with write_lock:
            try:
                res = await asyncio.to_thread(
                    client.block_user,
                    user_id=req.userId or "",
                    screen_name=req.screenName or req.username or "",
                )
                return {"success": True, "data": res}
            except Exception as exc:
                return {"success": False, "error": str(exc)}

    return app


def _parse_url_map(items: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        if k.strip() and v.strip():
            out[k.strip()] = v.strip()
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Zero-browser X HTTP cookie API bridge")
    parser.add_argument("--host", default=os.environ.get("X_BRIDGE_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", os.environ.get("X_BRIDGE_PORT", "3847"))))
    parser.add_argument("--session", default=os.environ.get("X_SESSION_FILE", ""), help="Path to twitter.json cookies file")
    parser.add_argument("--account", default=os.environ.get("X_ACCOUNT_HANDLE", ""), help="X handle without @")
    parser.add_argument(
        "--api-key-env",
        default="API_KEY",
        help="Environment variable containing the X-API-Key secret (default: API_KEY, fallback SOCIALCRABS_API_KEY)",
    )
    parser.add_argument("--query-cache", default=os.environ.get("X_QUERY_CACHE", ""), help="Path to shared GraphQL queryId cache")
    parser.add_argument("--dedup-cache", default=os.environ.get("X_DEDUP_CACHE", ""), help="Path to persistent dedup cache JSON")
    parser.add_argument("--dedup-seconds", type=int, default=int(os.environ.get("X_DEDUP_SECONDS", "1800")))
    parser.add_argument(
        "--allow-local-dir",
        action="append",
        default=[],
        help="Local directory allowed for direct media file reads (repeatable)",
    )
    parser.add_argument(
        "--url-map",
        action="append",
        default=[],
        help="Map URL prefix to local directory, format: https://host/uploads/=/path/to/uploads (repeatable)",
    )
    parser.add_argument(
        "--allow-media-host",
        action="append",
        default=[],
        help="Trusted media hostname allowed for HTTP fetch (repeatable)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
    )

    api_key = (
        os.environ.get(args.api_key_env, "").strip()
        or os.environ.get("SOCIALCRABS_API_KEY", "").strip()
        or os.environ.get("X_BRIDGE_API_KEY", "").strip()
    )
    if not api_key:
        raise SystemExit(f"Missing API key in env ({args.api_key_env} / SOCIALCRABS_API_KEY / X_BRIDGE_API_KEY)")

    session_path = Path(args.session) if args.session else None
    if not session_path or not session_path.is_file():
        raise SystemExit(f"Session file not found: {args.session!r}")

    dedup_path = Path(args.dedup_cache) if args.dedup_cache else (session_path.parent / "x-bridge-posted-cache.json")
    query_cache = Path(args.query_cache) if args.query_cache else (session_path.parent / "x-bridge-queryids.json")

    env_local_dirs = [p.strip() for p in os.environ.get("X_ALLOW_LOCAL_DIRS", "").split(":") if p.strip()]
    env_url_maps = [p.strip() for p in os.environ.get("X_URL_MAP", "").split(",") if p.strip()]
    env_hosts = [h.strip() for h in os.environ.get("X_ALLOW_MEDIA_HOSTS", "").split(",") if h.strip()]

    client = XHttpClient(
        session_file=session_path,
        account_handle=args.account,
        query_cache_path=query_cache,
        allowed_local_dirs=[*args.allow_local_dir, *env_local_dirs],
        url_to_dir_map=_parse_url_map([*args.url_map, *env_url_maps]),
        allowed_media_hosts={*args.allow_media_host, *env_hosts},
    )

    app = create_bridge_app(
        client,
        api_key=api_key,
        dedup_cache_path=dedup_path,
        dedup_seconds=args.dedup_seconds,
    )

    log.info("Starting notme-x-bridge for @%s on %s:%d (zero-browser HTTP mode)", args.account or "auto", args.host, args.port)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
