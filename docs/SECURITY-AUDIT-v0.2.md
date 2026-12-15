# NOT ME v0.2 — Security Audit Report

**Date:** 2026-12-12
**Scope:** `runtime/` Python package, `/socials` FastAPI review console, channel adapters, LLM triage & learning engine, knowledge indexer, Matrix (`tuwunel` + `mautrix-meta`) localhost deployment, and OS-level privilege isolation.

---

## 1. Threat Model

An autonomous social media agent processes **hostile, attacker-controlled text** from public comments and unencrypted private chats while holding credentials to reply, moderate, and notify the owner. Primary threat classes:

1. **Indirect & direct Prompt Injection** (via message text, author display names, parent posts, or conversation history) attempting to hijack replies, leak API keys/tokens, make binding commitments, or trigger fraudulent blocks.
2. **Tier 0 Contamination (`never-tier-zero`)** — accidental or malicious routing of automated replies onto Signal, SimpleX, or Threema.
3. **Chat Control / Illegal Media Exposure (`no-media`)** — generation or forwarding of images/files that could trigger client-side scanning or legal liability.
4. **Web Console Compromise (`/socials`)** — stored XSS from untrusted social text, CSRF on Approve/Block/Mode mutations, brute-force password guessing, header spoofing, session hijacking, or email-scanner consumption of magic links.
5. **SSRF via Knowledge Base Indexer** — malicious redirects targeting internal services (`127.0.0.1`, RFC1918, cloud metadata).
6. **Credential & Privilege Escalation** — process argv password exposure, overly broad database or sudo permissions, exposed internal sockets, or secrets/PII committed to the public repository.

---

## 2. Findings Discovered & Remediated During Audit

| ID | Severity | Finding | Remediation & Verification |
|---|---|---|---|
| **AUD-01** | **High** | `PostizCredentialLoader` originally passed `POSTIZ_DATABASE_URL` on `psql` CLI argv (`ps aux` visible) and logged `CalledProcessError` containing the connection URL on failure; additionally `psql -c` did not interpolate `-v` variables. | Rewrote `runtime/notme/adapters/postiz_loader.py` to pass `PGPASSWORD` exclusively via subprocess environment variables, transmit parameterized SQL via stdin (`:'iid'`), log only exit code + sanitized stderr, and rotated the read-only DB role password on the server. |
| **AUD-02** | **High** | `KnowledgeIndexer` validated initial URLs with `validate_public_http_url()`, but `httpx` `follow_redirects=True` did not re-validate HTTP 30x redirect hops (SSRF bypass vector). | Added `_ssrf_request_hook` (`httpx` `event_hooks={"request": [...]}`) validating every outbound request including redirect destinations against private, loopback, link-local, and reserved IP ranges. |
| **AUD-03** | **High** | Indirect prompt injection possible via untrusted `author_name`, `author_handle`, `parent_post_text`, and `thread_history` placed outside the cryptographic-nonce untrusted envelope in `triage.py` and `learning.py`. | Consolidated ALL attacker-controlled fields (`author_name`, `author_handle`, `parent_post_text`, `thread_history`, `text`) inside the per-call random cryptographic nonce `<untrusted_social_input nonce="...">` block, stripped spoofed closing tags, and extended `_PROMPT_INJECTION_PATTERNS` checks to author metadata. |
| **AUD-04** | **Medium** | `_client_ip()` in `web/app.py` read the leftmost `X-Forwarded-For` entry (`split(",")[0]`), which an external attacker could spoof to bypass login brute-force rate limiting behind Apache `mod_proxy`. | Switched to reading the rightmost entry appended by the trusted localhost reverse proxy (`split(",")[-1]`), verified by unit test `test_magic_link_single_use_and_login_rate_limit`. |
| **AUD-05** | **Medium** | `GET /socials/magic?token=...` immediately consumed single-use magic login links, making them vulnerable to email security pre-fetchers and violating HTTP GET idempotency. | Split into `GET /socials/magic` (renders confirmation page without consuming token) and `POST /socials/magic` (consumes SHA-256 hashed token exactly once). |
| **AUD-06** | **Medium** | Open-source test fixtures and one adapter fallback contained owner-specific names/handles. | Replaced all fixture identifiers with synthetic test data (`Jana`, `@jana.99`, `*.example`) and verified zero personal identifiers or secrets across `runtime/` via automated grep audit. |

---

## 3. Defense-in-Depth Controls Verified

### 3.1 Structural NOT ME Standard Guarantees
- **Tier 0 Exclusion (`never-tier-zero`)**: `ChannelTier` enum excludes `0`, `ADAPTER_REGISTRY` contains zero Tier 0 adapters, and `NotMeStandard.assert_not_tier_zero()` blocks Signal/SimpleX/Threema at config validation, adapter construction, and inbound guardrail checks (`test_tier0_exclusion.py` — 15/15 passing).
- **OS-Level Signal Containment**: On production servers, the Signal alert wrapper (`/usr/local/bin/notme-signal-alert`, owned by `root:root 0755`) hardcodes both the bot account and the single operator recipient, making third-party Signal messaging impossible even under full agent compromise.
- **No Media (`no-media`)**: `OutboundTextOnly` uses Pydantic `extra="forbid"` with a single `text: str` field; `sanitize_outbound_text()` strips markdown images, data URIs, and control characters; Matrix replies send strictly `msgtype: "m.text"`.
- **Untrusted-Model Guardrails**: Deterministic code enforces `always-admit` (8 languages), `crisis-escalation` (hard stop + Signal alert), outbound secret/key/IBAN/crypto/commitment/domain-allowlist filtering, mandatory NOT ME disclosure, rate limits, anti-loop cooldowns, and learned-rule integrity validation (rejecting any rule attempting to disable guardrails).

### 3.2 Web Application Hardening (`/socials`)
- **Authentication**: Salted `scrypt` (`N=16384, r=8, p=1`) with constant-time comparison, optional TOTP 2FA, single-use SHA-256 magic links, per-IP brute-force limit (10 failures / 15 min → HTTP 429).
- **Sessions & CSRF**: Server-side SHA-256 session store, `HttpOnly` + `Secure` + `SameSite=Lax` cookies, per-session 256-bit CSRF token checked in constant time on all POST routes.
- **XSS & Clickjacking**: Strict Jinja2 autoescaping (zero `|safe`), URL scheme validator (`http`/`https` only; blocks `javascript:`/`data:`), strict CSP (`default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'`), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.

### 3.3 Infrastructure & Least Privilege
- Dedicated unprivileged system users (`notme-agent`, `notme-matrix`) with hardened systemd units (`ProtectSystem=strict`, `PrivateTmp=true`, `ProtectKernel*`, `RestrictNamespaces=true`, `UMask=0077`).
- Least-privilege PostgreSQL read-only role (`SELECT` limited strictly to specific columns of `"Integration"`).
- All internal daemons (`tuwunel:6167`, `mautrix-meta:29319`, `mautrix-instagram:29320`, `notme-web:8742`, `notme-x-bridge`, Chrome CDP `9222`) bound exclusively to `127.0.0.1` and protected by per-UID loopback firewall rules (`iptables`/`nftables`).
- Matrix homeserver (`tuwunel`) runs with `allow_federation = false` and `allow_registration = false` (zero internet attack surface).

---

## 4. Automated Test Coverage

- **v0.1/v0.2 Standard, Prompt Pack, 8-Language Manuals & Both Websites**: 267 Python tests + 63 Node.js tests — **PASS**
- **v0.2 Runtime, Guardrails, Tier-0 Exclusion, RAG, Triage, Learning, Adapters, Passkeys, X Bridge, Web Security & Hygiene**: 69 Python tests — **PASS**
- **Total**: **399/399 automated tests passing**.
