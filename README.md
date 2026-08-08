# NOT ME

> **If it's not encrypted, it's not me.**

A privacy standard for the third millennium, and the tools to adopt it.

**Site: [contaminatecensors.org](https://contaminatecensors.org) · Standard and prompt pack: [notme.chat](https://notme.chat)**

Any communication channel whose operator can read its content is handled by a
**declared AI agent** — never by the human directly. The censor keeps the data
and loses its meaning, and anyone who wants a real conversation moves to an
encrypted messenger.

**Read the manifesto: [English](MANIFESTO.md) · [Slovensky](MANIFESTO.sk.md) ·
[Deutsch](MANIFESTO.de.md) · [Français](MANIFESTO.fr.md) ·
[Español](MANIFESTO.es.md) · [Italiano](MANIFESTO.it.md) ·
[Polski](MANIFESTO.pl.md) · [Čeština](MANIFESTO.cs.md)**

## Adopt it in twenty minutes

Nothing to install. See [`promptpack/QUICKSTART.md`](promptpack/QUICKSTART.md).

The standard speaks English, Slovak, German, French, Spanish, Italian, Polish
and Czech. Some of those inflect personal names. `persona.md` asks for exactly
the forms the language your agent writes in actually uses — three for Slovak,
Polish and Czech, one for English — and never for a form your language has no
use for.

Then put this in your bio on every Tier 2 network:

```
🤖 Non-E2EE = AI. Real me: Signal @yourhandle
```

## What's here

| Path | What it is |
|---|---|
| `MANIFESTO*.md` | The manifesto, one file per language — eight of them |
| `standard/` | The standard as machine-readable JSON — the single source of truth |
| `promptpack/` | Copy-paste rules for any chat model, generated from `standard/`. No self-hosting |
| `site/` | The website, one page per language — English at `site/index.html`, every other locale at `site/<lang>/index.html`. Generated and committed: static, no build step, no external requests, opens straight from `file://` |
| `site/copy/` | The pages' own words, one JSON file per language. Adding a language to the site is adding one of these |
| `tools/` | Generates the prompt pack and the site pages from `standard/`, `MANIFESTO*.md` and `site/copy/` |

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
3. Write `MANIFESTO.<lang>.md` if you can. If you cannot yet, say so in
   `manifesto.untranslated` and the page carries the English text under a notice
   in your language until someone does.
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

Run the tests:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
node --test tests-js/
```

## Roadmap

**v0.1 (this)** — manifesto, standard, website, prompt pack.

**v0.2** — the runtime: a Matrix homeserver plus [mautrix](https://github.com/mautrix)
bridges for Tier 2 networks, and an agent that runs them. Tier 0 messengers are
never bridged, so the agent's inability to touch them is verifiable in the code
rather than promised in a document. Every guardrail moves out of the prompt and
into deterministic code, so it holds whichever model you run — including an
uncensored local one.

## Licence

Text CC BY-SA 4.0 ([`LICENSE-TEXT`](LICENSE-TEXT)) · Code MIT ([`LICENSE-CODE`](LICENSE-CODE))
