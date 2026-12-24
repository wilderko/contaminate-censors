"""Hardened FastAPI review application for `/socials`.

Security properties:
- Strict CSP (`default-src 'self'; script-src 'self'; style-src 'self'`), X-Frame-Options DENY, nosniff
- HttpOnly, SameSite=Lax, Secure session cookies with server-side SHA-256 session store
- Per-session CSRF token verified in constant time on all state-changing routes
- Login brute-force rate limiting (per-IP window in SQLite)
- Jinja2 strict autoescaping + URL scheme sanitizer (blocks javascript:/data: links)
- Zero inline JavaScript
"""

from __future__ import annotations

import asyncio
import hmac
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, FastAPI, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ..adapters import BaseChannelAdapter, PostizCredentialLoader, build_adapter
from ..adapters.base import sanitize_error_text
from ..config import NotMeConfig
from ..db import NotMeDB
from ..guardrails import GuardrailEngine
from ..healthcheck import is_proxy_offline_error
from ..knowledge import KnowledgeIndexer, KnowledgeRetriever
from ..learning import LearningEngine
from ..llm import LLMRouter
from ..models import InboundMessage, ItemStatus, LearningRule, MessageKind, RuntimeMode
from ..notifications import SignalAlertNotifier
from ..triage import TriageEngine
from .auth import (
    env_password_hash,
    env_totp_secret,
    generate_token,
    sha256_token,
    verify_password,
    verify_totp,
)
from .passkeys import PasskeyManager

log = logging.getLogger(__name__)
SESSION_COOKIE = "notme_session"
_WEB_DIR = Path(__file__).resolve().parent


def safe_external_url(url: str) -> str:
    """Only allow http/https external links to prevent javascript:/data: XSS."""
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return raw
    return ""


class PromptRequest(BaseModel):
    prompt: str
    save_rule: bool = True
    scope_account: str = "*"


class ApproveRequest(BaseModel):
    reply_text: str


class ModeRequest(BaseModel):
    mode: str


class CreateRuleRequest(BaseModel):
    scope_account: str = "*"
    scope_topic: str = "general"
    condition_summary: str
    instruction: str


class PasskeyRegisterVerifyRequest(BaseModel):
    challenge_id: str
    credential: dict[str, Any]
    label: str = ""


class PasskeyLoginVerifyRequest(BaseModel):
    challenge_id: str
    credential: dict[str, Any]


def create_web_app(
    config: NotMeConfig,
    *,
    db: NotMeDB | None = None,
    adapters: dict[str, BaseChannelAdapter] | None = None,
    llm: LLMRouter | None = None,
    signal_notifier: SignalAlertNotifier | None = None,
) -> FastAPI:
    """Create the hardened FastAPI web application mounted at `config.web.base_path`."""
    standard = config.resolve_standard()
    db_inst = db or NotMeDB(config.runtime.db_path)
    guardrails = GuardrailEngine(config, standard)
    sig_notifier = signal_notifier or SignalAlertNotifier(config)
    llm_inst = llm or LLMRouter(
        config.llm, db_inst, on_failover=sig_notifier.send_llm_failover_alert
    )
    retriever = KnowledgeRetriever(db_inst, config.knowledge_sources)
    indexer = KnowledgeIndexer(db_inst)
    learning = LearningEngine(config, db_inst, llm_inst, guardrails, retriever)
    triage_engine = TriageEngine(config, db_inst, guardrails, llm_inst, retriever)
    passkeys = PasskeyManager(config, db_inst)

    if adapters is not None:
        adapter_map = adapters
    else:
        postiz = PostizCredentialLoader()
        adapter_map = {}
        for acc in config.accounts:
            if acc.enabled:
                adapter_map[acc.id] = build_adapter(
                    acc,
                    db_inst,
                    standard,
                    postiz=postiz,
                    runtime_settings=config.runtime,
                )

    base = config.web.base_path  # e.g. "/socials" or ""
    app = FastAPI(
        title="NOT ME Review Console",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    account_groups: list[str] = []
    for _acc in config.accounts:
        _grp = (_acc.group or "").strip()
        if _grp and _grp not in account_groups:
            account_groups.append(_grp)
    if not account_groups:
        account_groups = ["personal"]

    templates = Jinja2Templates(directory=str(_WEB_DIR / "templates"))
    templates.env.autoescape = True
    templates.env.globals["safe_url"] = safe_external_url
    templates.env.globals["base_path"] = base
    templates.env.globals["account_groups"] = account_groups

    # Store references for testing / inspection
    app.state.config = config
    app.state.db = db_inst
    app.state.adapters = adapter_map
    app.state.learning = learning
    app.state.triage = triage_engine
    app.state.passkeys = passkeys

    # Security headers middleware
    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response: Response = await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; font-src 'self'; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if not request.url.path.startswith(f"{base}/static"):
            response.headers["Cache-Control"] = "no-store, max-age=0"
        return response

    app.mount(f"{base}/static", StaticFiles(directory=str(_WEB_DIR / "static")), name="static")

    def _get_session(request: Request) -> dict[str, Any] | None:
        raw = request.cookies.get(SESSION_COOKIE, "")
        if not raw:
            return None
        return db_inst.get_web_session(sha256_token(raw))

    def _require_session(request: Request) -> dict[str, Any]:
        sess = _get_session(request)
        if not sess:
            raise HTTPException(status_code=401, detail="Authentication required")
        return sess

    def _verify_csrf(session: dict[str, Any], token: str) -> None:
        expected = str(session.get("csrf_token") or "")
        if not expected or not token or not hmac.compare_digest(expected, token):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")

    def _set_session_cookie(response: Response, username: str) -> str:
        raw_tok = generate_token(32)
        csrf_tok = generate_token(24)
        db_inst.create_web_session(
            sha256_token(raw_tok),
            username=username,
            csrf_token=csrf_tok,
            ttl_hours=config.web.session_ttl_hours,
        )
        response.set_cookie(
            key=SESSION_COOKIE,
            value=raw_tok,
            httponly=True,
            secure=config.web.cookie_secure,
            samesite="lax",
            max_age=config.web.session_ttl_hours * 3600,
            path=base or "/",
        )
        return csrf_tok

    def _client_ip(request: Request) -> str:
        # Only trust X-Forwarded-For when Apache reverse proxy is on localhost.
        # Use the RIGHTMOST entry appended by the trusted proxy to prevent header spoofing!
        direct = request.client.host if request.client else "unknown"
        if direct in ("127.0.0.1", "::1"):
            parts = [p.strip() for p in (request.headers.get("x-forwarded-for") or "").split(",") if p.strip()]
            if parts:
                return parts[-1]
        return direct

    router = APIRouter(prefix=base)

    # ------------------------------------------------------------------
    # Health (public minimal status, zero sensitive info)
    # ------------------------------------------------------------------

    @router.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    # ------------------------------------------------------------------
    # Authentication routes
    # ------------------------------------------------------------------

    @router.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request, error: str = "") -> Response:
        if _get_session(request):
            return RedirectResponse(url=f"{base}/", status_code=303)
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={
                "error": error,
                "require_totp": config.web.require_totp or bool(env_totp_secret()),
                "has_passkeys": db_inst.count_passkeys(config.web.admin_username) > 0,
            },
        )

    @router.post("/login")
    async def login_submit(
        request: Request,
        username: str = Form(...),
        password: str = Form(...),
        totp: str = Form(""),
    ) -> Response:
        ip = _client_ip(request)
        fails = db_inst.count_rate_events(f"ip:{ip}", "login_fail", window_seconds=900)
        if fails >= 10:
            raise HTTPException(status_code=429, detail="Too many failed login attempts. Try again in 15 minutes.")

        stored_hash = env_password_hash()
        totp_secret = env_totp_secret()
        user_ok = hmac.compare_digest(username.strip(), config.web.admin_username)
        pass_ok = verify_password(password, stored_hash)
        totp_ok = verify_totp(totp, totp_secret) if (config.web.require_totp or totp_secret) else True

        if not (user_ok and pass_ok and totp_ok):
            db_inst.record_rate_event(f"ip:{ip}", "login_fail")
            db_inst.log_audit("system", "web_login_failed", summary=f"Failed login from {ip}")
            return templates.TemplateResponse(
                request=request,
                name="login.html",
                context={
                    "error": "Nesprávne prihlasovacie údaje alebo 2FA kód.",
                    "require_totp": config.web.require_totp or bool(totp_secret),
                    "has_passkeys": db_inst.count_passkeys(config.web.admin_username) > 0,
                },
                status_code=401,
            )

        resp = RedirectResponse(url=f"{base}/", status_code=303)
        _set_session_cookie(resp, config.web.admin_username)
        db_inst.log_audit("owner", "web_login_ok", summary=f"Admin logged in from {ip}")
        return resp

    @router.post("/api/passkeys/login/options")
    async def api_passkey_login_options(request: Request) -> JSONResponse:
        ip = _client_ip(request)
        fails = db_inst.count_rate_events(f"ip:{ip}", "login_fail", window_seconds=900)
        if fails >= 10:
            raise HTTPException(status_code=429, detail="Too many failed login attempts. Try again in 15 minutes.")
        try:
            payload = passkeys.begin_authentication()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return JSONResponse({"ok": True, **payload})

    @router.post("/api/passkeys/login/verify")
    async def api_passkey_login_verify(
        request: Request, body: PasskeyLoginVerifyRequest
    ) -> JSONResponse:
        ip = _client_ip(request)
        fails = db_inst.count_rate_events(f"ip:{ip}", "login_fail", window_seconds=900)
        if fails >= 10:
            raise HTTPException(status_code=429, detail="Too many failed login attempts. Try again in 15 minutes.")
        try:
            verified = passkeys.finish_authentication(
                challenge_id=body.challenge_id,
                credential=body.credential,
            )
        except ValueError as exc:
            db_inst.record_rate_event(f"ip:{ip}", "login_fail")
            db_inst.log_audit(
                "system",
                "web_passkey_login_failed",
                summary=f"Failed passkey login from {ip}: {str(exc)[:160]}",
            )
            raise HTTPException(status_code=401, detail=str(exc)) from exc

        resp = JSONResponse({"ok": True, "redirect": f"{base}/"})
        _set_session_cookie(resp, verified["username"])
        db_inst.log_audit(
            "owner",
            "web_passkey_login_ok",
            summary=f"Admin logged in via passkey #{verified['passkey_id']} ({verified['label']}) from {ip}",
        )
        return resp

    @router.get("/magic", response_class=HTMLResponse)
    async def magic_login_confirm(request: Request, token: str = "") -> Response:
        # Render confirmation button on GET so email security scanners cannot burn the one-time token!
        if not token or len(token) < 20:
            return RedirectResponse(url=f"{base}/login", status_code=303)
        return templates.TemplateResponse(
            request=request,
            name="magic_confirm.html",
            context={"token": token},
        )

    @router.post("/magic")
    async def magic_login_submit(request: Request, token: str = Form(...)) -> Response:
        if not token or len(token) < 20:
            return RedirectResponse(url=f"{base}/login", status_code=303)
        username = db_inst.consume_magic_link(sha256_token(token))
        if not username:
            return templates.TemplateResponse(
                request=request,
                name="login.html",
                context={
                    "error": "Odkaz na prihlásenie expiroval alebo už bol použitý.",
                    "require_totp": config.web.require_totp or bool(env_totp_secret()),
                    "has_passkeys": db_inst.count_passkeys(config.web.admin_username) > 0,
                },
                status_code=401,
            )
        resp = RedirectResponse(url=f"{base}/", status_code=303)
        _set_session_cookie(resp, username)
        db_inst.log_audit("owner", "web_magic_login_ok", summary=f"Magic link login for {username}")
        return resp

    @router.post("/logout")
    async def logout(request: Request, csrf_token: str = Form(...)) -> Response:
        sess = _require_session(request)
        _verify_csrf(sess, csrf_token)
        raw = request.cookies.get(SESSION_COOKIE, "")
        if raw:
            db_inst.delete_web_session(sha256_token(raw))
        resp = RedirectResponse(url=f"{base}/login", status_code=303)
        resp.delete_cookie(SESSION_COOKIE, path=base or "/")
        return resp

    # ------------------------------------------------------------------
    # Dashboard & pages
    # ------------------------------------------------------------------

    @router.get("", response_class=HTMLResponse)
    @router.get("/", response_class=HTMLResponse)
    async def dashboard(
        request: Request,
        tab: str = "pending",
        group: str = "",
        kind: str = "",
    ) -> Response:
        sess = _get_session(request)
        if not sess:
            return RedirectResponse(url=f"{base}/login", status_code=303)

        tab_status_map = {
            "pending": [
                ItemStatus.URGENT_OPEN.value,
                ItemStatus.PENDING_REVIEW.value,
                ItemStatus.SHADOW_AUTO_REPLY.value,
                ItemStatus.SHADOW_BLOCK.value,
            ],
            "urgent": [ItemStatus.URGENT_OPEN.value],
            "sent": [ItemStatus.SENT_AUTO.value, ItemStatus.SENT_APPROVED.value],
            "blocked": [
                ItemStatus.BLOCKED_AUTO.value,
                ItemStatus.BLOCKED_APPROVED.value,
                ItemStatus.SHADOW_BLOCK.value,
            ],
            "all": None,
        }
        statuses = tab_status_map.get(tab, tab_status_map["pending"])
        items = db_inst.list_items(
            statuses=statuses,
            group=group or None,
            kind=kind or None,
            limit=120,
        )
        counts = db_inst.status_counts()
        pending_total = sum(
            counts.get(s, 0)
            for s in (
                ItemStatus.URGENT_OPEN.value,
                ItemStatus.PENDING_REVIEW.value,
                ItemStatus.SHADOW_AUTO_REPLY.value,
                ItemStatus.SHADOW_BLOCK.value,
            )
        )
        mode = db_inst.get_runtime_mode(config.runtime.mode).value
        return templates.TemplateResponse(
            request=request,
            name="dashboard.html",
            context={
                "csrf_token": sess["csrf_token"],
                "mode": mode,
                "tab": tab,
                "group": group,
                "kind": kind,
                "items": items,
                "counts": counts,
                "pending_total": pending_total,
                "accounts": config.accounts,
                "page_name": "dashboard",
            },
        )

    @router.get("/rules", response_class=HTMLResponse)
    async def rules_page(request: Request) -> Response:
        sess = _get_session(request)
        if not sess:
            return RedirectResponse(url=f"{base}/login", status_code=303)
        rules = db_inst.list_learning_rules(enabled_only=False)
        mode = db_inst.get_runtime_mode(config.runtime.mode).value
        return templates.TemplateResponse(
            request=request,
            name="rules.html",
            context={
                "csrf_token": sess["csrf_token"],
                "mode": mode,
                "rules": rules,
                "accounts": config.accounts,
                "page_name": "rules",
            },
        )

    @router.get("/passkeys", response_class=HTMLResponse)
    async def passkeys_page(request: Request) -> Response:
        sess = _get_session(request)
        if not sess:
            return RedirectResponse(url=f"{base}/login", status_code=303)
        rp_id, rp_name, origins = passkeys.rp_info()
        creds = db_inst.list_passkeys(sess["username"])
        mode = db_inst.get_runtime_mode(config.runtime.mode).value
        return templates.TemplateResponse(
            request=request,
            name="passkeys.html",
            context={
                "csrf_token": sess["csrf_token"],
                "mode": mode,
                "username": sess["username"],
                "passkeys": creds,
                "rp_id": rp_id,
                "rp_name": rp_name,
                "origins": origins,
                "page_name": "passkeys",
            },
        )

    @router.get("/audit", response_class=HTMLResponse)
    async def audit_page(request: Request) -> Response:
        sess = _get_session(request)
        if not sess:
            return RedirectResponse(url=f"{base}/login", status_code=303)
        logs = db_inst.list_audit_log(limit=150)
        kb_stats = db_inst.kb_stats()

        def _collect_channel_health() -> list[dict[str, Any]]:
            rows: list[dict[str, Any]] = []
            for acc_id, ad in adapter_map.items():
                h = dict(ad.health())
                poll_state = db_inst.get_account_poll_health(acc_id)
                if poll_state:
                    h["last_ok_at"] = str(poll_state.get("last_ok_at") or "")
                    h["last_poll_at"] = str(poll_state.get("last_poll_at") or "")
                    if h.get("ok") and not poll_state.get("ok"):
                        last_err = str(poll_state.get("last_error") or "poll error").strip()
                        consec = int(poll_state.get("consecutive_errors") or 0)
                        suffix = f" ({consec}×)" if consec > 1 else ""
                        short_err = (last_err[:68] + "…") if len(last_err) > 69 else last_err
                        h["ok"] = False
                        h["detail"] = f"{short_err}{suffix}"
                        h["full_detail"] = f"{last_err}{suffix}"
                        h["standby"] = is_proxy_offline_error(last_err)
                if not h.get("ok") and not h.get("detail"):
                    h["detail"] = str(h.get("error") or "offline")
                rows.append(h)
            return rows

        health = await asyncio.to_thread(_collect_channel_health)
        mode = db_inst.get_runtime_mode(config.runtime.mode).value
        providers = [f"{p.name} ({p.model})" for p in llm_inst.available_providers()]
        return templates.TemplateResponse(
            request=request,
            name="audit.html",
            context={
                "csrf_token": sess["csrf_token"],
                "mode": mode,
                "logs": logs,
                "kb_stats": kb_stats,
                "health": health,
                "providers": providers,
                "llm_calls_today": db_inst.count_llm_calls_today(),
                "llm_daily_cap": config.llm.max_calls_per_day,
                "page_name": "audit",
            },
        )

    # ------------------------------------------------------------------
    # Authenticated JSON Action APIs (CSRF-protected)
    # ------------------------------------------------------------------

    @router.post("/api/mode")
    async def api_set_mode(request: Request, body: ModeRequest) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        if body.mode not in (RuntimeMode.SHADOW.value, RuntimeMode.LIVE.value):
            raise HTTPException(status_code=400, detail="Mode must be 'shadow' or 'live'")
        db_inst.set_runtime_mode(RuntimeMode(body.mode), actor="owner")
        return JSONResponse({"ok": True, "mode": body.mode})

    @router.post("/api/items/{item_id}/approve")
    async def api_approve_item(request: Request, item_id: int, body: ApproveRequest) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        item = db_inst.get_item(item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        account = config.get_account(item["account_id"])
        if not account:
            raise HTTPException(status_code=400, detail="Account no longer in config")

        # Even manual overrides enforce text-only & secret-leak prevention!
        outbound, verdict = guardrails.check_outbound(
            body.reply_text,
            account,
            is_manual_override=True,
        )
        if outbound is None or not verdict.allowed:
            raise HTTPException(status_code=400, detail="; ".join(verdict.reasons))

        adapter = adapter_map.get(account.id)
        if adapter is None:
            raise HTTPException(status_code=400, detail=f"Adapter for account '{account.id}' is not active")

        msg_obj = _item_to_inbound(item)
        ok = await asyncio.to_thread(adapter.send_reply, msg_obj, outbound)
        if not ok:
            reason = (getattr(adapter, "last_error", "") or "Platform adapter failed to deliver reply").strip()[:300]
            db_inst.log_audit(
                "owner",
                "manual_send_failed",
                account_id=account.id,
                item_id=item_id,
                summary=f"Failed sending approved reply: {reason}",
            )
            raise HTTPException(status_code=502, detail=reason)

        db_inst.update_item(
            item_id,
            status=ItemStatus.SENT_APPROVED,
            draft_reply=outbound.text,
            sent_reply=outbound.text,
        )
        if msg_obj.kind == MessageKind.DM:
            db_inst.mark_thread_disclosed(account.id, msg_obj.thread_id, item.get("language") or "sk")
        db_inst.record_rate_event(account.id, "reply", thread_id=msg_obj.thread_id)
        db_inst.log_audit(
            "owner",
            "reply_sent_approved",
            account_id=account.id,
            item_id=item_id,
            summary=f"Owner approved & sent reply to {item.get('author_name') or item.get('author_handle')}",
        )
        return JSONResponse({"ok": True, "status": ItemStatus.SENT_APPROVED.value, "sent_reply": outbound.text})

    @router.post("/api/items/{item_id}/prompt")
    async def api_prompt_item(request: Request, item_id: int, body: PromptRequest) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        item = db_inst.get_item(item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        account = config.get_account(item["account_id"])
        if not account:
            raise HTTPException(status_code=400, detail="Account not found")
        try:
            result = await asyncio.to_thread(
                learning.regenerate_and_learn,
                item,
                account,
                body.prompt,
                save_rule=body.save_rule,
                scope_account=body.scope_account,
            )
            return JSONResponse({"ok": True, **result})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            log.exception("Prompt regeneration failed for item %d", item_id)
            raise HTTPException(status_code=502, detail=f"LLM regeneration failed: {exc}") from exc

    @router.post("/api/items/{item_id}/block")
    async def api_block_item(request: Request, item_id: int) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        item = db_inst.get_item(item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        account = config.get_account(item["account_id"])
        if not account:
            raise HTTPException(status_code=400, detail="Account not found")

        adapter = adapter_map.get(account.id)
        msg_obj = _item_to_inbound(item)
        executed = await asyncio.to_thread(adapter.block_user, msg_obj) if adapter else False
        db_inst.record_blocked_user(
            account_id=account.id,
            platform=item["platform"],
            author_id=item["author_id"],
            author_handle=item.get("author_handle", ""),
            author_name=item.get("author_name", ""),
            reason=item.get("rationale") or "Blocked by owner in /socials",
            item_id=item_id,
            executed=executed,
        )
        db_inst.update_item(item_id, status=ItemStatus.BLOCKED_APPROVED)
        db_inst.log_audit(
            "owner",
            "user_blocked_approved",
            account_id=account.id,
            item_id=item_id,
            summary=f"Owner blocked {item.get('author_handle') or item.get('author_id')} (platform_ok={executed})",
        )
        return JSONResponse({"ok": True, "platform_executed": executed, "status": ItemStatus.BLOCKED_APPROVED.value})

    @router.post("/api/items/{item_id}/dismiss")
    async def api_dismiss_item(request: Request, item_id: int) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        item = db_inst.get_item(item_id)
        if not item:
            raise HTTPException(status_code=404, detail="Item not found")
        db_inst.update_item(item_id, status=ItemStatus.DISMISSED)
        db_inst.log_audit("owner", "item_dismissed", account_id=item["account_id"], item_id=item_id, summary="Dismissed")
        return JSONResponse({"ok": True, "status": ItemStatus.DISMISSED.value})

    @router.post("/api/rules")
    async def api_create_rule(request: Request, body: CreateRuleRequest) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        try:
            LearningEngine.validate_rule_safe(body.instruction)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        rule = LearningRule(
            scope_account=body.scope_account.strip() or "*",
            scope_topic=body.scope_topic.strip() or "general",
            condition_summary=body.condition_summary.strip()[:240],
            instruction=body.instruction.strip()[:600],
        )
        rid = db_inst.add_learning_rule(rule)
        db_inst.log_audit("owner", "learning_rule_created", summary=f"Manual rule #{rid}: {rule.condition_summary}")
        return JSONResponse({"ok": True, "id": rid})

    @router.post("/api/rules/{rule_id}/toggle")
    async def api_toggle_rule(request: Request, rule_id: int, enabled: bool = Form(...)) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        db_inst.toggle_learning_rule(rule_id, enabled)
        return JSONResponse({"ok": True, "enabled": enabled})

    @router.post("/api/rules/{rule_id}/delete")
    async def api_delete_rule(request: Request, rule_id: int) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        db_inst.delete_learning_rule(rule_id)
        db_inst.log_audit("owner", "learning_rule_deleted", summary=f"Deleted rule #{rule_id}")
        return JSONResponse({"ok": True})

    @router.post("/api/passkeys/register/options")
    async def api_passkey_register_options(request: Request) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        payload = passkeys.begin_registration(sess["username"])
        return JSONResponse({"ok": True, **payload})

    @router.post("/api/passkeys/register/verify")
    async def api_passkey_register_verify(
        request: Request, body: PasskeyRegisterVerifyRequest
    ) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        try:
            created = passkeys.finish_registration(
                username=sess["username"],
                challenge_id=body.challenge_id,
                credential=body.credential,
                label=body.label,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        db_inst.log_audit(
            "owner",
            "passkey_registered",
            summary=f"Registered passkey #{created['id']} ({created['label']})",
        )
        return JSONResponse({"ok": True, "passkey": created})

    @router.post("/api/passkeys/{passkey_id}/delete")
    async def api_passkey_delete(request: Request, passkey_id: int) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        deleted = db_inst.delete_passkey(passkey_id, sess["username"])
        if not deleted:
            raise HTTPException(status_code=404, detail="Passkey not found")
        db_inst.log_audit("owner", "passkey_deleted", summary=f"Deleted passkey #{passkey_id}")
        return JSONResponse({"ok": True})

    @router.post("/api/kb/reindex")
    async def api_reindex_kb(request: Request) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        stats = await asyncio.to_thread(indexer.index_all, config.knowledge_sources)
        db_inst.log_audit("owner", "kb_reindexed", summary=f"KB reindexed: {stats}")
        return JSONResponse({"ok": True, "stats": stats})

    @router.post("/api/poll-now")
    async def api_poll_now(request: Request) -> JSONResponse:
        sess = _require_session(request)
        _verify_csrf(sess, request.headers.get("x-csrf-token", ""))
        summary: dict[str, Any] = {}
        for acc in config.accounts:
            if not acc.enabled or acc.id not in adapter_map:
                continue
            ad = adapter_map[acc.id]
            try:
                poll_fn = ad.poll_forced if hasattr(ad, "poll_forced") else ad.poll
                msgs = await asyncio.to_thread(poll_fn)
                if getattr(ad, "last_poll_skipped", False) and not getattr(ad, "last_error", ""):
                    summary[acc.id] = {
                        "skipped": True,
                        "reason": str(getattr(ad, "last_skip_reason", "") or "paced"),
                    }
                    continue
                processed = 0
                for msg in msgs:
                    res = await asyncio.to_thread(
                        triage_engine.process_message,
                        msg,
                        acc,
                        adapter=ad,
                        signal_notifier=sig_notifier,
                    )
                    if not res.get("skipped"):
                        processed += 1
                if getattr(ad, "last_error", ""):
                    err_text = sanitize_error_text(ad.last_error)
                    db_inst.record_account_poll(acc.id, ok=False, error=err_text)
                    summary[acc.id] = {"fetched": len(msgs), "processed": processed, "error": err_text}
                else:
                    db_inst.record_account_poll(acc.id, ok=True)
                    summary[acc.id] = {"fetched": len(msgs), "processed": processed}
            except Exception as exc:
                err_text = sanitize_error_text(str(exc))
                db_inst.record_account_poll(acc.id, ok=False, error=err_text)
                summary[acc.id] = {"error": err_text}
        db_inst.log_audit("owner", "manual_poll", summary=f"Manual poll completed: {summary}")
        return JSONResponse({"ok": True, "summary": summary})

    app.include_router(router)
    return app


def _item_to_inbound(item: dict[str, Any]) -> InboundMessage:
    return InboundMessage(
        account_id=item["account_id"],
        account_name=item.get("account_name", ""),
        account_group=item.get("account_group", "personal"),
        platform=item["platform"],
        tier=item["tier"],
        kind=MessageKind(item["kind"]),
        external_id=item["external_id"],
        thread_id=item["thread_id"],
        author_id=item["author_id"],
        author_handle=item.get("author_handle", ""),
        author_name=item.get("author_name", ""),
        text=item["text"],
        parent_post_id=item.get("parent_post_id", ""),
        parent_post_text=item.get("parent_post_text", ""),
        parent_post_url=item.get("parent_post_url", ""),
        permalink=item.get("permalink", ""),
        language=item.get("language", ""),
        timestamp=item.get("received_at", ""),
        meta=item.get("meta") or {},
    )
