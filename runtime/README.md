# NOT ME v0.2 Runtime

> **If it's not encrypted, it's not me.**

This directory contains the open-source **NOT ME v0.2** runtime: a declared AI agent that monitors, triages, and manages non-end-to-end-encrypted social channels (Tier 2 and optional Tier 1) while structurally excluding Tier 0 messengers (Signal, SimpleX, Threema) from automated replies.

## Security-by-Design Highlights

1. **Structural Tier 0 Exclusion (`never-tier-zero`)** — No reply adapter exists for Signal, SimpleX, or Threema. `NotMeStandard.assert_not_tier_zero()` rejects them at config load, adapter creation, and guardrail evaluation. Signal is permitted *only* as an outbound-only urgent alert channel to the single configured `operator_recipient`.
2. **Untrusted-Model Principle** — All guardrails from [`../standard/guardrails.json`](../standard/guardrails.json) run in deterministic Python code outside the LLM:
   - `no-media`: `OutboundTextOnly` (`extra="forbid"`) has no media/file fields, and markdown images / data URIs are stripped.
   - `always-admit`: Direct *"are you a bot?"* questions across 8 languages bypass the LLM and return the normative answer from [`../standard/disclosure.json`](../standard/disclosure.json).
   - `crisis-escalation`: Multilingual distress/emergency detection halts automated replies and escalates immediately via Signal.
   - **Prompt-Injection Defense**: Untrusted social text is isolated inside per-call random cryptographic nonce tags (`<untrusted_social_input nonce="...">`), inbound injection patterns force human review, and outbound filters block secret leaks, financial/crypto addresses, binding commitments, and non-allowlisted URLs/contacts.
3. **Hardened Review Web Console (`/socials`)** — FastAPI + strict Jinja2 autoescaping, `scrypt` password hashing + optional TOTP 2FA + single-use SHA-256 magic links, per-session CSRF protection, login rate limiting, strict CSP (`default-src 'self'`, zero inline JS), and Shadow/Live mode switch.
4. **Feedback Learning (`Learn for next time`)** — Owner prompt instructions regenerate drafts live and distill reusable rules into SQLite, validated so learned rules can never disable core NOT ME guardrails.

## Full Migration & Automation Manual (8 Languages)

- [English](../docs/MANUAL.md) · [Slovensky](../docs/MANUAL.sk.md) · [Deutsch](../docs/MANUAL.de.md) · [Français](../docs/MANUAL.fr.md) · [Español](../docs/MANUAL.es.md) · [Italiano](../docs/MANUAL.it.md) · [Polski](../docs/MANUAL.pl.md) · [Čeština](../docs/MANUAL.cs.md)
- Web version: [notme.chat/manual/](https://notme.chat/manual/)

## Quick Start

```bash
python3 -m venv .venv
.venv/bin/pip install -e ./runtime[dev]
cp runtime/config.example.yaml config.local.yaml
cp runtime/.env.example .env

# Generate admin password hash and web secret
.venv/bin/notme-agent init-secrets

# Index configured websites / knowledge base
NOTME_CONFIG=config.local.yaml .venv/bin/notme-agent index-kb

# Run one poll cycle in safe SHADOW mode
NOTME_CONFIG=config.local.yaml .venv/bin/notme-agent poll-once

# Start the review web console on 127.0.0.1:8742/socials
NOTME_CONFIG=config.local.yaml .venv/bin/notme-agent serve-ui
```

## Supported Channel Adapters

| Platform | Adapter | Capabilities |
|---|---|---|
| Facebook Pages | `facebook_page` (Meta Graph API) | Read comments & replies, text-only reply, hide comment & block user |
| Facebook Personal Profile | `facebook_cdp` (Chrome CDP over residential IP) | Read profile post comment notifications & full comment thread context, text-only reply, hide abusive comment (immediate abort on security checkpoint/CAPTCHA) |
| Instagram Business | `instagram` (Meta Graph API) | Read comments & replies, text-only reply, hide abusive comment |
| FB Messenger & IG DM | `matrix_meta` (local Tuwunel + `mautrix-meta`) | Read & reply text-only DMs (`m.text`), ban/leave abusive rooms |
| X / Twitter | `x_cookie_api` (zero-browser native HTTP session API) + `notme-x-bridge` | Read mentions/replies & DMs (<400 ms, zero Chromium), direct GraphQL `CreateTweet`/`createTweetNoteTweetMutation` replies, native HTTP block, plus drop-in SocialCrabs-compatible HTTP publishing bridge (images, GIFs, chunked MP4 video, long posts, dedup, auto-refreshing GraphQL queryIds) |
| LinkedIn | `linkedin_cdp` (Chrome CDP over residential IP) | Read DMs & post comment notifications, text-only reply, block user, optional auto-accept person connection requests |
| Nostr | `nostr` (native relay WebSockets + Schnorr/NIP-04) | Read `kind:1` mentions & `kind:4` DMs, reply, NIP-51 `kind:10000` mute |
| WordPress Blogs | `wordpress_comments` (REST API or `wp_cli` wrapper) | Read approved & pending comments, text-only reply, mark abusers as spam |

## Running Tests

```bash
.venv/bin/pytest
```
