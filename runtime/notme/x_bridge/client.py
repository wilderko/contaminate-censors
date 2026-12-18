"""Zero-browser X (Twitter) HTTP API client using session cookies (`auth_token` + `ct0`).

Supports:
- Session verification & keepalive (`GET /i/api/1.1/account/multi/list.json`)
- Chunked image, GIF, and MP4 video uploads (`upload.x.com/i/media/upload.json`)
- Standard tweets (`CreateTweet`, <= 280 weighted chars)
- Long Premium tweets (`createTweetNoteTweetMutation`, > 280 weighted chars)
- Replies / threads (`reply.in_reply_to_tweet_id`)
- Tweet inspection (`TweetResultByRestId`) and deletion (`DeleteTweet`)
- Direct Messages (`1.1/dm/new2.json`) and user blocking (`1.1/blocks/create.json`)
- Automatic zero-browser GraphQL queryId & Relay providedVariables discovery from x.com bundles
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import mimetypes
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import httpx

log = logging.getLogger(__name__)

# Standard public X web-app bearer token embedded in x.com frontend bundle
X_WEB_BEARER = (
    "Bearer AAAAAAAAAAAAAAAAAAAAANRILgAAAAAAnNwIzUejRCOuH5E6I8xnZz4puTs"
    "%3D1Zv7ttfk8LF81IUq16cHjhLTvJu4FA33AGWWjCpTnA"
)
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36"
)

# Verified live X x-web Relay GraphQL operation IDs (auto-refreshed on 404/422)
DEFAULT_QUERY_IDS: dict[str, str] = {
    "CreateTweet": "6RZkBTvi5m6wHTjLwhrE4Q",
    "createTweetNoteTweetMutation": "ZVwYoQARqnxeLYfdsiT8Rg",
    "TweetResultByRestId": "xBkKE4nKrQakPeV3-kd3Kg",
    "DeleteTweet": "VaenaVgh5q5ih7kvyVjgtg",
}

DEFAULT_PROVIDED_VARIABLES: dict[str, bool] = {
    "__relay_internal__pv__xclientsfeaturesappviewerisloggedinrelayprovider": True,
    "__relay_internal__pv__replydownvoteenabledrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestweetcomponentspostctapostctafetchenabledrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestweetcomponentsgrokanalyzepostrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestranslationgroktranslatedpostenabledrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestranslationnoteautotranslationenabledrelayprovider": False,
    "__relay_internal__pv__composerv2enabledrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestweetliveeventpostcontextliveeventpostcontextenabledrelayprovider": False,
    "__relay_internal__pv__xclientsfeaturestweetsportspostcontextenabledrelayprovider": False,
}

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_TWEET_ID_RE = re.compile(r"(?:/status(?:es)?/|^)(\d{5,25})(?:[/?#]|$)")

_CHUNK_SIZE = 4 * 1024 * 1024  # 4 MiB per APPEND segment
_MAX_IMAGE_BYTES = 15 * 1024 * 1024
_MAX_VIDEO_BYTES = 512 * 1024 * 1024


class XHttpError(RuntimeError):
    """Structured error raised by XHttpClient."""

    def __init__(self, message: str, *, status_code: int = 0, x_codes: list[int] | None = None, waf_blocked: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.x_codes = x_codes or []
        self.waf_blocked = waf_blocked


def x_weighted_length(text: str) -> int:
    """Compute X's weighted character count (t.co URLs = 23, CJK/emojis = 2, Latin/BMP = 1)."""
    if not text:
        return 0
    # Replace URLs with 23 ASCII placeholder characters
    normalized = _URL_RE.sub("x" * 23, text)
    weight = 0
    for ch in normalized:
        cp = ord(ch)
        if (
            cp > 0xFFFF  # Astral planes (emojis, etc.)
            or 0x1100 <= cp <= 0x11FF  # Hangul Jamo
            or 0x2E80 <= cp <= 0x9FFF  # CJK Radicals / Ideographs / Kana
            or 0xAC00 <= cp <= 0xD7AF  # Hangul Syllables
            or 0xF900 <= cp <= 0xFAFF  # CJK Compatibility Ideographs
            or 0xFE10 <= cp <= 0xFE6F  # CJK Vertical/Small forms
            or 0xFF00 <= cp <= 0xFF60  # Fullwidth ASCII/punctuation
            or 0xFFE0 <= cp <= 0xFFE6
        ):
            weight += 2
        else:
            weight += 1
    return weight


def extract_tweet_id(id_or_url: str) -> str:
    """Extract numeric tweet ID from a raw ID or x.com/twitter.com status URL."""
    s = (id_or_url or "").strip()
    if s.isdigit():
        return s
    m = _TWEET_ID_RE.search(s)
    if m:
        return m.group(1)
    raise XHttpError(f"Could not extract numeric tweet ID from: {id_or_url!r}")


def _detect_mime(data: bytes, source_hint: str = "", content_type_hint: str = "") -> str:
    """Detect image/video MIME type reliably from magic bytes, Content-Type, and extension."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "video/mp4"

    ct = (content_type_hint or "").split(";")[0].strip().lower()
    if ct in ("image/jpeg", "image/jpg", "image/png", "image/gif", "image/webp", "video/mp4", "video/quicktime"):
        return "image/jpeg" if ct == "image/jpg" else ct

    clean_path = source_hint.split("?")[0].split("#")[0]
    guessed, _ = mimetypes.guess_type(clean_path)
    if guessed:
        return "image/jpeg" if guessed == "image/jpg" else guessed
    return "application/octet-stream"


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _validate_public_url(url: str, allowed_hosts: set[str] | None = None) -> None:
    """SSRF guard for fetching remote media URLs."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise XHttpError(f"Unsupported media URL scheme: {parsed.scheme!r}")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise XHttpError("Media URL missing hostname")
    if allowed_hosts and host in allowed_hosts:
        return
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        raise XHttpError(f"Refused media fetch from local hostname: {host}")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError as exc:
        raise XHttpError(f"DNS lookup failed for media host {host}: {exc}") from exc
    if not infos:
        raise XHttpError(f"No IP addresses resolved for media host {host}")
    for info in infos:
        addr = info[4][0]
        if _is_forbidden_ip(addr):
            raise XHttpError(f"Refused media fetch from private/loopback IP {addr} ({host})")


def _atomic_write_json(path: Path, payload: Any, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _extract_tweet_id_from_create_response(data: dict[str, Any]) -> str:
    """Extract created tweet rest_id from CreateTweet or createTweetNoteTweetMutation JSON."""
    root = data.get("data") or {}
    for key in ("create_tweet", "notetweet_create"):
        node = root.get(key)
        if not isinstance(node, dict):
            continue
        tr = node.get("tweet_results")
        if not isinstance(tr, dict):
            continue
        for candidate in (
            tr.get("rest_id"),
            (tr.get("result") or {}).get("rest_id") if isinstance(tr.get("result"), dict) else None,
            ((tr.get("result") or {}).get("tweet") or {}).get("rest_id")
            if isinstance(tr.get("result"), dict) and isinstance((tr.get("result") or {}).get("tweet"), dict)
            else None,
        ):
            if candidate and str(candidate).isdigit():
                return str(candidate)
    return ""


def _extract_tweet_info(data: dict[str, Any]) -> dict[str, Any] | None:
    """Extract normalized tweet details from TweetResultByRestId response."""
    root = (data.get("data") or {}).get("tweet_result_by_rest_id")
    if not isinstance(root, dict):
        return None
    result = root.get("result")
    if not isinstance(result, dict):
        return None
    typename = str(result.get("__typename") or "")
    if typename == "TweetWithVisibilityResults" and isinstance(result.get("tweet"), dict):
        result = result["tweet"]
        typename = str(result.get("__typename") or "")
    if typename in ("TweetTombstone", "TweetUnavailable"):
        return None

    rest_id = str(result.get("rest_id") or root.get("rest_id") or "")
    if not rest_id:
        return None

    # Note tweet (long post) carries full text under note_tweet.note_tweet_results.result.text
    note_text = ""
    nt = result.get("note_tweet")
    if isinstance(nt, dict):
        ntr = nt.get("note_tweet_results")
        if isinstance(ntr, dict) and isinstance(ntr.get("result"), dict):
            note_text = str(ntr["result"].get("text") or "")

    legacy = result.get("legacy") if isinstance(result.get("legacy"), dict) else {}
    text = note_text or str(legacy.get("full_text") or result.get("text") or "")

    author = ""
    core = result.get("core")
    if isinstance(core, dict):
        ur = core.get("user_results")
        if isinstance(ur, dict) and isinstance(ur.get("result"), dict):
            u = ur["result"]
            author = str((u.get("core") or {}).get("screen_name") or (u.get("legacy") or {}).get("screen_name") or "")

    return {
        "tweetId": rest_id,
        "author": author,
        "text": text,
    }


def _normalize_text_for_match(text: str) -> str:
    no_urls = _URL_RE.sub(" ", text or "")
    return re.sub(r"[\s\u200b-\u200d\ufeff]+", " ", no_urls).strip().lower()


class XHttpClient:
    """Zero-browser X HTTP API client backed by Playwright/SocialCrabs session JSON or env cookies."""

    def __init__(
        self,
        *,
        session_file: str | Path | None = None,
        cookies: dict[str, str] | None = None,
        account_handle: str = "",
        query_cache_path: str | Path | None = None,
        allowed_local_dirs: list[str | Path] | None = None,
        url_to_dir_map: dict[str, str | Path] | None = None,
        allowed_media_hosts: set[str] | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 30.0,
    ) -> None:
        self.session_file = Path(session_file) if session_file else None
        self._explicit_cookies = dict(cookies) if cookies else None
        self.account_handle = account_handle.lstrip("@")
        self.query_cache_path = Path(query_cache_path) if query_cache_path else None
        self.allowed_local_dirs = [Path(d).resolve() for d in (allowed_local_dirs or [])]
        self.url_to_dir_map = {
            k.rstrip("/") + "/": Path(v).resolve() for k, v in (url_to_dir_map or {}).items() if k and v
        }
        self.allowed_media_hosts = {h.lower() for h in (allowed_media_hosts or set())}
        self.user_agent = user_agent
        self.timeout = timeout

        self._lock = threading.Lock()
        self._query_ids: dict[str, str] = dict(DEFAULT_QUERY_IDS)
        self._provided_vars: dict[str, bool] = dict(DEFAULT_PROVIDED_VARIABLES)
        self._load_query_cache()

    # ------------------------------------------------------------------
    # Cookies & headers
    # ------------------------------------------------------------------

    def load_cookies(self) -> dict[str, str]:
        if self._explicit_cookies:
            if self._explicit_cookies.get("auth_token") and self._explicit_cookies.get("ct0"):
                return dict(self._explicit_cookies)
            return {}
        if not self.session_file or not self.session_file.is_file():
            return {}
        try:
            data = json.loads(self.session_file.read_text(encoding="utf-8"))
        except Exception as exc:
            log.warning("Failed to read X session file %s: %s", self.session_file, exc)
            return {}
        out: dict[str, str] = {}
        raw_cookies = data.get("cookies") or []
        for domain_token in ("twitter.com", "x.com"):
            for item in raw_cookies:
                dom = str(item.get("domain") or "")
                if domain_token in dom:
                    name = str(item.get("name") or "")
                    val = str(item.get("value") or "")
                    if name and val:
                        out[name] = val
        return out if (out.get("auth_token") and out.get("ct0")) else {}

    def _persist_rotated_ct0(self, resp: httpx.Response, current_ct0: str) -> None:
        new_ct0 = resp.cookies.get("ct0")
        if not new_ct0 or new_ct0 == current_ct0:
            return
        with self._lock:
            if self._explicit_cookies is not None:
                self._explicit_cookies["ct0"] = new_ct0
                return
            if not self.session_file or not self.session_file.is_file():
                return
            try:
                data = json.loads(self.session_file.read_text(encoding="utf-8"))
                updated = False
                for item in data.get("cookies") or []:
                    if item.get("name") == "ct0" and ("x.com" in str(item.get("domain") or "") or "twitter.com" in str(item.get("domain") or "")):
                        item["value"] = new_ct0
                        updated = True
                if updated:
                    _atomic_write_json(self.session_file, data, mode=0o600)
                    log.info("Persisted rotated ct0 cookie to %s", self.session_file)
            except Exception as exc:
                log.warning("Failed to persist rotated ct0 cookie: %s", exc)

    def _http_client(self, *, timeout: float | None = None) -> httpx.Client:
        """Create an httpx.Client with HTTP/2 enabled when h2 is installed (matching Chrome)."""
        t = timeout if timeout is not None else self.timeout
        try:
            return httpx.Client(timeout=t, http2=True)
        except ImportError:
            return httpx.Client(timeout=t)

    def _headers(
        self,
        cookies: dict[str, str],
        *,
        referer: str = "https://x.com/home",
        json_body: bool = False,
        same_origin: bool = False,
    ) -> dict[str, str]:
        # Send the full authenticated x.com cookie jar (including twid, guest_id, __cuid,
        # personalization_id, cf_clearance, d_prefs, etc.), not just auth_token/ct0, so X's
        # anti-automation scoring sees the real browser session identity.
        cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items() if k and v)
        hdrs = {
            "authorization": X_WEB_BEARER,
            "x-csrf-token": cookies["ct0"],
            "x-twitter-auth-type": "OAuth2Session",
            "x-twitter-active-user": "yes",
            "x-twitter-client-language": cookies.get("lang") or "en",
            "accept": "*/*",
            "accept-language": "en-US,en;q=0.9",
            "user-agent": self.user_agent,
            "sec-ch-ua": '"Google Chrome";v="145", "Chromium";v="145", "Not:A-Brand";v="99"',
            "sec-ch-ua-mobile": "?0",
            "sec-ch-ua-platform": '"Linux"',
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-origin" if same_origin else "same-site",
            "referer": referer,
            "origin": "https://x.com",
            "cookie": cookie_str,
        }
        if json_body:
            hdrs["content-type"] = "application/json"
        return hdrs

    def _require_cookies(self) -> dict[str, str]:
        cookies = self.load_cookies()
        if not cookies:
            raise XHttpError("Missing auth_token/ct0 cookies in session file")
        return cookies

    # ------------------------------------------------------------------
    # GraphQL Query ID cache & live auto-discovery (zero browser)
    # ------------------------------------------------------------------

    def _load_query_cache(self) -> None:
        if not self.query_cache_path or not self.query_cache_path.is_file():
            return
        try:
            raw = json.loads(self.query_cache_path.read_text(encoding="utf-8"))
            if isinstance(raw.get("query_ids"), dict):
                self._query_ids.update({k: str(v) for k, v in raw["query_ids"].items() if v})
            if isinstance(raw.get("provided_vars"), dict):
                self._provided_vars.update({k: bool(v) for k, v in raw["provided_vars"].items()})
        except Exception as exc:
            log.warning("Failed to load X queryId cache %s: %s", self.query_cache_path, exc)

    def get_query_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "query_ids": dict(self._query_ids),
                "provided_vars_count": len(self._provided_vars),
            }

    def refresh_query_ids(self) -> dict[str, str]:
        """Discover live Relay GraphQL queryIds & providedVariables from x.com JS bundles via curl+httpx."""
        cookies = self._require_cookies()
        cookie_hdr = f"auth_token={cookies['auth_token']}; ct0={cookies['ct0']}"
        try:
            html = subprocess.check_output(
                [
                    "curl",
                    "-sS",
                    "-L",
                    "--max-time",
                    "20",
                    "-H",
                    f"User-Agent: {self.user_agent}",
                    "-H",
                    "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "-H",
                    f"Cookie: {cookie_hdr}",
                    "https://x.com/home",
                ],
                text=True,
                timeout=25,
            )
        except Exception as exc:
            raise XHttpError(f"Failed fetching x.com/home for queryId discovery: {exc}") from exc

        entry_matches = re.findall(r"https://abs\.twimg\.com/x-web/x-web/entry-client-[A-Za-z0-9_-]+\.js", html)
        if not entry_matches:
            raise XHttpError("Could not locate x-web entry-client JS bundle in x.com/home HTML")

        base_url = "https://abs.twimg.com/x-web/x-web/"
        discovered_ids: dict[str, str] = {}
        discovered_pvs: dict[str, bool] = {}

        target_ops = {"CreateTweet", "createTweetNoteTweetMutation", "TweetResultByRestId"}
        param_re = re.compile(
            r"params:\{id:`([^`]+)`,metadata:\{[^}]*\},name:`([^`]+)`,operationKind:`(?:mutation|query)`"
            r"(?:,text:null)?(?:,providedVariables:\{([^}]+)\})?"
        )

        with httpx.Client(timeout=15.0) as client:
            entry_js = client.get(entry_matches[0]).text
            top_chunks = sorted(set(re.findall(r"assets/[A-Za-z0-9_-]+\.js", entry_js)))

            # Collect full Vite mapDeps asset list from entry chunks
            all_chunks: set[str] = set(top_chunks)
            def _extract_refs(ch: str) -> list[str]:
                try:
                    t = client.get(base_url + ch).text
                    return re.findall(r"assets/[A-Za-z0-9_-]+\.js", t)
                except Exception:
                    return []

            with ThreadPoolExecutor(max_workers=24) as pool:
                for refs in pool.map(_extract_refs, top_chunks[:40]):
                    if len(refs) > 50:
                        all_chunks.update(refs)

            def _scan_chunk(ch: str) -> list[tuple[str, str, str]]:
                try:
                    t = client.get(base_url + ch).text
                except Exception:
                    return []
                if not any(op in t for op in target_ops):
                    return []
                found: list[tuple[str, str, str]] = []
                for m in param_re.finditer(t):
                    op_name = m.group(2)
                    if op_name in target_ops:
                        found.append((op_name, m.group(1), m.group(3) or ""))
                return found

            with ThreadPoolExecutor(max_workers=32) as pool:
                for hits in pool.map(_scan_chunk, sorted(all_chunks)):
                    for op_name, qid, pv_raw in hits:
                        discovered_ids[op_name] = qid
                        for pv_key in re.findall(r"(__relay_internal__pv__[A-Za-z0-9_]+)\s*:", pv_raw):
                            discovered_pvs[pv_key] = "viewerisloggedin" in pv_key.lower()

        if not discovered_ids:
            raise XHttpError("QueryId discovery scanned x-web chunks but found no matching mutations")

        with self._lock:
            self._query_ids.update(discovered_ids)
            if discovered_pvs:
                self._provided_vars.update(discovered_pvs)
            snapshot = {
                "updated_at": time.time(),
                "query_ids": dict(self._query_ids),
                "provided_vars": dict(self._provided_vars),
            }
            if self.query_cache_path:
                try:
                    _atomic_write_json(self.query_cache_path, snapshot, mode=0o640)
                except Exception as exc:
                    log.warning("Could not write queryId cache %s: %s", self.query_cache_path, exc)

        log.info("Refreshed X GraphQL queryIds: %s", discovered_ids)
        return discovered_ids

    # ------------------------------------------------------------------
    # Session health & keepalive
    # ------------------------------------------------------------------

    def verify_session(self) -> dict[str, Any]:
        """Verify X session via fast zero-browser REST endpoint (~150ms)."""
        cookies = self.load_cookies()
        if not cookies:
            return {"loggedIn": False, "error": "Missing auth_token/ct0 cookies"}

        last_err = ""
        for attempt in range(2):
            try:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.get(
                        "https://x.com/i/api/1.1/account/multi/list.json",
                        headers=self._headers(cookies),
                    )
                self._persist_rotated_ct0(resp, cookies["ct0"])
                if resp.status_code == 200:
                    users = resp.json().get("users") or []
                    if users:
                        u = users[0]
                        screen_name = str(u.get("screen_name") or self.account_handle)
                        user_id = str(u.get("user_id") or "")
                        if screen_name and not self.account_handle:
                            self.account_handle = screen_name
                        return {
                            "loggedIn": True,
                            "username": screen_name,
                            "userId": user_id,
                            "mode": "http-api",
                        }
                    return {"loggedIn": False, "error": "Empty users list from account/multi/list.json"}
                if resp.status_code in (401, 403):
                    return {"loggedIn": False, "error": f"X session rejected (HTTP {resp.status_code})"}
                last_err = f"HTTP {resp.status_code}: {resp.text[:160]}"
            except Exception as exc:
                last_err = str(exc)
            if attempt == 0:
                time.sleep(1.0)

        return {"loggedIn": False, "transient": True, "error": f"Session check failed: {last_err}"}

    def keepalive(self) -> dict[str, Any]:
        """Keep X cookies warm and persist any rotated ct0."""
        status = self.verify_session()
        if not status.get("loggedIn"):
            return {"success": False, **status}
        cookies = self.load_cookies()
        if cookies:
            try:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.get(
                        "https://x.com/i/api/2/notifications/mentions.json",
                        headers=self._headers(cookies, referer="https://x.com/notifications/mentions"),
                        params={"count": "1"},
                    )
                    self._persist_rotated_ct0(resp, cookies["ct0"])
            except Exception as exc:
                log.debug("Keepalive secondary ping warning: %s", exc)
        return {"success": True, **status}

    # ------------------------------------------------------------------
    # Media download & chunked upload (image / GIF / MP4 video)
    # ------------------------------------------------------------------

    def _read_media_bytes(self, source: str) -> tuple[bytes, str]:
        """Load media bytes safely from mapped local dir, allowed local dir, or public HTTPS URL."""
        src = (source or "").strip()
        if not src:
            raise XHttpError("Empty media source")

        # 1. Check URL-to-local-directory mapping first (e.g. Postiz /uploads/ on same host)
        for prefix, base_dir in self.url_to_dir_map.items():
            if src.startswith(prefix):
                rel = unquote(src[len(prefix) :].split("?")[0].split("#")[0]).lstrip("/")
                candidate = (base_dir / rel).resolve()
                if not candidate.is_relative_to(base_dir):
                    raise XHttpError(f"Path traversal blocked for media URL: {src}")
                if candidate.is_file():
                    data = candidate.read_bytes()
                    return data, _detect_mime(data, source_hint=str(candidate))

        # 2. Remote HTTP(S) URL with SSRF protection on every redirect hop
        if src.startswith(("http://", "https://")):
            _validate_public_url(src, self.allowed_media_hosts)

            def _check_redirect(request: httpx.Request) -> None:
                _validate_public_url(str(request.url), self.allowed_media_hosts)

            with httpx.Client(
                timeout=60.0,
                follow_redirects=True,
                event_hooks={"request": [_check_redirect]},
            ) as client:
                with client.stream("GET", src) as resp:
                    if resp.status_code != 200:
                        raise XHttpError(f"Failed fetching media {src}: HTTP {resp.status_code}")
                    ct = resp.headers.get("content-type", "")
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes(chunk_size=262144):
                        total += len(chunk)
                        if total > _MAX_VIDEO_BYTES:
                            raise XHttpError(f"Media exceeds maximum allowed size ({_MAX_VIDEO_BYTES} bytes)")
                        chunks.append(chunk)
                    data = b"".join(chunks)
            return data, _detect_mime(data, source_hint=src, content_type_hint=ct)

        # 3. Local filesystem path — strictly bounded to allowed_local_dirs
        if not self.allowed_local_dirs:
            raise XHttpError(f"Local file media paths are disabled: {src}")
        candidate = Path(src).resolve()
        if not any(candidate.is_relative_to(d) for d in self.allowed_local_dirs):
            raise XHttpError(f"Refused local media path outside allowed directories: {src}")
        if not candidate.is_file():
            raise XHttpError(f"Local media file not found: {src}")
        size = candidate.stat().st_size
        if size > _MAX_VIDEO_BYTES:
            raise XHttpError(f"Media file too large: {size} bytes")
        data = candidate.read_bytes()
        return data, _detect_mime(data, source_hint=str(candidate))

    def upload_media(self, source: str) -> str:
        """Upload an image, GIF, or MP4 video via X chunked upload API; return media_id_string."""
        cookies = self._require_cookies()
        data, mime = self._read_media_bytes(source)
        if not data:
            raise XHttpError(f"Media is empty: {source}")

        is_video = mime.startswith("video/")
        is_gif = mime == "image/gif"
        if not is_video and len(data) > _MAX_IMAGE_BYTES:
            raise XHttpError(f"Image exceeds 15 MiB limit ({len(data)} bytes)")

        if is_video:
            category = "tweet_video"
        elif is_gif:
            category = "tweet_gif"
        else:
            category = "tweet_image"

        upload_url = "https://upload.x.com/i/media/upload.json"
        hdrs = self._headers(cookies, referer="https://x.com/compose/post")

        with httpx.Client(timeout=120.0) as client:
            # 1. INIT
            r_init = client.post(
                upload_url,
                headers=hdrs,
                data={
                    "command": "INIT",
                    "total_bytes": str(len(data)),
                    "media_type": mime,
                    "media_category": category,
                },
            )
            self._persist_rotated_ct0(r_init, cookies["ct0"])
            if r_init.status_code not in (200, 201, 202):
                raise XHttpError(
                    f"X media INIT failed (HTTP {r_init.status_code}): {r_init.text[:300]}",
                    status_code=r_init.status_code,
                )
            media_id = str(r_init.json().get("media_id_string") or "")
            if not media_id:
                raise XHttpError(f"X media INIT returned no media_id_string: {r_init.text[:200]}")

            # 2. APPEND (4 MiB chunks)
            seg_idx = 0
            for offset in range(0, len(data), _CHUNK_SIZE):
                chunk = data[offset : offset + _CHUNK_SIZE]
                r_app = client.post(
                    upload_url,
                    headers=hdrs,
                    data={
                        "command": "APPEND",
                        "media_id": media_id,
                        "segment_index": str(seg_idx),
                    },
                    files={"media": ("blob", chunk, "application/octet-stream")},
                )
                if r_app.status_code not in (200, 201, 202, 204):
                    raise XHttpError(
                        f"X media APPEND segment {seg_idx} failed (HTTP {r_app.status_code}): {r_app.text[:300]}",
                        status_code=r_app.status_code,
                    )
                seg_idx += 1

            # 3. FINALIZE
            r_fin = client.post(
                upload_url,
                headers=hdrs,
                data={"command": "FINALIZE", "media_id": media_id},
            )
            if r_fin.status_code not in (200, 201, 202):
                raise XHttpError(
                    f"X media FINALIZE failed (HTTP {r_fin.status_code}): {r_fin.text[:300]}",
                    status_code=r_fin.status_code,
                )
            fin_body = r_fin.json()
            proc = fin_body.get("processing_info")

            # 4. STATUS polling (for async video / animated GIF transcoding)
            deadline = time.monotonic() + 180.0
            while isinstance(proc, dict) and proc.get("state") in ("pending", "in_progress"):
                if time.monotonic() > deadline:
                    raise XHttpError(f"X media processing timed out for media_id={media_id}")
                wait_s = max(1, min(int(proc.get("check_after_secs", 2)), 10))
                time.sleep(wait_s)
                r_st = client.get(
                    upload_url,
                    headers=hdrs,
                    params={"command": "STATUS", "media_id": media_id},
                )
                if r_st.status_code != 200:
                    raise XHttpError(
                        f"X media STATUS failed (HTTP {r_st.status_code}): {r_st.text[:300]}",
                        status_code=r_st.status_code,
                    )
                proc = r_st.json().get("processing_info")

            if isinstance(proc, dict) and proc.get("state") == "failed":
                err = proc.get("error") or {}
                raise XHttpError(f"X media processing failed: {err.get('message') or err}")

        return media_id

    # ------------------------------------------------------------------
    # Create Tweet / Long Note Tweet / Reply
    # ------------------------------------------------------------------

    def create_tweet(
        self,
        text: str,
        *,
        media: list[str] | None = None,
        reply_to_id: str | None = None,
    ) -> dict[str, Any]:
        """Publish a tweet, Premium long post (>280 chars), or reply via X GraphQL API."""
        cookies = self._require_cookies()
        clean_text = (text or "").strip()
        media_list = [m for m in (media or []) if isinstance(m, str) and m.strip()]
        if not clean_text and not media_list:
            raise XHttpError("Cannot publish empty tweet without text or media")

        # Upload media before calling CreateTweet (each upload is idempotent/unattached until referenced)
        media_ids: list[str] = []
        for src in media_list[:4]:
            media_ids.append(self.upload_media(src))

        weighted = x_weighted_length(clean_text)
        op_name = "createTweetNoteTweetMutation" if weighted > 280 else "CreateTweet"

        refreshed = False
        transient_retries = 0
        max_transient_retries = 4
        # Alternate between x.com/i/api/graphql (same-origin) and api.x.com/graphql (same-site)
        # because X backend shards intermittently return transient [226]/[344] rejections on one edge.
        endpoints = [
            ("https://x.com/i/api/graphql", True),
            ("https://api.x.com/graphql", False),
        ]
        while True:
            with self._lock:
                qid = self._query_ids.get(op_name, DEFAULT_QUERY_IDS[op_name])
                pv = dict(self._provided_vars)

            variables: dict[str, Any] = {
                **pv,
                "tweet_text": clean_text,
                "isEdit": False,
            }
            if media_ids:
                variables["media"] = {
                    "media_entities": [{"media_id": mid} for mid in media_ids],
                    "possibly_sensitive": False,
                }
            if reply_to_id:
                rid = extract_tweet_id(reply_to_id)
                variables["reply"] = {
                    "in_reply_to_tweet_id": rid,
                    "exclude_reply_user_ids": [],
                }

            payload = {"variables": variables, "queryId": qid}
            base_ep, is_same_origin = endpoints[transient_retries % len(endpoints)]
            url = f"{base_ep}/{qid}/{op_name}"
            hdrs = self._headers(
                cookies,
                referer="https://x.com/compose/post",
                json_body=True,
                same_origin=is_same_origin,
            )

            with self._http_client() as client:
                resp = client.post(url, headers=hdrs, json=payload)

            self._persist_rotated_ct0(resp, cookies["ct0"])
            server_hdr = (resp.headers.get("server") or "").lower()

            # Cloudflare WAF content block (e.g. code/config tokens like web.config)
            if resp.status_code == 403 and "cloudflare" in server_hdr and (
                "you have been blocked" in resp.text.lower() or "attention required" in resp.text.lower()
            ):
                raise XHttpError(
                    "X Cloudflare WAF blocked this post payload (check for WAF-triggering strings such as web.config/machineKey)",
                    status_code=403,
                    waf_blocked=True,
                )

            # QueryId rotated or Relay providedVariables changed -> auto-discover once and retry
            needs_refresh = resp.status_code == 404 or (
                resp.status_code == 422 and "GRAPHQL_VALIDATION_FAILED" in resp.text
            )
            if needs_refresh and not refreshed:
                refreshed = True
                log.warning("X %s returned HTTP %d; refreshing GraphQL queryIds...", op_name, resp.status_code)
                self.refresh_query_ids()
                cookies = self._require_cookies()
                continue

            if resp.status_code != 200:
                raise XHttpError(
                    f"X {op_name} failed (HTTP {resp.status_code}): {resp.text[:400]}",
                    status_code=resp.status_code,
                )

            try:
                body = resp.json()
            except Exception as exc:
                raise XHttpError(f"X {op_name} returned non-JSON body: {resp.text[:250]}") from exc

            tweet_id = _extract_tweet_id_from_create_response(body)
            if tweet_id:
                handle = self.account_handle or "i/web"
                post_url = f"https://x.com/{handle}/status/{tweet_id}"
                return {
                    "tweetId": tweet_id,
                    "postUrl": post_url,
                    "opName": op_name,
                    "weightedLength": weighted,
                    "mediaCount": len(media_ids),
                }

            errors = body.get("errors") or []
            if errors:
                codes = [int(e["code"]) for e in errors if isinstance(e, dict) and str(e.get("code", "")).isdigit()]
                msgs = "; ".join(
                    f"[{e.get('code')}] {e.get('message')}" for e in errors if isinstance(e, dict)
                )
                # Safe retry on transient non-creating X backend rejections [226]/[344]
                if any(c in (226, 344) for c in codes) and transient_retries < max_transient_retries:
                    transient_retries += 1
                    wait_s = 1.0 + 0.6 * transient_retries
                    log.warning(
                        "X %s transient rejection %s on %s (attempt %d/%d) — retrying in %.1fs...",
                        op_name,
                        codes,
                        base_ep,
                        transient_retries,
                        max_transient_retries + 1,
                        wait_s,
                    )
                    time.sleep(wait_s)
                    cookies = self._require_cookies()
                    continue
                raise XHttpError(
                    f"X {op_name} rejected: {msgs}",
                    status_code=resp.status_code,
                    x_codes=codes,
                )

            raise XHttpError(f"X {op_name} returned HTTP 200 but no tweet rest_id: {json.dumps(body)[:400]}")

    # ------------------------------------------------------------------
    # Inspect & Delete Tweet
    # ------------------------------------------------------------------

    def inspect_tweet(self, tweet_id_or_url: str, *, expect_text: str | None = None) -> dict[str, Any]:
        """Fetch live tweet details via TweetResultByRestId GraphQL query."""
        cookies = self._require_cookies()
        tid = extract_tweet_id(tweet_id_or_url)
        refreshed = False

        while True:
            with self._lock:
                qid = self._query_ids.get("TweetResultByRestId", DEFAULT_QUERY_IDS["TweetResultByRestId"])
                pv = dict(self._provided_vars)

            variables = {"restId": tid, "withFocalTweet": True, **pv}
            url = f"https://api.x.com/graphql/{qid}/TweetResultByRestId"
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.get(
                    url,
                    headers=self._headers(cookies),
                    params={"variables": json.dumps(variables, separators=(",", ":"))},
                )
            self._persist_rotated_ct0(resp, cookies["ct0"])

            if (resp.status_code == 404 or (resp.status_code == 422 and "GRAPHQL_VALIDATION_FAILED" in resp.text)) and not refreshed:
                refreshed = True
                self.refresh_query_ids()
                cookies = self._require_cookies()
                continue

            if resp.status_code != 200:
                raise XHttpError(
                    f"X TweetResultByRestId failed (HTTP {resp.status_code}): {resp.text[:300]}",
                    status_code=resp.status_code,
                )

            info = _extract_tweet_info(resp.json())
            if not info:
                return {"exists": False, "tweetId": tid, "text": "", "author": "", "textMatches": False}

            text_matches = True
            if expect_text:
                want = _normalize_text_for_match(expect_text)
                got = _normalize_text_for_match(info["text"])
                text_matches = bool(want) and (want in got or got in want)

            return {
                "exists": True,
                "tweetId": info["tweetId"],
                "author": info["author"],
                "text": info["text"],
                "textMatches": text_matches,
            }

    def delete_tweet(
        self,
        tweet_id_or_url: str,
        *,
        expect_text: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Safely verify and delete an own tweet via DeleteTweet GraphQL mutation."""
        cookies = self._require_cookies()
        tid = extract_tweet_id(tweet_id_or_url)

        inspected = self.inspect_tweet(tid, expect_text=expect_text)
        if not inspected["exists"]:
            return {"deleted": False, "exists": False, "tweetId": tid, "reason": "Tweet does not exist"}
        if expect_text and not inspected["textMatches"]:
            raise XHttpError(f"Refused delete for tweet {tid}: text did not match expectText")
        if self.account_handle and inspected.get("author"):
            if inspected["author"].lower() != self.account_handle.lower():
                raise XHttpError(
                    f"Refused delete for tweet {tid}: author @{inspected['author']} != @{self.account_handle}"
                )
        if dry_run:
            return {"deleted": False, "dryRun": True, **inspected}

        qid = self._query_ids.get("DeleteTweet", DEFAULT_QUERY_IDS["DeleteTweet"])
        url = f"https://api.x.com/graphql/{qid}/DeleteTweet"
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                url,
                headers=self._headers(cookies, json_body=True),
                json={"variables": {"tweet_id": tid, "dark_request": False}, "queryId": qid},
            )
        self._persist_rotated_ct0(resp, cookies["ct0"])
        if resp.status_code != 200:
            raise XHttpError(f"X DeleteTweet failed (HTTP {resp.status_code}): {resp.text[:300]}", status_code=resp.status_code)

        body = resp.json()
        if body.get("errors"):
            msgs = "; ".join(str(e.get("message")) for e in body["errors"] if isinstance(e, dict))
            raise XHttpError(f"X DeleteTweet error: {msgs}")

        after = self.inspect_tweet(tid)
        return {"deleted": not after["exists"], "tweetId": tid, "author": inspected.get("author", "")}

    # ------------------------------------------------------------------
    # Direct Message & Block helpers
    # ------------------------------------------------------------------

    def send_dm(self, conversation_id: str, text: str) -> dict[str, Any]:
        cookies = self._require_cookies()
        conv = (conversation_id or "").strip()
        if not conv or not (text or "").strip():
            raise XHttpError("conversation_id and non-empty text are required for DM")

        def _post(client: httpx.Client) -> httpx.Response:
            body = {
                "conversation_id": conv,
                "text": text.strip(),
                "request_id": str(uuid.uuid4()),
                "cards_platform": "Web-12",
                "include_cards": 1,
                "include_quote_count": True,
                "dm_users": False,
            }
            return client.post(
                "https://x.com/i/api/1.1/dm/new2.json",
                headers=self._headers(cookies, referer=f"https://x.com/messages/{conv}", json_body=True, same_origin=True),
                json=body,
            )

        with httpx.Client(timeout=self.timeout) as client:
            resp = _post(client)
            if resp.status_code == 403:
                acc_resp = client.post(
                    f"https://x.com/i/api/1.1/dm/conversation/{conv}/accept.json",
                    headers=self._headers(cookies, referer=f"https://x.com/messages/{conv}", same_origin=True),
                )
                if acc_resp.status_code in (200, 204):
                    resp = _post(client)
        self._persist_rotated_ct0(resp, cookies["ct0"])
        if resp.status_code != 200:
            raise XHttpError(f"X DM send failed (HTTP {resp.status_code}): {resp.text[:300]}", status_code=resp.status_code)
        return {"sent": True, "conversationId": conv}

    def block_user(self, *, user_id: str = "", screen_name: str = "") -> dict[str, Any]:
        cookies = self._require_cookies()
        data: dict[str, str] = {}
        if user_id and user_id.strip().isdigit():
            data["user_id"] = user_id.strip()
        elif screen_name and screen_name.strip():
            data["screen_name"] = screen_name.strip().lstrip("@")
        else:
            raise XHttpError("Either user_id or screen_name is required to block user")
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(
                "https://x.com/i/api/1.1/blocks/create.json",
                headers=self._headers(cookies),
                data=data,
            )
        self._persist_rotated_ct0(resp, cookies["ct0"])
        if resp.status_code != 200:
            raise XHttpError(f"X block failed (HTTP {resp.status_code}): {resp.text[:300]}", status_code=resp.status_code)
        return {"blocked": True, **data}


def make_post_dedup_key(text: str, media: list[str] | None = None, reply_to_id: str | None = None) -> str:
    """Stable SHA-256 idempotency key for normalized post content + media + reply target."""
    norm_text = re.sub(r"[\s\u200b-\u200d\ufeff]+", " ", (text or "")).strip()
    media_part = "|".join(sorted(m.strip() for m in (media or []) if isinstance(m, str) and m.strip()))
    reply_part = (reply_to_id or "").strip()
    raw = f"{norm_text}\x00{media_part}\x00{reply_part}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
