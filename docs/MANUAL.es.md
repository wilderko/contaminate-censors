# NOT ME — Manual de migración y automatización de redes sociales (v0.2)

> **Si no está cifrado, no soy yo.**

Este manual explica paso a paso cómo migrar tus conversaciones reales a aplicaciones de mensajería cifradas de extremo a extremo y automatizar **todas las redes sociales y chats sin cifrado de extremo a extremo** mediante un agente de IA declarado — ya sea en 20 minutos sin instalación (Prompt Pack) o totalmente autoalojado 24/7 con el **runtime de NOT ME v0.2 (`notme-agent`)**.

- **Código fuente:** [github.com/wilderko/contaminate-censors](https://github.com/wilderko/contaminate-censors)
- **Estándar y herramientas:** [notme.chat/#es](https://notme.chat/#es)
- **Manifiesto:** [contaminatecensors.org/es/](https://contaminatecensors.org/es/)
- **Auditoría de seguridad:** [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md)

---

## 1. Comprende los tres niveles (Tiers) y las garantías de seguridad

Antes de automatizar nada, clasifica cada canal de comunicación que utilizas según `standard/tiers.json`:

| Nivel | Nombre | Canales | Regla |
|---|---|---|---|
| **Tier 2** | **Leído** | Instagram DM, TikTok DM, Telegram (cloud chats), Snapchat, X DM, LinkedIn, Reddit DM, Discord, Bluesky DM, Mastodon DM, además de comentarios públicos en redes sociales y blogs | **Agente de IA declarado. Siempre.** |
| **Tier 1** | **Prometido** | WhatsApp, Google Messages (RCS), iMessage, Facebook Messenger (chats personales; los chats grupales son Tier 2), Viber, LINE, Wickr | **Tú decides. El estándar recomienda un agente.** |
| **Tier 0** | **Sagrado** | Signal, SimpleX, Threema | **Sin agente, nunca. Solo personas.** |

### Qué aplica `notme-agent` v0.2 mediante código determinista

Todas las reglas esenciales de seguridad se ejecutan en Python **fuera del LLM**, por lo que se mantienen independientemente del modelo que utilices (incluidos los modelos locales sin censura) e incluso frente a ataques hostiles de inyección de prompts:

1. **Exclusión estructural del Tier 0 (`never-tier-zero`):** No existe ningún adaptador de respuesta para Signal, SimpleX ni Threema. Configurar cualquiera de ellos falla de inmediato tanto al cargar la configuración como en tiempo de ejecución. Signal solo se permite *estrictamente* como alerta unidireccional de salida hacia tu propia cuenta personal mediante un wrapper propiedad de `root`.
2. **Solo texto (`no-media`):** `OutboundTextOnly` (`extra="forbid"`) acepta un único campo `text`. Las imágenes en Markdown, las data URIs y los archivos adjuntos se eliminan; Matrix envía estrictamente `msgtype: "m.text"`.
3. **Declaración obligatoria (`always-admit`):** El primer contacto en cada hilo de mensajes directos antepone la apertura normativa de NOT ME (traducida a 8 idiomas) con tu usuario de Signal. Las preguntas directas del tipo *«¿eres un bot?»* omiten el LLM por completo y devuelven la admisión normativa exacta.
4. **Traspaso en caso de crisis (`crisis-escalation`):** Los patrones multilingües de angustia o emergencia detienen la automatización de inmediato y te envían una alerta urgente por Signal.
5. **Defensa contra inyección de prompts y filtraciones:** Todos los campos sociales no confiables (nombre del autor, identificador, publicación padre, historial, texto del mensaje) se envuelven en etiquetas con un nonce criptográfico aleatorio por llamada (`<untrusted_social_input nonce="...">`). Los filtros de salida bloquean claves API, claves privadas, números IBAN, carteras cripto, compromisos vinculantes y dominios/correos/teléfonos que no estén en tu lista blanca.
6. **Sin kit de evasión:** Sin suplantación de huellas digitales (fingerprints), sin elusión de CAPTCHA, sin bots encubiertos. El agente siempre se declara abiertamente.

---

## 2. Paso 1 — Lleva a las personas reales al Tier 0 y publica tu distintivo

Haz esto primero, antes de iniciar cualquier automatización:

1. **Configura tu mensajero de Tier 0:** Instala [Signal](https://signal.org/) (y opcionalmente SimpleX o Threema). En los Ajustes de Signal, crea un **Nombre de usuario (Username)** (p. ej. `@tuusuario.01`) para no tener que publicar nunca tu número de teléfono.
2. **Coloca tu distintivo NOT ME en la biografía de cada perfil de Tier 2 (y Tier 1):**

```text
🤖 Sin cifrar = no soy yo. Signal: @tuusuario
```

También puedes generarlo sin conexión en [contaminatecensors.org/es/#block-badge](https://contaminatecensors.org/es/#block-badge).

3. **Publica una entrada fijada clara** en todas tus redes sociales explicando que a partir de ahora todos los chats sin cifrar y las interacciones sociales rutinarias los gestiona un agente de IA declarado, y que cualquiera que quiera hablar con la persona real debe escribirte por Signal (enlazando `https://contaminatecensors.org/es/` y `https://notme.chat/#es`).

---

## 3. Opción A — Adopción en 20 minutos sin instalación (Prompt Pack)

Si quieres adoptar el estándar de inmediato sin administrar un servidor:

1. Abre la carpeta [`promptpack/`](https://github.com/wilderko/contaminate-censors/tree/main/promptpack).
2. Copia `promptpack/persona.md` y sustituye todos los marcadores entre paréntesis angulares (`<NAME>`, `<SIGNAL>`, además de las formas flexionadas del nombre si tu idioma las utiliza). Describe tu tono, los temas permitidos y tus límites estrictos.
3. Abre un chat nuevo en tu LLM preferido (Ollama local, Venice E2EE, Gemini, Claude, ChatGPT) y pega en este orden:
   1. Tu `persona.md` rellenado
   2. `promptpack/disclosure.md`
   3. `promptpack/operating-rules.md`
   4. `promptpack/escalation.md`
4. Pega los mensajes entrantes de Tier 2 en el modelo y copia sus respuestas declaradas de vuelta.

**Importante:** En modo manual, las reglas basadas en prompts son más débiles que el código — *tú* eres la capa de control y debes leer cada respuesta antes de enviarla. Para una aplicación determinista y automatización 24/7, continúa con la **Opción B** a continuación.

---

## 4. Opción B — Automatización completa autoalojada (`notme-agent` v0.2)

### 4.1 Requisitos previos

- Un VPS Linux o servidor doméstico (Ubuntu 22.04/24.04 o Debian 12+) con systemd
- Python **3.11+** (`python3`, `python3-venv`, `git`)
- RAM: ~512 MB–1 GB para canales HTTP/API/Matrix; 2 GB si además conectas una sesión Chrome CDP para LinkedIn o un perfil personal de Facebook
- Un dominio con HTTPS (p. ej. `https://example.com/socials`) para la consola de revisión endurecida
- Una clave API de al menos un proveedor de LLM: **Google Gemini** (`GEMINI_API_KEY`), **Venice E2EE** (`VENICE_E2EE_API_KEY`), cualquier API compatible con OpenAI o una instancia local de **Ollama** (`http://127.0.0.1:11434/v1`)

### 4.2 Crea usuarios de sistema aislados e instala el runtime

Ejecuta como `root` en tu servidor para mantener las credenciales y el estado del runtime aislados bajo el principio de mínimo privilegio:

```bash
# 1. Crear usuarios de sistema dedicados sin privilegios
useradd --system --no-create-home --shell /usr/sbin/nologin notme-agent
useradd --system --no-create-home --shell /usr/sbin/nologin notme-matrix
useradd --system --no-create-home --shell /usr/sbin/nologin notme-x-bridge

# 2. Crear directorios con permisos estrictos
mkdir -p /opt/notme-agent /etc/notme-agent /var/lib/notme-agent
chown -R notme-agent:notme-agent /var/lib/notme-agent
chmod 750 /etc/notme-agent /var/lib/notme-agent

# 3. Clonar el repositorio e instalar en un entorno virtual de Python
git clone https://github.com/wilderko/contaminate-censors.git /opt/notme-agent/repo
python3 -m venv /opt/notme-agent/.venv
/opt/notme-agent/.venv/bin/pip install --upgrade pip
/opt/notme-agent/.venv/bin/pip install -e /opt/notme-agent/repo/runtime

# Opcional: instala Playwright solo si quieres automatizar LinkedIn o un perfil personal de Facebook mediante Chrome CDP
/opt/notme-agent/.venv/bin/pip install -e '/opt/notme-agent/repo/runtime[cdp]'
```

### 4.3 Genera los secretos y el archivo de entorno

```bash
cp /opt/notme-agent/repo/runtime/config.example.yaml /etc/notme-agent/config.yaml
cp /opt/notme-agent/repo/runtime/.env.example /etc/notme-agent/env

# Generar hash scrypt de contraseña de administrador, clave de sesión web de 256 bits y secreto TOTP 2FA opcional
/opt/notme-agent/.venv/bin/notme-agent init-secrets --totp
```

Pega los valores generados `NOTME_WEB_SECRET_KEY`, `NOTME_ADMIN_PASSWORD_HASH`, `NOTME_ADMIN_TOTP_SECRET` y tu clave de LLM (p. ej. `GEMINI_API_KEY` o `VENICE_E2EE_API_KEY`) en `/etc/notme-agent/env`, y bloquea los permisos:

```bash
chown root:notme-agent /etc/notme-agent/config.yaml /etc/notme-agent/env
chmod 640 /etc/notme-agent/config.yaml
chmod 600 /etc/notme-agent/env
```

---

## 5. Configura persona, idiomas, reglas de seguridad y base de conocimiento

Edita `/etc/notme-agent/config.yaml`:

1. **`runtime`:** ¡Mantén `mode: "shadow"` durante la configuración! Define `standard_dir: "/opt/notme-agent/repo/standard"`, tu `timezone` (p. ej. `"Europe/Madrid"` o `"UTC"`), `poll_interval_seconds: 180` y horas de descanso opcionales (`sleep_start_hour: 23`, `sleep_end_hour: 7`).
2. **`owner`:**
   - Rellena `name`, `signal_handle` (`@tuusuario.01`), `bio_context`, `voice_style`, `business_topics` e `interest_topics`.
   - Rellena `name_forms` para cada idioma que hable tu agente. Los idiomas con declinación (**eslovaco, checo, polaco**) requieren `NAME`, `NAME_ACC` y `NAME_INS` para que las frases de declaración sean gramaticalmente correctas.
   - Configura `allowed_domains` (cada dominio que el agente tiene permiso de citar en respuestas autónomas) y `allowed_contacts` (tu usuario de Signal y cualquier correo público que permitas).
   - `public_comment_disclosure_default: false` mantiene concisas las respuestas a comentarios públicos, declarando igualmente de forma determinista el carácter de IA + tu ID de Signal en cada primer contacto por DM, en cada pregunta del tipo *«¿eres un bot?»* y en cada solicitud de contacto directo. Ponlo en `true` si quieres una firma de IA también en todos los comentarios públicos.
3. **`llm`:** Configura `primary` (p. ej. `gemini` u `openai_compat`) y `fallbacks` opcionales (p. ej. Venice E2EE u Ollama local). Si el proveedor principal agota su cuota o falla, el enrutador cambia automáticamente al respaldo y te envía una alerta por Signal.
4. **`knowledge_sources`:** Añade tus sitios web, blogs, documentación o boletines para que el agente responda preguntas frecuentes con precisión a partir de tus propias fuentes verificadas (indexadas localmente en SQLite FTS5 con clasificación por actualidad y protección completa frente a SSRF):

```yaml
knowledge_sources:
  - id: "main-site"
    name: "Sitio web principal"
    domain_tag: "business"
    kind: "wordpress_api"   # wordpress_api | sitemap | rss_feed | html_link_archive | web_pages | markdown_dir
    base_url: "https://example.com"
    max_items: 250
    priority_topics:
      - "servicios, precios, preguntas frecuentes, documentación"
```

Ejecuta la indexación inicial de la base de conocimiento:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent index-kb
```

---

## 6. Conecta todas las redes sociales y chats sin cifrado E2EE

Añade solo las cuentas que utilices bajo `accounts:` en `/etc/notme-agent/config.yaml` y establece `enabled: true` en cada canal configurado.

### 6.1 Páginas de Facebook y comentarios de Instagram Business (`facebook_page`, `instagram`)

Utiliza Meta Graph API v20.0 para supervisar comentarios y respuestas anidadas, enviar respuestas solo de texto y ocultar/bloquear cuentas abusivas. Meta Graph API solo admite **Páginas de Facebook** — para un perfil personal de Facebook, usa `facebook_cdp` en la sección 6.2 más abajo.

1. Obtén un **Page Access Token** de larga duración (permisos: `pages_read_engagement`, `pages_manage_engagement`, `instagram_basic`, `instagram_manage_comments`) desde Meta for Developers, o reutiliza los tokens de una base de datos PostgreSQL de Postiz existente mediante `postiz_integration_id` (usando un rol de base de datos de solo lectura con mínimo privilegio).
2. Guarda los tokens en `/etc/notme-agent/env` (`FB_PAGE_ACCESS_TOKEN=...`, `IG_ACCESS_TOKEN=...`).
3. Configúralo en `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-page"
    name: "Mi página de Facebook"
    group: "business"
    platform: "facebook_page"
    tier: 2
    enabled: true
    handle: "mipagina"
    settings:
      access_token_env: "FB_PAGE_ACCESS_TOKEN"
      page_id: "123456789012345"

  - id: "ig-business"
    name: "Mi Instagram"
    group: "business"
    platform: "instagram"
    tier: 2
    enabled: true
    handle: "miusuario"
    settings:
      access_token_env: "IG_ACCESS_TOKEN"
      ig_user_id: "17841400000000000"
```

### 6.2 Comentarios en perfil personal de Facebook (`facebook_cdp`)

Meta Graph API no admite perfiles personales de Facebook. `facebook_cdp` reutiliza una sesión autenticada de Chrome DevTools Protocol (CDP) (recomendado a través de una IP residencial / túnel inverso SSH hacia `127.0.0.1:9222` — puede compartir exactamente la misma instancia de Chrome que `linkedin_cdp`) para supervisar notificaciones de comentarios en tus publicaciones mediante `facebook.com/notifications/`, leer el contexto completo del hilo, enviar respuestas solo de texto (`OutboundTextOnly`) y ocultar comentarios abusivos. Si Facebook muestra una página de inicio de sesión, un control de seguridad o un CAPTCHA, el adaptador aborta de inmediato y nunca intenta eludirlo.

1. Inicia Chromium/Chrome en tu equipo residencial con `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, inicia sesión en Facebook con normalidad y reenvía el puerto `9222` a tu servidor mediante SSH o WireGuard (`127.0.0.1:9222`).
2. Añade la cuenta en `/etc/notme-agent/config.yaml`:

```yaml
  - id: "fb-profile"
    name: "Perfil personal de Facebook"
    group: "personal"
    platform: "facebook_cdp"
    tier: 2
    enabled: true
    handle: "yourhandle"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Tu Nombre"
      owner_names: ["Tu Nombre"]
      profile_handle: "yourhandle"
      # Opcional: si se deja vacío, se detecta automáticamente desde la cookie c_user de Facebook
      owner_uid: ""
      max_notification_posts: 8
      max_comments_per_post: 20
      max_comment_age_hours: 24
      reply_to_nested_peer_replies: false
```

### 6.3 Instagram DM y Facebook Messenger (`matrix_meta` mediante Tuwunel local + `mautrix-meta`)

Para automatizar los mensajes directos privados en Instagram (Tier 2) y Facebook Messenger (Tier 1 chats personales / Tier 2 chats grupales) **sin exponer nada a internet**, ejecuta un servidor local exclusivo de Matrix en Rust (**Tuwunel**) vinculado únicamente a `127.0.0.1:6167` con la federación y el registro abierto deshabilitados, junto con [mautrix-meta](https://github.com/mautrix/meta):

1. Descarga los binarios `tuwunel` y `mautrix-meta` en `/opt/notme-matrix/` (crea una segunda copia o enlace simbólico `mautrix-instagram` para Instagram DM).
2. Crea `/etc/notme-matrix/tuwunel.toml` a partir de `runtime/deploy/matrix/tuwunel.toml.example` (`address = ["127.0.0.1"]`, `port = [6167]`, `allow_federation = false`, `allow_registration = false`).
3. Genera dos configuraciones de bridge y sus registros de appservice:
   - `/etc/notme-matrix/mautrix-meta.yaml` (`mode: messenger`, escuchando en `127.0.0.1:29319`)
   - `/etc/notme-matrix/mautrix-instagram.yaml` (`mode: instagram`, escuchando en `127.0.0.1:29320`)
4. Instala e inicia las unidades de systemd desde `runtime/deploy/systemd/`:
   - `notme-tuwunel.service`
   - `notme-mautrix-meta.service`
   - `notme-mautrix-instagram.service`
5. Registra un único usuario bot local de Matrix (p. ej. `@notme_bot:notme.local`), guarda su token de acceso como `MATRIX_ACCESS_TOKEN` en `/etc/notme-agent/env` e inicia sesión en los bridges a través de un túnel SSH (`ssh -L 6167:127.0.0.1:6167 tu-servidor`) usando cualquier cliente local de Matrix (envía `login` a `@metabot:notme.local` y `@instagrambot:notme.local`).
6. Añade las cuentas en `/etc/notme-agent/config.yaml`:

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
      owner_names: ["Tu Nombre"]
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
      owner_names: ["Tu Nombre"]
      bridge_bot_prefix: "@metabot:"
```

### 6.4 Menciones, respuestas y DMs en X / Twitter (`x_cookie_api` + `notme-x-bridge` opcional)

Utiliza una API ligera de sesión HTTP sin navegador (~20 MB de RAM, latencia <400 ms — cero cierres inesperados de Chromium):

1. Inicia sesión en `x.com` en tu navegador y lee tus cookies de sesión `auth_token` y `ct0` (o exporta un archivo JSON de cookies de Playwright).
2. Añade `X_AUTH_TOKEN=...` y `X_CT0=...` en `/etc/notme-agent/env`.
3. Añade la cuenta en `/etc/notme-agent/config.yaml`:

```yaml
  - id: "x-personal"
    name: "X (@tuusuario)"
    group: "personal"
    platform: "x_cookie_api"
    tier: 2
    enabled: true
    handle: "tuusuario"
    char_limit: 280   # o 4000 / 25000 si tienes X Premium
    settings:
      auth_token_env: "X_AUTH_TOKEN"
      ct0_env: "X_CT0"
```

4. **Bridge de publicación opcional (`notme-x-bridge`):** Si además quieres un bridge HTTP local (compatible con SocialCrabs/Postiz) para publicar entradas, respuestas, multimedia o mantener la sesión activa en varias cuentas de X, copia `runtime/deploy/systemd/notme-x-bridge@.service`, crea `/etc/notme-x-bridge/<cuenta>.env` y ejecuta `systemctl enable --now notme-x-bridge@<cuenta>`.

### 6.5 Mensajes directos, comentarios e invitaciones de LinkedIn (`linkedin_cdp`)

Supervisa los mensajes privados de LinkedIn y las notificaciones de comentarios en publicaciones mediante una sesión autenticada de Chrome DevTools Protocol (CDP) (recomendado a través de una IP residencial / túnel inverso SSH hacia `127.0.0.1:9222`; puede compartir la misma instancia de Chrome que `facebook_cdp`). Si LinkedIn muestra un desafío de seguridad o un CAPTCHA, el adaptador aborta de inmediato y nunca intenta eludirlo.

1. Inicia Chromium/Chrome en tu equipo residencial con `--remote-debugging-port=9222 --remote-debugging-address=127.0.0.1`, inicia sesión en LinkedIn con normalidad y reenvía el puerto `9222` a tu servidor mediante SSH o WireGuard (`127.0.0.1:9222`).
2. Añade la cuenta en `/etc/notme-agent/config.yaml`:

```yaml
  - id: "linkedin-personal"
    name: "LinkedIn"
    group: "personal"
    platform: "linkedin_cdp"
    tier: 2
    enabled: true
    handle: "tu-slug-de-linkedin"
    settings:
      cdp_url: "http://127.0.0.1:9222"
      owner_name: "Tu Nombre"
      auto_accept_connections: false
```

### 6.6 Menciones en Nostr y DMs NIP-04 (`nostr`)

Firma Schnorr BIP-340 en Python puro y cifrado NIP-04 sobre WebSockets de relays (con silenciamiento NIP-51 `kind:10000` para cuentas abusivas):

1. Añade `NOSTR_NSEC=nsec1...` en `/etc/notme-agent/env`.
2. Añade la cuenta en `/etc/notme-agent/config.yaml`:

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

### 6.7 Comentarios en blogs de WordPress (`wordpress_comments`)

Supervisa los comentarios aprobados y pendientes en tu blog de WordPress, responde únicamente en texto y marca como spam las cuentas abusivas:

1. En WordPress Admin → Usuarios → Perfil, crea una **Contraseña de aplicación (Application Password)**.
2. Añade `WP_USER=...` y `WP_APP_PASSWORD=...` en `/etc/notme-agent/env`.
3. Añade la cuenta en `/etc/notme-agent/config.yaml`:

```yaml
  - id: "blog-comments"
    name: "Comentarios del blog"
    group: "personal"
    platform: "wordpress_comments"
    tier: 2
    enabled: true
    settings:
      mode: "rest_api"
      base_url: "https://example.com"
      wp_user_env: "WP_USER"
      wp_password_env: "WP_APP_PASSWORD"
      own_authors: ["Tu Nombre"]
```

### 6.8 Ampliar a otras plataformas de mensajería de Tier 2 / Tier 1: Telegram (cloud chats), Discord, Bluesky, etc.

Como `matrix_meta` utiliza la API estándar Matrix Client-Server frente a tu servidor Tuwunel local, puedes conectar cualquier otro bridge de [mautrix](https://github.com/mautrix) — como `mautrix-telegram` para **Telegram (cloud chats)** o `mautrix-discord` para **Discord** — siguiendo exactamente el mismo patrón solo local (`allow_federation = false`).

**Nunca hagas puente con Signal, SimpleX ni Threema.** Son de Tier 0 (Sagrado) y `notme-agent` los rechaza estructuralmente.

---

## 7. Configura alertas urgentes por Signal y el resumen diario por correo electrónico

### 7.1 Alertas por Signal solo de salida (crisis y asuntos urgentes)

Signal **nunca** se utiliza para responder a terceros — únicamente para alertarte *a ti* de inmediato cuando ocurre una crisis, un incidente de seguridad activo o un cambio de respaldo del LLM:

1. Registra un número dedicado para el bot con [`signal-cli`](https://github.com/AsamK/signal-cli).
2. Instala el wrapper propiedad de `root` desde `runtime/deploy/signal/notme-signal-alert.sh.example` en `/usr/local/bin/notme-signal-alert` (`chown root:root`, `chmod 0755`) y fija en el código tu `BOT_ACCOUNT` y tu único `OPERATOR_RECIPIENT`. Incluso si `notme-agent` se viera comprometido, no puede enviar mensajes a nadie más.
3. Habilita `notifications.signal` en `/etc/notme-agent/config.yaml` y pruébalo:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent test-signal
```

### 7.2 Resumen diario por correo electrónico

Configura `notifications.email` en `/etc/notme-agent/config.yaml` (`from_address`, `to_address`, `review_url: "https://example.com/socials"`). Configura un Postfix local (`127.0.0.1:25`) o credenciales SMTP en `/etc/notme-agent/env`.

Prueba el resumen diario con un enlace mágico de inicio de sesión de un solo uso:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent send-digest --force --magic-link
```

---

## 8. Despliega la consola de revisión endurecida (`/socials`), Passkeys y aprendizaje

La aplicación web `/socials` se vincula estrictamente a `127.0.0.1:8742` y debe servirse detrás de un proxy inverso HTTPS:

1. **Apache2:** Copia `runtime/deploy/apache/notme-socials.conf.example` dentro de tu bloque HTTPS `<VirtualHost *:443>` y recarga Apache (`systemctl reload apache2`).
2. **Nginx:** Copia `runtime/deploy/nginx/notme-socials.conf.example` dentro de tu bloque HTTPS `server` y recarga Nginx (`systemctl reload nginx`).
3. **Passkeys (WebAuthn / FIDO2):** Configura `web.webauthn_rp_id` (p. ej. `"example.com"`) y `web.webauthn_origins` (`["https://example.com"]`), inicia sesión en `https://example.com/socials`, abre **Passkeys** y registra tu llave física de seguridad o la biometría de tu teléfono.
4. **Flujo diario de revisión y aprendizaje por retroalimentación:**
   - Cada mañana, haz clic en el enlace de tu resumen por correo electrónico (o ejecuta `notme-agent magic-link --signal` para recibir un enlace de un solo uso por Signal).
   - Revisa las consultas profesionales escaladas, los hilos personales de interés y los borradores en modo shadow.
   - Haz clic en **Aprobar y enviar**, edita el borrador o introduce una instrucción en lenguaje natural (p. ej. *«Agradécelo y remítelo a example.com/contact»*) con **Aprender para la próxima vez** marcado. El agente regenera la respuesta de inmediato y destila una regla reutilizable en SQLite — validada de forma determinista para que las reglas aprendidas nunca puedan desactivar las protecciones de NOT ME.

---

## 9. Despliegue seguro: Modo Shadow → Modo Live y lista de verificación de endurecimiento

### 9.1 Inicia todos los servicios de systemd

```bash
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.service /etc/systemd/system/
cp /opt/notme-agent/repo/runtime/deploy/systemd/notme-*.timer /etc/systemd/system/
systemctl daemon-reload

systemctl enable --now notme-web.service notme-worker.service
systemctl enable --now notme-digest.timer notme-kb-sync.timer notme-healthcheck.timer
```

Verifica que todo funciona correctamente con una única ejecución de prueba y comprobación de estado:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent poll-once
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml /opt/notme-agent/.venv/bin/notme-agent status
```

### 9.2 Primero en modo Shadow (recomendado: 3–7 días)

En `mode: "shadow"`:
- Todos los canales se consultan, clasifican, contrastan con tu Base de Conocimiento y generan borradores.
- Las alertas urgentes por Signal ya funcionan 24/7.
- **No se envía ni se bloquea nada automáticamente** — inspeccionas cada respuesta y bloqueo propuestos en `/socials` y afinas tu tono y las reglas aprendidas.

Cuando estés satisfecho con la calidad de los borradores, cambia a **modo LIVE** directamente desde la cabecera de `/socials` o mediante CLI:

```bash
sudo -u notme-agent NOTME_CONFIG=/etc/notme-agent/config.yaml \
  /opt/notme-agent/.venv/bin/notme-agent set-mode live
```

### 9.3 Lista de verificación de endurecimiento de seguridad

- [ ] `/etc/notme-agent/env` tiene permisos `chmod 600`, pertenece a `root:notme-agent` y nunca se sube a Git.
- [ ] Todos los servicios internos que escuchan en red (`127.0.0.1:8742`, `127.0.0.1:6167`, `127.0.0.1:29319`, `127.0.0.1:29320`, `127.0.0.1:9222`, `notme-x-bridge`) están vinculados estrictamente a `127.0.0.1` y verificados con `ss -tlnp`.
- [ ] Tuwunel tiene `allow_federation = false` y `allow_registration = false`.
- [ ] Las alertas por Signal se ejecutan a través del wrapper `/usr/local/bin/notme-signal-alert` propiedad de `root` con el destinatario fijado en el código.
- [ ] `/socials` es accesible únicamente mediante HTTPS con TLS válido y TOTP 2FA o Passkeys habilitados.
- [ ] Lee el informe completo de auditoría en [`docs/SECURITY-AUDIT-v0.2.md`](SECURITY-AUDIT-v0.2.md) antes de pasar a producción.

**Si no está cifrado, no soy yo.**
