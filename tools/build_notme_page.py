#!/usr/bin/env python3
"""Build https://notme.chat/ — the NOT ME standard, tools, prompt pack, and
8-language migration & automation manual.

contaminatecensors.org carries the manifesto and the campaign. notme.chat
carries the working parts:
  - /index.html                 Multilingual hub with #en, #sk, #de, #fr, #es,
                                #it, #pl, #cs anchors (referenced directly by
                                live NOT ME agents as https://notme.chat/#<lang>)
  - /manual/index.html          Full English migration & automation manual
  - /manual/<lang>/index.html   Full manual in sk, de, fr, es, it, pl, cs
  - /standard/*.json            Machine-readable NOT ME standard (JSON)
  - /promptpack/*.md            Copy-paste 20-minute prompt pack
  - /assets/style.css           Shared stylesheet (zero external requests)

Every messenger list comes from standard/tiers.json, every campaign headline
comes from site/copy/<lang>.json, and every manual page is rendered from
docs/MANUAL*.md.
"""
import html
import json
import pathlib
import re
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/wilderko/contaminate-censors"
AUDIT_URL = f"{REPO_URL}/blob/main/docs/SECURITY-AUDIT-v0.2.md"

# Locale order matches standard/disclosure.json: the two the project was written
# in, then the rest by number of speakers in the EU.
LOCALES = ["en", "sk", "de", "fr", "es", "it", "pl", "cs"]

LANG_NAMES = {
    "en": "English",
    "sk": "Slovensky",
    "de": "Deutsch",
    "fr": "Français",
    "es": "Español",
    "it": "Italiano",
    "pl": "Polski",
    "cs": "Čeština",
}

COPY = {
    "en": {
        "status": "v0.2 · Live & Open Source",
        "lead": "Everything you need to move real conversations to end-to-end encrypted messengers and hand every unencrypted social network and chat over to a declared AI agent.",
        "path_a_title": "Option A · 20 minutes, nothing to install",
        "path_a_body": "Copy the normative prompt pack into any chat model (local Ollama, Venice E2EE, Gemini, Claude, ChatGPT), fill in your persona and Signal handle, and post your badge.",
        "path_b_title": "Option B · Full 24/7 automation (notme-agent v0.2)",
        "path_b_body": "Self-hosted Python runtime with deterministic code guardrails outside the LLM, structural Tier 0 exclusion, Facebook Pages, Personal Profile (CDP) & Instagram comments, Messenger & IG DM via local Tuwunel + mautrix-meta, zero-browser X/Twitter API, LinkedIn CDP, Nostr, WordPress comments, FTS5 knowledge base RAG, urgent Signal alerts, daily digest, and hardened /socials review console with Passkeys.",
        "cta_manual": "Read the full migration & automation manual →",
        "cta_github": "Source code on GitHub",
        "cta_promptpack": "Prompt pack (20 min)",
        "cta_audit": "Security audit (v0.2)",
        "standard_label": "Machine-readable standard (JSON)",
        "t2": "Always an agent — the operator reads these in plaintext",
        "t1": "Consider an agent — encrypted, but through a client you cannot audit",
        "t0": "Never an agent — this is where you talk to people",
        "meanwhile": "Read the manifesto at",
        "manual_title": "Migration & Automation Manual",
        "manual_back": "← Back to notme.chat",
        "toc": "Contents",
    },
    "sk": {
        "status": "v0.2 · Funguje & Open Source",
        "lead": "Všetko, čo potrebuješ na presun skutočných rozhovorov do end-to-end šifrovaných messengerov a plnú automatizáciu všetkých nešifrovaných sociálnych sietí a chatov cez deklarovaného AI agenta.",
        "path_a_title": "Možnosť A · 20 minút bez inštalácie",
        "path_a_body": "Skopíruj normatívny balík promptov do ľubovoľného chat modelu (lokálna Ollama, Venice E2EE, Gemini, Claude, ChatGPT), vyplň personu a Signal ID a vlož odznak do profilu.",
        "path_b_title": "Možnosť B · Plná 24/7 automatizácia (notme-agent v0.2)",
        "path_b_body": "Self-hosted Python runtime s deterministickými guardrailmi mimo LLM, štrukturálnym vylúčením Tier 0, komentármi na Facebook stránkach, osobnom FB profile (CDP) a Instagrame, Messenger a IG DM cez lokálny Tuwunel + mautrix-meta, X/Twitter API bez prehliadača, LinkedIn CDP, Nostr, WordPress komentármi, lokálnou FTS5 vedomostnou bázou, urgentnými Signal alertmi, denným digestom a zabezpečenou konzolou /socials s Passkeys.",
        "cta_manual": "Čítať kompletný manuál prechodu a automatizácie →",
        "cta_github": "Zdrojový kód na GitHube",
        "cta_promptpack": "Balík promptov (20 min)",
        "cta_audit": "Bezpečnostný audit (v0.2)",
        "standard_label": "Strojovo čitateľný štandard (JSON)",
        "t2": "Vždy agent — prevádzkovateľ ich číta v čitateľnej podobe",
        "t1": "Zváž agenta — šifrované, ale cez klient, ktorý si neoveríš",
        "t0": "Nikdy agent — tu sa rozprávaš s ľuďmi",
        "meanwhile": "Manifest nájdeš na",
        "manual_title": "Manuál prechodu a automatizácie",
        "manual_back": "← Späť na notme.chat",
        "toc": "Obsah",
    },
    "de": {
        "status": "v0.2 · Live & Open Source",
        "lead": "Alles, was du brauchst, um echte Gespräche in Ende-zu-Ende-verschlüsselte Messenger zu verlagern und jedes unverschlüsselte soziale Netzwerk sowie jeden Chat an einen deklarierten KI-Agenten zu übergeben.",
        "path_a_title": "Option A · 20 Minuten ohne Installation",
        "path_a_body": "Kopiere das normative Prompt-Paket in ein beliebiges Chat-Modell (lokales Ollama, Venice E2EE, Gemini, Claude, ChatGPT), trage Persona und Signal-Handle ein und setze dein Abzeichen ins Profil.",
        "path_b_title": "Option B · Volle 24/7-Automatisierung (notme-agent v0.2)",
        "path_b_body": "Selbst gehostete Python-Runtime mit deterministischen Guardrails außerhalb des LLM, strukturellem Tier-0-Ausschluss, Kommentaren auf Facebook-Seiten, persönlichem Facebook-Profil (CDP) & Instagram, Messenger & IG DM über lokales Tuwunel + mautrix-meta, browserloser X/Twitter-API, LinkedIn CDP, Nostr, WordPress-Kommentaren, lokaler FTS5-Wissensdatenbank, dringenden Signal-Alarmen, täglichem Digest und gehärteter /socials-Konsole mit Passkeys.",
        "cta_manual": "Vollständiges Migrations- & Automatisierungshandbuch lesen →",
        "cta_github": "Quelltext auf GitHub",
        "cta_promptpack": "Prompt-Paket (20 Min.)",
        "cta_audit": "Sicherheitsaudit (v0.2)",
        "standard_label": "Maschinenlesbarer Standard (JSON)",
        "t2": "Immer ein Agent — der Betreiber liest hier im Klartext mit",
        "t1": "Agent überlegen — verschlüsselt, aber über einen Client, den du nicht prüfen kannst",
        "t0": "Nie ein Agent — hier sprichst du mit Menschen",
        "meanwhile": "Das Manifest steht auf",
        "manual_title": "Migrations- und Automatisierungshandbuch",
        "manual_back": "← Zurück zu notme.chat",
        "toc": "Inhalt",
    },
    "fr": {
        "status": "v0.2 · En ligne & Open Source",
        "lead": "Tout ce qu'il faut pour déplacer les vraies conversations vers des messageries chiffrées de bout en bout et confier chaque réseau social et chat non chiffré à un agent IA déclaré.",
        "path_a_title": "Option A · 20 minutes, sans installation",
        "path_a_body": "Copie le pack de prompts normatif dans n'importe quel modèle de chat (Ollama local, Venice E2EE, Gemini, Claude, ChatGPT), renseigne ta persona et ton identifiant Signal, puis affiche ton badge.",
        "path_b_title": "Option B · Automatisation complète 24/7 (notme-agent v0.2)",
        "path_b_body": "Runtime Python auto-hébergé avec garde-fous déterministes hors du LLM, exclusion structurelle du Tier 0, commentaires sur Pages Facebook, profil personnel Facebook (CDP) et Instagram, Messenger et IG DM via Tuwunel local + mautrix-meta, API X/Twitter sans navigateur, LinkedIn CDP, Nostr, commentaires WordPress, base de connaissances FTS5, alertes Signal urgentes, résumé quotidien et console /socials durcie avec Passkeys.",
        "cta_manual": "Lire le manuel complet de migration et d'automatisation →",
        "cta_github": "Code source sur GitHub",
        "cta_promptpack": "Pack de prompts (20 min)",
        "cta_audit": "Audit de sécurité (v0.2)",
        "standard_label": "Standard lisible par machine (JSON)",
        "t2": "Toujours un agent — l'opérateur les lit en clair",
        "t1": "Envisage un agent — chiffré, mais via un client que tu ne peux pas auditer",
        "t0": "Jamais d'agent — c'est ici que tu parles aux gens",
        "meanwhile": "Le manifeste est sur",
        "manual_title": "Manuel de migration et d'automatisation",
        "manual_back": "← Retour à notme.chat",
        "toc": "Sommaire",
    },
    "es": {
        "status": "v0.2 · Activo y Open Source",
        "lead": "Todo lo que necesitas para mover tus conversaciones reales a mensajerías cifradas de extremo a extremo y delegar cada red social y chat sin cifrar en un agente de IA declarado.",
        "path_a_title": "Opción A · 20 minutos, sin instalar nada",
        "path_a_body": "Copia el pack de prompts normativo en cualquier modelo de chat (Ollama local, Venice E2EE, Gemini, Claude, ChatGPT), rellena tu perfil y tu usuario de Signal y pon tu distintivo en la bio.",
        "path_b_title": "Opción B · Automatización total 24/7 (notme-agent v0.2)",
        "path_b_body": "Runtime Python autoalojado con salvaguardas deterministas fuera del LLM, exclusión estructural del Tier 0, comentarios en Páginas de Facebook, perfil personal de Facebook (CDP) e Instagram, Messenger e IG DM vía Tuwunel local + mautrix-meta, API de X/Twitter sin navegador, LinkedIn CDP, Nostr, comentarios de WordPress, base de conocimiento FTS5, alertas urgentes por Signal, resumen diario y consola /socials endurecida con Passkeys.",
        "cta_manual": "Leer el manual completo de migración y automatización →",
        "cta_github": "Código fuente en GitHub",
        "cta_promptpack": "Pack de prompts (20 min)",
        "cta_audit": "Auditoría de seguridad (v0.2)",
        "standard_label": "Estándar legible por máquina (JSON)",
        "t2": "Siempre un agente — el operador las lee en texto claro",
        "t1": "Plantéate un agente — cifrado, pero con un cliente que no puedes auditar",
        "t0": "Nunca un agente — aquí hablas con personas",
        "meanwhile": "El manifiesto está en",
        "manual_title": "Manual de migración y automatización",
        "manual_back": "← Volver a notme.chat",
        "toc": "Contenido",
    },
    "it": {
        "status": "v0.2 · Attivo & Open Source",
        "lead": "Tutto ciò che serve per spostare le conversazioni reali su messaggerie crittografate end-to-end e affidare ogni social network e chat non cifrata a un agente IA dichiarato.",
        "path_a_title": "Opzione A · 20 minuti, niente da installare",
        "path_a_body": "Copia il pacchetto di prompt normativo in qualsiasi modello di chat (Ollama locale, Venice E2EE, Gemini, Claude, ChatGPT), inserisci la tua persona e il tuo handle Signal e aggiungi il badge nella bio.",
        "path_b_title": "Opzione B · Automazione completa 24/7 (notme-agent v0.2)",
        "path_b_body": "Runtime Python self-hosted con guardrail deterministici fuori dall'LLM, esclusione strutturale del Tier 0, commenti su Pagine Facebook, profilo personale Facebook (CDP) e Instagram, Messenger e IG DM via Tuwunel locale + mautrix-meta, API X/Twitter senza browser, LinkedIn CDP, Nostr, commenti WordPress, knowledge base FTS5, avvisi urgenti su Signal, digest giornaliero e console /socials blindata con Passkeys.",
        "cta_manual": "Leggi il manuale completo di migrazione e automazione →",
        "cta_github": "Codice sorgente su GitHub",
        "cta_promptpack": "Pacchetto prompt (20 min)",
        "cta_audit": "Audit di sicurezza (v0.2)",
        "standard_label": "Standard machine-readable (JSON)",
        "t2": "Sempre un agente — l'operatore le legge in chiaro",
        "t1": "Valuta un agente — cifrate, ma con un client che non puoi verificare",
        "t0": "Mai un agente — qui parli con le persone",
        "meanwhile": "Il manifesto è su",
        "manual_title": "Manuale di migrazione e automazione",
        "manual_back": "← Torna a notme.chat",
        "toc": "Indice",
    },
    "pl": {
        "status": "v0.2 · Działa & Open Source",
        "lead": "Wszystko, czego potrzebujesz, aby przenieść prawdziwe rozmowy na szyfrowane end-to-end komunikatory i przekazać każdą nieszyfrowaną sieć społecznościową oraz czat jawnemu agentowi AI.",
        "path_a_title": "Opcja A · 20 minut, bez instalacji",
        "path_a_body": "Skopiuj normatywny pakiet promptów do dowolnego modelu czatu (lokalna Ollama, Venice E2EE, Gemini, Claude, ChatGPT), uzupełnij personę i nick na Signalu, a potem wrzuć plakietkę do bio.",
        "path_b_title": "Opcja B · Pełna automatyzacja 24/7 (notme-agent v0.2)",
        "path_b_body": "Samodzielnie hostowany runtime Python z deterministycznymi zabezpieczeniami poza LLM, strukturalnym wykluczeniem Tier 0, komentarzami na Stronach Facebooka, osobistym profilu Facebooka (CDP) i Instagramie, Messengerem i IG DM przez lokalny Tuwunel + mautrix-meta, API X/Twitter bez przeglądarki, LinkedIn CDP, Nostr, komentarzami WordPress, bazą wiedzy FTS5, pilnymi alertami na Signal, dziennym podsumowaniem i utwardzoną konsolą /socials z Passkeys.",
        "cta_manual": "Przeczytaj pełną instrukcję migracji i automatyzacji →",
        "cta_github": "Kod źródłowy na GitHubie",
        "cta_promptpack": "Pakiet promptów (20 min)",
        "cta_audit": "Audyt bezpieczeństwa (v0.2)",
        "standard_label": "Standard odczytywalny maszynowo (JSON)",
        "t2": "Zawsze agent — operator czyta je otwartym tekstem",
        "t1": "Rozważ agenta — szyfrowane, ale przez klienta, którego nie sprawdzisz",
        "t0": "Nigdy agent — tutaj rozmawiasz z ludźmi",
        "meanwhile": "Manifest jest na",
        "manual_title": "Instrukcja migracji i automatyzacji",
        "manual_back": "← Powrót do notme.chat",
        "toc": "Spis treści",
    },
    "cs": {
        "status": "v0.2 · Funguje & Open Source",
        "lead": "Vše, co potřebuješ k přesunu skutečných rozhovorů do end-to-end šifrovaných messengerů a plné automatizaci všech nešifrovaných sociálních sítí a chatů pomocí deklarovaného AI agenta.",
        "path_a_title": "Možnost A · 20 minut bez instalace",
        "path_a_body": "Zkopíruj normativní balík promptů do libovolného chat modelu (lokální Ollama, Venice E2EE, Gemini, Claude, ChatGPT), vyplň personu a Signal handle a vlož odznak do profilu.",
        "path_b_title": "Možnost B · Plná 24/7 automatizace (notme-agent v0.2)",
        "path_b_body": "Self-hosted Python runtime s deterministickými guardraily mimo LLM, strukturálním vyloučením Tier 0, komentáři na Facebook stránkách, osobním FB profilu (CDP) a Instagramu, Messengerem a IG DM přes lokální Tuwunel + mautrix-meta, X/Twitter API bez prohlížeče, LinkedIn CDP, Nostr, komentáři WordPressu, lokální FTS5 znalostní bází, urgentními Signal alerty, denním digestem a zabezpečenou konzolí /socials s Passkeys.",
        "cta_manual": "Číst kompletní manuál přechodu a automatizace →",
        "cta_github": "Zdrojový kód na GitHubu",
        "cta_promptpack": "Balík promptů (20 min)",
        "cta_audit": "Bezpečnostní audit (v0.2)",
        "standard_label": "Strojově čitelný standard (JSON)",
        "t2": "Vždy agent — provozovatel je čte v čitelné podobě",
        "t1": "Zvaž agenta — šifrované, ale přes klienta, kterého si neověříš",
        "t0": "Nikdy agent — tady mluvíš s lidmi",
        "meanwhile": "Manifest najdeš na",
        "manual_title": "Manuál přechodu a automatizace",
        "manual_back": "← Zpět na notme.chat",
        "toc": "Obsah",
    },
}

_INLINE_CODE = re.compile(r"`([^`]+)`")
_INLINE_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_INLINE_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_INLINE_EM = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")


def tiers():
    data = json.loads((ROOT / "standard" / "tiers.json").read_text(encoding="utf-8"))
    return {t["id"]: t["channels"] for t in data["tiers"]}


def site_cover(code):
    data = json.loads((ROOT / "site" / "copy" / f"{code}.json").read_text(encoding="utf-8"))
    return data.get("cover", {})


def manual_source_path(code):
    return ROOT / "docs" / ("MANUAL.md" if code == "en" else f"MANUAL.{code}.md")


def manual_rel_href_from_root(code):
    return "manual/index.html" if code == "en" else f"manual/{code}/index.html"


def manual_rel_href_between(here, there):
    # en lives at manual/index.html; others live at manual/<lang>/index.html
    if here == "en":
        return "index.html" if there == "en" else f"{there}/index.html"
    return "../index.html" if there == "en" else f"../{there}/index.html"


def rewrite_manual_href(url):
    if url == "SECURITY-AUDIT-v0.2.md":
        return AUDIT_URL
    return url


def render_inline_md(text):
    spans = []

    def _stash(match):
        spans.append(match.group(1))
        return f"\x00{len(spans) - 1}\x00"

    text = _INLINE_CODE.sub(_stash, text)
    text = html.escape(text)
    text = _INLINE_LINK.sub(
        lambda m: f'<a href="{html.escape(rewrite_manual_href(html.unescape(m.group(2))), quote=True)}">{m.group(1)}</a>',
        text,
    )
    text = _INLINE_BOLD.sub(r"<strong>\1</strong>", text)
    text = _INLINE_EM.sub(r"<em>\1</em>", text)
    return re.sub(
        r"\x00(\d+)\x00",
        lambda m: f"<code>{html.escape(spans[int(m.group(1))])}</code>",
        text,
    )


def _split_table_row(line):
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [cell.strip() for cell in row.split("|")]


def render_manual_markdown(md_text):
    """Zero-dependency Markdown-to-HTML renderer for docs/MANUAL*.md.

    Returns (title_text, toc_items, body_html).
    """
    lines = md_text.splitlines()
    n = len(lines)
    i = 0
    title = "NOT ME Manual"
    toc = []
    out = []
    h2_counter = 0

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1  # consume closing fence
            code_html = html.escape("\n".join(code_lines))
            lang_attr = f' data-lang="{html.escape(lang, quote=True)}"' if lang else ""
            out.append(f'<pre class="code"{lang_attr}><code>{code_html}</code></pre>')
            continue

        # Horizontal rule
        if stripped == "---":
            out.append("<hr>")
            i += 1
            continue

        # Headings
        if line.startswith("# "):
            title = stripped[2:].strip()
            out.append(f"<h1>{render_inline_md(title)}</h1>")
            i += 1
            continue
        if line.startswith("## "):
            h2_counter += 1
            heading_text = stripped[3:].strip()
            sec_id = f"sec-{h2_counter}"
            toc.append((sec_id, heading_text))
            out.append(f'<h2 id="{sec_id}">{render_inline_md(heading_text)}</h2>')
            i += 1
            continue
        if line.startswith("### "):
            heading_text = stripped[4:].strip()
            sub_id = re.sub(r"[^a-z0-9]+", "-", heading_text.lower()).strip("-") or f"sub-{i}"
            out.append(f'<h3 id="{sub_id}">{render_inline_md(heading_text)}</h3>')
            i += 1
            continue

        # Blockquote
        if stripped.startswith("> "):
            bq = []
            while i < n and lines[i].strip().startswith("> "):
                bq.append(lines[i].strip()[2:])
                i += 1
            out.append(f'<blockquote><p>{render_inline_md(" ".join(bq))}</p></blockquote>')
            continue

        # GFM Table
        if stripped.startswith("|") and i + 1 < n and re.match(r"^\|[\s:\-|]+\|?$", lines[i + 1].strip()):
            headers = _split_table_row(lines[i])
            i += 2  # skip header and separator
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_split_table_row(lines[i]))
                i += 1
            th_html = "".join(f"<th>{render_inline_md(h)}</th>" for h in headers)
            tr_html = []
            for row in rows:
                tds = "".join(f"<td>{render_inline_md(cell)}</td>" for cell in row)
                tr_html.append(f"<tr>{tds}</tr>")
            out.append(
                '<div class="table-wrap"><table>'
                f"<thead><tr>{th_html}</tr></thead>"
                f'<tbody>{"".join(tr_html)}</tbody>'
                "</table></div>"
            )
            continue

        # Unordered list / checklist
        if re.match(r"^- ", stripped):
            items = []
            while i < n and re.match(r"^\s*- ", lines[i]):
                raw_item = re.sub(r"^\s*- ", "", lines[i]).strip()
                if raw_item.startswith("[ ] "):
                    items.append(
                        '<li class="check"><span class="chk" aria-hidden="true">&#9744;</span> '
                        f"{render_inline_md(raw_item[4:])}</li>"
                    )
                else:
                    items.append(f"<li>{render_inline_md(raw_item)}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue

        # Ordered list (with optional indented sub-items)
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                i += 1
                sub_items = []
                sub_ol = []
                while i < n and (
                    re.match(r"^\s{2,}-\s+", lines[i]) or re.match(r"^\s{2,}\d+\.\s+", lines[i])
                ):
                    if re.match(r"^\s{2,}-\s+", lines[i]):
                        sub_items.append(re.sub(r"^\s+-\s+", "", lines[i]).strip())
                    else:
                        sub_ol.append(re.sub(r"^\s+\d+\.\s+", "", lines[i]).strip())
                    i += 1
                inner = render_inline_md(item_text)
                if sub_items:
                    inner += "<ul>" + "".join(f"<li>{render_inline_md(s)}</li>" for s in sub_items) + "</ul>"
                if sub_ol:
                    inner += "<ol>" + "".join(f"<li>{render_inline_md(s)}</li>" for s in sub_ol) + "</ol>"
                items.append(f"<li>{inner}</li>")
            out.append("<ol>" + "".join(items) + "</ol>")
            continue

        # Paragraph
        para = []
        while i < n:
            cur = lines[i]
            cs = cur.strip()
            if (
                not cs
                or cs.startswith(("```", "# ", "## ", "### ", "> ", "|", "- "))
                or cs == "---"
                or re.match(r"^\d+\.\s+", cs)
            ):
                break
            para.append(cs)
            i += 1
        out.append(f'<p>{render_inline_md(" ".join(para))}</p>')

    return title, toc, "\n".join(out)


def block(code, channels):
    c = COPY[code]
    cov = site_cover(code)
    campaign = cov.get("campaign", "")
    proposition = cov.get("proposition", "")
    manual_href = manual_rel_href_from_root(code)
    manifesto_url = f"https://contaminatecensors.org/{'' if code == 'en' else code + '/'}"

    parts = [f'  <section class="lang" id="{code}" lang="{code}">']
    if campaign:
        parts.append(f'    <p class="campaign">{html.escape(campaign)}</p>')
    if proposition:
        parts.append(f'    <h2 class="proposition">{html.escape(proposition)}</h2>')
    parts += [
        f'    <p class="status">{html.escape(c["status"])}</p>',
        f'    <p class="lead">{html.escape(c["lead"])}</p>',
        '    <div class="actions">',
        f'      <a class="btn btn-primary" href="{manual_href}">{html.escape(c["cta_manual"])}</a>',
        f'      <a class="btn btn-secondary" href="{REPO_URL}">{html.escape(c["cta_github"])}</a>',
        "    </div>",
        '    <div class="paths">',
        '      <div class="path-card">',
        f'        <h3>{html.escape(c["path_a_title"])}</h3>',
        f'        <p>{html.escape(c["path_a_body"])}</p>',
        '        <p class="card-links">'
        f'<a href="promptpack/QUICKSTART.md">{html.escape(c["cta_promptpack"])}</a> &middot; '
        '<a href="promptpack/persona.md">persona.md</a> &middot; '
        '<a href="promptpack/disclosure.md">disclosure.md</a> &middot; '
        '<a href="promptpack/operating-rules.md">operating-rules.md</a>'
        "</p>",
        "      </div>",
        '      <div class="path-card path-auto">',
        f'        <h3>{html.escape(c["path_b_title"])}</h3>',
        f'        <p>{html.escape(c["path_b_body"])}</p>',
        '        <p class="card-links">'
        f'<a href="{manual_href}">{html.escape(c["manual_title"])}</a> &middot; '
        f'<a href="{AUDIT_URL}">{html.escape(c["cta_audit"])}</a> &middot; '
        f'<a href="{REPO_URL}/tree/main/runtime">runtime/</a>'
        "</p>",
        "      </div>",
        "    </div>",
        f'    <p class="std-links"><span class="std-label">{html.escape(c["standard_label"])}:</span> '
        '<a href="standard/tiers.json">tiers.json</a> &middot; '
        '<a href="standard/disclosure.json">disclosure.json</a> &middot; '
        '<a href="standard/guardrails.json">guardrails.json</a> &middot; '
        '<a href="standard/claims.json">claims.json</a></p>',
    ]
    for tier, key in ((2, "t2"), (1, "t1"), (0, "t0")):
        names = " &middot; ".join(html.escape(n) for n in channels[tier])
        parts += [
            f'    <p class="tier-label t{tier}">{html.escape(c[key])}</p>',
            f'    <p class="channels">{names}</p>',
        ]
    parts += [
        f'    <p class="meanwhile">{html.escape(c["meanwhile"])} '
        f'<a href="{manifesto_url}">contaminatecensors.org</a></p>',
        "  </section>",
    ]
    return "\n".join(parts)


def build():
    channels = tiers()
    en_cov = site_cover("en")
    meta_desc = (
        f'{en_cov.get("campaign", "Contaminate censors")} — '
        f'{en_cov.get("proposition", COPY["en"]["lead"])}'
    )
    nav_langs = " &middot; ".join(
        f'<a href="#{c}">{html.escape(LANG_NAMES[c])}</a>' for c in LOCALES
    )
    blocks = "\n".join(block(c, channels) for c in LOCALES)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NOT ME — {html.escape(en_cov.get("campaign", "Contaminate censors"))}</title>
<meta name="description" content="{html.escape(meta_desc, quote=True)}">
<link rel="stylesheet" href="assets/style.css">
<style>
body {{ background: var(--paper); color: var(--ink); padding: 0; }}
main {{ max-width: 54rem; margin: 0 auto; padding: 2.5rem 1.25rem 5rem; }}
.top {{
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
  gap: 0.6rem 1.2rem;
  font-family: var(--mono); font-size: 0.72rem; letter-spacing: 0.1em;
  text-transform: uppercase; color: var(--ink-soft);
  border-bottom: 2px solid var(--eu); padding-bottom: 0.85rem; margin: 0 0 2.4rem;
}}
.top a {{ color: var(--ink-soft); }}
.top-links {{ display: flex; flex-wrap: wrap; gap: 0.4rem 0.9rem; }}
.wordmark {{
  font-family: var(--mono); font-weight: 700; font-size: 1.35rem;
  letter-spacing: -0.03em; color: var(--eu); margin: 0 0 2.5rem;
}}
.lang {{ border-top: 1px solid var(--rule); padding-top: 2.5rem; margin-top: 3.2rem; scroll-margin-top: 1.5rem; }}
.lang:first-of-type {{ border-top: 0; margin-top: 0; padding-top: 0; }}
.campaign {{
  font-family: var(--mono); font-size: 0.78rem; font-weight: 700; letter-spacing: 0.14em;
  text-transform: uppercase; color: var(--eu); margin: 0 0 0.5rem;
}}
.proposition {{
  font-family: var(--sans); text-transform: none;
  font-size: clamp(1.45rem, 3.3vw, 2.05rem); line-height: 1.22;
  letter-spacing: -0.02em; font-weight: 700; color: var(--ink);
  margin: 0 0 1.2rem; max-width: 34ch; text-wrap: pretty;
}}
.status {{
  font-family: var(--mono); font-size: 0.72rem; font-weight: 700; letter-spacing: 0.14em;
  text-transform: uppercase; color: var(--flag-ink); margin: 0 0 0.55rem;
}}
.lead {{
  font-size: clamp(1.02rem, 2vw, 1.18rem); line-height: 1.5;
  color: var(--ink-soft); margin: 0 0 1.5rem; max-width: 58ch; text-wrap: pretty;
}}
.actions {{ display: flex; flex-wrap: wrap; gap: 0.75rem; margin: 0 0 1.6rem; }}
.btn {{
  display: inline-block; font-family: var(--mono); font-size: 0.76rem; font-weight: 700;
  letter-spacing: 0.08em; text-transform: uppercase; text-decoration: none;
  padding: 0.72rem 1.15rem; border: 1px solid var(--eu);
}}
.btn-primary {{ background: var(--eu); color: var(--paper-raised); }}
.btn-secondary {{ background: var(--paper-raised); color: var(--eu); }}
.paths {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(17rem, 1fr));
  gap: 1rem; margin: 0 0 1.4rem;
}}
.path-card {{
  background: var(--paper-raised); border: 1px solid var(--rule);
  border-top: 2px solid var(--eu); padding: 1.1rem 1.2rem;
}}
.path-card.path-auto {{ border-top-color: var(--flag); }}
.path-card h3 {{
  font-family: var(--mono); font-size: 0.78rem; font-weight: 700; letter-spacing: 0.08em;
  text-transform: uppercase; margin: 0 0 0.55rem; color: var(--ink);
}}
.path-card p {{ margin: 0 0 0.7rem; font-size: 0.94rem; line-height: 1.52; color: var(--ink-soft); }}
.path-card .card-links {{
  margin: 0; font-family: var(--mono); font-size: 0.76rem; line-height: 1.6; color: var(--ink-soft);
}}
.std-links {{
  font-family: var(--mono); font-size: 0.76rem; color: var(--ink-soft);
  margin: 0 0 1.5rem; line-height: 1.65;
}}
.std-label {{ text-transform: uppercase; letter-spacing: 0.08em; color: var(--ink); font-weight: 700; }}
.tier-label {{
  font-family: var(--mono); font-size: 0.68rem; letter-spacing: 0.1em;
  text-transform: uppercase; color: var(--ink-soft); margin: 1.2rem 0 0.25rem;
}}
.tier-label.t2 {{ color: var(--flag-ink); }}
.tier-label.t0 {{ color: var(--eu); }}
.channels {{ font-family: var(--mono); font-size: 0.85rem; margin: 0; }}
.meanwhile {{ margin-top: 1.6rem; font-size: 0.92rem; color: var(--ink-soft); }}
footer {{
  margin-top: 4rem; padding-top: 1rem; border-top: 2px solid var(--eu);
  font-family: var(--mono); font-size: 0.72rem; color: var(--ink-soft);
}}
</style>
</head>
<body>
<main>

  <nav class="top" aria-label="Languages and resources">
    <span>{nav_langs}</span>
    <span class="top-links">
      <a href="manual/index.html">Manual</a>
      <a href="{REPO_URL}">GitHub</a>
    </span>
  </nav>
  <p class="wordmark">NOT ME</p>

{blocks}

  <footer>
    <p>Text CC BY-SA 4.0 &middot; Code MIT &middot; No cookies, no analytics, no external requests. <a href="{REPO_URL}">GitHub</a></p>
  </footer>

</main>
</body>
</html>
"""


def build_manual_page(code):
    c = COPY[code]
    src = manual_source_path(code)
    md_text = src.read_text(encoding="utf-8")
    title, toc, body_html = render_manual_markdown(md_text)
    asset_prefix = "../" if code == "en" else "../../"
    root_href = f"{asset_prefix}index.html#{code}"
    manifesto_url = f"https://contaminatecensors.org/{'' if code == 'en' else code + '/'}"

    lang_links = []
    for other in LOCALES:
        if other == code:
            lang_links.append(f'<strong lang="{other}">{html.escape(LANG_NAMES[other])}</strong>')
        else:
            href = manual_rel_href_between(code, other)
            lang_links.append(
                f'<a href="{href}" hreflang="{other}" lang="{other}">{html.escape(LANG_NAMES[other])}</a>'
            )
    switcher = " &middot; ".join(lang_links)

    toc_html = "\n".join(
        f'      <li><a href="#{sec_id}">{render_inline_md(label)}</a></li>'
        for sec_id, label in toc
    )

    return f"""<!doctype html>
<html lang="{code}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} — NOT ME</title>
<meta name="description" content="{html.escape(c['lead'], quote=True)}">
<link rel="stylesheet" href="{asset_prefix}assets/style.css">
<style>
body {{ background: var(--paper); color: var(--ink); padding: 0; }}
.manual-shell {{ max-width: 52rem; margin: 0 auto; padding: 2rem 1.25rem 5rem; }}
.manual-top {{
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
  gap: 0.6rem 1.2rem;
  font-family: var(--mono); font-size: 0.72rem; letter-spacing: 0.08em;
  text-transform: uppercase; color: var(--ink-soft);
  border-bottom: 2px solid var(--eu); padding-bottom: 0.8rem; margin-bottom: 1.5rem;
}}
.manual-top a {{ color: var(--eu); }}
.manual-langs {{
  font-family: var(--mono); font-size: 0.74rem; color: var(--ink-soft);
  margin: 0 0 2rem; line-height: 1.7;
}}
.manual-langs strong {{ color: var(--flag-ink); }}
.toc {{
  background: var(--paper-raised); border: 1px solid var(--rule);
  border-left: 3px solid var(--eu); padding: 1rem 1.25rem; margin: 1.5rem 0 2.5rem;
}}
.toc-title {{
  font-family: var(--mono); font-size: 0.72rem; font-weight: 700; letter-spacing: 0.14em;
  text-transform: uppercase; color: var(--eu); margin: 0 0 0.6rem;
}}
.toc ol {{ margin: 0; padding-left: 1.25rem; font-size: 0.92rem; line-height: 1.65; }}
.manual-body h1 {{
  font-family: var(--sans); font-size: clamp(1.6rem, 3.6vw, 2.25rem);
  line-height: 1.2; letter-spacing: -0.02em; margin: 0 0 1rem;
}}
.manual-body h2 {{
  font-family: var(--mono); font-size: 0.92rem; font-weight: 700; letter-spacing: 0.08em;
  text-transform: uppercase; color: var(--eu);
  border-top: 1px solid var(--rule); padding-top: 2rem; margin: 2.4rem 0 1rem;
  scroll-margin-top: 1.5rem;
}}
.manual-body h3 {{
  font-family: var(--sans); font-size: 1.12rem; font-weight: 700;
  color: var(--ink); margin: 1.75rem 0 0.6rem; scroll-margin-top: 1.5rem;
}}
.manual-body p {{ margin: 0 0 1rem; }}
.manual-body ul, .manual-body ol {{ margin: 0 0 1.1rem; padding-left: 1.45rem; }}
.manual-body li {{ margin-bottom: 0.45rem; }}
.manual-body li.check {{ list-style: none; margin-left: -1.1rem; }}
.manual-body .chk {{ font-family: var(--mono); color: var(--eu); }}
.manual-body blockquote {{
  margin: 1rem 0 1.4rem; padding: 0.7rem 1rem;
  background: var(--paper-raised); border-left: 3px solid var(--flag);
  font-family: var(--mono); font-size: 0.9rem; color: var(--ink);
}}
.manual-body blockquote p {{ margin: 0; }}
.manual-body pre.code {{
  background: var(--paper-raised); border: 1px solid var(--rule);
  border-left: 3px solid var(--eu); padding: 0.9rem 1rem;
  overflow-x: auto; font-family: var(--mono); font-size: 0.82rem; line-height: 1.55;
  margin: 0.9rem 0 1.25rem;
}}
.manual-body pre.code code {{ background: none; border: 0; padding: 0; font-size: inherit; }}
.manual-body hr {{ border: 0; border-top: 1px solid var(--rule); margin: 2rem 0; }}
.table-wrap {{ overflow-x: auto; margin: 1rem 0 1.4rem; }}
.manual-body table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
.manual-body th, .manual-body td {{
  text-align: left; vertical-align: top; padding: 0.65rem 0.75rem;
  border: 1px solid var(--rule);
}}
.manual-body th {{
  font-family: var(--mono); font-size: 0.72rem; letter-spacing: 0.08em;
  text-transform: uppercase; background: var(--paper-raised); color: var(--eu);
}}
footer {{
  margin-top: 3.5rem; padding-top: 1rem; border-top: 2px solid var(--eu);
  font-family: var(--mono); font-size: 0.72rem; color: var(--ink-soft);
}}
</style>
</head>
<body>
<div class="manual-shell">
  <header class="manual-top">
    <a href="{root_href}">{html.escape(c['manual_back'])}</a>
    <span>
      <a href="{manifesto_url}">contaminatecensors.org</a> &middot;
      <a href="{REPO_URL}">GitHub</a>
    </span>
  </header>

  <nav class="manual-langs" aria-label="Manual languages">
    {switcher}
  </nav>

  <nav class="toc" aria-label="{html.escape(c['toc'], quote=True)}">
    <p class="toc-title">{html.escape(c['toc'])}</p>
    <ol>
{toc_html}
    </ol>
  </nav>

  <article class="manual-body">
{body_html}
  </article>

  <footer>
    <p>Text CC BY-SA 4.0 &middot; Code MIT &middot; No cookies, no analytics, no external requests. <a href="{REPO_URL}">GitHub</a></p>
  </footer>
</div>
</body>
</html>
"""


def build_all(out_dir):
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "assets").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "site" / "assets" / "style.css", out / "assets" / "style.css")

    # Root multilingual hub
    (out / "index.html").write_text(build(), encoding="utf-8")

    # Static copies of machine-readable standard and prompt pack
    std_out = out / "standard"
    std_out.mkdir(exist_ok=True)
    for src in sorted((ROOT / "standard").glob("*.json")):
        shutil.copyfile(src, std_out / src.name)

    pp_out = out / "promptpack"
    pp_out.mkdir(exist_ok=True)
    for src in sorted((ROOT / "promptpack").glob("*.md")):
        shutil.copyfile(src, pp_out / src.name)

    # Full manuals in all 8 locales
    for code in LOCALES:
        target = out / ("manual/index.html" if code == "en" else f"manual/{code}/index.html")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(build_manual_page(code), encoding="utf-8")

    return out


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: build_notme_page.py OUTDIR")
    out = build_all(sys.argv[1])
    print(f"wrote {out}/index.html, {len(LOCALES)} manuals, standard/*.json and promptpack/*.md")


if __name__ == "__main__":
    main()
