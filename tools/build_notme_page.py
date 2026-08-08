#!/usr/bin/env python3
"""Build the landing page for notme.chat.

contaminatecensors.org carries the manifesto and the campaign. notme.chat
carries the working parts: the standard as machine-readable JSON, and the
prompt pack that implements it.

The page is generated from standard/*.json for the same reason the prompt pack
is: a hand-written copy of the tier taxonomy would drift from the standard, and
then the two would disagree about what the standard says.

Output goes to a directory given on the command line, alongside copies of the
files the page links to.
"""
import html
import json
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
STANDARD = ROOT / "standard"

# What the page says about its own state. The prompt pack works today; the
# runtime that drives your messengers for you does not exist yet. Saying only
# the first half oversells it, saying only the second undersells it, and the
# project's whole argument rests on being straight with people.
STATUS = {
    "label": "Work in progress",
    "now": (
        "Working today: the standard below, and a prompt pack you paste into "
        "Claude, ChatGPT or a local model to run a declared agent by hand. "
        "Twenty minutes, nothing to install."
    ),
    "next": (
        "Coming in the next few days: the prompts and the setup that hand your "
        "unencrypted messaging over to an AI agent that runs it for you, "
        "instead of you relaying every message yourself."
    ),
}

POLICY = {
    "required": "A declared agent handles this. Always.",
    "recommended": "Your call. The standard recommends an agent.",
    "forbidden": "No agent, ever.",
}

FILES = [
    ("promptpack/QUICKSTART.md", "Adopt the standard in twenty minutes. Nothing to install."),
    ("promptpack/persona.md", "Fill-in template: who your agent speaks for."),
    ("promptpack/disclosure.md", "Generated. What your agent must say, and when."),
    ("promptpack/operating-rules.md", "Generated. The tiers and the hard rules, as prompt text."),
    ("promptpack/escalation.md", "When the agent must stop and fetch a human."),
    ("standard/tiers.json", "The channel taxonomy — the single source of truth."),
    ("standard/disclosure.json", "The normative disclosure wording, in every language."),
    ("standard/guardrails.json", "The hard rules an agent operates under."),
    ("standard/claims.json", "Canonical claims, and the phrasings the standard forbids."),
    ("MANIFESTO.md", "The manifesto, English."),
    ("MANIFESTO.sk.md", "Manifest, po slovensky."),
]

COPY = ["standard", "promptpack", "MANIFESTO.md", "MANIFESTO.sk.md", "README.md",
        "LICENSE-CODE", "LICENSE-TEXT"]


def load(name):
    return json.loads((STANDARD / f"{name}.json").read_text(encoding="utf-8"))


def tier_blocks(tiers):
    out = []
    for tier in sorted(tiers["tiers"], key=lambda t: -t["id"]):
        channels = " · ".join(html.escape(c) for c in tier["channels"])
        out.append(
            f'    <div class="tier t{tier["id"]}">\n'
            f'      <h3>Tier {tier["id"]} — {html.escape(tier["name"]["en"])}</h3>\n'
            f'      <p>{html.escape(tier["definition"]["en"])}</p>\n'
            f'      <p class="channels">{channels}</p>\n'
            f'      <p class="policy">{html.escape(POLICY[tier["agent_policy"]])}</p>\n'
            f"    </div>"
        )
    return "\n".join(out)


def build(tiers):
    rule = tiers["rule"]["en"]
    links = "\n".join(
        f'    <li><a href="{p}"><code>{p}</code></a> — {html.escape(d)}</li>'
        for p, d in FILES
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NOT ME — the standard and the prompt pack</title>
<meta name="description" content="{html.escape(rule)} The NOT ME standard as machine-readable JSON, plus the prompt pack that implements it.">
<link rel="stylesheet" href="assets/style.css">
<style>
/* The status notice. Kept here rather than in the shared stylesheet because
   contaminatecensors.org has no such component and should not carry its CSS. */
.status {{
  border-left: 3px solid var(--flag);
  padding: 0.1rem 0 0.1rem 1rem;
  margin: 2rem 0 2.5rem;
}}
.status-label {{
  font-family: var(--mono);
  font-size: 0.7rem;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--flag-ink, var(--flag));
  margin: 0 0 0.5rem;
}}
.status p + p {{ margin-top: 0.6rem; }}
</style>
</head>
<body>
<main>

  <div class="docmeta">
    <span>NOT ME</span><span>Version 0.1</span><span><a href="https://contaminatecensors.org">contaminatecensors.org</a></span>
  </div>

  <h1>NOT ME</h1>
  <p class="rule-line">{html.escape(rule)}</p>

  <div class="status">
    <p class="status-label">{html.escape(STATUS["label"])}</p>
    <p>{html.escape(STATUS["now"])}</p>
    <p>{html.escape(STATUS["next"])}</p>
  </div>

  <p>Any communication channel whose operator can read its content is handled by a declared AI agent, never by the human directly. This page carries the standard and the prompt pack. The manifesto and the badge generator are at <a href="https://contaminatecensors.org">contaminatecensors.org</a>.</p>

  <h2>The three tiers</h2>
{tier_blocks(tiers)}

  <p><small>The channel lists are examples. The tier definition decides.</small></p>

  <h2>Start here</h2>
  <p>Open <a href="promptpack/QUICKSTART.md"><code>promptpack/QUICKSTART.md</code></a>. You need a browser, an account with any chat model, and your Signal handle.</p>

  <h2>Files</h2>
  <ul>
{links}
  </ul>

  <p><small>Two files in <code>promptpack/</code> are generated from <code>standard/*.json</code> and must not be hand-edited: if the pack and the standard disagree, adopters disclose different things and the standard stops meaning anything.</small></p>

  <footer>
    <p>Text CC BY-SA 4.0 · Code MIT · No cookies, no analytics, no external requests. Check the source.</p>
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
    for name in COPY:
        src = ROOT / name
        dst = out / name
        if src.is_dir():
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    for extra in sorted(ROOT.glob("MANIFESTO.*.md")):
        shutil.copy2(extra, out / extra.name)
    (out / "assets").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "site" / "assets" / "style.css", out / "assets" / "style.css")
    (out / "index.html").write_text(build(load("tiers")), encoding="utf-8")
    print(f"wrote {out}/index.html and copied {len(COPY)} paths")


if __name__ == "__main__":
    main()
