#!/usr/bin/env python3
"""Build notme.chat.

contaminatecensors.org carries the manifesto and the campaign. notme.chat will
carry the working parts. Until those are published it says so, in every language
the project speaks, and names the messengers it is about — so a visitor learns
what is coming and which of their apps it concerns, rather than reading a file
listing for something that is not finished.

The messenger lists come from standard/tiers.json rather than being typed here.
When a channel moves between tiers in the standard, this page follows.
"""
import html
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]

# Locale order is deliberate: the two the project was written in, then the rest
# by number of speakers in the EU.
LOCALES = ["en", "sk", "de", "fr", "es", "it", "pl", "cs"]

LANG_NAMES = {
    "en": "English", "sk": "Slovensky", "de": "Deutsch", "fr": "Français",
    "es": "Español", "it": "Italiano", "pl": "Polski", "cs": "Čeština",
}

COPY = {
    "en": {
        "soon": "Coming soon",
        "lead": "The prompts that turn your unencrypted messengers into AI agents.",
        "t2": "Always an agent — the operator reads these in plaintext",
        "t1": "Consider an agent — encrypted, but through a client you cannot audit",
        "t0": "Never an agent — this is where you talk to people",
        "meanwhile": "The manifesto is at",
    },
    "sk": {
        "soon": "Čoskoro",
        "lead": "Prompty, ktoré premenia tvoje nešifrované messengery na AI agentov.",
        "t2": "Vždy agent — prevádzkovateľ ich číta v čitateľnej podobe",
        "t1": "Zváž agenta — šifrované, ale cez klient, ktorý si neoveríš",
        "t0": "Nikdy agent — tu sa rozprávaš s ľuďmi",
        "meanwhile": "Manifest nájdeš na",
    },
    "de": {
        "soon": "Bald",
        "lead": "Die Prompts, die deine unverschlüsselten Messenger in KI-Agenten verwandeln.",
        "t2": "Immer ein Agent — der Betreiber liest hier im Klartext mit",
        "t1": "Agent überlegen — verschlüsselt, aber über einen Client, den du nicht prüfen kannst",
        "t0": "Nie ein Agent — hier sprichst du mit Menschen",
        "meanwhile": "Das Manifest steht auf",
    },
    "fr": {
        "soon": "Bientôt",
        "lead": "Les prompts qui transforment tes messageries non chiffrées en agents IA.",
        "t2": "Toujours un agent — l'opérateur les lit en clair",
        "t1": "Envisage un agent — chiffré, mais via un client que tu ne peux pas auditer",
        "t0": "Jamais d'agent — c'est ici que tu parles aux gens",
        "meanwhile": "Le manifeste est sur",
    },
    "es": {
        "soon": "Muy pronto",
        "lead": "Los prompts que convierten tus mensajerías sin cifrar en agentes de IA.",
        "t2": "Siempre un agente — el operador las lee en texto claro",
        "t1": "Plantéate un agente — cifrado, pero con un cliente que no puedes auditar",
        "t0": "Nunca un agente — aquí hablas con personas",
        "meanwhile": "El manifiesto está en",
    },
    "it": {
        "soon": "Presto",
        "lead": "I prompt che trasformano le tue chat non cifrate in agenti IA.",
        "t2": "Sempre un agente — l'operatore le legge in chiaro",
        "t1": "Valuta un agente — cifrate, ma con un client che non puoi verificare",
        "t0": "Mai un agente — qui parli con le persone",
        "meanwhile": "Il manifesto è su",
    },
    "pl": {
        "soon": "Wkrótce",
        "lead": "Prompty, które zamienią twoje nieszyfrowane komunikatory w agentów AI.",
        "t2": "Zawsze agent — operator czyta je otwartym tekstem",
        "t1": "Rozważ agenta — szyfrowane, ale przez klienta, którego nie sprawdzisz",
        "t0": "Nigdy agent — tutaj rozmawiasz z ludźmi",
        "meanwhile": "Manifest jest na",
    },
    "cs": {
        "soon": "Brzy",
        "lead": "Prompty, které promění tvoje nešifrované messengery v AI agenty.",
        "t2": "Vždy agent — provozovatel je čte v čitelné podobě",
        "t1": "Zvaž agenta — šifrované, ale přes klienta, kterého si neověříš",
        "t0": "Nikdy agent — tady mluvíš s lidmi",
        "meanwhile": "Manifest najdeš na",
    },
}


def tiers():
    data = json.loads((ROOT / "standard" / "tiers.json").read_text(encoding="utf-8"))
    return {t["id"]: t["channels"] for t in data["tiers"]}


def block(code, channels):
    c = COPY[code]
    parts = [f'  <section class="lang" lang="{code}">',
             f'    <p class="soon">{html.escape(c["soon"])}</p>',
             f'    <p class="lead">{html.escape(c["lead"])}</p>']
    for tier, key in ((2, "t2"), (1, "t1"), (0, "t0")):
        names = " · ".join(html.escape(n) for n in channels[tier])
        parts += [f'    <p class="tier-label t{tier}">{html.escape(c[key])}</p>',
                  f'    <p class="channels">{names}</p>']
    parts += [f'    <p class="meanwhile">{html.escape(c["meanwhile"])} '
              f'<a href="https://contaminatecensors.org/{"" if code == "en" else code + "/"}">'
              f'contaminatecensors.org</a></p>',
              "  </section>"]
    return "\n".join(parts)


def build():
    channels = tiers()
    nav = " · ".join(f'<a href="#{c}">{html.escape(LANG_NAMES[c])}</a>' for c in LOCALES)
    blocks = "\n".join(block(c, channels) for c in LOCALES)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NOT ME — coming soon</title>
<meta name="description" content="{html.escape(COPY['en']['lead'])}">
<link rel="stylesheet" href="assets/style.css">
<style>
body {{ background: var(--paper); color: var(--ink); }}
main {{ max-width: 46rem; margin: 0 auto; padding: 3rem 1.25rem 6rem; }}
.top {{
  font-family: var(--mono); font-size: 0.72rem; letter-spacing: 0.12em;
  text-transform: uppercase; color: var(--ink-soft);
  border-bottom: 1px solid var(--rule); padding-bottom: 0.8rem; margin-bottom: 3rem;
}}
.top a {{ color: var(--ink-soft); }}
.wordmark {{
  font-family: var(--mono); font-weight: 700; font-size: 1.3rem;
  letter-spacing: -0.03em; color: var(--eu); margin: 0 0 3rem;
}}
.lang {{ border-top: 1px solid var(--rule); padding-top: 2rem; margin-top: 3rem; }}
.lang:first-of-type {{ border-top: 0; margin-top: 0; padding-top: 0; }}
.soon {{
  font-family: var(--mono); font-size: 0.72rem; letter-spacing: 0.16em;
  text-transform: uppercase; color: var(--flag-ink, var(--flag)); margin: 0 0 0.6rem;
}}
.lead {{
  font-size: clamp(1.5rem, 3.4vw, 2.15rem); line-height: 1.22;
  letter-spacing: -0.02em; font-weight: 700; margin: 0 0 2rem; max-width: 22ch;
  text-wrap: pretty;
}}
.tier-label {{
  font-family: var(--mono); font-size: 0.68rem; letter-spacing: 0.1em;
  text-transform: uppercase; color: var(--ink-soft); margin: 1.3rem 0 0.3rem;
}}
.tier-label.t2 {{ color: var(--flag-ink, var(--flag)); }}
.tier-label.t0 {{ color: var(--eu); }}
.channels {{ font-family: var(--mono); font-size: 0.85rem; margin: 0; }}
.meanwhile {{ margin-top: 1.8rem; font-size: 0.92rem; color: var(--ink-soft); }}
footer {{
  margin-top: 4rem; padding-top: 1rem; border-top: 1px solid var(--rule);
  font-family: var(--mono); font-size: 0.7rem; color: var(--ink-soft);
}}
</style>
</head>
<body>
<main>

  <p class="top">{nav}</p>
  <p class="wordmark">NOT ME</p>

{blocks}

  <footer>
    <p>Text CC BY-SA 4.0 · Code MIT · No cookies, no analytics, no external requests.</p>
  </footer>

</main>
</body>
</html>
"""


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: build_notme_page.py OUTDIR")
    out = pathlib.Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    (out / "assets").mkdir(exist_ok=True)
    shutil_copy = pathlib.Path(ROOT / "site" / "assets" / "style.css")
    (out / "assets" / "style.css").write_text(
        shutil_copy.read_text(encoding="utf-8"), encoding="utf-8")
    (out / "index.html").write_text(build(), encoding="utf-8")
    print(f"wrote {out}/index.html in {len(LOCALES)} languages")


if __name__ == "__main__":
    main()
