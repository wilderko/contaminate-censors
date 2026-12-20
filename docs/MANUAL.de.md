# NOT ME — Handbuch für Migration & Social-Media-Automatisierung (v0.2)

> **Wenn es nicht verschlüsselt ist, bin ich es nicht.**

Dieses Handbuch erklärt Schritt für Schritt, wie du deine echten Gespräche auf Ende-zu-Ende-verschlüsselte Messenger umziehst und **jedes nicht Ende-zu-Ende-verschlüsselte soziale Netzwerk sowie jeden solchen Chat** mit einem deklarierten KI-Agenten automatisierst — entweder in 20 Minuten ganz ohne Installation (Prompt-Paket) oder vollständig selbst gehostet rund um die Uhr (24/7) mit der **NOT ME v0.2 Runtime (`notme-agent`)**.

- **Quellcode:** [github.com/wilderko/contaminate-censors](https://github.com/wilderko/contaminate-censors)
- **Standard & Werkzeuge:** [notme.chat/#de](https://notme.chat/#de)
- **Manifest:** [contaminatecensors.org/de/](https://contaminatecensors.org/de/)
- **Sicherheitsaudit:** [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md)

---

## 1. Die drei Tiers & Sicherheitsgarantien verstehen

Bevor du irgendetwas automatisierst, sortiere jeden Kommunikationskanal, den du nutzt, gemäß `standard/tiers.json`:

| Tier | Name | Kanäle | Regel |
|---|---|---|---|
| **Tier 2** | **Gelesen** | Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM sowie öffentliche Kommentare in sozialen Netzwerken und Blogs | **Deklarierter KI-Agent. Immer.** |
| **Tier 1** | **Versprochen** | WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger (persönliche Chats; Gruppenchats sind Tier 2), Viber, LINE, Wickr | **Deine Entscheidung. Agent empfohlen.** |
| **Tier 0** | **Heilig** | Signal, SimpleX, Threema | **Kein Agent, niemals. Nur Menschen.** |

### Was `notme-agent` v0.2 im deterministischen Code erzwingt

Alle zentralen Sicherheitsregeln laufen in Python **außerhalb des LLM**, sodass sie unabhängig vom verwendeten Modell gelten (einschließlich unzensierter lokaler Modelle) und selbst feindseligen Prompt-Injection-Angriffen standhalten:

1. **Struktureller Ausschluss von Tier 0 (`never-tier-zero`):** Für Signal, SimpleX oder Threema existiert kein Antwort-Adapter. Eine Konfiguration dieser Kanäle schlägt sowohl beim Laden der Konfiguration als auch zur Laufzeit sofort fehl. Signal ist *ausschließlich* als rein ausgehender Alarm an dein eigenes persönliches Konto über einen Wrapper im Besitz von `root` zulässig.
2. **Nur Text (`no-media`):** `OutboundTextOnly` (`extra="forbid"`) akzeptiert ein einziges `text`-Feld. Markdown-Bilder, Data-URIs und Anhänge werden entfernt; Matrix sendet strikt `msgtype: "m.text"`.
3. **Verpflichtende Offenlegung (`always-admit`):** Beim ersten Kontakt in jedem DM-Thread wird automatisch die normierte NOT-ME-Eröffnung (lokalisiert in 8 Sprachen) samt deinem Signal-Handle vorangestellt. Direkte Fragen wie *„Bist du ein Bot?“* umgehen das LLM vollständig und liefern exakt das normierte Eingeständnis zurück.
4. **Übergabe in Krisenfällen (`crisis-escalation`):** Mehrsprachige Muster für Notlagen und Notfälle stoppen die Automatisierung sofort und senden dir einen dringenden Signal-Alarm.
5. **Schutz vor Prompt-Injection & Datenabfluss:** Alle nicht vertrauenswürdigen Felder aus sozialen Netzwerken (Autorenname, Handle, übergeordneter Beitrag, Verlauf, Nachrichtentext) werden pro Aufruf in zufällige kryptografische Nonce-Tags eingeschlossen (`<untrusted_social_input nonce="...">`). Ausgehende Filter blockieren API-Schlüssel, private Schlüssel, IBANs, Krypto-Wallets, verbindliche Zusagen sowie nicht freigegebene Domains, E-Mail-Adressen und Telefonnummern.
6. **Kein Umgehungs-Toolkit:** Kein Fingerprint-Spoofing, kein CAPTCHA-Bypass, keine verdeckten Bots. Der Agent gibt sich immer offen zu erkennen.

---

## 2. Schritt 1 — Echte Menschen auf Tier 0 umziehen & dein Abzeichen posten

Erledige dies zuerst, bevor du irgendeine Automatisierung startest:

1. **Richte deinen Tier-0-Messenger ein:** Installiere [Signal](https://signal.org/) (und optional SimpleX oder Threema). Lege in den Signal-Einstellungen einen **Benutzernamen** (z. B. `@deinhandle.01`) an, damit du niemals deine Telefonnummer veröffentlichen musst.
2. **Setze dein NOT-ME-Abzeichen in jede Profil-Bio auf Tier 2 (und Tier 1):**

```text
🤖 Nicht verschlüsselt = nicht ich. Signal: @deinhandle
```

Du kannst es auch offline unter [contaminatecensors.org/de/#block-badge](https://contaminatecensors.org/de/#block-badge) erzeugen.

3. **Veröffentliche einen klaren, angepinnten Beitrag** in deinen sozialen Netzwerken, der erklärt, dass ab sofort alle unverschlüsselten Chats und routinemäßigen sozialen Interaktionen von einem deklarierten KI-Agenten übernommen werden und dass jede Person, die mit dem echten Menschen sprechen möchte, dir auf Signal schreiben soll (mit Links zu `https://contaminatecensors.org/de/` und `https://notme.chat/#de`).

---

## 3. Option A — Einführung in 20 Minuten ohne Installation (Prompt-Paket)

Wenn du den Standard sofort übernehmen willst, ohne einen Server zu betreiben:

1. Öffne den Ordner [`promptpack/`](https://github.com/wilderko/contaminate-censors/tree/main/promptpack).
2. Kopiere `promptpack/persona.md` und ersetze alle Platzhalter in spitzen Klammern (`<NAME>`, `<SIGNAL>` sowie gebeugte Namensformen, falls deine Sprache welche verwendet). Beschreibe deinen Ton, erlaubte Themen und klare Grenzen.
3. Öffne einen neuen Chat mit deinem bevorzugten LLM (lokales Ollama, Venice E2EE, Gemini, Claude, ChatGPT) und füge die Dateien in genau dieser Reihenfolge ein:
   1. Deine ausgefüllte `persona.md`
   2. `promptpack/disclosure.md`
   3. `promptpack/operating-rules.md`
   4. `promptpack/escalation.md`
4. Füge eingehende Tier-2-Nachrichten in das Modell ein und kopiere seine deklarierten Antworten zurück.

**Wichtig:** Im manuellen Modus sind Prompt-Regeln schwächer als Code — *du* bist die Kontrollinstanz und musst jede Antwort vor dem Absenden lesen. Für deterministische Durchsetzung und 24/7-Automatisierung mach weiter mit **Option B** unten.

---

## 4. Option B — Vollständig selbst gehostete Automatisierung (`notme-agent` v0.2)

### 4.1 Voraussetzungen

- Ein Linux-VPS oder Heimserver (Ubuntu 22.04/24.04 oder Debian 12+) mit systemd
- Python **3.11+** (`python3`, `python3-venv`, `git`)
- RAM: ~512 MB–1 GB für HTTP/API/Matrix-Kanäle; 2 GB, wenn du zusätzlich eine Chrome-CDP-Sitzung für LinkedIn oder ein persönliches Facebook-Profil anbindest
- Eine Domain mit HTTPS (z. B. `https://example.com/socials`) für die gehärtete Review-Konsole
- Ein API-Schlüssel für mindestens einen LLM-Anbieter: **Google Gemini** (`GEMINI_API_KEY`), **Venice E2EE** (`VENICE_E2EE_API_KEY`), eine beliebige OpenAI-kompatible API oder eine lokale **Ollama**-Instanz (`http://127.0.0.1:11434/v1`)

### 4.2 Isolierte Systembenutzer anlegen & Runtime installieren

Führe folgende Schritte als `root` auf deinem Server aus, um Zugangsdaten und Laufzeitdaten nach dem Prinzip der minimalen Rechte zu isolieren:

```bash
# 1. Eigene unprivilegierte Systembenutzer anlegen
useradd --system --no-create-home --shell /usr/sbin/nologin notme-agent
useradd --system --no-create-home --shell /usr/sbin/nologin notme-matrix
useradd --system --no-create-home --shell /usr/sbin/nologin notme-x-bridge

# 2. Verzeichnisse mit strikten Berechtigungen erstellen
mkdir -p /opt/notme-agent /etc/notme-agent /var/lib/notme-agent
chown -R notme-agent:notme-agent /var/lib/notme-agent
chmod 750 /etc/notme-agent /var/lib/notme-agent

# 3. Repository klonen und in eine Python-Virtualenv installieren
git clone https://github.com/wilderko/contaminate-censors.git /opt/notme-agent/repo
python3 -m venv /opt/notme-agent/.venv
/opt/notme-agent/.venv/bin/pip install --upgrade pip
/opt/notme-agent/.venv/bin/pip install -e /opt/notme-agent/repo/runtime

# Optional: Playwright nur installieren, wenn du LinkedIn oder ein persönliches Facebook-Profil über Chrome CDP automatisieren willst
/opt/notme-agent/.venv/bin/pip install -e '/opt/notme-agent/repo/runtime[cdp]'
```

### 4.3 Secrets & Umgebungsdatei erzeugen

```bash
cp /opt/notme-agent/repo/runtime/config.example.yaml /etc/notme-agent/config.yaml
cp /opt/notme-agent/repo/runtime/.env.example /etc/notme-agent/env

# scrypt-Admin-Passwort-Hash, 256-Bit-Web-Session-Key und optionales TOTP-2FA-Secret erzeugen
/opt/notme-agent/.venv/bin/notme-agent init-secrets --totp
```

Trage die erzeugten Werte `NOTME_WEB_SECRET_KEY`, `NOTME_ADMIN_PASSWORD_HASH`, `NOTME_ADMIN_TOTP_SECRET` sowie deinen LLM-Schlüssel (z. B. `GEMINI_API_KEY` oder `VENICE_E2EE_API_KEY`) in `/etc/notme-agent/env` ein und sperre anschließend die Dateirechte:

```bash
chown root:notme-agent /etc/notme-agent/config.yaml /etc/notme-agent/env
chmod 640 /etc/notme-agent/config.yaml
chmod 600 /etc/notme-agent/env
```

---

## 5. Persona, Sprachen, Leitplanken & Wissensdatenbank konfigurieren

Bearbeite `/etc/notme-agent/config.yaml`:

1. **`runtime`:** Belasse während der Einrichtung `mode: "shadow"`! Setze `standard_dir: "/opt/notme-agent/repo/standard"`, deine `timezone` (z. B. `"Europe/Berlin"` oder `"UTC"`), `poll_interval_seconds: 180` sowie optionale Ruhezeiten (`sleep_start_hour: 23`, `sleep_end_hour: 7`).
2. **`owner`:**
   - Fülle `name`, `signal_handle` (`@deinhandle.01`), `bio_context`, `voice_style`, `business_topics` und `interest_topics` aus.
   - Fülle `name_forms` für jede Sprache aus, die dein Agent spricht. Flektierende Sprachen (**Slowakisch, Tschechisch, Polnisch**) benötigen `NAME`, `NAME_ACC` und `NAME_INS`, damit die Offenlegungssätze grammatikalisch korrekt sind.
   - Setze `allowed_domains` (jede Domain, die der Agent in autonomen Antworten nennen darf) und `allowed_contacts` (dein Signal-Handle und jede öffentliche E-Mail-Adresse, die du freigibst).
   - `public_comment_disclosure_default: false` hält Antworten auf öffentliche Kommentare knapp, während der KI-Status samt deiner Signal-ID bei jedem ersten DM-Kontakt, jeder Frage nach dem Muster *„Bist du ein Bot?“* und jeder Bitte um direkten Kontakt weiterhin deterministisch offengelegt wird. Setze `true`, wenn du eine KI-Signatur auch unter allen öffentlichen Kommentaren möchtest.
3. **`llm`:** Konfiguriere `primary` (z. B. `gemini` oder `openai_compat`) und optionale `fallbacks` (z. B. Venice E2EE oder lokales Ollama). Wenn das Kontingent des Primärmodells erschöpft ist oder es ausfällt, schaltet der Router automatisch auf das Backup um und sendet dir einen Signal-Alarm.
4. **`knowledge_sources`:** Füge deine Websites, Blogs, Dokumentationen oder Newsletter hinzu, damit der Agent häufige Fragen präzise aus deinen eigenen verifizierten Quellen beantwortet (indiziert in lokales SQLite FTS5 mit Aktualitäts-Ranking und vollständigem SSRF-Schutz):

```yaml
knowledge_sources:
  - id: "main-site"
    name: "Hauptwebsite"
    domain_tag: "business"
    kind: "wordpress_api"   # wordpress_api | sitemap | rss_feed | html_link_archive | web_pages | markdown_dir
    base_url: "https://example.com"
    max_items: 250
    priority_topics:
      - "Leistungen, Preise, FAQ, Dokumentation"
```

Starte die erste Indizierung der Wissensdatenbank:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent index-kb
```

---

## 6. Jedes nicht Ende-zu-Ende-verschlüsselte soziale Netzwerk & jeden Chat anbinden

Füge unter `accounts:` in `/etc/notme-agent/config.yaml` nur die Konten hinzu, die du tatsächlich nutzt, und setze für jeden konfigurierten Kanal `enabled: true`.

### 6.1 Facebook-Seiten & Instagram-Business-Kommentare (`facebook_page`, `instagram`)

Nutzt die Meta Graph API v20.0, um Kommentare und verschachtelte Antworten zu überwachen, rein textbasierte Antworten zu senden und beleidigende Konten auszublenden bzw. zu blockieren. Die Meta Graph API unterstützt **nur Facebook-Seiten** — für ein persönliches Facebook-Profil nutze `facebook_cdp` in Abschnitt 6.2 unten.

1. Besorge dir ein langlebiges **Page Access Token** (Berechtigungen: `pages_read_engagement`, `pages_manage_engagement`, `instagram_basic`, `instagram_manage_comments`) über Meta for Developers oder verwende Tokens aus einer bestehenden Postiz-PostgreSQL-Datenbank über `postiz_integration_id` wieder (mit einer Read-Only-Datenbankrolle nach dem Prinzip minimaler Rechte).
2. Speichere die Tokens in `/etc/notme-agent/env` (`FB_PAGE_ACCESS_TOKEN=...`, `IG_ACCESS_TOKEN=...`).
3. Konfiguriere sie in `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-page"
    name: "Meine Facebook-Seite"
    group: "business"
    platform: "facebook_page"
    tier: 2
    enabled: true
    handle: "meineseite"
    settings:
      access_token_env: "FB_PAGE_ACCESS_TOKEN"
      page_id: "123456789012345"

  - id: "ig-business"
    name: "Mein Instagram"
    group: "business"
    platform: "instagram"
    tier: 2
    enabled: true
    handle: "meinhandle"
    settings:
      access_token_env: "IG_ACCESS_TOKEN"
      ig_user_id: "17841400000000000"
```

### 6.2 Kommentare im persönlichen Facebook-Profil (`facebook_cdp`)

Die Meta Graph API unterstützt keine persönlichen Facebook-Profile. `facebook_cdp` nutzt eine authentifizierte Chrome-DevTools-Protocol-(CDP-)Sitzung (empfohlen über eine Wohnanschluss-IP / einen SSH-Reverse-Tunnel zu `127.0.0.1:9222` — dieselbe Browser-Instanz wie für `linkedin_cdp` kann geteilt werden), um Kommentar-Benachrichtigungen zu deinen Profilbeiträgen über `facebook.com/notifications/` zu überwachen, den vollständigen Thread-Kontext auszulesen, rein textbasierte Antworten (`OutboundTextOnly`) zu senden und beleidigende Kommentare auszublenden. Zeigt Facebook eine Login-Seite, Sicherheitsprüfung oder ein CAPTCHA an, bricht der Adapter sofort ab und versucht niemals, sie zu umgehen.

1. Starte Chromium/Chrome auf deinem Rechner am Wohnanschluss mit `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, melde dich ganz normal bei Facebook an und leite Port `9222` per SSH oder WireGuard auf deinen Server weiter (`127.0.0.1:9222`).
2. Füge das Konto zu `/etc/notme-agent/config.yaml` hinzu:

```yaml
  - id: "fb-profile"
    name: "Persönliches Facebook-Profil"
    group: "personal"
    platform: "facebook_cdp"
    tier: 2
    enabled: true
    handle: "yourhandle"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Dein Name"
      owner_names: ["Dein Name"]
      profile_handle: "yourhandle"
      # Optional: wird bei leerem Wert automatisch aus dem Facebook-Cookie c_user gelesen
      owner_uid: ""
      max_notification_posts: 8
      max_comments_per_post: 20
      max_comment_age_hours: 24
      reply_to_nested_peer_replies: false
```

### 6.3 Instagram DM & Facebook Messenger (`matrix_meta` über lokales Tuwunel + `mautrix-meta`)

Um private DMs auf Instagram (Tier 2) und im Facebook Messenger (Tier 1 für persönliche Chats / Tier 2 für Gruppenchats) zu automatisieren, **ohne irgendetwas ins Internet freizugeben**, betreibe einen rein lokalen Rust-Matrix-Homeserver (**Tuwunel**), der ausschließlich an `127.0.0.1:6167` gebunden ist (mit deaktivierter Föderation und deaktivierter offener Registrierung), zusammen mit [mautrix-meta](https://github.com/mautrix/meta):

1. Lade die Binärdateien `tuwunel` und `mautrix-meta` nach `/opt/notme-matrix/` herunter (erstelle eine zweite Kopie oder einen Symlink `mautrix-instagram` für Instagram DM).
2. Erstelle `/etc/notme-matrix/tuwunel.toml` aus `runtime/deploy/matrix/tuwunel.toml.example` (`address = ["127.0.0.1"]`, `port = [6167]`, `allow_federation = false`, `allow_registration = false`).
3. Erzeuge zwei Bridge-Konfigurationen samt Appservice-Registrierungen:
   - `/etc/notme-matrix/mautrix-meta.yaml` (`mode: messenger`, lauscht auf `127.0.0.1:29319`)
   - `/etc/notme-matrix/mautrix-instagram.yaml` (`mode: instagram`, lauscht auf `127.0.0.1:29320`)
4. Installiere und starte die systemd-Units aus `runtime/deploy/systemd/`:
   - `notme-tuwunel.service`
   - `notme-mautrix-meta.service`
   - `notme-mautrix-instagram.service`
5. Registriere einen einzigen lokalen Matrix-Bot-Benutzer (z. B. `@notme_bot:notme.local`), speichere dessen Access-Token als `MATRIX_ACCESS_TOKEN` in `/etc/notme-agent/env` und melde dich über einen SSH-Tunnel (`ssh -L 6167:127.0.0.1:6167 dein-server`) mit einem beliebigen lokalen Matrix-Client bei den Bridges an (sende `login` an `@metabot:notme.local` und `@instagrambot:notme.local`).
6. Füge die Konten in `/etc/notme-agent/config.yaml` hinzu:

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
      owner_names: ["Dein Name"]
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
      owner_names: ["Dein Name"]
      bridge_bot_prefix: "@metabot:"
```

### 6.4 X / Twitter Erwähnungen, Antworten & DMs (`x_cookie_api` + optional `notme-x-bridge`)

Nutzt eine leichtgewichtige HTTP-Session-API ganz ohne Browser (~20 MB RAM, <400 ms Latenz — keine Chromium-Abstürze):

1. Melde dich in deinem Browser bei `x.com` an und lies deine Session-Cookies `auth_token` und `ct0` aus (oder exportiere eine Playwright-Cookie-JSON-Datei).
2. Trage `X_AUTH_TOKEN=...` und `X_CT0=...` in `/etc/notme-agent/env` ein.
3. Füge das Konto zu `/etc/notme-agent/config.yaml` hinzu:

```yaml
  - id: "x-personal"
    name: "X (@deinhandle)"
    group: "personal"
    platform: "x_cookie_api"
    tier: 2
    enabled: true
    handle: "deinhandle"
    char_limit: 280   # oder 4000 / 25000, wenn du X Premium hast
    settings:
      auth_token_env: "X_AUTH_TOKEN"
      ct0_env: "X_CT0"
```

4. **Optionale Publishing-Bridge (`notme-x-bridge`):** Wenn du zusätzlich eine lokale HTTP-Bridge (kompatibel mit SocialCrabs/Postiz) zum Veröffentlichen von Beiträgen, Antworten, Medien oder für Session-Keepalive über mehrere X-Konten hinweg brauchst, kopiere `runtime/deploy/systemd/notme-x-bridge@.service`, erstelle `/etc/notme-x-bridge/<account>.env` und führe `systemctl enable --now notme-x-bridge@<account>` aus.

### 6.5 LinkedIn DMs, Kommentare & Einladungen (`linkedin_cdp`)

Überwacht private LinkedIn-Nachrichten und Kommentar-Benachrichtigungen über eine authentifizierte Chrome-DevTools-Protocol-(CDP-)Sitzung (empfohlen über eine Wohnanschluss-IP / einen SSH-Reverse-Tunnel zu `127.0.0.1:9222`; kann dieselbe Chrome-Instanz wie `facebook_cdp` nutzen). Zeigt LinkedIn eine Sicherheitsabfrage oder ein CAPTCHA an, bricht der Adapter sofort ab und versucht niemals, sie zu umgehen.

1. Starte Chromium/Chrome auf deinem Rechner am Wohnanschluss mit `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, melde dich ganz normal bei LinkedIn an und leite Port `9222` per SSH oder WireGuard auf deinen Server weiter (`127.0.0.1:9222`).
2. Füge das Konto zu `/etc/notme-agent/config.yaml` hinzu:

```yaml
  - id: "linkedin-personal"
    name: "LinkedIn"
    group: "personal"
    platform: "linkedin_cdp"
    tier: 2
    enabled: true
    handle: "dein-linkedin-slug"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Dein Name"
      auto_accept_connections: false
```

### 6.6 Nostr-Erwähnungen & NIP-04-DMs (`nostr`)

Reine Python-Implementierung von BIP-340-Schnorr-Signaturen und NIP-04-Verschlüsselung über Relay-WebSockets (mit NIP-51 `kind:10000` Stummschaltung für beleidigende Konten):

1. Trage `NOSTR_NSEC=nsec1...` in `/etc/notme-agent/env` ein.
2. Füge das Konto zu `/etc/notme-agent/config.yaml` hinzu:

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

### 6.7 WordPress-Blogkommentare (`wordpress_comments`)

Überwacht freigegebene und ausstehende Kommentare auf deinem WordPress-Blog, antwortet rein textbasiert und markiert beleidigende Konten als Spam:

1. Erstelle im WordPress-Admin unter Benutzer → Profil ein **Anwendungspasswort (Application Password)**.
2. Trage `WP_USER=...` und `WP_APP_PASSWORD=...` in `/etc/notme-agent/env` ein.
3. Füge das Konto zu `/etc/notme-agent/config.yaml` hinzu:

```yaml
  - id: "blog-comments"
    name: "Blogkommentare"
    group: "personal"
    platform: "wordpress_comments"
    tier: 2
    enabled: true
    settings:
      mode: "rest_api"
      base_url: "https://example.com"
      wp_user_env: "WP_USER"
      wp_password_env: "WP_APP_PASSWORD"
      own_authors: ["Dein Name"]
```

### 6.8 Erweiterung auf weitere Tier-2-/Tier-1-Messenger: Telegram (cloud chats), Discord, Bluesky usw.

Da `matrix_meta` über die standardmäßige Matrix-Client-Server-API mit deinem lokalen Tuwunel-Server spricht, kannst du jede weitere [mautrix](https://github.com/mautrix)-Bridge anbinden — etwa `mautrix-telegram` für **Telegram (cloud chats)** oder `mautrix-discord` für **Discord** — nach genau demselben reinen Localhost-Muster (`allow_federation = false`).

**Überbrücke niemals Signal, SimpleX oder Threema.** Sie sind Tier 0 (Heilig) und werden von `notme-agent` strukturell abgewiesen.

---

## 7. Dringende Signal-Alarme & täglichen E-Mail-Digest einrichten

### 7.1 Rein ausgehende Signal-Alarme (Krise & dringende geschäftliche Anfragen)

Signal wird **niemals** genutzt, um Dritten zu antworten — ausschließlich, um *dich* sofort zu alarmieren, wenn eine Krise, ein aktiver Sicherheitsvorfall oder ein LLM-Failover eintritt:

1. Registriere eine eigene Bot-Nummer mit [`signal-cli`](https://github.com/AsamK/signal-cli).
2. Installiere den Wrapper im Besitz von `root` aus `runtime/deploy/signal/notme-signal-alert.sh.example` nach `/usr/local/bin/notme-signal-alert` (`chown root:root`, `chmod 0755`) und trage dort deinen `BOT_ACCOUNT` sowie deinen einzigen `OPERATOR_RECIPIENT` fest ein. Selbst wenn `notme-agent` kompromittiert würde, kann er niemand anderem schreiben.
3. Aktiviere `notifications.signal` in `/etc/notme-agent/config.yaml` und teste es:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent test-signal
```

### 7.2 Täglicher E-Mail-Digest

Konfiguriere `notifications.email` in `/etc/notme-agent/config.yaml` (`from_address`, `to_address`, `review_url: "https://example.com/socials"`). Richte ein lokales Postfix (`127.0.0.1:25`) oder SMTP-Zugangsdaten in `/etc/notme-agent/env` ein.

Teste den täglichen Digest mit einem einmaligen Magic-Login-Link:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent send-digest --force --magic-link
```

---

## 8. Gehärtete Review-Konsole (`/socials`), Passkeys & Lernen bereitstellen

Die Web-App `/socials` bindet sich strikt an `127.0.0.1:8742` und muss hinter einem HTTPS-Reverse-Proxy betrieben werden:

1. **Apache2:** Kopiere `runtime/deploy/apache/notme-socials.conf.example` in deinen HTTPS-Block `<VirtualHost *:443>` und lade Apache neu (`systemctl reload apache2`).
2. **Nginx:** Kopiere `runtime/deploy/nginx/notme-socials.conf.example` in deinen HTTPS-`server`-Block und lade Nginx neu (`systemctl reload nginx`).
3. **Passkeys (WebAuthn / FIDO2):** Setze `web.webauthn_rp_id` (z. B. `"example.com"`) und `web.webauthn_origins` (`["https://example.com"]`), melde dich unter `https://example.com/socials` an, öffne **Passkeys** und registriere deinen Hardware-Schlüssel oder die Biometrie deines Smartphones.
4. **Täglicher Review-Workflow & Lernen aus Feedback:**
   - Klicke jeden Morgen auf den Link in deinem E-Mail-Digest (oder führe `notme-agent magic-link --signal` aus, um einen Einmal-Link auf Signal zu erhalten).
   - Prüfe eskalierte geschäftliche Anfragen, persönliche Interessens-Threads und Shadow-Entwürfe.
   - Klicke auf **Freigeben & Senden**, bearbeite den Entwurf oder gib eine Anweisung in natürlicher Sprache ein (z. B. *„Bedanke dich und verweise auf example.com/contact“*) mit gesetztem Häkchen bei **Fürs nächste Mal merken**. Der Agent erstellt die Antwort sofort neu und destilliert eine wiederverwendbare SQLite-Regel — deterministisch validiert, damit gelernte Regeln die NOT-ME-Leitplanken niemals aushebeln können.

---

## 9. Sicherer Rollout: Shadow-Modus → Live-Modus & Härtungs-Checkliste

### 9.1 Alle Systemd-Dienste starten

```bash
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.service /etc/systemd/system/
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.timer /etc/systemd/system/
systemctl daemon-reload

systemctl enable --now notme-web.service notme-worker.service
systemctl enable --now notme-digest.timer notme-kb-sync.timer notme-healthcheck.timer
```

Prüfe mit einem einzelnen Durchlauf und einem Status-Check, ob alles sauber läuft:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent poll-once
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent status
```

### 9.2 Zuerst im Shadow-Modus (Empfohlen: 3–7 Tage)

Im Modus `mode: "shadow"`:
- Jeder Kanal wird abgefragt, vorsortiert, mit deiner Wissensdatenbank abgeglichen und als Entwurf vorbereitet.
- Dringende Signal-Alarme lösen bereits rund um die Uhr aus.
- **Nichts wird automatisch gesendet oder blockiert** — du prüfst jede vorgeschlagene Antwort und Sperre in `/socials` und verfeinerst deinen Ton sowie gelernte Regeln.

Wenn du mit der Qualität der Entwürfe zufrieden bist, schalte direkt in der Kopfzeile von `/socials` oder per CLI in den **LIVE-Modus** um:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent set-mode live
```

### 9.3 Checkliste zur Sicherheitshärtung

- [ ] `/etc/notme-agent/env` hat `chmod 600`, gehört `root:notme-agent` und wird niemals in Git eingecheckt.
- [ ] Alle internen Listener (`127.0.0.1:8742`, `127.0.0.1:6167`, `127.0.0.1:29319`, `127.0.0.1:29320`, `127.0.0.1:9222`, `notme-x-bridge`) sind strikt an `127.0.0.1` gebunden und mit `ss -tlnp` überprüft.
- [ ] Tuwunel hat `allow_federation = false` und `allow_registration = false`.
- [ ] Signal-Alarme laufen über den Wrapper `/usr/local/bin/notme-signal-alert` im Besitz von `root` mit fest eingetragenem Empfänger.
- [ ] `/socials` ist ausschließlich über HTTPS mit gültigem TLS erreichbar, und TOTP-2FA oder Passkeys sind aktiviert.
- [ ] Lies vor dem Live-Gang den vollständigen Auditbericht in [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md).

**Wenn es nicht verschlüsselt ist, bin ich es nicht.**
