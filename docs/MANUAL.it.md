# NOT ME — Manuale di migrazione e automazione dei social (v0.2)

> **Se non è crittografato, non sono io.**

Questo manuale spiega passo dopo passo come spostare le tue conversazioni reali su app di messaggistica crittografate end-to-end e automatizzare **tutti i social network e le chat non crittografate end-to-end** tramite un agente IA dichiarato — in 20 minuti senza alcuna installazione (Prompt Pack) oppure in modalità completamente self-hosted 24/7 con il **runtime NOT ME v0.2 (`notme-agent`)**.

- **Codice sorgente:** [github.com/wilderko/contaminate-censors](https://github.com/wilderko/contaminate-censors)
- **Standard e strumenti:** [notme.chat/#it](https://notme.chat/#it)
- **Manifesto:** [contaminatecensors.org/it/](https://contaminatecensors.org/it/)
- **Audit di sicurezza:** [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md)

---

## 1. Comprendere i tre livelli (Tier) e le garanzie di sicurezza

Prima di automatizzare qualsiasi cosa, classifica ogni canale di comunicazione che usi in base a `standard/tiers.json`:

| Livello | Nome | Canali | Regola |
|---|---|---|---|
| **Tier 2** | **Letto** | Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM, più i commenti pubblici su social network e blog | **Agente IA dichiarato. Sempre.** |
| **Tier 1** | **Promesso** | WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger (chat personali; le chat di gruppo sono Tier 2), Viber, LINE, Wickr | **Decidi tu. Lo standard consiglia un agente.** |
| **Tier 0** | **Sacro** | Signal, SimpleX, Threema | **Nessun agente, mai. Solo persone.** |

### Cosa applica `notme-agent` v0.2 tramite codice deterministico

Tutte le regole di sicurezza fondamentali vengono eseguite in Python **al di fuori dell'LLM**, quindi valgono indipendentemente dal modello utilizzato (inclusi modelli locali non censurati) e resistono anche ad attacchi ostili di prompt injection:

1. **Esclusione strutturale del Tier 0 (`never-tier-zero`):** Non esiste alcun adattatore di risposta per Signal, SimpleX o Threema. Configurarne uno qualsiasi genera un errore immediato sia al caricamento della configurazione sia a runtime. Signal è consentito *esclusivamente* come avviso unidirezionale in uscita verso il tuo account personale tramite un wrapper di proprietà di `root`.
2. **Solo testo (`no-media`):** `OutboundTextOnly` (`extra="forbid"`) accetta un unico campo `text`. Le immagini Markdown, i data URI e gli allegati vengono rimossi; Matrix invia esclusivamente `msgtype: "m.text"`.
3. **Dichiarazione obbligatoria (`always-admit`):** Il primo contatto in ogni thread DM antepone l'apertura normativa NOT ME (localizzata in 8 lingue) con il tuo handle Signal. Le domande dirette come *«sei un bot?»* saltano del tutto l'LLM e restituiscono l'esatta ammissione normativa.
4. **Passaggio di consegne in caso di crisi (`crisis-escalation`):** I pattern multilingue di disagio o emergenza bloccano immediatamente l'automazione e ti inviano un avviso urgente su Signal.
5. **Difesa da prompt injection e fughe di dati:** Tutti i campi social non attendibili (nome dell'autore, handle, post genitore, cronologia, testo del messaggio) sono racchiusi in tag con nonce crittografico casuale per singola chiamata (`<untrusted_social_input nonce="...">`). I filtri in uscita bloccano chiavi API, chiavi private, IBAN, wallet crypto, impegni vincolanti e domini/e-mail/numeri di telefono non inclusi nella tua lista consentita.
6. **Nessun kit di elusione:** Nessuno spoofing di fingerprint, nessun aggiramento di CAPTCHA, nessun bot nascosto. L'agente si dichiara sempre apertamente.

---

## 2. Passo 1 — Porta le persone reali sul Tier 0 e pubblica il tuo badge

Fai questo per prima cosa, prima di avviare qualsiasi automazione:

1. **Configura il tuo messenger di Tier 0:** Installa [Signal](https://signal.org/) (e facoltativamente SimpleX o Threema). Nelle Impostazioni di Signal, crea un **Nome utente (Username)** (es. `@tuonome.01`) così da non dover mai pubblicare il tuo numero di telefono.
2. **Inserisci il tuo badge NOT ME nella bio di ogni profilo di Tier 2 (e Tier 1):**

```text
🤖 Non crittografato = non sono io. Signal: @tuonome
```

Puoi generarlo anche offline su [contaminatecensors.org/it/#block-badge](https://contaminatecensors.org/it/#block-badge).

3. **Pubblica un post fissato chiaro** su tutti i tuoi social network spiegando che d'ora in poi tutte le chat non crittografate e le interazioni social di routine sono gestite da un agente IA dichiarato, e che chiunque voglia parlare con la persona reale deve scriverti su Signal (inserendo i link `https://contaminatecensors.org/it/` e `https://notme.chat/#it`).

---

## 3. Opzione A — Adozione in 20 minuti senza installazione (Prompt Pack)

Se vuoi adottare lo standard subito senza gestire un server:

1. Apri la cartella [`promptpack/`](https://github.com/wilderko/contaminate-censors/tree/main/promptpack).
2. Copia `promptpack/persona.md` e sostituisci tutti i segnaposto tra parentesi angolari (`<NAME>`, `<SIGNAL>`, più le forme flesse del nome se la tua lingua le richiede). Descrivi il tuo tono, gli argomenti consentiti e i limiti invalicabili.
3. Apri una nuova chat con il tuo LLM preferito (Ollama locale, Venice E2EE, Gemini, Claude, ChatGPT) e incolla in questo ordine:
   1. Il tuo `persona.md` compilato
   2. `promptpack/disclosure.md`
   3. `promptpack/operating-rules.md`
   4. `promptpack/escalation.md`
4. Incolla i messaggi Tier 2 in arrivo nel modello e copia le sue risposte dichiarate nella chat.

**Importante:** In modalità manuale, le regole basate sui prompt sono più deboli del codice — *tu* sei il livello di controllo e devi leggere ogni risposta prima di inviarla. Per un'applicazione deterministica e un'automazione 24/7, prosegui con l'**Opzione B** qui sotto.

---

## 4. Opzione B — Automazione completa self-hosted (`notme-agent` v0.2)

### 4.1 Prerequisiti

- Un VPS Linux o un server domestico (Ubuntu 22.04/24.04 o Debian 12+) con systemd
- Python **3.11+** (`python3`, `python3-venv`, `git`)
- RAM: ~512 MB–1 GB per canali HTTP/API/Matrix; 2 GB se colleghi anche una sessione Chrome CDP per LinkedIn o un profilo personale Facebook
- Un dominio con HTTPS (es. `https://example.com/socials`) per la console di revisione protetta
- Una chiave API per almeno un provider LLM: **Google Gemini** (`GEMINI_API_KEY`), **Venice E2EE** (`VENICE_E2EE_API_KEY`), qualsiasi API compatibile con OpenAI oppure un'istanza locale di **Ollama** (`http://127.0.0.1:11434/v1`)

### 4.2 Crea utenti di sistema isolati e installa il runtime

Esegui come `root` sul server per mantenere credenziali e stato del runtime isolati secondo il principio del minimo privilegio:

```bash
# 1. Crea utenti di sistema dedicati senza privilegi
useradd --system --no-create-home --shell /usr/sbin/nologin notme-agent
useradd --system --no-create-home --shell /usr/sbin/nologin notme-matrix
useradd --system --no-create-home --shell /usr/sbin/nologin notme-x-bridge

# 2. Crea le directory con permessi rigorosi
mkdir -p /opt/notme-agent /etc/notme-agent /var/lib/notme-agent
chown -R notme-agent:notme-agent /var/lib/notme-agent
chmod 750 /etc/notme-agent /var/lib/notme-agent

# 3. Clona il repository e installa in un virtualenv Python
git clone https://github.com/wilderko/contaminate-censors.git /opt/notme-agent/repo
python3 -m venv /opt/notme-agent/.venv
/opt/notme-agent/.venv/bin/pip install --upgrade pip
/opt/notme-agent/.venv/bin/pip install -e /opt/notme-agent/repo/runtime

# Opzionale: installa Playwright solo se vuoi automatizzare LinkedIn o un profilo personale Facebook tramite Chrome CDP
/opt/notme-agent/.venv/bin/pip install -e '/opt/notme-agent/repo/runtime[cdp]'
```

### 4.3 Genera i segreti e il file di ambiente

```bash
cp /opt/notme-agent/repo/runtime/config.example.yaml /etc/notme-agent/config.yaml
cp /opt/notme-agent/repo/runtime/.env.example /etc/notme-agent/env

# Genera l'hash scrypt della password admin, la chiave di sessione web a 256 bit e il segreto TOTP 2FA opzionale
/opt/notme-agent/.venv/bin/notme-agent init-secrets --totp
```

Incolla i valori generati `NOTME_WEB_SECRET_KEY`, `NOTME_ADMIN_PASSWORD_HASH`, `NOTME_ADMIN_TOTP_SECRET` e la tua chiave LLM (es. `GEMINI_API_KEY` o `VENICE_E2EE_API_KEY`) in `/etc/notme-agent/env`, quindi blocca i permessi:

```bash
chown root:notme-agent /etc/notme-agent/config.yaml /etc/notme-agent/env
chmod 640 /etc/notme-agent/config.yaml
chmod 600 /etc/notme-agent/env
```

---

## 5. Configura persona, lingue, guardrail e base di conoscenza

Modifica `/etc/notme-agent/config.yaml`:

1. **`runtime`:** Mantieni `mode: "shadow"` durante la configurazione! Imposta `standard_dir: "/opt/notme-agent/repo/standard"`, il tuo `timezone` (es. `"Europe/Rome"` o `"UTC"`), `poll_interval_seconds: 180` e le fasce orarie silenziose opzionali (`sleep_start_hour: 23`, `sleep_end_hour: 7`).
2. **`owner`:**
   - Compila `name`, `signal_handle` (`@tuonome.01`), `bio_context`, `voice_style`, `business_topics` e `interest_topics`.
   - Compila `name_forms` per ogni lingua parlata dal tuo agente. Le lingue con declinazione (**slovacco, ceco, polacco**) richiedono `NAME`, `NAME_ACC` e `NAME_INS` affinché le frasi di dichiarazione siano grammaticalmente corrette.
   - Imposta `allowed_domains` (tutti i domini che l'agente può citare nelle risposte autonome) e `allowed_contacts` (il tuo handle Signal e gli eventuali indirizzi e-mail pubblici consentiti).
   - `public_comment_disclosure_default: false` mantiene concise le risposte ai commenti pubblici continuando a dichiarare in modo deterministico lo stato di IA + il tuo ID Signal a ogni primo contatto in DM, a ogni domanda *«sei un bot?»* e a ogni richiesta di contatto diretto. Imposta `true` se desideri una firma IA anche in tutti i commenti pubblici.
3. **`llm`:** Configura `primary` (es. `gemini` o `openai_compat`) e gli eventuali `fallbacks` (es. Venice E2EE o Ollama locale). Se il provider primario esaurisce la quota o fallisce, il router passa automaticamente al fallback e ti invia un avviso su Signal.
4. **`knowledge_sources`:** Aggiungi i tuoi siti web, blog, documentazione o newsletter affinché l'agente risponda con precisione alle FAQ attingendo alle tue fonti verificate (indicizzate in locale in SQLite FTS5 con ordinamento per recenza e protezione completa da SSRF):

```yaml
knowledge_sources:
  - id: "main-site"
    name: "Sito principale"
    domain_tag: "business"
    kind: "wordpress_api"   # wordpress_api | sitemap | rss_feed | html_link_archive | web_pages | markdown_dir
    base_url: "https://example.com"
    max_items: 250
    priority_topics:
      - "servizi, prezzi, FAQ, documentazione"
```

Esegui l'indicizzazione iniziale della base di conoscenza:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent index-kb
```

---

## 6. Collega tutti i social network e le chat non E2EE

Aggiungi solo gli account che utilizzi sotto `accounts:` in `/etc/notme-agent/config.yaml` e imposta `enabled: true` per ciascun canale configurato.

### 6.1 Pagine Facebook e commenti di Instagram Business (`facebook_page`, `instagram`)

Utilizza Meta Graph API v20.0 per monitorare commenti e risposte annidate, inviare risposte solo testuali e nascondere/bloccare account molesti. Meta Graph API supporta **solo le Pagine Facebook** — per un profilo personale Facebook usa `facebook_cdp` nella sezione 6.2 qui sotto.

1. Ottieni un **Page Access Token** a lunga durata (permessi: `pages_read_engagement`, `pages_manage_engagement`, `instagram_basic`, `instagram_manage_comments`) da Meta for Developers, oppure riutilizza i token da un database PostgreSQL di Postiz esistente tramite `postiz_integration_id` (usando un ruolo DB in sola lettura con privilegi minimi).
2. Salva i token in `/etc/notme-agent/env` (`FB_PAGE_ACCESS_TOKEN=...`, `IG_ACCESS_TOKEN=...`).
3. Configurali in `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-page"
    name: "La mia pagina Facebook"
    group: "business"
    platform: "facebook_page"
    tier: 2
    enabled: true
    handle: "miapagina"
    settings:
      access_token_env: "FB_PAGE_ACCESS_TOKEN"
      page_id: "123456789012345"

  - id: "ig-business"
    name: "Il mio Instagram"
    group: "business"
    platform: "instagram"
    tier: 2
    enabled: true
    handle: "tuonome"
    settings:
      access_token_env: "IG_ACCESS_TOKEN"
      ig_user_id: "17841400000000000"
```

### 6.2 Commenti sul profilo personale Facebook (`facebook_cdp`)

Meta Graph API non supporta i profili personali Facebook. `facebook_cdp` riutilizza una sessione autenticata di Chrome DevTools Protocol (CDP) (consigliata tramite IP residenziale / tunnel SSH inverso verso `127.0.0.1:9222` — può condividere la stessa istanza di Chrome di `linkedin_cdp`) per monitorare le notifiche dei commenti ai post del tuo profilo tramite `facebook.com/notifications/`, leggere il contesto completo della conversazione, inviare risposte solo testuali (`OutboundTextOnly`) e nascondere i commenti offensivi. Se Facebook mostra una pagina di accesso, un controllo di sicurezza o un CAPTCHA, l'adattatore si interrompe immediatamente e non tenta mai di aggirarlo.

1. Avvia Chromium/Chrome sulla tua macchina residenziale con `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, accedi normalmente a Facebook e inoltra la porta `9222` al tuo server tramite SSH o WireGuard (`127.0.0.1:9222`).
2. Aggiungi l'account in `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-profile"
    name: "Profilo personale Facebook"
    group: "personal"
    platform: "facebook_cdp"
    tier: 2
    enabled: true
    handle: "yourhandle"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Il Tuo Nome"
      owner_names: ["Il Tuo Nome"]
      profile_handle: "yourhandle"
      # Opzionale: se lasciato vuoto viene rilevato automaticamente dal cookie c_user di Facebook
      owner_uid: ""
      max_notification_posts: 8
      max_comments_per_post: 20
      max_comment_age_hours: 24
      reply_to_nested_peer_replies: false
```

### 6.3 Instagram DM e Facebook Messenger (`matrix_meta` tramite Tuwunel locale + `mautrix-meta`)

Per automatizzare i DM privati su Instagram (Tier 2) e Facebook Messenger (Tier 1 chat personali / Tier 2 chat di gruppo) **senza esporre nulla su internet**, esegui un homeserver Matrix in Rust solo locale (**Tuwunel**) vincolato esclusivamente a `127.0.0.1:6167` con federazione e registrazione aperta disabilitate, insieme a [mautrix-meta](https://github.com/mautrix/meta):

1. Scarica i binari `tuwunel` e `mautrix-meta` in `/opt/notme-matrix/` (crea una seconda copia o un collegamento simbolico `mautrix-instagram` per Instagram DM).
2. Crea `/etc/notme-matrix/tuwunel.toml` da `runtime/deploy/matrix/tuwunel.toml.example` (`address = ["127.0.0.1"]`, `port = [6167]`, `allow_federation = false`, `allow_registration = false`).
3. Genera due configurazioni bridge e le relative registrazioni appservice:
   - `/etc/notme-matrix/mautrix-meta.yaml` (`mode: messenger`, in ascolto su `127.0.0.1:29319`)
   - `/etc/notme-matrix/mautrix-instagram.yaml` (`mode: instagram`, in ascolto su `127.0.0.1:29320`)
4. Installa e avvia le unit systemd da `runtime/deploy/systemd/`:
   - `notme-tuwunel.service`
   - `notme-mautrix-meta.service`
   - `notme-mautrix-instagram.service`
5. Registra un singolo utente bot Matrix locale (es. `@notme_bot:notme.local`), salva il suo token di accesso come `MATRIX_ACCESS_TOKEN` in `/etc/notme-agent/env` ed effettua il login nei bridge tramite un tunnel SSH (`ssh -L 6167:127.0.0.1:6167 tuo-server`) usando qualsiasi client Matrix locale (invia `login` a `@metabot:notme.local` e `@instagrambot:notme.local`).
6. Aggiungi gli account in `/etc/notme-agent/config.yaml`:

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
      owner_names: ["Il Tuo Nome"]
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
      owner_names: ["Il Tuo Nome"]
      bridge_bot_prefix: "@metabot:"
```

### 6.4 Menzioni, risposte e DM su X / Twitter (`x_cookie_api` + `notme-x-bridge` opzionale)

Utilizza una leggera API HTTP di sessione senza browser (~20 MB di RAM, latenza <400 ms — zero crash di Chromium):

1. Accedi a `x.com` nel tuo browser e recupera i cookie di sessione `auth_token` e `ct0` (oppure esporta un file JSON di cookie da Playwright).
2. Inserisci `X_AUTH_TOKEN=...` e `X_CT0=...` in `/etc/notme-agent/env`.
3. Aggiungi l'account in `/etc/notme-agent/config.yaml`:

```yaml
  - id: "x-personal"
    name: "X (@tuonome)"
    group: "personal"
    platform: "x_cookie_api"
    tier: 2
    enabled: true
    handle: "tuonome"
    char_limit: 280   # oppure 4000 / 25000 se hai X Premium
    settings:
      auth_token_env: "X_AUTH_TOKEN"
      ct0_env: "X_CT0"
```

4. **Bridge di pubblicazione opzionale (`notme-x-bridge`):** Se desideri anche un bridge HTTP locale (compatibile con SocialCrabs/Postiz) per pubblicare post, risposte, media o mantenere attiva la sessione su più account X, copia `runtime/deploy/systemd/notme-x-bridge@.service`, crea `/etc/notme-x-bridge/<account>.env` ed esegui `systemctl enable --now notme-x-bridge@<account>`.

### 6.5 DM, commenti e inviti su LinkedIn (`linkedin_cdp`)

Monitora i messaggi privati e le notifiche dei commenti ai post su LinkedIn tramite una sessione autenticata di Chrome DevTools Protocol (CDP) (consigliata tramite IP residenziale / tunnel SSH inverso verso `127.0.0.1:9222`; può condividere la stessa istanza di Chrome di `facebook_cdp`). Se LinkedIn mostra una verifica di sicurezza o un CAPTCHA, l'adattatore si interrompe immediatamente e non tenta mai di aggirarlo.

1. Avvia Chromium/Chrome sulla tua macchina residenziale con `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, accedi normalmente a LinkedIn e inoltra la porta `9222` al tuo server tramite SSH o WireGuard (`127.0.0.1:9222`).
2. Aggiungi l'account in `/etc/notme-agent/config.yaml`:

```yaml
  - id: "linkedin-personal"
    name: "LinkedIn"
    group: "personal"
    platform: "linkedin_cdp"
    tier: 2
    enabled: true
    handle: "tuo-slug-linkedin"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Il Tuo Nome"
      auto_accept_connections: false
```

### 6.6 Menzioni su Nostr e DM NIP-04 (`nostr`)

Firma Schnorr BIP-340 in puro Python e crittografia NIP-04 su WebSocket di relay (con silenziamento NIP-51 `kind:10000` per account molesti):

1. Inserisci `NOSTR_NSEC=nsec1...` in `/etc/notme-agent/env`.
2. Aggiungi l'account in `/etc/notme-agent/config.yaml`:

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

### 6.7 Commenti sul blog WordPress (`wordpress_comments`)

Monitora i commenti approvati e in sospeso sul tuo blog WordPress, risponde in solo testo e contrassegna come spam gli account molesti:

1. In WordPress Admin → Utenti → Profilo, crea una **Password dell'applicazione (Application Password)**.
2. Inserisci `WP_USER=...` e `WP_APP_PASSWORD=...` in `/etc/notme-agent/env`.
3. Aggiungi l'account in `/etc/notme-agent/config.yaml`:

```yaml
  - id: "blog-comments"
    name: "Commenti del blog"
    group: "personal"
    platform: "wordpress_comments"
    tier: 2
    enabled: true
    settings:
      mode: "rest_api"
      base_url: "https://example.com"
      wp_user_env: "WP_USER"
      wp_password_env: "WP_APP_PASSWORD"
      own_authors: ["Il Tuo Nome"]
```

### 6.8 Estendere ad altri messenger di Tier 2 / Tier 1: Telegram (cloud chats), Discord, Bluesky, ecc.

Poiché `matrix_meta` utilizza la standard Matrix Client-Server API con il tuo server locale Tuwunel, puoi collegare qualsiasi altro bridge [mautrix](https://github.com/mautrix) — come `mautrix-telegram` per **Telegram (cloud chats)** o `mautrix-discord` per **Discord** — seguendo esattamente lo stesso schema solo locale (`allow_federation = false`).

**Non creare mai un bridge per Signal, SimpleX o Threema.** Appartengono al Tier 0 (Sacro) e vengono rifiutati strutturalmente da `notme-agent`.

---

## 7. Configura gli avvisi urgenti su Signal e il riepilogo giornaliero via e-mail

### 7.1 Avvisi su Signal solo in uscita (crisi e urgenze lavorative)

Signal non viene **mai** usato per rispondere a terzi — serve unicamente ad avvisare *te* all'istante in caso di crisi, incidente di sicurezza attivo o failover dell'LLM:

1. Registra un numero dedicato per il bot con [`signal-cli`](https://github.com/AsamK/signal-cli).
2. Installa il wrapper di proprietà di `root` da `runtime/deploy/signal/notme-signal-alert.sh.example` in `/usr/local/bin/notme-signal-alert` (`chown root:root`, `chmod 0755`) e imposta nel codice il tuo `BOT_ACCOUNT` e il tuo unico `OPERATOR_RECIPIENT`. Anche qualora `notme-agent` venisse compromesso, non potrà scrivere a nessun altro.
3. Abilita `notifications.signal` in `/etc/notme-agent/config.yaml` ed esegui un test:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent test-signal
```

### 7.2 Riepilogo giornaliero via e-mail

Configura `notifications.email` in `/etc/notme-agent/config.yaml` (`from_address`, `to_address`, `review_url: "https://example.com/socials"`). Configura un Postfix locale (`127.0.0.1:25`) oppure le credenziali SMTP in `/etc/notme-agent/env`.

Metti alla prova il riepilogo giornaliero con un link magico di accesso monouso:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent send-digest --force --magic-link
```

---

## 8. Distribuisci la console di revisione protetta (`/socials`), Passkey e apprendimento

L'app web `/socials` ascolta esclusivamente su `127.0.0.1:8742` e deve essere esposta dietro un reverse proxy HTTPS:

1. **Apache2:** Copia `runtime/deploy/apache/notme-socials.conf.example` nel tuo blocco HTTPS `<VirtualHost *:443>` e ricarica Apache (`systemctl reload apache2`).
2. **Nginx:** Copia `runtime/deploy/nginx/notme-socials.conf.example` nel tuo blocco HTTPS `server` e ricarica Nginx (`systemctl reload nginx`).
3. **Passkeys (WebAuthn / FIDO2):** Imposta `web.webauthn_rp_id` (es. `"example.com"`) e `web.webauthn_origins` (`["https://example.com"]`), accedi a `https://example.com/socials`, apri **Passkeys** e registra la tua chiave hardware o la biometria del telefono.
4. **Flusso di revisione giornaliero e apprendimento da feedback:**
   - Ogni mattina, clicca sul link nel tuo riepilogo e-mail (oppure esegui `notme-agent magic-link --signal` per ricevere un link monouso su Signal).
   - Esamina le richieste lavorative inoltrate, i thread personali di interesse e le bozze in modalità shadow.
   - Clicca su **Approva e invia**, modifica la bozza o inserisci un'istruzione in linguaggio naturale (es. *«Ringrazia e rimanda a example.com/contact»*) con **Impara per la prossima volta** selezionato. L'agente rigenera subito la risposta e distilla una regola riutilizzabile in SQLite — validata in modo deterministico affinché le regole apprese non possano mai disattivare i guardrail NOT ME.

---

## 9. Rilascio sicuro: modalità Shadow → modalità Live e checklist di hardening

### 9.1 Avvia tutti i servizi systemd

```bash
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.service /etc/systemd/system/
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.timer /etc/systemd/system/
systemctl daemon-reload

systemctl enable --now notme-web.service notme-worker.service
systemctl enable --now notme-digest.timer notme-kb-sync.timer notme-healthcheck.timer
```

Verifica che tutto funzioni correttamente con una singola esecuzione di prova e un controllo di stato:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent poll-once
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent status
```

### 9.2 Prima in modalità Shadow (consigliato: 3–7 giorni)

In `mode: "shadow"`:
- Ogni canale viene monitorato, classificato, confrontato con la tua Base di Conoscenza e dotato di bozze di risposta.
- Gli avvisi urgenti su Signal sono già attivi 24/7.
- **Nulla viene inviato o bloccato automaticamente** — esamini ogni risposta e blocco proposto in `/socials` e affini il tuo tono e le regole apprese.

Quando sei soddisfatto della qualità delle bozze, passa alla **modalità LIVE** direttamente dall'intestazione di `/socials` oppure da CLI:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent set-mode live
```

### 9.3 Checklist di hardening della sicurezza

- [ ] `/etc/notme-agent/env` ha permessi `chmod 600`, appartiene a `root:notme-agent` e non viene mai committato su Git.
- [ ] Tutti i listener interni (`127.0.0.1:8742`, `127.0.0.1:6167`, `127.0.0.1:29319`, `127.0.0.1:29320`, `127.0.0.1:9222`, `notme-x-bridge`) sono vincolati strettamente a `127.0.0.1` e verificati con `ss -tlnp`.
- [ ] Tuwunel ha `allow_federation = false` e `allow_registration = false`.
- [ ] Gli avvisi su Signal passano dal wrapper `/usr/local/bin/notme-signal-alert` di proprietà di `root` con destinatario fissato nel codice.
- [ ] `/socials` è raggiungibile solo via HTTPS con TLS valido e TOTP 2FA o Passkeys abilitati.
- [ ] Leggi il report di audit completo in [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md) prima di andare in produzione.

**Se non è crittografato, non sono io.**
