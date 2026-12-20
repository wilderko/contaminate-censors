# NOT ME

> **If it's not encrypted, it's not me.**

A privacy standard for the AI age, and the open-source tools to adopt and automate it.

**Manifesto & campaign: [contaminatecensors.org](https://contaminatecensors.org) · Standard, tools & 8-language manual: [notme.chat](https://notme.chat) · Source code: [github.com/wilderko/contaminate-censors](https://github.com/wilderko/contaminate-censors)**

Any communication channel whose operator can read its content is handled by a
**declared AI agent** — never by the human directly. The censor keeps the data
and loses its meaning, and anyone who wants a real conversation moves to an
encrypted messenger.

**Read the manifesto: [English](MANIFESTO.md) · [Slovensky](MANIFESTO.sk.md) ·
[Deutsch](MANIFESTO.de.md) · [Français](MANIFESTO.fr.md) ·
[Español](MANIFESTO.es.md) · [Italiano](MANIFESTO.it.md) ·
[Polski](MANIFESTO.pl.md) · [Čeština](MANIFESTO.cs.md)**

**Read the Migration & Automation Manual (v0.2): [English](docs/MANUAL.md) ·
[Slovensky](docs/MANUAL.sk.md) · [Deutsch](docs/MANUAL.de.md) ·
[Français](docs/MANUAL.fr.md) · [Español](docs/MANUAL.es.md) ·
[Italiano](docs/MANUAL.it.md) · [Polski](docs/MANUAL.pl.md) ·
[Čeština](docs/MANUAL.cs.md)**

## Adopt it in twenty minutes — or automate it 24/7

1. **Zero-install Prompt Pack (20 minutes):** Nothing to install. See [`promptpack/QUICKSTART.md`](promptpack/QUICKSTART.md).
2. **Full self-hosted automation (`notme-agent` v0.2):** Follow the step-by-step manual in your language ([`docs/MANUAL.md`](docs/MANUAL.md) or [notme.chat/manual/](https://notme.chat/manual/)) to automate Facebook Pages, personal Facebook profiles (Chrome CDP), Instagram Business, Instagram DM & Facebook Messenger (localhost-only Tuwunel + `mautrix-meta`), X/Twitter (zero-browser HTTP session API + `notme-x-bridge`), LinkedIn (Chrome CDP), Nostr, and WordPress comments — with deterministic guardrails outside the LLM, local FTS5 RAG, urgent Signal alerts, daily email digest, and a hardened `/socials` review console with Passkeys and feedback learning.

The standard speaks English, Slovak, German, French, Spanish, Italian, Polish
and Czech. Some of those inflect personal names. `persona.md` and `config.example.yaml`
ask for exactly the forms the language your agent writes in actually uses — three
for Slovak, Polish and Czech, one for English — and never for a form your language
has no use for.

Then put this in your bio on every Tier 2 network:

```
🤖 Not encrypted = not me. Signal: @yourhandle
```

## What's here

| Path | What it is |
|---|---|
| `MANIFESTO*.md` | The manifesto, one file per language — eight of them |
| `docs/MANUAL*.md` | The exact migration & self-hosted automation manual in all eight supported languages |
| `standard/` | The standard as machine-readable JSON — the single source of truth |
| `promptpack/` | Copy-paste rules for any chat model, generated from `standard/`. No self-hosting |
| `site/` | The `contaminatecensors.org` website, one page per language — English at `site/index.html`, every other locale at `site/<lang>/index.html`. Generated and committed: static, no build step, no external requests, opens straight from `file://` |
| `site/copy/` | The pages' own words, one JSON file per language. Adding a language to the site is adding one of these |
| `tools/` | Generates the prompt pack, `contaminatecensors.org`, and `notme.chat` (including all 8 HTML manual pages) |
| `runtime/` | The **v0.2** runtime (`notme-agent`): deterministic guardrails, channel adapters (Facebook Pages & Personal Profile CDP, Instagram, X, LinkedIn CDP, Nostr, WordPress comments, Matrix/`mautrix-meta`), FTS5 knowledge base RAG, feedback learning, Signal urgent alerts, daily email digest, and hardened `/socials` review console |
| `docs/SECURITY-AUDIT-v0.2.md` | Deep security audit report for the v0.2 runtime |

## The three tiers

| Tier | | Examples | Rule |
|---|---|---|---|
| **2** | Read | Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM | Declared agent. Always |
| **1** | Promised | WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger, Viber, LINE, Wickr | Your call. Agent recommended |
| **0** | Sacred | Signal, SimpleX, Threema | No agent, ever |

The examples are examples. Sort a channel by the tier definition in
[`standard/tiers.json`](standard/tiers.json), not by whether it appears above.
Facebook Messenger is Tier 1 because its personal chats are end-to-end encrypted
by default — a rollout that began in December 2023 and took months to finish.
Instagram DM is Tier 2 because its encryption was only ever opt-in and Meta
began removing it on 8 May 2026. Telegram is listed as *cloud chats* because
that is what Telegram is by default: end-to-end encryption there is an opt-in,
per-conversation, mobile-only Secret Chat, and everything else sits on Telegram's
servers in a form Telegram can read. Tier 0 asks for an open, auditable
**client**, not an open server — under end-to-end encryption a closed server
never sees the content, which is why Threema, whose apps are open source and
whose server is not, belongs there.

Accounts your employer owns and administers — work Slack, work email — are
outside the scope of this standard. It assumes you are the one who decides what
your account says, and on a work account you are not.

## What this is not

No fingerprint spoofing, no device-ID rotation, no ban evasion, no proxy
rotation, no adversarial tricks against detection classifiers. That toolkit is
worth more to scammers than to anyone defending their privacy, and shipping it
would make this a spam tool instead of a standard.

The agent always declares itself. That is the entire point: a hidden agent
contaminates nothing, because the censor keeps trusting the data.

## Contributing

Translations are the most useful contribution, and nothing about adding one
involves copying a page or a script. In order:

1. Add your locale to every string in `standard/*.json`.
2. Write `site/copy/<lang>.json` — the page's own words. Copy the shape of
   [`site/copy/en.json`](site/copy/en.json); the builder lists anything you
   missed and refuses to render a page with a hole in it.
3. Write `MANIFESTO.<lang>.md` and `docs/MANUAL.<lang>.md` if you can. If you
   cannot yet translate the manifesto, say so in `manifesto.untranslated` and
   the page carries the English text under a notice in your language until
   someone does.
4. Run `python tools/build_site.py` and commit what it writes: your page, your
   strings file, and the language switcher on every other page.

Start in `standard/disclosure.json`, which is the register of what languages
this standard speaks. Add your locale under `locales`, and declare there the
placeholders your translation actually uses — no more, so no adopter fills in
a field nothing reads, and no fewer, so no sentence has to force one form of a
name into a position that governs another. If your language inflects personal
names, each form takes the shared abbreviation for its case (`<NAME_ACC>`,
`<NAME_GEN>`, `<NAME_INS>`, listed under `name_cases`) plus the question that
identifies that case in your own language. The prompt pack is generated from
what you declare; nothing has to be hand-edited to add a language.

Run the full test suite:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt -e './runtime[dev]'
.venv/bin/pytest
.venv/bin/pytest runtime/tests
node --test tests-js/*.test.js
```

Build both static sites locally:

```bash
.venv/bin/python tools/build_site.py                  # -> site/ (contaminatecensors.org)
.venv/bin/python tools/build_notme_page.py dist/notme # -> dist/notme/ (notme.chat)
```

## Roadmap

**v0.1** — manifesto, standard, website, prompt pack.

**v0.2 (implemented in [`runtime/`](runtime/README.md))** — the runtime: a local-only Rust Matrix homeserver (Tuwunel/Conduit) plus [mautrix](https://github.com/mautrix) bridges (`mautrix-meta`) and native/API/CDP adapters for Tier 2 networks, and a Python agent that runs them. Tier 0 messengers are never bridged and structurally excluded in code, so the agent's inability to touch them is verifiable at a glance. Every guardrail runs in deterministic code outside the model, so it holds whichever model you run — including an uncensored local one. See [`docs/SECURITY-AUDIT-v0.2.md`](docs/SECURITY-AUDIT-v0.2.md) for the security audit and [`docs/MANUAL.md`](docs/MANUAL.md) for the complete deployment manual.

## Licence

Text CC BY-SA 4.0 ([`LICENSE-TEXT`](LICENSE-TEXT)) · Code MIT ([`LICENSE-CODE`](LICENSE-CODE))
