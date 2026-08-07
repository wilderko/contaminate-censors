# Contaminate Censors / NOT ME — Design Spec

**Date:** 2026-08-07
**Status:** Approved for v0.1 implementation planning
**Language note:** Written in English; this repo is intended to be public and EU-wide.

---

## 1. Context and timing

The EU is on the verge of normalising suspicionless scanning of private
communication.

- **Chat Control 1.0** (voluntary scanning derogation) expired 4 April 2026 and
  was **reinstated on 9 July 2026** after Parliament failed to reach the
  absolute majority of 361 MEPs needed to reject the Council's fast-tracked
  text. Only 314 MEPs voted to reject. Scanning continues until 2028.
- **Chat Control 2.0** (the permanent CSA Regulation) is stuck in trilogue. The
  fifth round on 29 June 2026, billed as final, failed. A sixth round is
  expected **September 2026** under the Irish Council Presidency, historically
  aligned with the pro-scanning bloc.

This gives the project a concrete deadline: **v0.1 must ship before the
September trilogue**, when the topic returns to the news cycle.

Sources: [Fight Chat Control](https://fightchatcontrol.eu/chat-control-overview),
[State of Surveillance](https://stateofsurveillance.org/articles/government/eu-chat-control-surveillance-architecture-2026/).

## 2. The rule

> **If it's not encrypted, it's not me.**
> *Ak to nie je šifrované, nie som to ja.*

Formally: **any communication channel whose operator can read its content must
be handled by a declared AI agent, never by the human directly.**

### 2.1 Channel taxonomy

The taxonomy is the intellectual core of the standard. Everything else follows.

| Tier | Name | Examples | Rule |
|---|---|---|---|
| **2** | **Read** — operator sees plaintext | Messenger, Instagram DM, X DM, LinkedIn, Slack, Discord | **Always a declared agent.** This is where contamination lives. |
| **1** | **Promised** — E2EE via proprietary client, metadata harvested, client-side scanning deployable at will | WhatsApp, iMessage | Owner's choice. Standard recommends an agent. |
| **0** | **Sacred** — open, auditable E2EE, minimal metadata | Signal, SimpleX, Threema | **No agent, ever.** This is where humans meet. |

Tier 0 is enforced *architecturally*, not by promise: those networks are simply
never bridged, so the agent has no code path to them. This is verifiable in the
repo and is the project's strongest credibility asset.

## 3. Intellectual lineage

This is not a novel idea and should not claim to be. It is applied
**obfuscation** in the sense of Brunton & Nissenbaum, *Obfuscation: A User's
Guide for Privacy and Protest* (MIT Press) — deliberate production of ambiguous
or misleading data to degrade surveillance. Precedents: TrackMeNot, AdNauseam.

Their own conclusion is the honest one to adopt: obfuscation does not defeat
surveillance, it **imposes cost, creates friction, and buys time**.

**Pre-empt the strongest objection.** The standard critique of obfuscation is
that noise is filterable. The answer has two parts: (a) our output is not random
noise but text indistinguishable in kind from genuine traffic, so filtering it
requires solving the same problem the censor claims to have already solved;
(b) a *declared* agent is not noise at all — it is refusal, and refusal does not
need to hide to work.

## 4. Corrections to the original brief

Two claims from the initial concept are removed because they are wrong or
harmful, and removing them makes the project defensible.

**4.1 The liability claim is dropped.** Deploying an agent does **not** transfer
responsibility. Under EU law the deployer who grants an agent authority to act
on their behalf is the principal and answers for it; the AI Act assigns deployers
their own distinct obligations. The provider/deployer distinction is why
OpenAI's position is not analogous to an individual's — the same distinction as
between a car manufacturer and a driver (*qui facit per alium, facit per se*).

Replacement claim, which is true and stronger:

> The agent does not remove your responsibility. It removes the
> **evidentiary value** of everything collected about you.

The censor may still act against what appears under your account, but can no
longer claim it reveals your intent, beliefs, or relationships. The subject
remains; the signal is gone.

**4.2 No detection-evasion toolkit.** The project will not ship
reverse-engineering of platform detection systems, device-fingerprint or
device-ID rotation, ban-evasion via account rotation, residential-proxy
rotation, or adversarial perturbation against classifiers. Reasons, in order of
weight:

1. Such a kit is overwhelmingly more useful for romance scams and influence
   operations than for privacy activism, and publishing it reframes the movement
   as a spam toolkit — the exact framing opponents need to kill it.
2. It targets the wrong threat model (see §9.1).
3. It is unwinnable as an arms race.

Ban resistance is achieved instead by the measures in §9.2, which are both
legitimate and more effective.

## 5. Strategy: contamination scales with adoption, not volume

**Contamination is a function of share, not volume.** One account emitting
10,000 messages is banned within days and contaminates nothing. 100,000 people
holding ordinary-looking conversations that happen to be synthetic renders the
whole database worthless.

Design consequences, binding on all later decisions:

- Per-account volume is the enemy; adopter count is the goal.
- v0.1 must be usable by a non-technical person in ~20 minutes.
- Anything that only a weekend hacker can deploy is v0.2 at best.

## 6. Naming

Split the **campaign** from the **standard**, as Creative Commons and Do Not
Track do.

- **Campaign:** Contaminate Censors / Kontaminuj cenzorov — angry, shareable.
- **Standard:** **NOT ME** — simultaneously the rule, the slogan, and a profile
  badge.

### 6.1 Domains (checked 2026-08-07)

| Domain | Status | Note |
|---|---|---|
| `notme.chat` | **FREE — confirmed** | **Recommended for the standard.** TLD states the purpose; not EU-bound, so the standard outlives the regulation. |
| `contaminatecensors.org` | **FREE — confirmed** | **Recommended for the campaign.** |
| `contaminate.eu` | Probably free — unverified | No NS/SOA/A. `.eu` registry unreachable via RDAP and port-43 whois; confirm at registrar. |
| `isnotme.eu` | Probably free — unverified | Same caveat. |
| `notme.eu` | **TAKEN** | 3 NS, SOA and A records; live site. |
| `synthetic.eu` | **TAKEN** | 6 NS, SOA record. |
| `notme.org`, `contaminate.org` | **TAKEN** | RDAP 200. |

**Deployment split (owner's decision, 2026-08-07):**

- **`contaminatecensors.org`** — the public-facing site: manifesto, the tier
  taxonomy, the badge generator. This is what gets shared and linked.
- **`notme.chat`** — the GitHub repository: the standard as JSON and the prompt
  pack that replaces unencrypted communication with declared agents. Serve it as
  a redirect to the repo, or as GitHub Pages for the repo.

Consequence for implementation: the site's "adopt it" call to action links to
`https://notme.chat`, and the README's canonical site link is
`https://contaminatecensors.org`.

### 6.2 Slogans

- Cenzor dostane robota. Priatelia dostanú teba. / *The censor gets a robot. Your friends get you.*
- Plošné sledovanie funguje len na skutočných ľuďoch. / *Mass surveillance only works on real people.*
- Nezakazujeme sledovanie. Robíme ho bezcenným. / *We don't ban surveillance. We make it worthless.*
- Nečítaj mi správy. Čítaj moje halucinácie. / *Don't read my messages. Read my hallucinations.*

### 6.3 Profile badge

```
🤖 Non-E2EE = AI. Real me: Signal @handle
```

## 7. Website

**Aesthetic: technical standard, not activism.** Typography and layout of an RFC
or W3C specification. This is counterintuitive but load-bearing: a movement that
looks like a norm gets shared by a CTO on LinkedIn; a movement that looks like a
protest is shared by nobody with a job to lose.

- Static, no tracking, no cookies, no external requests — the site is itself
  evidence.
- Single interactive element in the hero: a live chat window showing an incoming
  message, the agent's disclosure, and its reply, with a `SCANNED` stamp in the
  margin.
- Badge generator: user enters their Signal handle, gets copy-paste bio text.
- Full manifesto in EN and SK, more languages via PR.

## 8. Deliverables and scope

Four separable subsystems. **v0.1 is A + B + C.**

| ID | Deliverable | Effort | Version |
|---|---|---|---|
| A | Manifesto + NOT ME standard (taxonomy, rules, FAQ, objections) | days | **v0.1** |
| B | Website + badge generator | days | **v0.1** |
| C | **Prompt pack** — portable rules any person pastes into Claude/ChatGPT/Kimi and runs manually, no self-hosting | days | **v0.1** |
| D | Runtime — Matrix + bridges + agent + guardrails + one-command installer | weeks | v0.2 |

C is the actual distribution vehicle. It is what an influencer can share and a
non-technical follower can use the same afternoon, which is what §5 demands.

### 8.1 Prompt pack contents (deliverable C)

Model-agnostic, plain Markdown, usable by copy-paste. Must work on Claude,
ChatGPT, Kimi, and local models alike, so it may rely on no vendor-specific
feature.

1. **`persona.md`** — fill-in template: who the owner is, tone, topics the agent
   may handle, what it must never promise, the owner's Signal handle.
2. **`disclosure.md`** — the mandated opening message in EN and SK, plus the
   fixed answer to "are you a bot?", plus the redirect-to-E2EE line. Wording is
   normative; the standard is only meaningful if disclosure is consistent.
3. **`operating-rules.md`** — the agent's standing instructions, including the
   §10.1 guardrails restated as prompt rules. **These are explicitly a weaker
   substitute** for the code enforcement in v0.2 and the document must say so:
   in manual mode the human is the enforcement layer, in particular for the
   media block and crisis escalation.
4. **`escalation.md`** — how the agent flags to the owner that a human must take
   over, since in manual mode there is no notification channel.
5. **`QUICKSTART.md`** — the 20-minute path: pick channels by tier, fill the
   persona, paste, post the badge, done.

## 9. Runtime architecture (v0.2, specified now for coherence)

```
Messenger / IG DM / X DM / LinkedIn        ← Tier 2 only
        │  mautrix bridges (native client protocol)
        ▼
   Matrix homeserver (Conduit — single binary)
        │
        ▼
   NOT ME agent  (Python + matrix-nio)
        │                       ╲
        ▼                        ╲ escalation
   LLM: Ollama (local, default)   ▶ Signal / ntfy → owner
        or API by choice

   Signal / SimpleX / Threema — deliberately NOT bridged
```

The [mautrix](https://github.com/mautrix) bridge family is actively maintained
(`mautrix-meta` covers Messenger and Instagram DM, last updated 4 August 2026;
plus `mautrix-twitter`, `mautrix-linkedin`). They are *puppeting* bridges: they
authenticate as the user over the real client protocol.

This choice does three things at once: the agent is written once as a Matrix bot
instead of five brittle UI automations; traffic looks like a legitimate client
session rather than emulator UI automation; and Tier 0 exclusion becomes a
structural fact.

### 9.1 Threat model — what actually causes bans

Platform enforcement against automation keys on **behavioural and
infrastructural** signals: unofficial clients, device fingerprint, action
velocity and rhythm, message volume, new-conversation rate, recipient reports,
datacenter logins. A "this text was AI-written" classifier is not a meaningful
ban trigger in DMs — and could not be evaded anyway, since the standard requires
an explicit disclosure sentence.

### 9.2 Ban resistance

- **Native protocol** via mautrix — a real client session, no UI-automation artefacts.
- **Human rhythm** — reply latency scaled to message length, typing indicators, pauses, sleep schedule in the owner's timezone.
- **Zero abuse patterns** — one account per real person, no account farms, no scraping, no unsolicited bulk outreach. This is the single strongest factor.
- **Residential network path** — runs on the owner's own connection, not a cloud IP range.

Bans will still happen. The manifesto states this as a price rather than hiding
it; mass enforcement against people who *declared* their agent is itself the
best press the campaign could get.

## 10. Agent mandate and guardrails

**Mandate: maximal.** The owner defines in YAML what the agent may do — topics,
tone, decision latitude, calendar access, what it may promise. The default is
broad. Optional trust tiers let an owner grant different latitude per contact,
but they are a tool, not a restriction.

### 10.1 The untrusted-model principle

**The generating model is untrusted by design.** Owners must be free to run
uncensored or foreign models — that freedom is a privacy requirement, since
routing Messenger threads through someone else's cloud merely swaps one observer
for another. Therefore **no safety property may depend on model alignment or on
prompt instructions.** All of it is deterministic code around the model:

| Guardrail | Enforcement | Why it survives an uncensored model |
|---|---|---|
| **No media or files, text only** | No code path to attach anything | Cannot invoke a function that does not exist |
| **"Are you a bot?" → yes, always** | Pattern match on inbound, forced response, model bypassed | Never reaches the model |
| **Crisis / distress → hard stop + escalate to owner** | Classifier on the **inbound** message | Not left to model discretion |
| **No financial or contractual commitments** | Pattern filter on **outbound** text, held for owner confirmation | Applied after generation |
| **Rate limits, sleep schedule** | Scheduler | Outside the model entirely |
| **Nothing illegal per se** | Separate small guard model reviewing outbound text | Independent of the generator |

The media block is the most important rule in the project: it eliminates the
entire class of risk where a generated image trips a Chat Control scanner and
brings police to the owner's door.

Crisis escalation is the second: someone in genuine distress reaching a bot is
the one scenario that can kill the project in the press, and it is the objection
the owner himself raised.

### 10.2 On removal of guardrails

The project is open source, so anyone can strip the guardrail code. This is not
preventable and the documentation will not pretend otherwise. The manifesto
frames guardrails as **protecting the operator**, which is true given §4.1 —
whoever removes them harms themselves first. Aligning incentives is more
effective than attempting enforcement.

## 11. Risks

| Risk | Mitigation |
|---|---|
| ToS violation; account bans | §9.2; framed as a stated price; mass adoption makes enforcement politically costly |
| Owner's legal exposure for generated content | §10.1 guardrails, especially media block and guard model |
| Project framed as a spam/bot toolkit | §4.2 (no evasion kit), disclosure requirement, standard-not-protest aesthetic |
| Cloud LLM re-creates the surveillance being fought | Local model (Ollama) is the documented default |
| Bridges broken by platform changes | mautrix is actively maintained and widely used; failure degrades to no service, not to unsafe service |
| Obfuscation dismissed as filterable noise | §3 pre-emptive answer in the manifesto |

## 12. Success criteria

**v0.1**
1. Manifesto, standard, and prompt pack published before the September 2026 trilogue.
2. A non-technical person can adopt the standard in under 20 minutes using only the prompt pack.
3. Tier taxonomy is stated precisely enough that a third party can implement it independently.
4. Every factual claim in the manifesto is sourced; no claim of removed liability appears anywhere.

**v0.2**
5. One-command install brings up Conduit + one bridge + agent.
6. Guardrails demonstrably hold with a deliberately uncensored local model.
7. Repo structure makes Tier 0 exclusion auditable at a glance.
