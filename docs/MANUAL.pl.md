# NOT ME — Podręcznik migracji i automatyzacji mediów społecznościowych (v0.2)

> **Jeśli to nie jest zaszyfrowane, to nie ja.**

Ten podręcznik wyjaśnia krok po kroku, jak przenieść prawdziwe rozmowy do komunikatorów z szyfrowaniem end-to-end i zautomatyzować **każdą sieć społecznościową oraz czat bez szyfrowania end-to-end** za pomocą zadeklarowanego agenta AI — albo w 20 minut bez żadnej instalacji (pakiet promptów), albo w pełni samodzielnie 24/7 na własnym serwerze ze środowiskiem uruchomieniowym **NOT ME v0.2 (`notme-agent`)**.

- **Kod źródłowy:** [github.com/wilderko/contaminate-censors](https://github.com/wilderko/contaminate-censors)
- **Standard i narzędzia:** [notme.chat/#pl](https://notme.chat/#pl)
- **Manifest:** [contaminatecensors.org/pl/](https://contaminatecensors.org/pl/)
- **Audyt bezpieczeństwa:** [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md)

---

## 1. Zrozum trzy Tiery i gwarancje bezpieczeństwa

Zanim cokolwiek zautomatyzujesz, przyporządkuj każdy używany kanał komunikacji według `standard/tiers.json`:

| Tier | Nazwa | Kanały | Zasada |
|---|---|---|---|
| **Tier 2** | **Czytane** | Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM oraz publiczne komentarze w mediach społecznościowych i na blogach | **Zadeklarowany agent AI. Zawsze.** |
| **Tier 1** | **Obiecane** | WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger (rozmowy prywatne; czaty grupowe należą do Tier 2), Viber, LINE, Wickr | **Twoja decyzja. Standard radzi agenta.** |
| **Tier 0** | **Święte** | Signal, SimpleX, Threema | **Tu agent nie wchodzi. Nigdy. Tylko ludzie.** |

### Co `notme-agent` v0.2 wymusza deterministycznie w kodzie

Wszystkie podstawowe reguły bezpieczeństwa działają w Pythonie **poza modelem LLM**, więc obowiązują niezależnie od wybranego modelu (włącznie z nieocenzurowanymi modelami lokalnymi) i działają nawet w obliczu wrogich ataków typu prompt injection:

1. **Strukturalne wykluczenie Tier 0 (`never-tier-zero`):** Dla Signala, SimpleXa i Threemy nie istnieje żaden adapter do odpowiadania. Próba skonfigurowania któregokolwiek z nich natychmiast kończy się błędem podczas wczytywania konfiguracji i działania programu. Signal jest dozwolony *wyłącznie* jako jednokierunkowy alert wychodzący na twoje własne konto przez wrapper należący do użytkownika `root`.
2. **Tylko tekst (`no-media`):** `OutboundTextOnly` (`extra="forbid"`) przyjmuje wyłącznie pojedyncze pole `text`. Obrazy Markdown, adresy data URI oraz załączniki są usuwane; Matrix wysyła wyłącznie `msgtype: "m.text"`.
3. **Obowiązkowa deklaracja (`always-admit`):** Przy pierwszym kontakcie w każdym wątku DM wiadomość jest automatycznie poprzedzana normatywnym wstępem NOT ME (zlokalizowanym w 8 językach) z twoim nickiem na Signalu. Bezpośrednie pytania w stylu *„Czy jesteś botem?”* całkowicie omijają LLM i zwracają dokładną, normatywną odpowiedź.
4. **Przekazanie w sytuacji kryzysowej (`crisis-escalation`):** Wielojęzyczne wzorce wykrywające kryzys lub nagły wypadek natychmiast wstrzymują automatyzację i wysyłają do ciebie pilny alert na Signala.
5. **Obrona przed prompt injection i wyciekiem danych:** Wszystkie niezaufane pola z mediów społecznościowych (nazwa autora, nick/handle, treść wpisu nadrzędnego, historia, treść wiadomości) są zamykane w losowych kryptograficznych znacznikach nonce generowanych przy każdym wywołaniu (`<untrusted_social_input nonce="...">`). Filtry wyjściowe blokują klucze API, klucze prywatne, numery IBAN, portfele kryptowalutowe, wiążące zobowiązania oraz domeny, adresy e-mail i numery telefonów spoza listy dozwolonych.
6. **Brak narzędzi do maskowania:** Żadnego fałszowania odcisku przeglądarki (fingerprint spoofing), żadnego omijania CAPTCHA, żadnych ukrytych botów. Agent zawsze otwarcie deklaruje swoją tożsamość.

---

## 2. Krok 1 — Przenieś prawdziwych ludzi na Tier 0 i wrzuć swoją plakietkę

Zrób to najpierw, zanim uruchomisz jakąkolwiek automatyzację:

1. **Skonfiguruj komunikator z Tier 0:** Zainstaluj [Signal](https://signal.org/) (a opcjonalnie także SimpleX lub Threemę). W ustawieniach Signala utwórz **Nazwę użytkownika (Username)** (np. `@twojnick.01`), dzięki czemu nigdy nie będziesz musiał upubliczniać swojego numeru telefonu.
2. **Umieść plakietkę NOT ME w bio na każdym profilu z Tier 2 (i Tier 1):**

```text
🤖 Niezaszyfrowane = nie ja. Signal: @twojnick
```

Możesz ją także wygenerować offline na stronie [contaminatecensors.org/pl/#block-badge](https://contaminatecensors.org/pl/#block-badge).

3. **Opublikuj jeden wyraźny przypięty wpis** w swoich mediach społecznościowych z informacją, że od teraz wszystkie niezaszyfrowane czaty i rutynowe interakcje obsługuje zadeklarowany agent AI, a każdy, kto chce porozmawiać z prawdziwym człowiekiem, powinien napisać do ciebie na Signalu (z linkami `https://contaminatecensors.org/pl/` i `https://notme.chat/#pl`).

---

## 3. Opcja A — Wdrożenie w 20 minut bez instalacji (pakiet promptów)

Jeśli chcesz przyjąć standard od razu, bez uruchamiania serwera:

1. Otwórz katalog [`promptpack/`](https://github.com/wilderko/contaminate-censors/tree/main/promptpack).
2. Skopiuj `promptpack/persona.md` i zastąp wszystkie symbole zastępcze w nawiasach ostrokątnych. Język polski odmienia imiona przez przypadki, dlatego uzupełnij wszystkie trzy formy imienia — `<NAME>` (kto? np. `Anna`), `<NAME_ACC>` (kogo? np. `Annę`) i `<NAME_INS>` (z kim? np. `Anną`, według `standard/disclosure.json`) — oraz `<SIGNAL>` (np. `@twojnick.01`). Opisz swój ton, dozwolone tematy i twarde granice.
3. Otwórz nowy czat w wybranym modelu LLM (lokalna Ollama, Venice E2EE, Gemini, Claude, ChatGPT) i wklej pliki w tej kolejności:
   1. Twój uzupełniony `persona.md`
   2. `promptpack/disclosure.md`
   3. `promptpack/operating-rules.md`
   4. `promptpack/escalation.md`
4. Wklejaj do modelu przychodzące wiadomości z Tier 2, a jego zadeklarowane odpowiedzi wklejaj z powrotem do rozmów.

**Ważne:** W trybie ręcznym reguły w promptach są słabsze niż kod — warstwą egzekwującą jesteś *ty* i musisz przeczytać każdą odpowiedź przed jej wysłaniem. Jeśli potrzebujesz deterministycznej ochrony i automatyzacji 24/7, przejdź do **Opcji B** poniżej.

---

## 4. Opcja B — Pełna automatyzacja na własnym serwerze (`notme-agent` v0.2)

### 4.1 Wymagania wstępne

- Serwer Linux VPS lub serwer domowy (Ubuntu 22.04/24.04 albo Debian 12+) z systemd
- Python **3.11+** (`python3`, `python3-venv`, `git`)
- RAM: ok. 512 MB–1 GB dla kanałów HTTP/API/Matrix; 2 GB, jeśli podłączysz również sesję Chrome CDP dla LinkedIna lub osobistego profilu na Facebooku
- Domena z HTTPS (np. `https://example.com/socials`) dla zabezpieczonej konsoli przeglądu
- Klucz API dla co najmniej jednego dostawcy LLM: **Google Gemini** (`GEMINI_API_KEY`), **Venice E2EE** (`VENICE_E2EE_API_KEY`), dowolnego API zgodnego z OpenAI lub lokalnej instancji **Ollama** (`http://127.0.0.1:11434/v1`)

### 4.2 Utwórz odizolowanych użytkowników systemowych i zainstaluj runtime

Uruchom poniższe polecenia jako `root` na swoim serwerze, aby odizolować dane uwierzytelniające i stan runtime zgodnie z zasadą najmniejszych uprawnień:

```bash
# 1. Utwórz dedykowanych nieuprzywilejowanych użytkowników systemowych
useradd --system --no-create-home --shell /usr/sbin/nologin notme-agent
useradd --system --no-create-home --shell /usr/sbin/nologin notme-matrix
useradd --system --no-create-home --shell /usr/sbin/nologin notme-x-bridge

# 2. Utwórz katalogi z restrykcyjnymi uprawnieniami
mkdir -p /opt/notme-agent /etc/notme-agent /var/lib/notme-agent
chown -R notme-agent:notme-agent /var/lib/notme-agent
chmod 750 /etc/notme-agent /var/lib/notme-agent

# 3. Sklonuj repozytorium i zainstaluj w środowisku wirtualnym Pythona
git clone https://github.com/wilderko/contaminate-censors.git /opt/notme-agent/repo
python3 -m venv /opt/notme-agent/.venv
/opt/notme-agent/.venv/bin/pip install --upgrade pip
/opt/notme-agent/.venv/bin/pip install -e /opt/notme-agent/repo/runtime

# Opcjonalnie: zainstaluj Playwright tylko wtedy, gdy chcesz automatyzować LinkedIna lub osobisty profil na Facebooku przez Chrome CDP
/opt/notme-agent/.venv/bin/pip install -e '/opt/notme-agent/repo/runtime[cdp]'
```

### 4.3 Wygeneruj sekrety i plik zmiennych środowiskowych

```bash
cp /opt/notme-agent/repo/runtime/config.example.yaml /etc/notme-agent/config.yaml
cp /opt/notme-agent/repo/runtime/.env.example /etc/notme-agent/env

# Wygeneruj skrót scrypt hasła administratora, 256-bitowy klucz sesji webowej i opcjonalny sekret TOTP 2FA
/opt/notme-agent/.venv/bin/notme-agent init-secrets --totp
```

Wklej wygenerowane `NOTME_WEB_SECRET_KEY`, `NOTME_ADMIN_PASSWORD_HASH`, `NOTME_ADMIN_TOTP_SECRET` oraz swój klucz LLM (np. `GEMINI_API_KEY` lub `VENICE_E2EE_API_KEY`) do pliku `/etc/notme-agent/env`, a następnie zablokuj uprawnienia:

```bash
chown root:notme-agent /etc/notme-agent/config.yaml /etc/notme-agent/env
chmod 640 /etc/notme-agent/config.yaml
chmod 600 /etc/notme-agent/env
```

---

## 5. Skonfiguruj personę, języki, zabezpieczenia i bazę wiedzy

Edytuj plik `/etc/notme-agent/config.yaml`:

1. **`runtime`:** Na czas konfiguracji pozostaw `mode: "shadow"`! Ustaw `standard_dir: "/opt/notme-agent/repo/standard"`, swoją strefę czasową `timezone` (np. `"Europe/Warsaw"` lub `"UTC"`), `poll_interval_seconds: 180` oraz opcjonalną ciszę nocną (`sleep_start_hour: 23`, `sleep_end_hour: 7`).
2. **`owner`:**
   - Wypełnij `name`, `signal_handle` (`@twojnick.01`), `bio_context`, `voice_style`, `business_topics` oraz `interest_topics`.
   - Uzupełnij `name_forms` dla każdego języka, którym posługuje się agent. Języki fleksyjne — w tym **polski** (a także czeski i słowacki) — odmieniają imiona przez przypadki i wymagają podania wszystkich trzech form: `NAME`, `NAME_ACC` oraz `NAME_INS` (np. `Anna`, `Annę`, `Anną`, według `standard/disclosure.json`), aby zdania deklaracji były poprawne gramatycznie.
   - Ustaw `allowed_domains` (wszystkie domeny, na które agent może powoływać się w autonomicznych odpowiedziach) oraz `allowed_contacts` (twój nick na Signalu i każdy publiczny adres e-mail, na który zezwalasz).
   - `public_comment_disclosure_default: false` utrzymuje zwięzłość odpowiedzi w publicznych komentarzach, przy jednoczesnym deterministycznym ujawnianiu statusu AI i twojego identyfikatora Signal przy każdym pierwszym kontakcie w DM, każdym pytaniu *„Czy jesteś botem?”* oraz każdej prośbie o bezpośredni kontakt. Ustaw `true`, jeśli chcesz dodawać podpis AI także pod wszystkimi publicznymi komentarzami.
3. **`llm`:** Skonfiguruj `primary` (np. `gemini` lub `openai_compat`) oraz opcjonalne `fallbacks` (np. Venice E2EE albo lokalną Ollamę). Jeśli główny dostawca wyczerpie limit lub zawiedzie, router automatycznie przełączy się na zapasowego i wyśle ci alert na Signala.
4. **`knowledge_sources`:** Dodaj swoje strony internetowe, blogi, dokumentację lub newslettery, aby agent dokładnie odpowiadał na częste pytania na podstawie twoich zweryfikowanych źródeł (indeksowanych w lokalnym SQLite FTS5 z premiowaniem świeżości i pełną ochroną przed SSRF):

```yaml
knowledge_sources:
  - id: "main-site"
    name: "Strona główna"
    domain_tag: "business"
    kind: "wordpress_api"   # wordpress_api | sitemap | rss_feed | html_link_archive | web_pages | markdown_dir
    base_url: "https://example.com"
    max_items: 250
    priority_topics:
      - "usługi, cennik, FAQ, dokumentacja"
```

Uruchom początkowe indeksowanie bazy wiedzy:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent index-kb
```

---

## 6. Podłącz każdą sieć społecznościową i czat bez szyfrowania E2EE

Pod sekcją `accounts:` w `/etc/notme-agent/config.yaml` dodaj wyłącznie konta, z których korzystasz, i ustaw `enabled: true` dla każdego skonfigurowanego kanału.

### 6.1 Strony na Facebooku i komentarze Instagram Business (`facebook_page`, `instagram`)

Wykorzystuje Meta Graph API v20.0 do monitorowania komentarzy oraz zagnieżdżonych odpowiedzi, wysyłania odpowiedzi wyłącznie tekstowych i ukrywania/blokowania obraźliwych kont. Meta Graph API obsługuje **tylko Strony na Facebooku** — dla osobistego profilu na Facebooku użyj `facebook_cdp` w sekcji 6.2 poniżej.

1. Uzyskaj długoterminowy **Page Access Token** (uprawnienia: `pages_read_engagement`, `pages_manage_engagement`, `instagram_basic`, `instagram_manage_comments`) w Meta for Developers albo wykorzystaj tokeny z istniejącej bazy PostgreSQL Postiz przez `postiz_integration_id` (z rolą bazodanową tylko do odczytu o minimalnych uprawnieniach).
2. Zapisz tokeny w `/etc/notme-agent/env` (`FB_PAGE_ACCESS_TOKEN=...`, `IG_ACCESS_TOKEN=...`).
3. Skonfiguruj w `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-page"
    name: "Moja strona na Facebooku"
    group: "business"
    platform: "facebook_page"
    tier: 2
    enabled: true
    handle: "mojastrona"
    settings:
      access_token_env: "FB_PAGE_ACCESS_TOKEN"
      page_id: "123456789012345"

  - id: "ig-business"
    name: "Mój Instagram"
    group: "business"
    platform: "instagram"
    tier: 2
    enabled: true
    handle: "twojnick"
    settings:
      access_token_env: "IG_ACCESS_TOKEN"
      ig_user_id: "17841400000000000"
```

### 6.2 Komentarze na osobistym profilu na Facebooku (`facebook_cdp`)

Meta Graph API nie obsługuje osobistych profili na Facebooku. `facebook_cdp` wykorzystuje uwierzytelnioną sesję Chrome DevTools Protocol (CDP) (zalecane z rezydencjalnego adresu IP / przez odwrotny tunel SSH na `127.0.0.1:9222` — może współdzielić dokładnie tę samą instancję Chrome co `linkedin_cdp`) do monitorowania powiadomień o komentarzach pod Twoimi wpisami na profilu przez `facebook.com/notifications/`, odczytywania pełnego kontekstu wątku, wysyłania odpowiedzi wyłącznie tekstowych (`OutboundTextOnly`) i ukrywania obraźliwych komentarzy. Jeśli Facebook wyświetli ekran logowania, kontrolę bezpieczeństwa lub CAPTCHA, adapter natychmiast przerywa działanie i nigdy nie próbuje ich omijać.

1. Uruchom Chromium/Chrome na swoim komputerze z rezydencjalnym IP z flagami `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, zaloguj się normalnie na Facebooka i przekieruj port `9222` na swój serwer przez SSH lub WireGuard (`127.0.0.1:9222`).
2. Dodaj konto do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-profile"
    name: "Osobisty profil Facebook"
    group: "personal"
    platform: "facebook_cdp"
    tier: 2
    enabled: true
    handle: "yourhandle"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Twoje Imię"
      owner_names: ["Twoje Imię"]
      profile_handle: "yourhandle"
      # Opcjonalnie: jeśli pozostanie puste, zostanie odczytane automatycznie z cookie c_user Facebooka
      owner_uid: ""
      max_notification_posts: 8
      max_comments_per_post: 20
      max_comment_age_hours: 24
      reply_to_nested_peer_replies: false
```

### 6.3 Instagram DM i Facebook Messenger (`matrix_meta` przez lokalny Tuwunel + `mautrix-meta`)

Aby zautomatyzować prywatne wiadomości na Instagramie (Tier 2) i Facebook Messengerze (Tier 1 rozmowy prywatne / Tier 2 czaty grupowe) **bez wystawiania czegokolwiek do internetu**, uruchom wyłącznie lokalny serwer Matrix w języku Rust (**Tuwunel**) nasłuchujący wyłącznie na `127.0.0.1:6167` z wyłączoną federacją i otwartą rejestracją, wraz z [mautrix-meta](https://github.com/mautrix/meta):

1. Pobierz pliki binarne `tuwunel` oraz `mautrix-meta` do `/opt/notme-matrix/` (utwórz drugą kopię lub dowiązanie symboliczne `mautrix-instagram` dla Instagram DM).
2. Utwórz `/etc/notme-matrix/tuwunel.toml` na podstawie `runtime/deploy/matrix/tuwunel.toml.example` (`address = ["127.0.0.1"]`, `port = [6167]`, `allow_federation = false`, `allow_registration = false`).
3. Wygeneruj dwie konfiguracje mostków (bridge) oraz ich rejestracje appservice:
   - `/etc/notme-matrix/mautrix-meta.yaml` (`mode: messenger`, nasłuchujący na `127.0.0.1:29319`)
   - `/etc/notme-matrix/mautrix-instagram.yaml` (`mode: instagram`, nasłuchujący na `127.0.0.1:29320`)
4. Zainstaluj i uruchom jednostki systemd z `runtime/deploy/systemd/`:
   - `notme-tuwunel.service`
   - `notme-mautrix-meta.service`
   - `notme-mautrix-instagram.service`
5. Zarejestruj jednego lokalnego bota Matrix (np. `@notme_bot:notme.local`), zapisz jego token dostępu jako `MATRIX_ACCESS_TOKEN` w `/etc/notme-agent/env`, a następnie zaloguj się do mostków przez tunel SSH (`ssh -L 6167:127.0.0.1:6167 twoj-serwer`) przy użyciu dowolnego lokalnego klienta Matrix (wyślij `login` do `@metabot:notme.local` oraz `@instagrambot:notme.local`).
6. Dodaj konta w `/etc/notme-agent/config.yaml`:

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
      owner_names: ["Twoje Imię"]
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
      owner_names: ["Twoje Imię"]
      bridge_bot_prefix: "@metabot:"
```

### 6.4 Wzmianki, odpowiedzi i DM na X / Twitterze (`x_cookie_api` + opcjonalny `notme-x-bridge`)

Korzysta z lekkiego, bezprzeglądarkowego sesyjnego API HTTP (~20 MB RAM, opóźnienie <400 ms — zero awarii Chromium):

1. Zaloguj się na `x.com` w swojej przeglądarce i odczytaj pliki cookie sesji `auth_token` oraz `ct0` (lub wyeksportuj plik JSON z ciasteczkami Playwright).
2. Wpisz `X_AUTH_TOKEN=...` i `X_CT0=...` do `/etc/notme-agent/env`.
3. Dodaj konto do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "x-personal"
    name: "X (@twojnick)"
    group: "personal"
    platform: "x_cookie_api"
    tier: 2
    enabled: true
    handle: "twojnick"
    char_limit: 280   # lub 4000 / 25000, jeśli masz X Premium
    settings:
      auth_token_env: "X_AUTH_TOKEN"
      ct0_env: "X_CT0"
```

4. **Opcjonalny mostek publikujący (`notme-x-bridge`):** Jeśli potrzebujesz również lokalnego mostka HTTP (zgodnego z SocialCrabs/Postiz) do publikowania wpisów, odpowiedzi, mediów lub podtrzymywania sesji na wielu kontach X, skopiuj `runtime/deploy/systemd/notme-x-bridge@.service`, utwórz `/etc/notme-x-bridge/<konto>.env` i uruchom `systemctl enable --now notme-x-bridge@<konto>`.

### 6.5 Wiadomości prywatne, komentarze i zaproszenia na LinkedInie (`linkedin_cdp`)

Monitoruje wiadomości prywatne i powiadomienia o komentarzach pod wpisami na LinkedInie przez uwierzytelnioną sesję Chrome DevTools Protocol (CDP) (zalecane z rezydencjalnego adresu IP / przez odwrotny tunel SSH na `127.0.0.1:9222`; może współdzielić tę samą instancję Chrome co `facebook_cdp`). Jeśli LinkedIn wyświetli weryfikację bezpieczeństwa lub CAPTCHA, adapter natychmiast przerywa działanie i nigdy nie próbuje jej omijać.

1. Uruchom Chromium/Chrome na swoim komputerze z rezydencjalnym IP z flagami `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, zaloguj się normalnie na LinkedIna i przekieruj port `9222` na swój serwer przez SSH lub WireGuard (`127.0.0.1:9222`).
2. Dodaj konto do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "linkedin-personal"
    name: "LinkedIn"
    group: "personal"
    platform: "linkedin_cdp"
    tier: 2
    enabled: true
    handle: "twoj-slug-linkedin"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Twoje Imię"
      auto_accept_connections: false
```

### 6.6 Wzmianki i DM NIP-04 w Nostr (`nostr`)

Napisana w czystym Pythonie implementacja podpisów Schnorra BIP-340 i szyfrowania NIP-04 przez WebSockety przekaźników (z wyciszaniem obraźliwych kont przez NIP-51 `kind:10000`):

1. Wpisz `NOSTR_NSEC=nsec1...` do `/etc/notme-agent/env`.
2. Dodaj konto do `/etc/notme-agent/config.yaml`:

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

### 6.7 Komentarze na blogu WordPress (`wordpress_comments`)

Monitoruje zatwierdzone i oczekujące komentarze na twoim blogu WordPress, odpowiada wyłącznie tekstem i oznacza obraźliwe konta jako spam:

1. W panelu WordPress Admin → Użytkownicy → Profil utwórz **Hasło aplikacji (Application Password)**.
2. Wpisz `WP_USER=...` oraz `WP_APP_PASSWORD=...` do `/etc/notme-agent/env`.
3. Dodaj konto do `/etc/notme-agent/config.yaml`:

```yaml
  - id: "blog-comments"
    name: "Komentarze na blogu"
    group: "personal"
    platform: "wordpress_comments"
    tier: 2
    enabled: true
    settings:
      mode: "rest_api"
      base_url: "https://example.com"
      wp_user_env: "WP_USER"
      wp_password_env: "WP_APP_PASSWORD"
      own_authors: ["Twoje Imię"]
```

### 6.8 Rozszerzenie na inne komunikatory Tier 2 / Tier 1: Telegram (cloud chats), Discord, Bluesky itd.

Ponieważ `matrix_meta` komunikuje się ze standardowym Matrix Client-Server API na twoim lokalnym serwerze Tuwunel, możesz podłączyć dowolny inny mostek [mautrix](https://github.com/mautrix) — taki jak `mautrix-telegram` dla **Telegram (cloud chats)** lub `mautrix-discord` dla **Discord** — według dokładnie tego samego wzorca wyłącznie na `localhost` (`allow_federation = false`).

**Nigdy nie twórz mostków dla Signala, SimpleXa ani Threemy.** Należą do Tier 0 (Święte) i są strukturalnie odrzucane przez `notme-agent`.

---

## 7. Skonfiguruj pilne alerty na Signalu i codzienny skrót e-mail

### 7.1 Wyłącznie wychodzące alerty na Signalu (kryzys i pilne sprawy biznesowe)

Signal **nigdy** nie służy do odpisywania osobom trzecim — służy wyłącznie do natychmiastowego alarmowania *ciebie*, gdy pojawi się kryzys, aktywny incydent bezpieczeństwa lub przełączenie awaryjne LLM:

1. Zarejestruj dedykowany numer bota za pomocą [`signal-cli`](https://github.com/AsamK/signal-cli).
2. Zainstaluj należący do `root` wrapper z `runtime/deploy/signal/notme-signal-alert.sh.example` w `/usr/local/bin/notme-signal-alert` (`chown root:root`, `chmod 0755`) i wpisz na sztywno swój `BOT_ACCOUNT` oraz jednego odbiorcę `OPERATOR_RECIPIENT`. Nawet w razie przejęcia `notme-agent` nie może wysłać wiadomości do nikogo innego.
3. Włącz `notifications.signal` w `/etc/notme-agent/config.yaml` i przetestuj wysyłkę:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent test-signal
```

### 7.2 Codzienny skrót e-mail (Digest)

Skonfiguruj `notifications.email` w `/etc/notme-agent/config.yaml` (`from_address`, `to_address`, `review_url: "https://example.com/socials"`). Skonfiguruj lokalnego Postfixa (`127.0.0.1:25`) lub dane uwierzytelniające SMTP w `/etc/notme-agent/env`.

Przetestuj codzienny skrót z jednorazowym linkiem logowania (magic link):

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent send-digest --force --magic-link
```

---

## 8. Wdróż zabezpieczoną konsolę przeglądu (`/socials`), Passkeys i uczenie się

Aplikacja webowa `/socials` nasłuchuje wyłącznie na `127.0.0.1:8742` i musi być udostępniana za odwrotnym proxy HTTPS:

1. **Apache2:** Skopiuj `runtime/deploy/apache/notme-socials.conf.example` do swojego bloku HTTPS `<VirtualHost *:443>` i przeładuj Apache (`systemctl reload apache2`).
2. **Nginx:** Skopiuj `runtime/deploy/nginx/notme-socials.conf.example` do swojego bloku HTTPS `server` i przeładuj Nginx (`systemctl reload nginx`).
3. **Passkeys (WebAuthn / FIDO2):** Ustaw `web.webauthn_rp_id` (np. `"example.com"`) oraz `web.webauthn_origins` (`["https://example.com"]`), zaloguj się na `https://example.com/socials`, otwórz **Passkeys** i zarejestruj swój klucz sprzętowy lub biometrię telefonu.
4. **Codzienny przegląd i uczenie się z informacji zwrotnej:**
   - Każdego ranka kliknij link w codziennym skrócie e-mail (lub uruchom `notme-agent magic-link --signal`, aby otrzymać jednorazowy link na Signalu).
   - Przejrzyj eskalowane zapytania biznesowe, wątki dotyczące zainteresowań osobistych oraz szkice z trybu shadow.
   - Kliknij **Zatwierdź i wyślij** (*Approve & Send*), edytuj szkic lub wpisz polecenie w języku naturalnym (np. *„Podziękuj i odeślij na example.com/contact”*) z zaznaczoną opcją **Zapamiętaj na przyszłość** (*Learn for next time*). Agent natychmiast wygeneruje odpowiedź na nowo i wyodrębni regułę wielokrotnego użytku w SQLite — deterministycznie walidowaną tak, aby wyuczone reguły nigdy nie mogły wyłączyć zabezpieczeń NOT ME.

---

## 9. Bezpieczne wdrożenie: tryb Shadow → tryb Live i lista kontrolna zabezpieczeń

### 9.1 Uruchom wszystkie usługi systemd

```bash
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.service /etc/systemd/system/
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.timer /etc/systemd/system/
systemctl daemon-reload

systemctl enable --now notme-web.service notme-worker.service
systemctl enable --now notme-digest.timer notme-kb-sync.timer notme-healthcheck.timer
```

Sprawdź, czy wszystko działa poprawnie, wykonując pojedynczy cykl próbny i sprawdzając status:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent poll-once
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent status
```

### 9.2 Najpierw tryb Shadow (zalecane: 3–7 dni)

W trybie `mode: "shadow"`:
- Każdy kanał jest odpytywany, klasyfikowany, dopasowywany do twojej bazy wiedzy, a odpowiedzi są przygotowywane jako szkice.
- Pilne alerty na Signalu działają już 24/7.
- **Nic nie jest automatycznie wysyłane ani blokowane** — przeglądasz każdą proponowaną odpowiedź i blokadę w `/socials`, dopracowując ton i wyuczone reguły.

Gdy będziesz zadowolony z jakości szkiców, przełącz system na **tryb LIVE** bezpośrednio w nagłówku `/socials` lub z wiersza poleceń:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent set-mode live
```

### 9.3 Lista kontrolna wzmocnienia zabezpieczeń

- [ ] Plik `/etc/notme-agent/env` ma uprawnienia `chmod 600`, należy do `root:notme-agent` i nigdy nie trafia do repozytorium Git.
- [ ] Wszystkie wewnętrzne usługi nasłuchujące (`127.0.0.1:8742`, `127.0.0.1:6167`, `127.0.0.1:29319`, `127.0.0.1:29320`, `127.0.0.1:9222`, `notme-x-bridge`) są przypięte wyłącznie do `127.0.0.1` i zweryfikowane poleceniem `ss -tlnp`.
- [ ] Tuwunel ma ustawione `allow_federation = false` oraz `allow_registration = false`.
- [ ] Alerty na Signalu działają przez należący do `root` wrapper `/usr/local/bin/notme-signal-alert` z wpisanym na sztywno odbiorcą.
- [ ] Panel `/socials` jest dostępny wyłącznie przez HTTPS z ważnym certyfikatem TLS oraz włączonym TOTP 2FA lub Passkeys.
- [ ] Przed przejściem w tryb Live przeczytaj pełny raport z audytu w [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md).

**Jeśli to nie jest zaszyfrowane, to nie ja.**
