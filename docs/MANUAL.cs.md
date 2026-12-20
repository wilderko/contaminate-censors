# NOT ME — Manuál migrace a automatizace sociálních sítí (v0.2)

> **Když to není šifrované, nejsem to já.**

Tento manuál krok za krokem vysvětluje, jak přesunout skutečné rozhovory na end-to-end šifrované messengery a zautomatizovat **každou sociální síť a chat bez end-to-end šifrování** pomocí deklarovaného AI agenta — buď za 20 minut bez jakékoli instalace (balík promptů), nebo plně samostatně (self-hosted) 24/7 s runtime **NOT ME v0.2 (`notme-agent`)**.

- **Zdrojový kód:** [github.com/wilderko/contaminate-censors](https://github.com/wilderko/contaminate-censors)
- **Standard a nástroje:** [notme.chat/#cs](https://notme.chat/#cs)
- **Manifest:** [contaminatecensors.org/cs/](https://contaminatecensors.org/cs/)
- **Bezpečnostní audit:** [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md)

---

## 1. Pochop tři úrovně (Tiery) a bezpečnostní záruky

Než začneš cokoli automatizovat, roztřiď každý komunikační kanál, který používáš, podle `standard/tiers.json`:

| Úroveň | Název | Kanály | Pravidlo |
|---|---|---|---|
| **Tier 2** | **Přečtené** | Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM a veřejné komentáře na sociálních sítích a blozích | **Deklarovaný AI agent. Vždycky.** |
| **Tier 1** | **Slíbené** | WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger (osobní chaty; skupinové chaty patří do Tier 2), Viber, LINE, Wickr | **Tvoje rozhodnutí. Standard doporučuje agenta.** |
| **Tier 0** | **Posvátné** | Signal, SimpleX, Threema | **Sem agent nevstoupí. Nikdy. Jen lidé.** |

### Co `notme-agent` v0.2 vynucuje v deterministickém kódu

Všechna klíčová bezpečnostní pravidla běží v Pythonu **mimo LLM**, takže platí bez ohledu na to, jaký model provozuješ (včetně necenzurovaných lokálních modelů), a odolávají i nepřátelským útokům prompt injection:

1. **Strukturální vyloučení Tier 0 (`never-tier-zero`):** Pro Signal, SimpleX ani Threemu neexistuje žádný odpovídací adaptér. Jejich konfigurace okamžitě selže při načtení konfigurace i za běhu. Signal je povolen *výhradně* jako jednosměrný odchozí alert na tvůj vlastní osobní účet přes wrapper vlastněný uživatelem `root`.
2. **Pouze text (`no-media`):** `OutboundTextOnly` (`extra="forbid"`) přijímá jediné pole `text`. Markdown obrázky, data URI i přílohy se odstraňují; Matrix odesílá výhradně `msgtype: "m.text"`.
3. **Povinná deklarace (`always-admit`):** Při prvním kontaktu v každém DM vlákně agent automaticky předřadí normativní NOT ME úvod (lokalizovaný v 8 jazycích) s tvým Signal handlem. Přímé otázky typu *„Jsi bot?“* zcela obcházejí LLM a vracejí přesnou normativní odpověď.
4. **Krizové předání (`crisis-escalation`):** Vícejazyčné vzory pro rozpoznání tísně či nouzové situace okamžitě zastaví automatizaci a pošlou ti urgentní upozornění na Signal.
5. **Obrana proti prompt injection a úniku dat:** Všechna nedůvěryhodná pole ze sociálních sítí (jméno autora, handle, nadřazený příspěvek, historie, text zprávy) jsou obalena náhodnými kryptografickými značkami nonce generovanými pro každé volání zvlášť (`<untrusted_social_input nonce="...">`). Výstupní filtry blokují API klíče, privátní klíče, IBANy, kryptopeněženky, závazné přísliby a domény, e-maily či telefonní čísla mimo povolený seznam.
6. **Žádné nástroje pro obcházení:** Žádné falšování otisků prohlížeče (fingerprint spoofing), žádné obcházení CAPTCHA, žádní skrytí boti. Agent se vždy otevřeně deklaruje.

---

## 2. Krok 1 — Přesuň skutečné lidi na Tier 0 a zveřejni svůj odznak

Tenhle krok udělej jako první, ještě než spustíš jakoukoli automatizaci:

1. **Nastav si Tier 0 messenger:** Nainstaluj si [Signal](https://signal.org/) (a volitelně SimpleX nebo Threemu). V nastavení Signalu si vytvoř **uživatelské jméno (Username)** (např. `@tvujnick.01`), abys nikdy nemusel zveřejňovat své telefonní číslo.
2. **Dej si odznak NOT ME do bio na každém profilu z Tier 2 (i Tier 1):**

```text
🤖 Nešifrované = nejsem to já. Signal: @tvujnick
```

Odznak si můžeš vygenerovat i offline na [contaminatecensors.org/cs/#block-badge](https://contaminatecensors.org/cs/#block-badge).

3. **Zveřejni jeden jasný připnutý příspěvek** napříč svými sociálními sítěmi s vysvětlením, že od teď všechny nešifrované chaty a rutinní sociální interakce vyřizuje deklarovaný AI agent a každý, kdo chce mluvit se skutečným člověkem, ti má napsat na Signal (s odkazy `https://contaminatecensors.org/cs/` a `https://notme.chat/#cs`).

---

## 3. Možnost A — Nasazení za 20 minut bez instalace (balík promptů)

Pokud chceš standard přijmout okamžitě bez provozování vlastního serveru:

1. Otevři složku [`promptpack/`](https://github.com/wilderko/contaminate-censors/tree/main/promptpack).
2. Zkopíruj `promptpack/persona.md` a nahraď všechny zástupné značky ve špičatých závorkách. Čeština skloňuje osobní jména, proto vyplň všechny tři tvary jména — `<NAME>` (kdo? např. `Jana`), `<NAME_ACC>` (koho? např. `Janu`) a `<NAME_INS>` (s kým? např. `Janou`, podle `standard/disclosure.json`) — a také `<SIGNAL>` (např. `@tvujnick.01`). Popiš svůj tón, povolená témata a pevné hranice.
3. Otevři nový chat ve svém preferovaném LLM (lokální Ollama, Venice E2EE, Gemini, Claude, ChatGPT) a vlož soubory v tomto pořadí:
   1. Tvůj vyplněný `persona.md`
   2. `promptpack/disclosure.md`
   3. `promptpack/operating-rules.md`
   4. `promptpack/escalation.md`
4. Vkládej příchozí zprávy z Tier 2 do modelu a jeho deklarované odpovědi vkládej zpět do konverzací.

**Důležité:** V ručním režimu jsou pravidla v promptech slabší než kód — kontrolní vrstvou jsi *ty* a před odesláním musíš každou odpověď přečíst. Pro deterministické vynucování a automatizaci 24/7 pokračuj níže na **Možnost B**.

---

## 4. Možnost B — Plná automatizace na vlastním serveru (`notme-agent` v0.2)

### 4.1 Předpoklady

- Linux VPS nebo domácí server (Ubuntu 22.04/24.04 nebo Debian 12+) se systemd
- Python **3.11+** (`python3`, `python3-venv`, `git`)
- RAM: ~512 MB–1 GB pro HTTP/API/Matrix kanály; 2 GB, pokud připojíš i Chrome CDP relaci pro LinkedIn nebo osobní Facebook profil
- Doména s HTTPS (např. `https://example.com/socials`) pro zabezpečenou konzoli pro kontrolu
- API klíč alespoň pro jednoho poskytovatele LLM: **Google Gemini** (`GEMINI_API_KEY`), **Venice E2EE** (`VENICE_E2EE_API_KEY`), libovolné OpenAI-kompatibilní API nebo lokální instanci **Ollama** (`http://127.0.0.1:11434/v1`)

### 4.2 Vytvoř izolované systémové uživatele a nainstaluj runtime

Spusť jako `root` na svém serveru, aby byly přihlašovací údaje a stav runtime izolovány podle principu nejmenších oprávnění:

```bash
# 1. Vytvoř vyhrazené neprivilegované systémové uživatele
useradd --system --no-create-home --shell /usr/sbin/nologin notme-agent
useradd --system --no-create-home --shell /usr/sbin/nologin notme-matrix
useradd --system --no-create-home --shell /usr/sbin/nologin notme-x-bridge

# 2. Vytvoř adresáře s přísnými oprávněními
mkdir -p /opt/notme-agent /etc/notme-agent /var/lib/notme-agent
chown -R notme-agent:notme-agent /var/lib/notme-agent
chmod 750 /etc/notme-agent /var/lib/notme-agent

# 3. Naklonuj repozitář a nainstaluj balíček do Python virtualenv
git clone https://github.com/wilderko/contaminate-censors.git /opt/notme-agent/repo
python3 -m venv /opt/notme-agent/.venv
/opt/notme-agent/.venv/bin/pip install --upgrade pip
/opt/notme-agent/.venv/bin/pip install -e /opt/notme-agent/repo/runtime

# Volitelné: nainstaluj Playwright pouze pokud chceš automatizovat LinkedIn nebo osobní Facebook profil přes Chrome CDP
/opt/notme-agent/.venv/bin/pip install -e '/opt/notme-agent/repo/runtime[cdp]'
```

### 4.3 Vygeneruj tajné klíče a soubor s proměnnými prostředí

```bash
cp /opt/notme-agent/repo/runtime/config.example.yaml /etc/notme-agent/config.yaml
cp /opt/notme-agent/repo/runtime/.env.example /etc/notme-agent/env

# Vygeneruj scrypt hash hesla administrátora, 256bitový webový klíč relace a volitelný TOTP 2FA secret
/opt/notme-agent/.venv/bin/notme-agent init-secrets --totp
```

Vlož vygenerované `NOTME_WEB_SECRET_KEY`, `NOTME_ADMIN_PASSWORD_HASH`, `NOTME_ADMIN_TOTP_SECRET` a svůj LLM klíč (např. `GEMINI_API_KEY` nebo `VENICE_E2EE_API_KEY`) do `/etc/notme-agent/env`, pak uzamkni oprávnění:

```bash
chown root:notme-agent /etc/notme-agent/config.yaml /etc/notme-agent/env
chmod 640 /etc/notme-agent/config.yaml
chmod 600 /etc/notme-agent/env
```

---

## 5. Nastav personu, jazyky, mantinely a znalostní bázi

Uprav `/etc/notme-agent/config.yaml`:

1. **`runtime`:** Během nastavování ponech `mode: "shadow"`! Nastav `standard_dir: "/opt/notme-agent/repo/standard"`, své `timezone` (např. `"Europe/Prague"` nebo `"UTC"`), `poll_interval_seconds: 180` a volitelné tiché hodiny (`sleep_start_hour: 23`, `sleep_end_hour: 7`).
2. **`owner`:**
   - Vyplň `name`, `signal_handle` (`@tvujnick.01`), `bio_context`, `voice_style`, `business_topics` a `interest_topics`.
   - Vyplň `name_forms` pro každý jazyk, kterým agent mluví. Flektivní jazyky — včetně **češtiny** (a také slovenštiny a polštiny) — skloňují osobní jména a vyžadují všechny tři tvary: `NAME`, `NAME_ACC` a `NAME_INS` (např. `Jana`, `Janu`, `Janou`, podle `standard/disclosure.json`), aby byly deklarační věty gramaticky správné.
   - Nastav `allowed_domains` (všechny domény, které smí agent citovat v autonomních odpovědích) a `allowed_contacts` (tvůj Signal handle a jakýkoli veřejný e-mail, který povolíš).
   - `public_comment_disclosure_default: false` udržuje veřejné odpovědi v komentářích stručné, zatímco deterministicky deklaruje AI + tvé Signal ID při každém prvním kontaktu v DM, při každé otázce *„Jsi bot?“* i při každé žádosti o přímý kontakt. Nastav `true`, pokud chceš AI podpis také u všech veřejných komentářů.
3. **`llm`:** Nastav `primary` (např. `gemini` nebo `openai_compat`) a volitelné `fallbacks` (např. Venice E2EE nebo lokální Ollama). Pokud primárnímu poskytovateli dojde kvóta nebo selže, router se automaticky přepne na zálohu a pošle ti upozornění na Signal.
4. **`knowledge_sources`:** Přidej své weby, blogy, dokumentaci nebo newslettery, aby agent přesně odpovídal na časté dotazy z tvých vlastních ověřených zdrojů (indexovaných do lokální SQLite FTS5 s řazením podle aktuálnosti a plnou ochranou proti SSRF):

```yaml
knowledge_sources:
  - id: "main-site"
    name: "Hlavní web"
    domain_tag: "business"
    kind: "wordpress_api"   # wordpress_api | sitemap | rss_feed | html_link_archive | web_pages | markdown_dir
    base_url: "https://example.com"
    max_items: 250
    priority_topics:
      - "služby, ceník, FAQ, dokumentace"
```

Spusť počáteční indexaci znalostní báze:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent index-kb
```

---

## 6. Připoj každou sociální síť a chat bez E2EE šifrování

Pod `accounts:` v `/etc/notme-agent/config.yaml` přidej jen účty, které používáš, a u každého nastaveného kanálu nastav `enabled: true`.

### 6.1 Facebook stránky a komentáře Instagram Business (`facebook_page`, `instagram`)

Používá Meta Graph API v20.0 ke sledování komentářů a vnořených odpovědí, posílání výhradně textových odpovědí a skrývání/blokování vulgárních účtů. Meta Graph API podporuje **pouze Facebook stránky (Pages)** — pro osobní Facebook profil použij adaptér `facebook_cdp` v sekci 6.2 níže.

1. Získej dlouhodobý **Page Access Token** (oprávnění: `pages_read_engagement`, `pages_manage_engagement`, `instagram_basic`, `instagram_manage_comments`) z Meta for Developers, nebo znovu použij tokeny z existující databáze PostgreSQL Postiz přes `postiz_integration_id` (s databázovou rolí jen pro čtení s nejnižšími oprávněními).
2. Ulož tokeny do `/etc/notme-agent/env` (`FB_PAGE_ACCESS_TOKEN=...`, `IG_ACCESS_TOKEN=...`).
3. Nastav v `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-page"
    name: "Moje Facebook stránka"
    group: "business"
    platform: "facebook_page"
    tier: 2
    enabled: true
    handle: "mojestranka"
    settings:
      access_token_env: "FB_PAGE_ACCESS_TOKEN"
      page_id: "123456789012345"

  - id: "ig-business"
    name: "Můj Instagram"
    group: "business"
    platform: "instagram"
    tier: 2
    enabled: true
    handle: "tvujnick"
    settings:
      access_token_env: "IG_ACCESS_TOKEN"
      ig_user_id: "17841400000000000"
```

### 6.2 Komentáře na osobním Facebook profilu (`facebook_cdp`)

Meta Graph API nepodporuje osobní Facebook profily. Adaptér `facebook_cdp` využívá přihlášenou relaci Chrome DevTools Protocol (CDP) (doporučeno z rezidenční IP / přes reverzní SSH tunel na `127.0.0.1:9222` — může sdílet stejnou instanci Chrome jako `linkedin_cdp`) ke sledování oznámení o komentářích u tvých příspěvků přes `facebook.com/notifications/`, čtení celého kontextu vlákna, odesílání výhradně textových odpovědí (`OutboundTextOnly`) a skrývání vulgárních komentářů. Pokud Facebook zobrazí přihlašovací stránku, bezpečnostní kontrolu nebo CAPTCHA, adaptér okamžitě skončí a nikdy se je nepokouší obejít.

1. Spusť Chromium/Chrome na svém stroji s rezidenční IP s parametry `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, běžně se přihlas na Facebook a přesměruj port `9222` na svůj server přes SSH nebo WireGuard (`127.0.0.1:9222`).
2. Přidej účet do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-profile"
    name: "Osobní Facebook profil"
    group: "personal"
    platform: "facebook_cdp"
    tier: 2
    enabled: true
    handle: "yourhandle"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Tvé Jméno"
      owner_names: ["Tvé Jméno"]
      profile_handle: "yourhandle"
      # Volitelné: pokud zůstane prázdné, načte se automaticky z Facebook cookie c_user
      owner_uid: ""
      max_notification_posts: 8
      max_comments_per_post: 20
      max_comment_age_hours: 24
      reply_to_nested_peer_replies: false
```

### 6.3 Instagram DM a Facebook Messenger (`matrix_meta` přes lokální Tuwunel + `mautrix-meta`)

K automatizaci soukromých DM na Instagramu (Tier 2) a Facebook Messengeru (Tier 1 osobní / Tier 2 skupinové chaty) **bez vystavení čehokoli do internetu** spusť čistě lokální Rust Matrix homeserver (**Tuwunel**) navázaný výhradně na `127.0.0.1:6167` s vypnutou federací a otevřenou registrací spolu s [mautrix-meta](https://github.com/mautrix/meta):

1. Stáhni binární soubory `tuwunel` a `mautrix-meta` do `/opt/notme-matrix/` (pro Instagram DM vytvoř druhou kopii nebo symlink `mautrix-instagram`).
2. Vytvoř `/etc/notme-matrix/tuwunel.toml` podle `runtime/deploy/matrix/tuwunel.toml.example` (`address = ["127.0.0.1"]`, `port = [6167]`, `allow_federation = false`, `allow_registration = false`).
3. Vygeneruj dvě konfigurace bridge a jejich appservice registrace:
   - `/etc/notme-matrix/mautrix-meta.yaml` (`mode: messenger`, naslouchající na `127.0.0.1:29319`)
   - `/etc/notme-matrix/mautrix-instagram.yaml` (`mode: instagram`, naslouchající na `127.0.0.1:29320`)
4. Nainstaluj a spusť systemd jednotky z `runtime/deploy/systemd/`:
   - `notme-tuwunel.service`
   - `notme-mautrix-meta.service`
   - `notme-mautrix-instagram.service`
5. Zaregistruj jednoho lokálního Matrix bota (např. `@notme_bot:notme.local`), ulož jeho přístupový token jako `MATRIX_ACCESS_TOKEN` do `/etc/notme-agent/env` a přihlas se do bridge přes SSH tunel (`ssh -L 6167:127.0.0.1:6167 tvuj-server`) v libovolném lokálním Matrix klientovi (pošli `login` botům `@metabot:notme.local` a `@instagrambot:notme.local`).
6. Přidej účty do `/etc/notme-agent/config.yaml`:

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
      owner_names: ["Tvoje Jméno"]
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
      owner_names: ["Tvoje Jméno"]
      bridge_bot_prefix: "@metabot:"
```

### 6.4 X / Twitter zmínky, odpovědi a DM (`x_cookie_api` + volitelný `notme-x-bridge`)

Používá lehké bezprohlížečové HTTP session API (~20 MB RAM, latence <400 ms — žádné pády Chromia):

1. Přihlas se na `x.com` ve svém prohlížeči a přečti session cookies `auth_token` a `ct0` (nebo vyexportuj Playwright cookie JSON soubor).
2. Vlož `X_AUTH_TOKEN=...` a `X_CT0=...` do `/etc/notme-agent/env`.
3. Přidej účet do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "x-personal"
    name: "X (@tvujnick)"
    group: "personal"
    platform: "x_cookie_api"
    tier: 2
    enabled: true
    handle: "tvujnick"
    char_limit: 280   # nebo 4000 / 25000, pokud máš X Premium
    settings:
      auth_token_env: "X_AUTH_TOKEN"
      ct0_env: "X_CT0"
```

4. **Volitelný publikační bridge (`notme-x-bridge`):** Pokud chceš také lokální HTTP bridge (kompatibilní se SocialCrabs/Postiz) pro publikování příspěvků, odpovědí, médií nebo udržování relací napříč více účty X, zkopíruj `runtime/deploy/systemd/notme-x-bridge@.service`, vytvoř `/etc/notme-x-bridge/<ucet>.env` a spusť `systemctl enable --now notme-x-bridge@<ucet>`.

### 6.5 LinkedIn DM, komentáře a pozvánky (`linkedin_cdp`)

Sleduje soukromé zprávy na LinkedInu a oznámení o komentářích pod příspěvky přes přihlášenou relaci Chrome DevTools Protocol (CDP) (doporučeno z rezidenční IP / přes reverzní SSH tunel na `127.0.0.1:9222`; může sdílet stejnou instanci Chrome jako `facebook_cdp`). Pokud LinkedIn zobrazí bezpečnostní výzvu nebo CAPTCHA, adaptér okamžitě skončí a nikdy se ji nepokouší obejít.

1. Spusť Chromium/Chrome na svém stroji s rezidenční IP s parametry `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, běžně se přihlas na LinkedIn a přesměruj port `9222` na svůj server přes SSH nebo WireGuard (`127.0.0.1:9222`).
2. Přidej účet do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "linkedin-personal"
    name: "LinkedIn"
    group: "personal"
    platform: "linkedin_cdp"
    tier: 2
    enabled: true
    handle: "tvuj-linkedin-slug"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Tvoje Jméno"
      auto_accept_connections: false
```

### 6.6 Nostr zmínky a NIP-04 DM (`nostr`)

Implementace v čistém Pythonu pro Schnorrovy podpisy BIP-340 a šifrování NIP-04 přes relay WebSockety (s NIP-51 `kind:10000` ztlumením vulgárních účtů):

1. Vlož `NOSTR_NSEC=nsec1...` do `/etc/notme-agent/env`.
2. Přidej účet do `/etc/notme-agent/config.yaml`:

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

### 6.7 Komentáře na WordPress blogu (`wordpress_comments`)

Sleduje schválené i čekající komentáře na tvém WordPress blogu, odpovídá čistě textově a označuje vulgární účty jako spam:

1. Ve WordPress administraci → Uživatelé → Profil vytvoř **Heslo aplikace (Application Password)**.
2. Vlož `WP_USER=...` a `WP_APP_PASSWORD=...` do `/etc/notme-agent/env`.
3. Přidej účet do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "blog-comments"
    name: "Komentáře na blogu"
    group: "personal"
    platform: "wordpress_comments"
    tier: 2
    enabled: true
    settings:
      mode: "rest_api"
      base_url: "https://example.com"
      wp_user_env: "WP_USER"
      wp_password_env: "WP_APP_PASSWORD"
      own_authors: ["Tvoje Jméno"]
```

### 6.8 Rozšíření na další messengery Tier 2 / Tier 1: Telegram (cloud chats), Discord, Bluesky atd.

Protože `matrix_meta` komunikuje standardním Matrix Client-Server API s tvým lokálním serverem Tuwunel, můžeš připojit jakýkoli další [mautrix](https://github.com/mautrix) bridge — například `mautrix-telegram` pro **Telegram (cloud chats)** nebo `mautrix-discord` pro **Discord** — úplně stejným postupem výhradně přes `localhost` (`allow_federation = false`).

**Nikdy nepřemosťuj Signal, SimpleX ani Threemu.** Patří do Tier 0 (Posvátné) a `notme-agent` je strukturálně odmítá.

---

## 7. Nastav urgentní Signal alerty a denní e-mailový přehled

### 7.1 Výhradně odchozí Signal alerty (krize a urgentní byznys)

Signal se **nikdy** nepoužívá k odpovídání třetím stranám — slouží jen k okamžitému upozornění *tebe*, když nastane krize, aktivní bezpečnostní incident nebo přepnutí LLM na zálohu:

1. Zaregistruj vyhrazené číslo bota pomocí [`signal-cli`](https://github.com/AsamK/signal-cli).
2. Nainstaluj wrapper vlastněný uživatelem `root` z `runtime/deploy/signal/notme-signal-alert.sh.example` do `/usr/local/bin/notme-signal-alert` (`chown root:root`, `chmod 0755`) a natvrdo do něj zapiš svůj `BOT_ACCOUNT` a jediného příjemce `OPERATOR_RECIPIENT`. Ani v případě kompromitace nemůže `notme-agent` napsat nikomu jinému.
3. Zapni `notifications.signal` v `/etc/notme-agent/config.yaml` a otestuj ho:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent test-signal
```

### 7.2 Denní e-mailový přehled (Digest)

Nastav `notifications.email` v `/etc/notme-agent/config.yaml` (`from_address`, `to_address`, `review_url: "https://example.com/socials"`). Nastav lokální Postfix (`127.0.0.1:25`) nebo SMTP přihlašovací údaje v `/etc/notme-agent/env`.

Otestuj denní přehled s jednorázovým přihlašovacím odkazem (magic link):

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent send-digest --force --magic-link
```

---

## 8. Nasaď zabezpečenou konzoli pro kontrolu (`/socials`), Passkeys a učení

Webová aplikace `/socials` naslouchá výhradně na `127.0.0.1:8742` a musí běžet za HTTPS reverzní proxy:

1. **Apache2:** Zkopíruj `runtime/deploy/apache/notme-socials.conf.example` do svého HTTPS bloku `<VirtualHost *:443>` a znovu načti Apache (`systemctl reload apache2`).
2. **Nginx:** Zkopíruj `runtime/deploy/nginx/notme-socials.conf.example` do svého HTTPS bloku `server` a znovu načti Nginx (`systemctl reload nginx`).
3. **Passkeys (WebAuthn / FIDO2):** Nastav `web.webauthn_rp_id` (např. `"example.com"`) a `web.webauthn_origins` (`["https://example.com"]`), přihlas se na `https://example.com/socials`, otevři **Passkeys** a zaregistruj svůj hardwarový klíč nebo biometrii telefonu.
4. **Denní kontrolní workflow a učení ze zpětné vazby:**
   - Každé ráno klikni na odkaz ve svém e-mailovém přehledu (nebo spusť `notme-agent magic-link --signal` a získej jednorázový odkaz na Signal).
   - Projdi eskalované obchodní poptávky, vlákna osobních zájmů a shadow návrhy.
   - Klikni na **Schválit a odeslat** (*Approve & Send*), uprav návrh nebo zadej pokyn v přirozeném jazyce (např. *„Poděkuj jim a nasměruj je na example.com/contact“*) se zaškrtnutou volbou **Naučit se pro příště** (*Learn for next time*). Agent odpověď okamžitě přegeneruje a vytvoří znovupoužitelné pravidlo v SQLite — deterministicky validované tak, aby naučená pravidla nikdy nemohla vypnout mantinely NOT ME.

---

## 9. Bezpečné spuštění: režim Shadow → režim Live a bezpečnostní checklist

### 9.1 Spusť všechny systemd služby

```bash
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.service /etc/systemd/system/
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.timer /etc/systemd/system/
systemctl daemon-reload

systemctl enable --now notme-web.service notme-worker.service
systemctl enable --now notme-digest.timer notme-kb-sync.timer notme-healthcheck.timer
```

Ověř, že vše funguje správně, pomocí jednoho zkušebního běhu a kontroly stavu:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent poll-once
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent status
```

### 9.2 Nejdřív režim Shadow (doporučeno: 3–7 dní)

V režimu `mode: "shadow"`:
- Z každého kanálu se stahují zprávy, třídí se, párují s tvou znalostní bází a připravují se návrhy odpovědí.
- Urgentní Signal alerty fungují už 24/7.
- **Nic se automaticky neodesílá ani neblokuje** — každý navrhovaný text a blokaci si zkontroluješ v `/socials` a doladíš tón i naučená pravidla.

Až budeš s kvalitou návrhů spokojený, přepni na **režim LIVE** přímo v hlavičce `/socials` nebo přes CLI:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent set-mode live
```

### 9.3 Bezpečnostní checklist před ostrým spuštěním

- [ ] `/etc/notme-agent/env` má oprávnění `chmod 600`, patří `root:notme-agent` a nikdy není uložený v Gitu.
- [ ] Všechny interní naslouchající služby (`127.0.0.1:8742`, `127.0.0.1:6167`, `127.0.0.1:29319`, `127.0.0.1:29320`, `127.0.0.1:9222`, `notme-x-bridge`) jsou vázány výhradně na `127.0.0.1` a ověřeny příkazem `ss -tlnp`.
- [ ] Tuwunel má `allow_federation = false` a `allow_registration = false`.
- [ ] Signal alerty běží přes wrapper `/usr/local/bin/notme-signal-alert` vlastněný uživatelem `root` s natvrdo zapsaným příjemcem.
- [ ] `/socials` je dostupné jen přes HTTPS s platným TLS a zapnutým TOTP 2FA nebo Passkeys.
- [ ] Před přechodem do ostrého provozu si přečti celou zprávu z bezpečnostního auditu v [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md).

**Když to není šifrované, nejsem to já.**
