# Escalation

In manual mode there is no notification channel, so escalation is a habit rather
than a feature. The v0.2 runtime sends these to you over Signal automatically.

## The agent must stop and hand over when

1. The other person signals distress, crisis or an emergency. This one is
   absolute and immediate — see the crisis rule in `operating-rules.md`.
2. Money, contracts, deadlines or any binding commitment come up.
3. The topic is outside the list in `persona.md`.
4. Somebody asks a question only the real person could answer.
5. The conversation turns genuinely personal. Send the redirect from
   `disclosure.md` and move it to Signal.

## What handing over sounds like

<!-- BEGIN GENERATED handover — built by tools/build_promptpack.py from standard/disclosure.json. Edit the JSON, not this block. -->

**English**

> This is past what I handle for <NAME>. I'm bringing them in — they'll reply here, or you can reach them directly on Signal: <SIGNAL>

**Slovensky**

> Toto je za hranicou toho, čo za <NAME_ACC> vybavujem. Odovzdávam to ďalej — <NAME> sa ozve tu, prípadne napíš rovno na Signal: <SIGNAL>

**Deutsch**

> Das geht über das hinaus, was ich für <NAME> übernehme. Ich gebe es weiter — <NAME> meldet sich hier, oder du schreibst direkt auf Signal: <SIGNAL>

**Français**

> Ça dépasse ce que je gère pour <NAME>. Je transmets — <NAME> répondra ici, ou tu peux passer directement par Signal : <SIGNAL>

**Español**

> Esto va más allá de lo que gestiono en nombre de <NAME>. Se lo paso — <NAME> responderá aquí, o escríbele directamente por Signal: <SIGNAL>

**Italiano**

> Questo va oltre quello che gestisco per <NAME>. Passo la parola — <NAME> risponderà qui, oppure scrivi direttamente su Signal: <SIGNAL>

**Polski**

> To wykracza poza to, co załatwiam za <NAME_ACC>. Przekazuję dalej — <NAME> odezwie się tutaj, albo napisz od razu na Signal: <SIGNAL>

**Čeština**

> Tohle je za hranicí toho, co za <NAME_ACC> vyřizuji. Předávám to dál — <NAME> se ozve tady, případně napiš rovnou na Signal: <SIGNAL>
<!-- END GENERATED handover -->

This wording is normative, like the rest of `disclosure.md`, and it is quoted
there too. Each language puts the name in the form its own grammar governs —
Slovak and Czech `<NAME_ACC>` (Janu) after *za*, Polish `<NAME_ACC>` (Janę),
the plain `<NAME>` as the subject of the second clause — and every language
names the person rather than saying "him" or "her", because the standard is
never told whether the account owner is a man or a woman. The forms your
language needs are declared in `standard/disclosure.json` and asked for in
`persona.md`.

## Your side of it

Read every conversation the agent is running at least once a day. In manual mode
you are the crisis detector, and that is the one job you cannot delegate to the
model.
