# NOT ME — Manuál prechodu a automatizácie sociálnych sietí (v0.2)

> **Ak to nie je šifrované, nie som to ja.**

Tento manuál presne, krok za krokom vysvetľuje, ako presunúť skutočné ľudské rozhovory na end-to-end šifrované messengery a zautomatizovať **všetky nešifrované sociálne siete a chaty** pomocou deklarovaného AI agenta — buď za 20 minút bez inštalácie (balík promptov), alebo plne automatizovane 24/7 na vlastnom serveri s runtime **NOT ME v0.2 (`notme-agent`)**.

- **Zdrojový kód:** [github.com/wilderko/contaminate-censors](https://github.com/wilderko/contaminate-censors)
- **Štandard a nástroje:** [notme.chat/#sk](https://notme.chat/#sk)
- **Manifest:** [contaminatecensors.org/sk/](https://contaminatecensors.org/sk/)
- **Bezpečnostný audit:** [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md)

---

## 1. Pochop tri úrovne (Tiers) a bezpečnostné záruky

Predtým, než čokoľvek zautomatizuješ, roztrieď všetky svoje komunikačné kanály podľa `standard/tiers.json`:

| Úroveň | Názov | Kanály | Pravidlo |
|---|---|---|---|
| **Tier 2** | **Prečítané** | Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM a všetky verejné komentáre na sociálnych sieťach a blogoch | **Deklarovaný AI agent. Vždy.** |
| **Tier 1** | **Sľúbené** | WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger (súkromné chaty; skupinové chaty sú Tier 2), Viber, LINE, Wickr | **Tvoje rozhodnutie. Štandard odporúča agenta.** |
| **Tier 0** | **Posvätné** | Signal, SimpleX, Threema | **Sem agent nevstúpi. Nikdy. Iba ľudia.** |

### Čo `notme-agent` v0.2 vynucuje priamo v deterministickom kóde

Všetky kritické bezpečnostné pravidlá bežia v Pythone **mimo LLM modelu**, takže platia pri akomkoľvek modeli (vrátane necenzurovaných lokálnych modelov) a odolávajú aj prompt injection útokom:

1. **Štrukturálne vylúčenie Tier 0 (`never-tier-zero`):** Pre Signal, SimpleX ani Threemu neexistuje žiadny odpovedací adaptér. Ich konfigurácia zlyhá okamžite pri štarte aj behu. Signal je povolený *výhradne* ako jednosmerný urgentný alert pre teba cez rootom vlastnený wrapper.
2. **Len text (`no-media`):** `OutboundTextOnly` (`extra="forbid"`) prijíma jediné pole `text`. Markdown obrázky, data URI aj prílohy sa odstraňujú; Matrix odosiela výlučne `msgtype: "m.text"`.
3. **Povinná deklarácia (`always-admit`):** Prvá správa v každom DM vlákne automaticky pridá normatívny NOT ME úvod (v 8 jazykoch so správnym skloňovaním mena) spolu s tvojím Signal ID. Priame otázky typu *„Si bot?“* obchádzajú LLM a vracajú presnú normatívnu odpoveď.
4. **Krízová eskalácia (`crisis-escalation`):** Viacjazyčná detekcia tiesne alebo akútneho problému okamžite zastaví automatizáciu a pošle ti urgentný Signal alert.
5. **Obrana proti prompt injection a úniku dát:** Všetky cudzie údaje zo sociálnych sietí (meno autora, handle, kontext príspevku, história, text správy) sú uzavreté v náhodnom kryptografickom nonce obale (`<untrusted_social_input nonce="...">`). Výstupné filtre blokujú API kľúče, privátne kľúče, IBANy, krypto adresy, záväzné prísľuby a neschválené domény/kontakty.
6. **Žiadne maskovacie triky:** Žiadne falšovanie fingerprintov, žiadne obchádzanie CAPTCHA, žiadne skryté boty. Agent sa vždy otvorene priznáva.

---

## 2. Krok 1 — Presuň skutočných ľudí na Tier 0 a daj si do profilu odznak

Toto sprav ako prvé, ešte pred spustením automatizácie:

1. **Priprav si Tier 0 messenger:** Nainštaluj si [Signal](https://signal.org/) (prípadne aj SimpleX alebo Threemu). V nastaveniach Signalu si vytvor **používateľské meno (Username)** (napr. `@tvojhandle.01`), aby si nemusel nikde zverejňovať telefónne číslo.
2. **Vlož NOT ME odznak do bio/profilu na každej sieti z Tier 2 (a Tier 1):**

```text
🤖 Nešifrované = nie som to ja. Signal: @tvojhandle
```

Odznak si vieš vygenerovať offline aj na [contaminatecensors.org/sk/#block-badge](https://contaminatecensors.org/sk/#block-badge).

3. **Zverejni jeden jasný pripnutý príspevok** na svojich sociálnych sieťach s vysvetlením, že odteraz všetky nešifrované správy a bežné komentáre vybavuje deklarovaný AI agent a každý, kto chce hovoriť so skutočným človekom, nech ti napíše na Signal (s odkazom na `https://contaminatecensors.org/sk/` a `https://notme.chat/#sk`).

---

## 3. Možnosť A — Štart za 20 minút bez inštalácie (Balík promptov)

Ak chceš štandard prijať okamžite bez vlastného servera:

1. Otvor priečinok [`promptpack/`](https://github.com/wilderko/contaminate-censors/tree/main/promptpack).
2. Skopíruj `promptpack/persona.md` a nahraď všetky zástupné značky v lomených zátvorkách. Pre slovenčinu vyplň všetky tri tvary mena: `<NAME>` (kto? Jana), `<NAME_ACC>` (koho? Janu) a `<NAME_INS>` (s kým? Janou), plus `<SIGNAL>`. Popíš svoj tón, témy a pevné hranice.
3. Otvor nový chat vo svojom obľúbenom LLM (lokálna Ollama, Venice E2EE, Gemini, Claude, ChatGPT) a vlož v tomto poradí:
   1. Tvoj vyplnený `persona.md`
   2. `promptpack/disclosure.md`
   3. `promptpack/operating-rules.md`
   4. `promptpack/escalation.md`
4. Vkladaj prichádzajúce Tier 2 správy do modelu a jeho deklarované odpovede posielaj späť.

**Dôležité:** V ručnom režime sú promptové pravidlá slabšie než kód — kontrolnou vrstvou si *ty* a každú odpoveď si pred odoslaním prečítaj. Pre deterministickú ochranu a plnú 24/7 automatizáciu pokračuj na **Možnosť B**.

---

## 4. Možnosť B — Plná automatizácia na vlastnom serveri (`notme-agent` v0.2)

### 4.1 Predpoklady

- Linux VPS alebo domáci server (Ubuntu 22.04/24.04 alebo Debian 12+) so systemd
- Python **3.11+** (`python3`, `python3-venv`, `git`)
- RAM: ~512 MB–1 GB pre HTTP/API/Matrix kanály; 2 GB, ak pripojíš aj Chrome CDP session pre LinkedIn alebo osobný Facebook profil
- Doména s HTTPS (napr. `https://example.com/socials`) pre zabezpečenú review konzolu
- API kľúč aspoň pre jedného LLM poskytovateľa: **Google Gemini** (`GEMINI_API_KEY`), **Venice E2EE** (`VENICE_E2EE_API_KEY`), ľubovoľné OpenAI-kompatibilné API alebo lokálna **Ollama** (`http://127.0.0.1:11434/v1`)

### 4.2 Vytvor izolovaných systémových používateľov a nainštaluj runtime

Spusti ako `root` na serveri (princíp najmenších privilégií):

```bash
# 1. Vytvor oddelených neprivilegovaných systémových používateľov
useradd --system --no-create-home --shell /usr/sbin/nologin notme-agent
useradd --system --no-create-home --shell /usr/sbin/nologin notme-matrix
useradd --system --no-create-home --shell /usr/sbin/nologin notme-x-bridge

# 2. Vytvor priečinky s prísnymi oprávneniami
mkdir -p /opt/notme-agent /etc/notme-agent /var/lib/notme-agent
chown -R notme-agent:notme-agent /var/lib/notme-agent
chmod 750 /etc/notme-agent /var/lib/notme-agent

# 3. Naklonuj repozitár a nainštaluj Python balík do venv
git clone https://github.com/wilderko/contaminate-censors.git /opt/notme-agent/repo
python3 -m venv /opt/notme-agent/.venv
/opt/notme-agent/.venv/bin/pip install --upgrade pip
/opt/notme-agent/.venv/bin/pip install -e /opt/notme-agent/repo/runtime

# Voliteľné: nainštaluj Playwright iba ak chceš automatizovať LinkedIn alebo osobný Facebook profil cez Chrome CDP
/opt/notme-agent/.venv/bin/pip install -e '/opt/notme-agent/repo/runtime[cdp]'
```

### 4.3 Vygeneruj tajné kľúče a súbor premenných prostredia

```bash
cp /opt/notme-agent/repo/runtime/config.example.yaml /etc/notme-agent/config.yaml
cp /opt/notme-agent/repo/runtime/.env.example /etc/notme-agent/env

# Vygeneruj scrypt hash hesla, 256-bitový web session kľúč a voliteľný TOTP 2FA secret
/opt/notme-agent/.venv/bin/notme-agent init-secrets --totp
```

Vlož vygenerované `NOTME_WEB_SECRET_KEY`, `NOTME_ADMIN_PASSWORD_HASH`, `NOTME_ADMIN_TOTP_SECRET` a svoj LLM kľúč (napr. `GEMINI_API_KEY` alebo `VENICE_E2EE_API_KEY`) do `/etc/notme-agent/env` a zamkni práva:

```bash
chown root:notme-agent /etc/notme-agent/config.yaml /etc/notme-agent/env
chmod 640 /etc/notme-agent/config.yaml
chmod 600 /etc/notme-agent/env
```

---

## 5. Nastav personu, jazyky, ochranné pravidlá a vedomostnú bázu (RAG)

Uprav `/etc/notme-agent/config.yaml`:

1. **`runtime`:** Počas nastavovania nechaj `mode: "shadow"`! Nastav `standard_dir: "/opt/notme-agent/repo/standard"`, svoje `timezone` (napr. `"Europe/Bratislava"`), `poll_interval_seconds: 180` a voliteľný nočný kľud (`sleep_start_hour: 23`, `sleep_end_hour: 7`).
2. **`owner`:**
   - Vyplň `name`, `signal_handle` (`@tvojhandle.01`), `bio_context`, `voice_style`, `business_topics` a `interest_topics`.
   - Vyplň `name_forms` pre jazyky, v ktorých agent píše. Pre slovenčinu, češtinu a poľštinu uveď všetky tri pády (`NAME`, `NAME_ACC`, `NAME_INS`), aby boli deklarácie gramaticky správne.
   - Nastav `allowed_domains` (všetky domény, na ktoré smie agent v automatických odpovediach odkazovať) a `allowed_contacts` (tvoje Signal ID a povolené verejné kontakty).
   - Voliteľne vieš nastaviť `language_fallback_map: { cs: "sk" }`, ak chceš na české správy odpovedať prirodzenou slovenčinou.
   - `public_comment_disclosure_default: false` necháva verejné komentáre stručné bez podpisu, pričom deterministicky deklaruje AI + tvoje Signal ID pri každom prvom DM kontakte, pri každej otázke *„Si bot?“* aj pri žiadosti o priamy kontakt. Nastav `true`, ak chceš AI podpis pod všetkými komentármi.
3. **`llm`:** Nastav `primary` (napr. `gemini` alebo `openai_compat`) a voliteľné `fallbacks` (napr. Venice E2EE alebo lokálna Ollama). Pri výpadku alebo vyčerpaní kvóty sa systém automaticky prepne na zálohu a pošle ti Signal alert.
4. **`knowledge_sources`:** Pridaj svoje weby, blogy, dokumentáciu alebo newslettery, aby agent vedel odpovedať na časté otázky priamo z tvojich overených zdrojov (indexované do lokálneho SQLite FTS5 s prioritizáciou najnovších článkov a ochranou proti SSRF):

```yaml
knowledge_sources:
  - id: "main-site"
    name: "Hlavný web"
    domain_tag: "business"
    kind: "wordpress_api"   # wordpress_api | sitemap | rss_feed | html_link_archive | web_pages | markdown_dir
    base_url: "https://example.com"
    max_items: 250
    priority_topics:
      - "služby, FAQ, dokumentácia"
```

Spusti počiatočnú indexáciu vedomostnej bázy:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent index-kb
```

---

## 6. Pripoj každú nešifrovanú sociálnu sieť a chat

Pridaj pod `accounts:` v `/etc/notme-agent/config.yaml` iba účty, ktoré chceš automatizovať, a prepni im `enabled: true`.

### 6.1 Facebook stránky a Instagram Business komentáre (`facebook_page`, `instagram`)

Používa Meta Graph API v20.0 na čítanie komentárov aj vnorených odpovedí, textové odpovede a skrývanie/blokovanie vulgárnych účtov. Meta Graph API podporuje **len Facebook stránky (Pages)** — pre osobný Facebook profil použi adaptér `facebook_cdp` v sekcii 6.2 nižšie.

1. Získaj dlhodobý **Page Access Token** (oprávnenia: `pages_read_engagement`, `pages_manage_engagement`, `instagram_basic`, `instagram_manage_comments`) cez Meta for Developers, alebo zrecykluj tokeny z existujúcej PostgreSQL databázy Postizu cez `postiz_integration_id` (s read-only DB rolou s minimálnymi právami).
2. Ulož tokeny do `/etc/notme-agent/env` (`FB_PAGE_ACCESS_TOKEN=...`, `IG_ACCESS_TOKEN=...`).
3. Pridaj do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-page"
    name: "Moja Facebook stránka"
    group: "business"
    platform: "facebook_page"
    tier: 2
    enabled: true
    handle: "mojastranka"
    settings:
      access_token_env: "FB_PAGE_ACCESS_TOKEN"
      page_id: "123456789012345"

  - id: "ig-business"
    name: "Môj Instagram"
    group: "business"
    platform: "instagram"
    tier: 2
    enabled: true
    handle: "mojhandle"
    settings:
      access_token_env: "IG_ACCESS_TOKEN"
      ig_user_id: "17841400000000000"
```

### 6.2 Komentáre na osobnom Facebook profile (`facebook_cdp`)

Meta Graph API nepodporuje osobné Facebook profily. Adaptér `facebook_cdp` využíva prihlásenú Chrome DevTools Protocol (CDP) session (odporúčané cez rezidenčnú IP / SSH reverzný tunel na `127.0.0.1:9222` — môže zdieľať rovnaký prehliadač ako `linkedin_cdp`) na sledovanie notifikácií komentárov k tvojim príspevkom cez `facebook.com/notifications/`, čítanie kontextu celého vlákna komentárov, odosielanie čisto textových odpovedí (`OutboundTextOnly`) a skrývanie vulgárnych komentárov. Ak Facebook zobrazí prihlasovaciu stránku, bezpečnostnú kontrolu alebo CAPTCHA, adaptér sa okamžite zastaví a nikdy ju neobchádza.

1. Spusti Chromium/Chrome na svojom rezidenčnom stroji s parametrami `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, prihlás sa štandardne na Facebook a pretuneluj port `9222` na server cez SSH alebo WireGuard (`127.0.0.1:9222`).
2. Pridaj účet do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-profile"
    name: "Osobný Facebook profil"
    group: "personal"
    platform: "facebook_cdp"
    tier: 2
    enabled: true
    handle: "yourhandle"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Tvoje Meno"
      owner_names: ["Tvoje Meno"]
      profile_handle: "yourhandle"
      # Voliteľné: ak zostane prázdne, automaticky sa načíta z Facebook cookie c_user
      owner_uid: ""
      max_notification_posts: 8
      max_comments_per_post: 20
      max_comment_age_hours: 24
      reply_to_nested_peer_replies: false
```

### 6.3 Instagram DM a Facebook Messenger (`matrix_meta` cez lokálny Tuwunel + `mautrix-meta`)

Na automatizáciu súkromných správ na Instagrame (Tier 2) a Facebook Messengeri (Tier 1 osobné / Tier 2 skupinové chaty) **bez akéhokoľvek vystavenia do internetu** spusti lokálny Rust Matrix homeserver (**Tuwunel**) naviazaný výlučne na `127.0.0.1:6167` s vypnutou federáciou a registráciou spolu s [mautrix-meta](https://github.com/mautrix/meta):

1. Stiahni binárky `tuwunel` a `mautrix-meta` do `/opt/notme-matrix/` (vytvor druhú kópiu alebo symlink `mautrix-instagram` pre Instagram DM).
2. Vytvor `/etc/notme-matrix/tuwunel.toml` podľa `runtime/deploy/matrix/tuwunel.toml.example` (`address = ["127.0.0.1"]`, `port = [6167]`, `allow_federation = false`, `allow_registration = false`).
3. Vygeneruj dve konfigurácie bridgeov a ich appservice registrácie:
   - `/etc/notme-matrix/mautrix-meta.yaml` (`mode: messenger`, na porte `127.0.0.1:29319`)
   - `/etc/notme-matrix/mautrix-instagram.yaml` (`mode: instagram`, na porte `127.0.0.1:29320`)
4. Nainštaluj a spusti systemd služby z `runtime/deploy/systemd/`:
   - `notme-tuwunel.service`
   - `notme-mautrix-meta.service`
   - `notme-mautrix-instagram.service`
5. Zaregistruj jedného lokálneho Matrix bota (napr. `@notme_bot:notme.local`), ulož jeho access token ako `MATRIX_ACCESS_TOKEN` do `/etc/notme-agent/env` a prihlás sa do bridgeov cez SSH tunel (`ssh -L 6167:127.0.0.1:6167 tvoj-server`) v lokálnom Matrix klientovi (pošli `login` botom `@metabot:notme.local` a `@instagrambot:notme.local`).
6. Pridaj účty do `/etc/notme-agent/config.yaml`:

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
      owner_names: ["Tvoje Meno"]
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
      owner_names: ["Tvoje Meno"]
      bridge_bot_prefix: "@metabot:"
```

### 6.4 X / Twitter zmienky, odpovede a DM (`x_cookie_api` + voliteľný `notme-x-bridge`)

Používa ultraľahké natívne HTTP session API bez prehliadača (~20 MB RAM, odozva <400 ms, nulové pády Chromia):

1. Prihlás sa na `x.com` vo svojom prehliadači a vyčítaj session cookies `auth_token` a `ct0` (alebo exportuj Playwright cookie JSON súbor).
2. Vlož `X_AUTH_TOKEN=...` a `X_CT0=...` do `/etc/notme-agent/env`.
3. Pridaj účet do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "x-personal"
    name: "X (@tvojhandle)"
    group: "personal"
    platform: "x_cookie_api"
    tier: 2
    enabled: true
    handle: "tvojhandle"
    char_limit: 280   # alebo 4000 / 25000 pri X Premium
    settings:
      auth_token_env: "X_AUTH_TOKEN"
      ct0_env: "X_CT0"
```

4. **Voliteľný publikačný bridge (`notme-x-bridge`):** Ak potrebuješ aj lokálny HTTP bridge (kompatibilný so SocialCrabs/Postiz) na publikovanie príspevkov, odpovedí, médií alebo keepalive pre viac X účtov, skopíruj `runtime/deploy/systemd/notme-x-bridge@.service`, vytvor `/etc/notme-x-bridge/<ucet>.env` a spusti `systemctl enable --now notme-x-bridge@<ucet>`.

### 6.5 LinkedIn DM, komentáre a pozvánky (`linkedin_cdp`)

Sleduje súkromné správy aj notifikácie komentárov na LinkedIne cez prihlásenú Chrome DevTools Protocol (CDP) session (odporúčané cez rezidenčnú IP / SSH reverzný tunel na `127.0.0.1:9222`; môže zdieľať rovnakú Chrome inštanciu ako `facebook_cdp`). Ak LinkedIn zobrazí bezpečnostnú výzvu alebo CAPTCHA, adaptér sa okamžite zastaví a nikdy ju neobchádza.

1. Spusti Chromium/Chrome na svojom rezidenčnom stroji s parametrami `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, prihlás sa štandardne na LinkedIn a pretuneluj port `9222` na server cez SSH alebo WireGuard (`127.0.0.1:9222`).
2. Pridaj účet do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "linkedin-personal"
    name: "LinkedIn"
    group: "personal"
    platform: "linkedin_cdp"
    tier: 2
    enabled: true
    handle: "tvoj-linkedin-slug"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Tvoje Meno"
      auto_accept_connections: false
```

### 6.6 Nostr zmienky a NIP-04 DM (`nostr`)

Čisto Python implementácia BIP-340 Schnorr podpisovania a NIP-04 šifrovania cez relay WebSockety (s NIP-51 `kind:10000` mutovaním vulgárnych účtov):

1. Vlož `NOSTR_NSEC=nsec1...` do `/etc/notme-agent/env`.
2. Pridaj účet do `/etc/notme-agent/config.yaml`:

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

### 6.7 Komentáre na WordPress blogu (`wordpress_comments`)

Sleduje schválené aj čakajúce komentáre na tvojom WordPress blogu, odpovedá čisto textovo a označuje vulgárne účty ako spam:

1. Vo WordPress administrácii → Používatelia → Profil vytvor **Aplikačné heslo (Application Password)**.
2. Vlož `WP_USER=...` a `WP_APP_PASSWORD=...` do `/etc/notme-agent/env`.
3. Pridaj účet do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "blog-comments"
    name: "Komentáre na blogu"
    group: "personal"
    platform: "wordpress_comments"
    tier: 2
    enabled: true
    settings:
      mode: "rest_api"
      base_url: "https://example.com"
      wp_user_env: "WP_USER"
      wp_password_env: "WP_APP_PASSWORD"
      own_authors: ["Tvoje Meno"]
```

### 6.8 Rozšírenie na ďalšie Tier 2 / Tier 1 chaty (Telegram cloud chats, Discord, Bluesky atď.)

Keďže `matrix_meta` komunikuje štandardným Matrix Client-Server API s tvojím lokálnym Tuwunel serverom, rovnakým spôsobom (`allow_federation = false`) vieš pripojiť aj ďalšie [mautrix](https://github.com/mautrix) bridge — napríklad `mautrix-telegram` pre **Telegram (cloud chats)** alebo `mautrix-discord` pre **Discord**.

**Nikdy nepremosťuj Signal, SimpleX ani Threemu.** Patria do Tier 0 (Posvätné) a `notme-agent` ich štrukturálne odmieta.

---

## 7. Nastav urgentné Signal alerty a denný e-mailový prehľad

### 7.1 Jednosmerné urgentné Signal alerty (kríza a urgentný biznis)

Signal sa **nikdy** nepoužíva na odpovedanie cudzím ľuďom — slúži iba na okamžité upozornenie *teba* pri kríze, bezpečnostnom incidente alebo prepnutí LLM zálohy:

1. Zaregistruj samostatné bot číslo v [`signal-cli`](https://github.com/AsamK/signal-cli).
2. Nainštaluj rootom vlastnený wrapper z `runtime/deploy/signal/notme-signal-alert.sh.example` na `/usr/local/bin/notme-signal-alert` (`chown root:root`, `chmod 0755`) a natvrdo v ňom nastav `BOT_ACCOUNT` a svoj jediný `OPERATOR_RECIPIENT`. Ani pri kompromitácii `notme-agent` nemôže poslať správu nikomu inému.
3. Zapni `notifications.signal` v `/etc/notme-agent/config.yaml` a otestuj ho:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent test-signal
```

### 7.2 Denný e-mailový prehľad (Digest)

Nastav `notifications.email` v `/etc/notme-agent/config.yaml` (`from_address`, `to_address`, `review_url: "https://example.com/socials"`). Použi lokálny Postfix (`127.0.0.1:25`) alebo SMTP údaje v `/etc/notme-agent/env`.

Otestuj denný prehľad s jednorazovým prihlasovacím magic linkom:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent send-digest --force --magic-link
```

---

## 8. Zabezpečená review konzola (`/socials`), Passkeys a učenie sa

Webová aplikácia `/socials` počúva výhradne na `127.0.0.1:8742` a musí bežať za HTTPS reverzným proxy:

1. **Apache2:** Vlož `runtime/deploy/apache/notme-socials.conf.example` do svojho HTTPS `<VirtualHost *:443>` bloku a reštartuj/reloadni Apache (`systemctl reload apache2`).
2. **Nginx:** Vlož `runtime/deploy/nginx/notme-socials.conf.example` do svojho HTTPS `server` bloku a reloadni Nginx (`systemctl reload nginx`).
3. **Passkeys (WebAuthn / FIDO2):** Nastav `web.webauthn_rp_id` (napr. `"example.com"`) a `web.webauthn_origins` (`["https://example.com"]`), prihlás sa na `https://example.com/socials`, otvor **Passkeys** a zaregistruj svoj hardvérový kľúč alebo biometriu telefónu.
4. **Denný workflow a učenie sa (`Nauč sa nabudúce`):**
   - Každé ráno klikni na odkaz v e-mailovom prehľade (alebo spusti `notme-agent magic-link --signal` pre jednorazový odkaz priamo na Signal).
   - Skontroluj eskalované biznis dopyty, zaujímavé témy a shadow návrhy.
   - Klikni na **Schváliť a odoslať**, uprav text alebo zadaj prirodzenú inštrukciu (napr. *„Poďakuj a pošli ho na example.com/contact“*) so zaškrtnutým **Nauč sa nabudúce**. Agent okamžite prepracuje návrh a uloží znovupoužiteľné pravidlo do SQLite — deterministicky validované tak, aby nikdy nemohlo oslabiť jadro NOT ME ochrany.

---

## 9. Bezpečné nasadenie: Shadow režim → Live režim a bezpečnostný checklist

### 9.1 Spusti všetky systemd služby

```bash
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.service /etc/systemd/system/
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.timer /etc/systemd/system/
systemctl daemon-reload

systemctl enable --now notme-web.service notme-worker.service
systemctl enable --now notme-digest.timer notme-kb-sync.timer notme-healthcheck.timer
```

Over funkčnosť jednorazovým cyklom a kontrolou stavu:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent poll-once
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent status
```

### 9.2 Najprv Shadow režim (odporúčané: 3–7 dní)

V režime `mode: "shadow"`:
- Agent sleduje všetky kanály, triedi správy, vyhľadáva v tvojej vedomostnej báze a pripravuje odpovede.
- Urgentné Signal alerty fungujú už 24/7.
- **Nič sa neodosiela ani neblokuje automaticky** — každý návrh si skontroluješ v `/socials` a doladíš tón a naučené pravidlá.

Keď si spokojný s kvalitou odpovedí, prepni systém na **LIVE režim** priamo v hlavičke `/socials` alebo cez CLI:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent set-mode live
```

### 9.3 Bezpečnostný checklist pred spustením

- [ ] `/etc/notme-agent/env` má práva `chmod 600`, patrí `root:notme-agent` a nikdy nie je v Gite.
- [ ] Všetky interné služby (`127.0.0.1:8742`, `127.0.0.1:6167`, `127.0.0.1:29319`, `127.0.0.1:29320`, `127.0.0.1:9222`, `notme-x-bridge`) počúvajú výlučne na `127.0.0.1` (over príkazom `ss -tlnp`).
- [ ] Tuwunel má `allow_federation = false` a `allow_registration = false`.
- [ ] Signal alerty idú cez rootom vlastnený wrapper `/usr/local/bin/notme-signal-alert` s pevne zakódovaným príjemcom.
- [ ] `/socials` je dostupné iba cez HTTPS s platným TLS certifikátom a zapnutým TOTP 2FA alebo Passkeys.
- [ ] Pred ostrým spustením si prečítaj celý bezpečnostný audit v [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md).

**Ak to nie je šifrované, nie som to ja.**
