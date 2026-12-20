# NOT ME — Migration & Social Automation Manual (v0.2)

> **If it's not encrypted, it's not me.**

This manual explains step by step how to migrate your real conversations to end-to-end encrypted messengers and automate **every non-end-to-end-encrypted social network and chat** using a declared AI agent — either in 20 minutes with zero installation (Prompt Pack) or fully self-hosted 24/7 with the **NOT ME v0.2 runtime (`notme-agent`)**.

- **Source code:** [github.com/wilderko/contaminate-censors](https://github.com/wilderko/contaminate-censors)
- **Standard & tools:** [notme.chat](https://notme.chat/#en)
- **Manifesto:** [contaminatecensors.org](https://contaminatecensors.org/)
- **Security audit:** [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md)

---

## 1. Understand the Three Tiers & Security Guarantees

Before automating anything, sort every communication channel you use according to `standard/tiers.json`:

| Tier | Name | Channels | Rule |
|---|---|---|---|
| **Tier 2** | **Read** | Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM, plus public comments on social networks and blogs | **Declared AI agent. Always.** |
| **Tier 1** | **Promised** | WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger (personal chats; group chats are Tier 2), Viber, LINE, Wickr | **Your call. Agent recommended.** |
| **Tier 0** | **Sacred** | Signal, SimpleX, Threema | **No agent, ever. Humans only.** |

### What `notme-agent` v0.2 enforces in deterministic code

All core safety rules run in Python **outside the LLM**, so they hold regardless of which model you run (including uncensored local models) and even against hostile prompt injection:

1. **Structural Tier 0 exclusion (`never-tier-zero`):** No reply adapter exists for Signal, SimpleX, or Threema. Configuring any of them fails immediately at config load and runtime. Signal is allowed *strictly* as an outbound-only alert to your own personal account via a root-owned wrapper.
2. **Text only (`no-media`):** `OutboundTextOnly` (`extra="forbid"`) accepts a single `text` field. Markdown images, data URIs, and attachments are stripped; Matrix sends strictly `msgtype: "m.text"`.
3. **Mandatory disclosure (`always-admit`):** First contact in every DM thread prepends the normative NOT ME opening (localized across 8 languages) with your Signal handle. Direct *"are you a bot?"* questions bypass the LLM entirely and return the exact normative admission.
4. **Crisis handover (`crisis-escalation`):** Multilingual distress/emergency patterns halt automation immediately and send an urgent Signal alert to you.
5. **Prompt-injection & leak defense:** All untrusted social fields (author name, handle, parent post, history, message text) are wrapped inside per-call random cryptographic nonce tags (`<untrusted_social_input nonce="...">`). Outbound filters block API keys, private keys, IBANs, crypto wallets, binding commitments, and non-allowlisted domains/emails/phone numbers.
6. **No evasion toolkit:** No fingerprint spoofing, no CAPTCHA bypass, no stealth bots. The agent always declares itself openly.

---

## 2. Step 1 — Move Real Humans to Tier 0 & Post Your Badge

Do this first, before starting any automation:

1. **Set up your Tier 0 messenger:** Install [Signal](https://signal.org/) (and optionally SimpleX or Threema). In Signal Settings, create a **Username** (e.g. `@yourhandle.01`) so you never have to publish your phone number.
2. **Put your NOT ME badge in every Tier 2 (and Tier 1) profile bio:**

```text
🤖 Not encrypted = not me. Signal: @yourhandle
```

You can also generate it offline at [contaminatecensors.org/#block-badge](https://contaminatecensors.org/#block-badge).

3. **Publish one clear pinned post** across your social networks explaining that from now on all unencrypted chats and routine social interactions are handled by a declared AI agent, and anyone who wants to talk to the real human should message you on Signal (linking `https://contaminatecensors.org/` and `https://notme.chat/#en`).

---

## 3. Option A — 20-Minute Zero-Install Adoption (Prompt Pack)

If you want to adopt the standard immediately without running a server:

1. Open the [`promptpack/`](https://github.com/wilderko/contaminate-censors/tree/main/promptpack) folder.
2. Copy `promptpack/persona.md` and replace every placeholder in angle brackets (`<NAME>`, `<SIGNAL>`, plus inflected name forms if your language uses them). Describe your tone, allowed topics, and hard boundaries.
3. Open a new chat with your preferred LLM (local Ollama, Venice E2EE, Gemini, Claude, ChatGPT) and paste in this order:
   1. Your filled-in `persona.md`
   2. `promptpack/disclosure.md`
   3. `promptpack/operating-rules.md`
   4. `promptpack/escalation.md`
4. Paste incoming Tier 2 messages into the model and paste its declared replies back out.

**Important:** In manual mode, prompt rules are weaker than code — *you* are the enforcement layer and must read every reply before sending it. For deterministic enforcement and 24/7 automation, continue to **Option B** below.

---

## 4. Option B — Full Self-Hosted Automation (`notme-agent` v0.2)

### 4.1 Prerequisites

- A Linux VPS or home server (Ubuntu 22.04/24.04 or Debian 12+) with systemd
- Python **3.11+** (`python3`, `python3-venv`, `git`)
- RAM: ~512 MB–1 GB for HTTP/API/Matrix channels; 2 GB if you also attach a Chrome CDP session for LinkedIn or a personal Facebook profile
- A domain with HTTPS (e.g. `https://example.com/socials`) for the hardened review console
- An API key for at least one LLM provider: **Google Gemini** (`GEMINI_API_KEY`), **Venice E2EE** (`VENICE_E2EE_API_KEY`), any OpenAI-compatible API, or a local **Ollama** instance (`http://127.0.0.1:11434/v1`)

### 4.2 Create Isolated System Users & Install the Runtime

Run as `root` on your server to keep credentials and runtime state isolated by least privilege:

```bash
# 1. Create dedicated unprivileged system users
useradd --system --no-create-home --shell /usr/sbin/nologin notme-agent
useradd --system --no-create-home --shell /usr/sbin/nologin notme-matrix
useradd --system --no-create-home --shell /usr/sbin/nologin notme-x-bridge

# 2. Create directories with strict permissions
mkdir -p /opt/notme-agent /etc/notme-agent /var/lib/notme-agent
chown -R notme-agent:notme-agent /var/lib/notme-agent
chmod 750 /etc/notme-agent /var/lib/notme-agent

# 3. Clone the repository and install into a Python virtualenv
git clone https://github.com/wilderko/contaminate-censors.git /opt/notme-agent/repo
python3 -m venv /opt/notme-agent/.venv
/opt/notme-agent/.venv/bin/pip install --upgrade pip
/opt/notme-agent/.venv/bin/pip install -e /opt/notme-agent/repo/runtime

# Optional: install Playwright only if you want to automate LinkedIn or a personal Facebook profile via Chrome CDP
/opt/notme-agent/.venv/bin/pip install -e '/opt/notme-agent/repo/runtime[cdp]'
```

### 4.3 Generate Secrets & Environment File

```bash
cp /opt/notme-agent/repo/runtime/config.example.yaml /etc/notme-agent/config.yaml
cp /opt/notme-agent/repo/runtime/.env.example /etc/notme-agent/env

# Generate scrypt admin password hash, 256-bit web session key, and optional TOTP 2FA secret
/opt/notme-agent/.venv/bin/notme-agent init-secrets --totp
```

Paste the generated `NOTME_WEB_SECRET_KEY`, `NOTME_ADMIN_PASSWORD_HASH`, `NOTME_ADMIN_TOTP_SECRET`, and your LLM key (e.g. `GEMINI_API_KEY` or `VENICE_E2EE_API_KEY`) into `/etc/notme-agent/env`, then lock permissions:

```bash
chown root:notme-agent /etc/notme-agent/config.yaml /etc/notme-agent/env
chmod 640 /etc/notme-agent/config.yaml
chmod 600 /etc/notme-agent/env
```

---

## 5. Configure Persona, Languages, Guardrails & Knowledge Base

Edit `/etc/notme-agent/config.yaml`:

1. **`runtime`:** Keep `mode: "shadow"` during setup! Set `standard_dir: "/opt/notme-agent/repo/standard"`, your `timezone` (e.g. `"Europe/Berlin"` or `"UTC"`), `poll_interval_seconds: 180`, and optional quiet hours (`sleep_start_hour: 23`, `sleep_end_hour: 7`).
2. **`owner`:**
   - Fill `name`, `signal_handle` (`@yourhandle.01`), `bio_context`, `voice_style`, `business_topics`, and `interest_topics`.
   - Fill `name_forms` for every language your agent speaks. Inflecting languages (**Slovak, Czech, Polish**) require `NAME`, `NAME_ACC`, and `NAME_INS` so disclosure sentences are grammatically accurate.
   - Set `allowed_domains` (every domain the agent is permitted to cite in autonomous replies) and `allowed_contacts` (your Signal handle and any public email you permit).
   - `public_comment_disclosure_default: false` keeps public comment replies concise while still deterministically disclosing AI status + your Signal ID on every DM first contact, every *"are you a bot?"* question, and every direct-contact request. Set `true` if you want an AI signature on all public comments too.
3. **`llm`:** Configure `primary` (e.g. `gemini` or `openai_compat`) and optional `fallbacks` (e.g. Venice E2EE or local Ollama). If the primary runs out of quota or fails, the router fails over automatically and sends you a Signal alert.
4. **`knowledge_sources`:** Add your websites, blogs, documentation, or newsletters so the agent answers FAQs accurately from your own verified sources (indexed into local SQLite FTS5 with recency ranking and full SSRF protection):

```yaml
knowledge_sources:
  - id: "main-site"
    name: "Main Website"
    domain_tag: "business"
    kind: "wordpress_api"   # wordpress_api | sitemap | rss_feed | html_link_archive | web_pages | markdown_dir
    base_url: "https://example.com"
    max_items: 250
    priority_topics:
      - "services, pricing, FAQ, documentation"
```

Run the initial knowledge index:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent index-kb
```

---

## 6. Connect Every Non-E2EE Social Network & Chat

Add only the accounts you use under `accounts:` in `/etc/notme-agent/config.yaml` and set `enabled: true` for each configured channel.

### 6.1 Facebook Pages & Instagram Business Comments (`facebook_page`, `instagram`)

Uses Meta Graph API v20.0 to monitor comments and nested replies, send text-only replies, and hide/block abusive accounts. Meta Graph API supports **Facebook Pages only** — for a personal Facebook profile, use `facebook_cdp` in section 6.2 below.

1. Obtain a long-lived **Page Access Token** (permissions: `pages_read_engagement`, `pages_manage_engagement`, `instagram_basic`, `instagram_manage_comments`) from Meta for Developers, or reuse tokens from an existing Postiz PostgreSQL database via `postiz_integration_id` (using a least-privilege read-only DB role).
2. Store tokens in `/etc/notme-agent/env` (`FB_PAGE_ACCESS_TOKEN=...`, `IG_ACCESS_TOKEN=...`).
3. Configure in `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-page"
    name: "My Facebook Page"
    group: "business"
    platform: "facebook_page"
    tier: 2
    enabled: true
    handle: "mypage"
    settings:
      access_token_env: "FB_PAGE_ACCESS_TOKEN"
      page_id: "123456789012345"

  - id: "ig-business"
    name: "My Instagram"
    group: "business"
    platform: "instagram"
    tier: 2
    enabled: true
    handle: "myhandle"
    settings:
      access_token_env: "IG_ACCESS_TOKEN"
      ig_user_id: "17841400000000000"
```

### 6.2 Personal Facebook Profile Comments (`facebook_cdp`)

Meta Graph API does not support personal Facebook profiles. `facebook_cdp` reuses an authenticated Chrome DevTools Protocol (CDP) session (recommended over a residential IP / SSH reverse tunnel to `127.0.0.1:9222` — it can share the exact same browser session as `linkedin_cdp`) to monitor comment notifications on your profile posts via `facebook.com/notifications/`, read the full comment thread context, send text-only replies (`OutboundTextOnly`), and hide abusive comments. If Facebook shows a login page, security checkpoint, or CAPTCHA, the adapter aborts immediately and never attempts to bypass it.

1. Launch Chromium/Chrome on your residential machine with `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, log into Facebook normally, and forward port `9222` to your server via SSH or WireGuard (`127.0.0.1:9222`).
2. Add the account to `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-profile"
    name: "Personal Facebook Profile"
    group: "personal"
    platform: "facebook_cdp"
    tier: 2
    enabled: true
    handle: "yourhandle"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Your Name"
      owner_names: ["Your Name"]
      profile_handle: "yourhandle"
      # Optional: auto-detected from Facebook's c_user cookie if omitted
      owner_uid: ""
      max_notification_posts: 8
      max_comments_per_post: 20
      max_comment_age_hours: 24
      reply_to_nested_peer_replies: false
```

### 6.3 Instagram DM & Facebook Messenger (`matrix_meta` via Local Tuwunel + `mautrix-meta`)

To automate private DMs on Instagram (Tier 2) and Facebook Messenger (Tier 1 personal / Tier 2 group chats) **without exposing anything to the internet**, run a local-only Rust Matrix homeserver (**Tuwunel**) bound exclusively to `127.0.0.1:6167` with federation and open registration disabled, plus [mautrix-meta](https://github.com/mautrix/meta):

1. Download the `tuwunel` binary and the `mautrix-meta` binary into `/opt/notme-matrix/` (make a second copy or symlink `mautrix-instagram` for Instagram DM).
2. Create `/etc/notme-matrix/tuwunel.toml` from `runtime/deploy/matrix/tuwunel.toml.example` (`address = ["127.0.0.1"]`, `port = [6167]`, `allow_federation = false`, `allow_registration = false`).
3. Generate two bridge configs & appservice registrations:
   - `/etc/notme-matrix/mautrix-meta.yaml` (`mode: messenger`, listening on `127.0.0.1:29319`)
   - `/etc/notme-matrix/mautrix-instagram.yaml` (`mode: instagram`, listening on `127.0.0.1:29320`)
4. Install and start the systemd units from `runtime/deploy/systemd/`:
   - `notme-tuwunel.service`
   - `notme-mautrix-meta.service`
   - `notme-mautrix-instagram.service`
5. Register a single local Matrix bot user (e.g. `@notme_bot:notme.local`), save its access token as `MATRIX_ACCESS_TOKEN` in `/etc/notme-agent/env`, and log into the bridges over an SSH tunnel (`ssh -L 6167:127.0.0.1:6167 your-server`) using any local Matrix client (send `login` to `@metabot:notme.local` and `@instagrambot:notme.local`).
6. Add the accounts in `/etc/notme-agent/config.yaml`:

```yaml
  - id: "ig-dm"
    name: "Instagram DM"
    group: "personal"
    platform: "matrix_meta"
    tier: 2
    enabled: true
    settings:
      homeserver_url: "http://127.0.0.1:6167"
      access_token_env: "MATRIX_ACCESS_TOKEN"
      user_id: "@notme_bot:notme.local"
      owner_names: ["Your Name"]
      bridge_bot_prefix: "@instagrambot:"

  - id: "fb-messenger"
    name: "Facebook Messenger"
    group: "personal"
    platform: "matrix_meta"
    tier: 1
    enabled: true
    settings:
      homeserver_url: "http://127.0.0.1:6167"
      access_token_env: "MATRIX_ACCESS_TOKEN"
      user_id: "@notme_bot:notme.local"
      owner_names: ["Your Name"]
      bridge_bot_prefix: "@metabot:"
```

### 6.4 X / Twitter Mentions, Replies & DMs (`x_cookie_api` + optional `notme-x-bridge`)

Uses a lightweight zero-browser HTTP session API (~20 MB RAM, <400 ms latency — zero Chromium crashes):

1. Log into `x.com` in your browser and read your session cookies `auth_token` and `ct0` (or export a Playwright cookie JSON file).
2. Put `X_AUTH_TOKEN=...` and `X_CT0=...` in `/etc/notme-agent/env`.
3. Add the account to `/etc/notme-agent/config.yaml`:

```yaml
  - id: "x-personal"
    name: "X (@yourhandle)"
    group: "personal"
    platform: "x_cookie_api"
    tier: 2
    enabled: true
    handle: "yourhandle"
    char_limit: 280   # or 4000 / 25000 if you have X Premium
    settings:
      auth_token_env: "X_AUTH_TOKEN"
      ct0_env: "X_CT0"
```

4. **Optional publishing bridge (`notme-x-bridge`):** If you also want a local HTTP bridge (SocialCrabs/Postiz-compatible) for publishing posts, replies, media, or session keepalive across multiple X accounts, copy `runtime/deploy/systemd/notme-x-bridge@.service`, create `/etc/notme-x-bridge/<account>.env`, and run `systemctl enable --now notme-x-bridge@<account>`.

### 6.5 LinkedIn DMs, Comments & Invitations (`linkedin_cdp`)

Monitors LinkedIn private messages and post comment notifications via an authenticated Chrome DevTools Protocol (CDP) session (recommended over a residential IP / SSH reverse tunnel to `127.0.0.1:9222`; can share the same Chrome instance as `facebook_cdp`). If LinkedIn displays a security challenge or CAPTCHA, the adapter immediately aborts and never attempts to bypass it.

1. Launch Chromium/Chrome on your residential machine with `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, log into LinkedIn normally, and forward port `9222` to your server via SSH or WireGuard (`127.0.0.1:9222`).
2. Add the account to `/etc/notme-agent/config.yaml`:

```yaml
  - id: "linkedin-personal"
    name: "LinkedIn"
    group: "personal"
    platform: "linkedin_cdp"
    tier: 2
    enabled: true
    handle: "your-linkedin-slug"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Your Name"
      auto_accept_connections: false
```

### 6.6 Nostr Mentions & NIP-04 DMs (`nostr`)

Pure-Python BIP-340 Schnorr signing and NIP-04 encryption over relay WebSockets (with NIP-51 `kind:10000` muting for abusers):

1. Put `NOSTR_NSEC=nsec1...` in `/etc/notme-agent/env`.
2. Add the account to `/etc/notme-agent/config.yaml`:

```yaml
  - id: "nostr-personal"
    name: "Nostr"
    group: "personal"
    platform: "nostr"
    tier: 2
    enabled: true
    handle: "npub1..."
    settings:
      nsec_env: "NOSTR_NSEC"
      relays:
        - "wss://relay.damus.io"
        - "wss://nos.lol"
        - "wss://relay.primal.net"
```

### 6.7 WordPress Blog Comments (`wordpress_comments`)

Monitors approved and pending comments on your WordPress blog, replies text-only, and marks abusive accounts as spam:

1. In WordPress Admin → Users → Profile, create an **Application Password**.
2. Put `WP_USER=...` and `WP_APP_PASSWORD=...` in `/etc/notme-agent/env`.
3. Add the account to `/etc/notme-agent/config.yaml`:

```yaml
  - id: "blog-comments"
    name: "Blog Comments"
    group: "personal"
    platform: "wordpress_comments"
    tier: 2
    enabled: true
    settings:
      mode: "rest_api"
      base_url: "https://example.com"
      wp_user_env: "WP_USER"
      wp_password_env: "WP_APP_PASSWORD"
      own_authors: ["Your Name"]
```

### 6.8 Extending to Other Tier 2 / Tier 1 Messengers (Telegram Cloud Chats, Discord, Bluesky, etc.)

Because `matrix_meta` speaks standard Matrix Client-Server API to your localhost Tuwunel server, you can attach any other [mautrix](https://github.com/mautrix) bridge — such as `mautrix-telegram` for **Telegram (cloud chats)** or `mautrix-discord` for **Discord** — using the exact same localhost-only pattern (`allow_federation = false`).

**Never bridge Signal, SimpleX, or Threema.** They are Tier 0 (Sacred) and structurally rejected by `notme-agent`.

---

## 7. Set Up Urgent Signal Alerts & Daily Email Digest

### 7.1 Outbound-Only Signal Alerts (Crisis & Urgent Business)

Signal is **never** used to reply to third parties — only to alert *you* immediately when a crisis, active security incident, or LLM failover occurs:

1. Register a dedicated bot number with [`signal-cli`](https://github.com/AsamK/signal-cli).
2. Install the root-owned wrapper from `runtime/deploy/signal/notme-signal-alert.sh.example` to `/usr/local/bin/notme-signal-alert` (`chown root:root`, `chmod 0755`) and hardcode your `BOT_ACCOUNT` and your single `OPERATOR_RECIPIENT`. Even if `notme-agent` were compromised, it cannot message anyone else.
3. Enable `notifications.signal` in `/etc/notme-agent/config.yaml` and test it:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent test-signal
```

### 7.2 Daily Email Digest

Configure `notifications.email` in `/etc/notme-agent/config.yaml` (`from_address`, `to_address`, `review_url: "https://example.com/socials"`). Configure local Postfix (`127.0.0.1:25`) or SMTP credentials in `/etc/notme-agent/env`.

Test the daily digest with a single-use magic login link:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent send-digest --force --magic-link
```

---

## 8. Deploy the Hardened Review Console (`/socials`), Passkeys & Learning

The `/socials` web app binds strictly to `127.0.0.1:8742` and must be served behind an HTTPS reverse proxy:

1. **Apache2:** Copy `runtime/deploy/apache/notme-socials.conf.example` into your HTTPS `<VirtualHost *:443>` block and reload Apache (`systemctl reload apache2`).
2. **Nginx:** Copy `runtime/deploy/nginx/notme-socials.conf.example` into your HTTPS `server` block and reload Nginx (`systemctl reload nginx`).
3. **Passkeys (WebAuthn / FIDO2):** Set `web.webauthn_rp_id` (e.g. `"example.com"`) and `web.webauthn_origins` (`["https://example.com"]`), sign in at `https://example.com/socials`, open **Passkeys**, and register your hardware key or phone biometrics.
4. **Daily review workflow & Feedback Learning:**
   - Every morning, click the link in your email digest (or run `notme-agent magic-link --signal` to receive a one-time link on Signal).
   - Review escalated business inquiries, personal interest threads, and shadow drafts.
   - Click **Approve & Send**, edit the draft, or enter a natural-language instruction (e.g. *"Thank them and point to example.com/contact"*) with **Learn for next time** checked. The agent regenerates the reply immediately and distills a reusable SQLite rule — deterministically validated so learned rules can never disable NOT ME guardrails.

---

## 9. Safe Rollout: Shadow Mode → Live Mode & Hardening Checklist

### 9.1 Start All Systemd Services

```bash
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.service /etc/systemd/system/
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.timer /etc/systemd/system/
systemctl daemon-reload

systemctl enable --now notme-web.service notme-worker.service
systemctl enable --now notme-digest.timer notme-kb-sync.timer notme-healthcheck.timer
```

Verify everything is healthy with a single dry run and status check:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent poll-once
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent status
```

### 9.2 Shadow Mode First (Recommended: 3–7 Days)

In `mode: "shadow"`:
- Every channel is polled, triaged, matched against your Knowledge Base, and drafted.
- Urgent Signal alerts already fire 24/7.
- **Nothing is auto-sent or auto-blocked** — you inspect every proposed reply and block in `/socials` and refine your tone and learned rules.

When you are satisfied with the quality of drafts, flip to **LIVE mode** directly in the `/socials` header or via CLI:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent set-mode live
```

### 9.3 Security Hardening Checklist

- [ ] `/etc/notme-agent/env` is `chmod 600`, owned by `root:notme-agent`, and never committed to Git.
- [ ] All internal listeners (`127.0.0.1:8742`, `127.0.0.1:6167`, `127.0.0.1:29319`, `127.0.0.1:29320`, `127.0.0.1:9222`, `notme-x-bridge`) are bound strictly to `127.0.0.1` and verified with `ss -tlnp`.
- [ ] Tuwunel has `allow_federation = false` and `allow_registration = false`.
- [ ] Signal alerts run through the root-owned `/usr/local/bin/notme-signal-alert` wrapper with hardcoded recipient.
- [ ] `/socials` is reachable only over HTTPS with valid TLS, TOTP 2FA or Passkeys enabled.
- [ ] Read the full audit report in [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md) before going live.

**If it's not encrypted, it's not me.**
