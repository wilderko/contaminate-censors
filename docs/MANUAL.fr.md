# NOT ME — Manuel de migration et d'automatisation sociale (v0.2)

> **Si ce n'est pas chiffré, ce n'est pas moi.**

Ce manuel explique étape par étape comment migrer tes vraies conversations vers des messageries chiffrées de bout en bout et automatiser **chaque réseau social et chaque messagerie non chiffrée de bout en bout** à l'aide d'un agent IA déclaré — soit en 20 minutes sans aucune installation (Pack de prompts), soit en auto-hébergement complet 24h/24 et 7j/7 avec le **runtime NOT ME v0.2 (`notme-agent`)**.

- **Code source :** [github.com/wilderko/contaminate-censors](https://github.com/wilderko/contaminate-censors)
- **Standard et outils :** [notme.chat/#fr](https://notme.chat/#fr)
- **Manifeste :** [contaminatecensors.org/fr/](https://contaminatecensors.org/fr/)
- **Audit de sécurité :** [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md)

---

## 1. Comprendre les trois Tiers et les garanties de sécurité

Avant d'automatiser quoi que ce soit, classe chaque canal de communication que tu utilises conformément à `standard/tiers.json` :

| Tier | Nom | Canaux | Règle |
|---|---|---|---|
| **Tier 2** | **Lu** | Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM, ainsi que les commentaires publics sur les réseaux sociaux et les blogs | **Agent IA déclaré. Toujours.** |
| **Tier 1** | **Promis** | WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger (conversations personnelles ; les discussions de groupe relèvent du Tier 2), Viber, LINE, Wickr | **À toi de voir. Agent recommandé.** |
| **Tier 0** | **Sacré** | Signal, SimpleX, Threema | **Aucun agent, jamais. Uniquement des humains.** |

### Ce que `notme-agent` v0.2 applique en code déterministe

Toutes les règles de sécurité fondamentales s'exécutent en Python **en dehors du LLM**, si bien qu'elles tiennent quel que soit le modèle utilisé (y compris les modèles locaux non censurés) et même face à une injection de prompt hostile :

1. **Exclusion structurelle du Tier 0 (`never-tier-zero`) :** Aucun adaptateur de réponse n'existe pour Signal, SimpleX ou Threema. En configurer un échoue immédiatement au chargement de la configuration comme à l'exécution. Signal n'est autorisé *strictement* que pour des alertes sortantes vers ton propre compte personnel, via un wrapper appartenant à `root`.
2. **Texte uniquement (`no-media`) :** `OutboundTextOnly` (`extra="forbid"`) n'accepte qu'un seul champ `text`. Les images Markdown, les data URI et les pièces jointes sont supprimées ; Matrix envoie strictement `msgtype: "m.text"`.
3. **Déclaration obligatoire (`always-admit`) :** Le premier contact dans chaque fil de DM préfixe automatiquement la formule d'ouverture normative NOT ME (localisée en 8 langues) avec ton identifiant Signal. Les questions directes du type *« Tu es un bot ? »* contournent complètement le LLM et renvoient la déclaration normative exacte.
4. **Passage de relais en cas de crise (`crisis-escalation`) :** Des motifs multilingues de détresse ou d'urgence interrompent immédiatement l'automatisation et t'envoient une alerte Signal urgente.
5. **Défense contre l'injection de prompt et les fuites :** Tous les champs sociaux non fiables (nom de l'auteur, identifiant, publication parente, historique, texte du message) sont encapsulés dans des balises à nonce cryptographique aléatoire généré à chaque appel (`<untrusted_social_input nonce="...">`). Les filtres sortants bloquent les clés API, clés privées, IBAN, portefeuilles crypto, engagements contraignants ainsi que les domaines, adresses e-mail et numéros de téléphone hors liste autorisée.
6. **Aucun outil d'évasion :** Pas d'usurpation d'empreinte (fingerprint spoofing), pas de contournement de CAPTCHA, pas de bots furtifs. L'agent se déclare toujours ouvertement.

---

## 2. Étape 1 — Déplacer les vrais humains vers le Tier 0 et afficher ton badge

Commence par cela avant de lancer la moindre automatisation :

1. **Configure ta messagerie de Tier 0 :** Installe [Signal](https://signal.org/) (et éventuellement SimpleX ou Threema). Dans les paramètres de Signal, crée un **nom d'utilisateur** (p. ex. `@tonpseudo.01`) afin de ne jamais avoir à publier ton numéro de téléphone.
2. **Place ton badge NOT ME dans la bio de chaque profil de Tier 2 (et Tier 1) :**

```text
🤖 Pas chiffré = pas moi. Signal : @tonpseudo
```

Tu peux aussi le générer hors ligne sur [contaminatecensors.org/fr/#block-badge](https://contaminatecensors.org/fr/#block-badge).

3. **Publie un message épinglé clair** sur tes réseaux sociaux expliquant que désormais toutes les messageries non chiffrées et interactions sociales courantes sont gérées par un agent IA déclaré, et que quiconque souhaite parler à l'humain réel doit t'écrire sur Signal (avec les liens `https://contaminatecensors.org/fr/` et `https://notme.chat/#fr`).

---

## 3. Option A — Adoption en 20 minutes sans installation (Pack de prompts)

Si tu veux adopter le standard immédiatement sans faire tourner de serveur :

1. Ouvre le dossier [`promptpack/`](https://github.com/wilderko/contaminate-censors/tree/main/promptpack).
2. Copie `promptpack/persona.md` et remplace chaque espace réservé entre chevrons (`<NAME>`, `<SIGNAL>`, plus les formes fléchies du nom si ta langue en utilise). Décris ton ton, les sujets autorisés et tes limites strictes.
3. Ouvre une nouvelle conversation avec ton LLM préféré (Ollama en local, Venice E2EE, Gemini, Claude, ChatGPT) et colle dans cet ordre :
   1. Ton fichier `persona.md` rempli
   2. `promptpack/disclosure.md`
   3. `promptpack/operating-rules.md`
   4. `promptpack/escalation.md`
4. Colle les messages entrants du Tier 2 dans le modèle et recopie ses réponses déclarées en retour.

**Important :** En mode manuel, les règles de prompt sont plus faibles que du code — c'est *toi* la couche d'application et tu dois relire chaque réponse avant de l'envoyer. Pour une application déterministe et une automatisation 24h/24 et 7j/7, passe à l'**Option B** ci-dessous.

---

## 4. Option B — Automatisation complète auto-hébergée (`notme-agent` v0.2)

### 4.1 Prérequis

- Un VPS Linux ou un serveur domestique (Ubuntu 22.04/24.04 ou Debian 12+) avec systemd
- Python **3.11+** (`python3`, `python3-venv`, `git`)
- RAM : ~512 Mo–1 Go pour les canaux HTTP/API/Matrix ; 2 Go si tu attaches aussi une session Chrome CDP pour LinkedIn ou un profil Facebook personnel
- Un domaine avec HTTPS (p. ex. `https://example.com/socials`) pour la console de révision durcie
- Une clé API pour au moins un fournisseur de LLM : **Google Gemini** (`GEMINI_API_KEY`), **Venice E2EE** (`VENICE_E2EE_API_KEY`), toute API compatible OpenAI ou une instance **Ollama** locale (`http://127.0.0.1:11434/v1`)

### 4.2 Créer des utilisateurs système isolés et installer le runtime

Exécute ces commandes en tant que `root` sur ton serveur afin d'isoler les identifiants et l'état d'exécution selon le principe du moindre privilège :

```bash
# 1. Créer des utilisateurs système dédiés non privilégiés
useradd --system --no-create-home --shell /usr/sbin/nologin notme-agent
useradd --system --no-create-home --shell /usr/sbin/nologin notme-matrix
useradd --system --no-create-home --shell /usr/sbin/nologin notme-x-bridge

# 2. Créer les répertoires avec des permissions strictes
mkdir -p /opt/notme-agent /etc/notme-agent /var/lib/notme-agent
chown -R notme-agent:notme-agent /var/lib/notme-agent
chmod 750 /etc/notme-agent /var/lib/notme-agent

# 3. Cloner le dépôt et installer dans un environnement virtuel Python
git clone https://github.com/wilderko/contaminate-censors.git /opt/notme-agent/repo
python3 -m venv /opt/notme-agent/.venv
/opt/notme-agent/.venv/bin/pip install --upgrade pip
/opt/notme-agent/.venv/bin/pip install -e /opt/notme-agent/repo/runtime

# Optionnel : installer Playwright uniquement si tu veux automatiser LinkedIn ou un profil Facebook personnel via Chrome CDP
/opt/notme-agent/.venv/bin/pip install -e '/opt/notme-agent/repo/runtime[cdp]'
```

### 4.3 Générer les secrets et le fichier d'environnement

```bash
cp /opt/notme-agent/repo/runtime/config.example.yaml /etc/notme-agent/config.yaml
cp /opt/notme-agent/repo/runtime/.env.example /etc/notme-agent/env

# Générer le hash scrypt du mot de passe admin, la clé de session web 256 bits et le secret TOTP 2FA optionnel
/opt/notme-agent/.venv/bin/notme-agent init-secrets --totp
```

Colle les valeurs générées `NOTME_WEB_SECRET_KEY`, `NOTME_ADMIN_PASSWORD_HASH`, `NOTME_ADMIN_TOTP_SECRET` ainsi que ta clé LLM (p. ex. `GEMINI_API_KEY` ou `VENICE_E2EE_API_KEY`) dans `/etc/notme-agent/env`, puis verrouille les permissions :

```bash
chown root:notme-agent /etc/notme-agent/config.yaml /etc/notme-agent/env
chmod 640 /etc/notme-agent/config.yaml
chmod 600 /etc/notme-agent/env
```

---

## 5. Configurer la persona, les langues, les garde-fous et la base de connaissances

Modifie `/etc/notme-agent/config.yaml` :

1. **`runtime` :** Garde `mode: "shadow"` pendant la configuration ! Renseigne `standard_dir: "/opt/notme-agent/repo/standard"`, ton fuseau `timezone` (p. ex. `"Europe/Paris"` ou `"UTC"`), `poll_interval_seconds: 180` et les heures de silence optionnelles (`sleep_start_hour: 23`, `sleep_end_hour: 7`).
2. **`owner` :**
   - Renseigne `name`, `signal_handle` (`@tonpseudo.01`), `bio_context`, `voice_style`, `business_topics` et `interest_topics`.
   - Renseigne `name_forms` pour chaque langue que parle ton agent. Les langues à déclinaisons (**slovaque, tchèque, polonais**) requièrent `NAME`, `NAME_ACC` et `NAME_INS` afin que les phrases de déclaration soient grammaticalement exactes.
   - Configure `allowed_domains` (chaque domaine que l'agent est autorisé à citer dans ses réponses autonomes) et `allowed_contacts` (ton identifiant Signal et toute adresse e-mail publique que tu autorises).
   - `public_comment_disclosure_default: false` garde les réponses aux commentaires publics concises tout en déclarant de manière déterministe le statut IA + ton identifiant Signal à chaque premier contact par DM, à chaque question *« Tu es un bot ? »* et à chaque demande de contact direct. Passe-le à `true` si tu souhaites aussi une signature IA sur tous les commentaires publics.
3. **`llm` :** Configure `primary` (p. ex. `gemini` ou `openai_compat`) et les `fallbacks` optionnels (p. ex. Venice E2EE ou Ollama local). Si le fournisseur principal épuise son quota ou échoue, le routeur bascule automatiquement et t'envoie une alerte Signal.
4. **`knowledge_sources` :** Ajoute tes sites web, blogs, documentations ou infolettres pour que l'agent réponde avec précision aux FAQ à partir de tes propres sources vérifiées (indexées en local dans SQLite FTS5 avec classement par fraîcheur et protection complète contre les attaques SSRF) :

```yaml
knowledge_sources:
  - id: "main-site"
    name: "Site principal"
    domain_tag: "business"
    kind: "wordpress_api"   # wordpress_api | sitemap | rss_feed | html_link_archive | web_pages | markdown_dir
    base_url: "https://example.com"
    max_items: 250
    priority_topics:
      - "services, tarifs, FAQ, documentation"
```

Lance l'indexation initiale de la base de connaissances :

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent index-kb
```

---

## 6. Connecter chaque réseau social et messagerie non chiffrée de bout en bout

Ajoute uniquement les comptes que tu utilises sous `accounts:` dans `/etc/notme-agent/config.yaml` et définis `enabled: true` pour chaque canal configuré.

### 6.1 Pages Facebook et commentaires Instagram Business (`facebook_page`, `instagram`)

Utilise l'API Meta Graph v20.0 pour surveiller les commentaires et réponses imbriquées, envoyer des réponses texte uniquement et masquer/bloquer les comptes abusifs. L'API Meta Graph ne prend en charge que les **Pages Facebook** — pour un profil Facebook personnel, utilise `facebook_cdp` dans la section 6.2 ci-dessous.

1. Obtiens un **Page Access Token** de longue durée (permissions : `pages_read_engagement`, `pages_manage_engagement`, `instagram_basic`, `instagram_manage_comments`) depuis Meta for Developers, ou réutilise des jetons issus d'une base PostgreSQL Postiz existante via `postiz_integration_id` (avec un rôle de base de données en lecture seule à privilèges minimaux).
2. Stocke les jetons dans `/etc/notme-agent/env` (`FB_PAGE_ACCESS_TOKEN=...`, `IG_ACCESS_TOKEN=...`).
3. Configure-les dans `/etc/notme-agent/config.yaml` :

```yaml
  - id: "fb-page"
    name: "Ma page Facebook"
    group: "business"
    platform: "facebook_page"
    tier: 2
    enabled: true
    handle: "mapage"
    settings:
      access_token_env: "FB_PAGE_ACCESS_TOKEN"
      page_id: "123456789012345"

  - id: "ig-business"
    name: "Mon Instagram"
    group: "business"
    platform: "instagram"
    tier: 2
    enabled: true
    handle: "monpseudo"
    settings:
      access_token_env: "IG_ACCESS_TOKEN"
      ig_user_id: "17841400000000000"
```

### 6.2 Commentaires sur un profil Facebook personnel (`facebook_cdp`)

L'API Meta Graph ne prend pas en charge les profils Facebook personnels. `facebook_cdp` réutilise une session Chrome DevTools Protocol (CDP) authentifiée (recommandée via une IP résidentielle / un tunnel SSH inversé vers `127.0.0.1:9222` — elle peut partager exactement la même instance Chrome que `linkedin_cdp`) pour surveiller les notifications de commentaires sur tes publications via `facebook.com/notifications/`, lire l'historique complet du fil, envoyer des réponses texte uniquement (`OutboundTextOnly`) et masquer les commentaires abusifs. Si Facebook affiche une page de connexion, un contrôle de sécurité ou un CAPTCHA, l'adaptateur s'interrompt immédiatement et ne tente jamais de le contourner.

1. Lance Chromium/Chrome sur ta machine résidentielle avec `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, connecte-toi normalement à Facebook et redirige le port `9222` vers ton serveur via SSH ou WireGuard (`127.0.0.1:9222`).
2. Ajoute le compte dans `/etc/notme-agent/config.yaml` :

```yaml
  - id: "fb-profile"
    name: "Profil Facebook personnel"
    group: "personal"
    platform: "facebook_cdp"
    tier: 2
    enabled: true
    handle: "yourhandle"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Ton Nom"
      owner_names: ["Ton Nom"]
      profile_handle: "yourhandle"
      # Optionnel : détecté automatiquement via le cookie Facebook c_user si laissé vide
      owner_uid: ""
      max_notification_posts: 8
      max_comments_per_post: 20
      max_comment_age_hours: 24
      reply_to_nested_peer_replies: false
```

### 6.3 Instagram DM et Facebook Messenger (`matrix_meta` via Tuwunel local + `mautrix-meta`)

Pour automatiser les messages privés sur Instagram (Tier 2) et Facebook Messenger (Tier 1 personnel / Tier 2 discussions de groupe) **sans rien exposer sur Internet**, fais tourner un serveur Matrix exclusivement local écrit en Rust (**Tuwunel**) lié uniquement à `127.0.0.1:6167` avec la fédération et l'inscription ouverte désactivées, accompagné de [mautrix-meta](https://github.com/mautrix/meta) :

1. Télécharge les binaires `tuwunel` et `mautrix-meta` dans `/opt/notme-matrix/` (crée une seconde copie ou un lien symbolique `mautrix-instagram` pour Instagram DM).
2. Crée `/etc/notme-matrix/tuwunel.toml` à partir de `runtime/deploy/matrix/tuwunel.toml.example` (`address = ["127.0.0.1"]`, `port = [6167]`, `allow_federation = false`, `allow_registration = false`).
3. Génère deux configurations de pont (bridge) et leurs enregistrements appservice :
   - `/etc/notme-matrix/mautrix-meta.yaml` (`mode: messenger`, en écoute sur `127.0.0.1:29319`)
   - `/etc/notme-matrix/mautrix-instagram.yaml` (`mode: instagram`, en écoute sur `127.0.0.1:29320`)
4. Installe et démarre les unités systemd fournies dans `runtime/deploy/systemd/` :
   - `notme-tuwunel.service`
   - `notme-mautrix-meta.service`
   - `notme-mautrix-instagram.service`
5. Enregistre un seul utilisateur bot Matrix local (p. ex. `@notme_bot:notme.local`), enregistre son jeton d'accès sous `MATRIX_ACCESS_TOKEN` dans `/etc/notme-agent/env`, puis connecte-toi aux ponts via un tunnel SSH (`ssh -L 6167:127.0.0.1:6167 ton-serveur`) avec n'importe quel client Matrix local (envoie `login` à `@metabot:notme.local` et `@instagrambot:notme.local`).
6. Ajoute les comptes dans `/etc/notme-agent/config.yaml` :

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
      owner_names: ["Ton Nom"]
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
      owner_names: ["Ton Nom"]
      bridge_bot_prefix: "@metabot:"
```

### 6.4 Mentions, réponses et DM X / Twitter (`x_cookie_api` + `notme-x-bridge` optionnel)

Utilise une API de session HTTP légère sans navigateur (~20 Mo de RAM, latence <400 ms — aucun plantage de Chromium) :

1. Connecte-toi à `x.com` dans ton navigateur et relève tes cookies de session `auth_token` et `ct0` (ou exporte un fichier JSON de cookies Playwright).
2. Place `X_AUTH_TOKEN=...` et `X_CT0=...` dans `/etc/notme-agent/env`.
3. Ajoute le compte dans `/etc/notme-agent/config.yaml` :

```yaml
  - id: "x-personal"
    name: "X (@tonpseudo)"
    group: "personal"
    platform: "x_cookie_api"
    tier: 2
    enabled: true
    handle: "tonpseudo"
    char_limit: 280   # ou 4000 / 25000 si tu as X Premium
    settings:
      auth_token_env: "X_AUTH_TOKEN"
      ct0_env: "X_CT0"
```

4. **Pont de publication optionnel (`notme-x-bridge`) :** Si tu souhaites également un pont HTTP local (compatible SocialCrabs/Postiz) pour publier des messages, des réponses, des médias ou maintenir la session active sur plusieurs comptes X, copie `runtime/deploy/systemd/notme-x-bridge@.service`, crée `/etc/notme-x-bridge/<account>.env` et lance `systemctl enable --now notme-x-bridge@<account>`.

### 6.5 DM, commentaires et invitations LinkedIn (`linkedin_cdp`)

Surveille les messages privés LinkedIn et les notifications de commentaires via une session Chrome DevTools Protocol (CDP) authentifiée (recommandée via une IP résidentielle / un tunnel SSH inversé vers `127.0.0.1:9222` ; peut partager la même instance Chrome que `facebook_cdp`). Si LinkedIn affiche un contrôle de sécurité ou un CAPTCHA, l'adaptateur s'interrompt immédiatement et ne tente jamais de le contourner.

1. Lance Chromium/Chrome sur ta machine résidentielle avec `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, connecte-toi normalement à LinkedIn et redirige le port `9222` vers ton serveur via SSH ou WireGuard (`127.0.0.1:9222`).
2. Ajoute le compte dans `/etc/notme-agent/config.yaml` :

```yaml
  - id: "linkedin-personal"
    name: "LinkedIn"
    group: "personal"
    platform: "linkedin_cdp"
    tier: 2
    enabled: true
    handle: "ton-slug-linkedin"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Ton Nom"
      auto_accept_connections: false
```

### 6.6 Mentions Nostr et DM NIP-04 (`nostr`)

Signature Schnorr BIP-340 et chiffrement NIP-04 en Python pur via les WebSockets de relais (avec mise en sourdine NIP-51 `kind:10000` pour les comptes abusifs) :

1. Place `NOSTR_NSEC=nsec1...` dans `/etc/notme-agent/env`.
2. Ajoute le compte dans `/etc/notme-agent/config.yaml` :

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

### 6.7 Commentaires de blog WordPress (`wordpress_comments`)

Surveille les commentaires approuvés et en attente sur ton blog WordPress, répond en texte uniquement et marque les comptes abusifs comme indésirables :

1. Dans l'administration WordPress → Utilisateurs → Profil, crée un **Mot de passe d'application (Application Password)**.
2. Place `WP_USER=...` et `WP_APP_PASSWORD=...` dans `/etc/notme-agent/env`.
3. Ajoute le compte dans `/etc/notme-agent/config.yaml` :

```yaml
  - id: "blog-comments"
    name: "Commentaires du blog"
    group: "personal"
    platform: "wordpress_comments"
    tier: 2
    enabled: true
    settings:
      mode: "rest_api"
      base_url: "https://example.com"
      wp_user_env: "WP_USER"
      wp_password_env: "WP_APP_PASSWORD"
      own_authors: ["Ton Nom"]
```

### 6.8 Extension à d'autres messageries Tier 2 / Tier 1 : Telegram (cloud chats), Discord, Bluesky, etc.

Comme `matrix_meta` utilise l'API Client-Server standard de Matrix vers ton serveur Tuwunel local, tu peux raccorder n'importe quel autre pont [mautrix](https://github.com/mautrix) — tel que `mautrix-telegram` pour **Telegram (cloud chats)** ou `mautrix-discord` pour **Discord** — en suivant exactement le même modèle strictement local (`allow_federation = false`).

**Ne raccorde jamais Signal, SimpleX ou Threema.** Ils appartiennent au Tier 0 (Sacré) et sont structurellement rejetés par `notme-agent`.

---

## 7. Configurer les alertes Signal urgentes et le résumé e-mail quotidien

### 7.1 Alertes Signal strictement sortantes (crises et urgences professionnelles)

Signal n'est **jamais** utilisé pour répondre à des tiers — uniquement pour t'alerter *toi* immédiatement lorsqu'une crise, un incident de sécurité actif ou un basculement de secours LLM survient :

1. Enregistre un numéro de bot dédié avec [`signal-cli`](https://github.com/AsamK/signal-cli).
2. Installe le wrapper appartenant à `root` depuis `runtime/deploy/signal/notme-signal-alert.sh.example` vers `/usr/local/bin/notme-signal-alert` (`chown root:root`, `chmod 0755`) et inscris-y en dur ton `BOT_ACCOUNT` ainsi que ton unique `OPERATOR_RECIPIENT`. Même si `notme-agent` venait à être compromis, il ne pourrait écrire à personne d'autre.
3. Active `notifications.signal` dans `/etc/notme-agent/config.yaml` et teste-le :

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent test-signal
```

### 7.2 Résumé e-mail quotidien

Configure `notifications.email` dans `/etc/notme-agent/config.yaml` (`from_address`, `to_address`, `review_url: "https://example.com/socials"`). Configure un Postfix local (`127.0.0.1:25`) ou des identifiants SMTP dans `/etc/notme-agent/env`.

Teste le résumé quotidien avec un lien magique de connexion à usage unique :

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent send-digest --force --magic-link
```

---

## 8. Déployer la console de révision durcie (`/socials`), les Passkeys et l'apprentissage

L'application web `/socials` écoute strictement sur `127.0.0.1:8742` et doit être servie derrière un proxy inverse HTTPS :

1. **Apache2 :** Copie `runtime/deploy/apache/notme-socials.conf.example` dans ton bloc HTTPS `<VirtualHost *:443>` et recharge Apache (`systemctl reload apache2`).
2. **Nginx :** Copie `runtime/deploy/nginx/notme-socials.conf.example` dans ton bloc HTTPS `server` et recharge Nginx (`systemctl reload nginx`).
3. **Passkeys (WebAuthn / FIDO2) :** Définis `web.webauthn_rp_id` (p. ex. `"example.com"`) et `web.webauthn_origins` (`["https://example.com"]`), connecte-toi sur `https://example.com/socials`, ouvre **Passkeys** et enregistre ta clé matérielle ou la biométrie de ton téléphone.
4. **Flux de révision quotidien et apprentissage par retour :**
   - Chaque matin, clique sur le lien de ton résumé e-mail (ou exécute `notme-agent magic-link --signal` pour recevoir un lien à usage unique sur Signal).
   - Passe en revue les demandes professionnelles remontées, les fils d'intérêt personnel et les brouillons du mode shadow.
   - Clique sur **Approuver et envoyer**, modifie le brouillon ou saisis une instruction en langage naturel (p. ex. *« Remercie-le et renvoie vers example.com/contact »*) en cochant **Retenir pour la prochaine fois**. L'agent regénère immédiatement la réponse et en extrait une règle SQLite réutilisable — validée de façon déterministe afin que les règles apprises ne puissent jamais désactiver les garde-fous NOT ME.

---

## 9. Déploiement sécurisé : Mode Shadow → Mode Live et liste de contrôle de durcissement

### 9.1 Démarrer tous les services systemd

```bash
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.service /etc/systemd/system/
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.timer /etc/systemd/system/
systemctl daemon-reload

systemctl enable --now notme-web.service notme-worker.service
systemctl enable --now notme-digest.timer notme-kb-sync.timer notme-healthcheck.timer
```

Vérifie que tout fonctionne sainement par un premier passage et un contrôle d'état :

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent poll-once
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent status
```

### 9.2 Mode Shadow d'abord (recommandé : 3 à 7 jours)

En `mode: "shadow"` :
- Chaque canal est relevé, trié, confronté à ta base de connaissances et préparé en brouillon.
- Les alertes Signal urgentes fonctionnent déjà 24h/24 et 7j/7.
- **Rien n'est envoyé ni bloqué automatiquement** — tu inspectes chaque réponse et chaque blocage proposé dans `/socials` et tu affines ton ton ainsi que les règles apprises.

Lorsque la qualité des brouillons te convient, passe en **mode LIVE** directement depuis l'en-tête de `/socials` ou via la ligne de commande :

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent set-mode live
```

### 9.3 Liste de contrôle de durcissement de la sécurité

- [ ] `/etc/notme-agent/env` est en `chmod 600`, appartient à `root:notme-agent` et n'est jamais versionné dans Git.
- [ ] Tous les ports d'écoute internes (`127.0.0.1:8742`, `127.0.0.1:6167`, `127.0.0.1:29319`, `127.0.0.1:29320`, `127.0.0.1:9222`, `notme-x-bridge`) sont strictement liés à `127.0.0.1` et vérifiés avec `ss -tlnp`.
- [ ] Tuwunel a `allow_federation = false` et `allow_registration = false`.
- [ ] Les alertes Signal passent par le wrapper `/usr/local/bin/notme-signal-alert` appartenant à `root`, avec un destinataire codé en dur.
- [ ] `/socials` n'est accessible qu'en HTTPS avec un certificat TLS valide, et la 2FA TOTP ou les Passkeys sont activés.
- [ ] Lis l'intégralité du rapport d'audit dans [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md) avant de passer en production.

**Si ce n'est pas chiffré, ce n'est pas moi.**
