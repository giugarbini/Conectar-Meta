# Chatwoot — enchufar los tres canales de Meta

Esto es para un **Chatwoot autohosteado** (el que corre en el servidor del cliente, típicamente en
Coolify). Cubre las tres bandejas de entrada de Meta —WhatsApp Cloud, Messenger e Instagram—, las
etiquetas que el agente necesita, y el webhook que le pasa cada mensaje a n8n.

Todo lo de acá está verificado contra el **código del repositorio de Chatwoot** (rama `develop`,
agosto de 2026), no contra la documentación. La documentación oficial de Chatwoot está vieja en
varios puntos, y queda avisado donde corresponde.

**Lo que se automatiza y lo que no, en una línea:** las BANDEJAS de WhatsApp Cloud y de Messenger
se crean 100% por API (la de Messenger, con un endpoint no documentado); la de Instagram no tiene
endpoint de creación y pasa por el navegador sí o sí. Del lado de Meta siempre queda trabajo a mano
(crear la app, agregarle el producto, los permisos).

---

## 🔴 Primero la trampa que costó más caro: "ID de cuenta de negocio"

**Qué ves.** Cargaste la bandeja de entrada de "Nube de WhatsApp" con los cinco campos, Chatwoot te
la guardó sin protestar, y no entra un solo mensaje. O te rebota al guardar con "Invalid
Credentials" y los datos, mirándolos, parecen correctos.

**Qué pasa de verdad.** El campo se llama **"ID de cuenta de negocio"** y esa frase te empuja
derecho al ID del **portafolio de negocios** (el Business Portfolio / Business Manager, el que sale
en la URL de `business.facebook.com/settings/...?business_id=XXXX`). **No es ese.**

Ese campo se llena con el **ID de la CUENTA DE WHATSAPP** — el WABA ID, que Meta muestra
literalmente como **"ID de la cuenta de WhatsApp"** en el panel de la app. En la API de Chatwoot la
clave es `business_account_id`, y ahí está toda la confusión: se llama "business" y no es el
business.

Son dos números largos, parecidos, y no hay nada en pantalla que te diga cuál va.

El recorrido es casi siempre el mismo: se carga primero el ID del portafolio, porque es lo que
sugiere el rótulo; la bandeja guarda sin protestar; no entra ningún mensaje; y recién después se
prueba con el que Meta rotula **"ID de la cuenta de WhatsApp"**, que es el que anda. Entre una prueba
y la otra se va un rato largo, porque **los dos campos aceptan cualquier número largo** y ningún
error te orienta: se termina probando a ciegas. No lo adivines — sacá el WABA de la API.

**Cómo se arregla.**

```bash
# el WABA correcto sale de la API, nunca de una pantalla
python meta.py diagnostico          # imprime WHATSAPP_WABA_ID y WHATSAPP_PHONE_ID
python chatwoot.py estado           # compara lo que tiene cargado la bandeja contra el .env
```

`chatwoot.py estado` lee `provider_config.business_account_id` de **todas** las bandejas de WhatsApp
y lo compara contra `WHATSAPP_WABA_ID`. Si no coincide te lo dice con los dos números en pantalla,
que es la única forma de que no vuelvas a dudar.

| Campo de Chatwoot | Clave en la API | Qué va adentro | De dónde sale |
|---|---|---|---|
| ID de cuenta de negocio | `business_account_id` | **WABA ID** (Meta: "ID de la cuenta de WhatsApp") | `WHATSAPP_WABA_ID` del `.env` |
| ID de número de teléfono | `phone_number_id` | El ID del número, **no el número** | `WHATSAPP_PHONE_ID` |
| Clave de API | `api_key` | Token **permanente** de usuario de sistema | `META_TOKEN` |

⚠️ **El ID del portafolio (`META_BUSINESS_ID`) no va en ningún campo de Chatwoot.** Sirve para
descubrir el WABA por API y nada más.

---

## 1. Los dos tokens de Chatwoot que se confunden

Chatwoot tiene dos APIs con dos tokens distintos. Si cargás el equivocado, **todas** las llamadas
devuelven `Invalid access_token` y el error no te dice cuál de los dos pusiste.

| | Personal Access Token | Token de Platform App |
|---|---|---|
| Dónde se saca | Avatar abajo a la izquierda → **Ajustes del perfil** → abajo de todo → **Token de acceso** | Consola de super administrador → `super_admin/platform_apps` |
| Cómo viaja | Cabecera `api_access_token` | Cabecera `api_access_token` |
| Qué habilita | **Application APIs**: `/api/v1/accounts/{id}/…` | **Platform APIs**: `/platform/api/v1/…` |
| ¿Sirve para esto? | **SÍ. Es el que va.** | **No.** |

**El que necesitás es el Personal Access Token del usuario**, y el usuario tiene que ser
administrador para verlo. Va al `.env` como `CHATWOOT_TOKEN`.

⛔ **La Platform API no sirve para nada de esto.** Solo expone `users`, `agent_bots`, `accounts`,
`account_users` y `email_channel_migrations`. **No tiene bandejas de entrada ni canales.** Si
alguien te manda a buscar ahí el endpoint de bandejas de entrada (`/inboxes`), no existe.

### La URL va cortada en la primera barra

`CHATWOOT_URL` es la URL base de la instalación: hasta la primera barra después del dominio, sin
`/app/accounts/...` y sin `/api/v1` (eso lo agrega el cliente).

```bash
CHATWOOT_URL=https://chat.tucliente.com          # bien
CHATWOOT_URL=https://chat.tucliente.com/app/accounts/1/dashboard   # mal
CHATWOOT_TOKEN=xxxxxxxxxxxxxxxx
CHATWOOT_ACCOUNT_ID=1
```

El `CHATWOOT_ACCOUNT_ID` casi siempre es `1` en una instalación de un cliente, y se ve en la URL
del panel (`/app/accounts/1/…`).

Chequeo de que el token sirve, antes de cualquier otra cosa:

```bash
curl -s -H "api_access_token: $CHATWOOT_TOKEN" \
  "$CHATWOOT_URL/api/v1/accounts/$CHATWOOT_ACCOUNT_ID/inboxes"
```

Si eso devuelve la lista de bandejas, el token es el correcto. Si devuelve `Invalid access_token`,
o pusiste el de Platform App, o el usuario no es administrador.

---

## 2. WhatsApp Cloud — bandeja y webhook, los dos por API

Es el canal más fácil de los tres: cuatro datos y listo. Y es el único donde el webhook del lado de
Meta también queda hecho solo, sin tocar el panel (más abajo, en esta misma sección).

### Por API (lo que hace el script)

```bash
python chatwoot.py inbox --crear
```

Por dentro es un solo pedido:

```
POST /api/v1/accounts/{ACCOUNT_ID}/inboxes
Cabecera: api_access_token: <Personal Access Token>

{
  "name": "WhatsApp de la empresa",
  "channel": {
    "type": "whatsapp",
    "provider": "whatsapp_cloud",
    "phone_number": "5491122334455",
    "provider_config": {
      "api_key": "<META_TOKEN>",
      "phone_number_id": "<WHATSAPP_PHONE_ID>",
      "business_account_id": "<WHATSAPP_WABA_ID>"
    }
  }
}
```

- El `webhook_verify_token` **no se manda**: Chatwoot lo genera solo (`SecureRandom.hex(16)`).
- Antes de guardar, **Chatwoot valida las credenciales contra Graph**. Si el token no tiene permiso
  sobre esa WABA, la creación falla con `Invalid Credentials`. Es una buena noticia: te avisa en el
  momento en vez de dejarte una bandeja muerta.

⚠️ **El número va en E.164: con `+`, con código de país, SIN espacios, SIN guiones y sin
paréntesis.** El formulario lo valida con `isPhoneE164OrEmpty` y la API es igual de estricta.
`+54 9 11 2233-4455` no entra; `5491122334455` sí. `chatwoot.py` lo normaliza solo, pero si lo
cargás a mano es el error de tipeo que más se repite.

### ⭐ Al crearlo, Chatwoot registra SOLO el webhook del lado de Meta

Esto es lo que más tiempo ahorra y casi nadie lo sabe. Al crear el canal de WhatsApp Cloud,
Chatwoot dispara `setup_webhooks` y hace, contra Meta, la suscripción de la cuenta de WhatsApp a
**su propia** dirección de retorno:

```
{FRONTEND_URL}/webhooks/whatsapp/{numero}
```

con el verify token que se autogeneró y los campos **`messages`** y **`smb_message_echoes`** (más
`calls` si la WABA los tiene habilitados).

**O sea: para WhatsApp Cloud armado desde Chatwoot NO tenés que ir a configurar el webhook al panel
de Meta.** Es el paso 6 de `references/whatsapp.md`, y te lo salteás entero.

🔴 **Requisito duro: `FRONTEND_URL` tiene que estar bien cargada en el servidor**, pública y con
HTTPS de verdad (certificado válido, nada autofirmado). Es la variable con la que Chatwoot arma esa
URL. Si está mal (apuntando a `localhost`, a `http://`, o al dominio viejo), la dirección de retorno
queda mal armada, Meta la rechaza y no entra un mensaje. Y el síntoma es el mismo de siempre: todo
verde, cero mensajes.

⚠️ **Si igual no llega nada, el paso de respaldo es el manual:** la documentación de Chatwoot para
el flujo manual todavía te manda a copiar la URL de webhook y el token de verificación que muestra
la bandeja y pegarlos en Meta → *WhatsApp → Configuración* → *Verificar y guardar*, y después
tildar el campo `messages`. Para eso está:

```bash
python chatwoot.py callback     # imprime la URL de retorno y el verify token de la bandeja
```

Y antes de pegarlo en Meta, comprobá que el servidor conteste bien el desafío:

```bash
python meta.py webhook --simular --url https://chat.tucliente.com/webhooks/whatsapp/5491122334455 --token EL_VERIFY
```

### Por interfaz (cuando la API no está disponible o querés mirarlo)

*Ajustes → Entradas → Añadir → **Nube de WhatsApp*** → los 5 campos, en este orden:

| # | Etiqueta en español | Qué va |
|---|---|---|
| 1 | Nombre de la bandeja de entrada | El que quieras. Lo ven los agentes, no el cliente final. |
| 2 | Número de teléfono | E.164 con `+`, sin espacios ni guiones |
| 3 | ID de número de teléfono | `WHATSAPP_PHONE_ID` (numérico) |
| 4 | **ID de cuenta de negocio** | **WABA ID** ← la trampa de arriba |
| 5 | Clave de API | El token permanente |

⚠️ **Puede que los 5 campos no aparezcan.** Si la instancia tiene configurado el registro
incorporado de Meta (`WHATSAPP_APP_ID` + `WHATSAPP_CONFIGURATION_ID` + `WHATSAPP_APP_SECRET`), al
elegir "Nube de WhatsApp" te sale el botón **"Conectar con WhatsApp Business"** de Meta y los campos
manuales aparecen **recién al tocar el enlace de configuración manual**. No es un error, es otro
camino. Si el registro incorporado no está configurado, los 5 campos salen directo.

⚠️ **La "Clave de API" tiene que ser un token PERMANENTE de usuario de sistema** con
`whatsapp_business_messaging` y `whatsapp_business_management`.
**No el token temporal de 24 horas** que muestra el panel de desarrolladores — ese anda hoy y mañana
la bandeja está muerta sin ninguna explicación. Cómo sacarlo: `references/whatsapp.md`, paso 3.

⚠️ Hoy la interfaz solo ofrece dos proveedores: **WhatsApp Cloud** y **Twilio**. 360Dialog quedó
afuera de la lista.

---

## 3. Messenger — se puede, pero no con el endpoint de siempre

**Qué ves.** Buscás cómo crear la bandeja de Facebook por API, encontrás
`POST /api/v1/accounts/{id}/inboxes`, le pasás `type: "facebook"` y Chatwoot te crea una bandeja
**sin canal**: un cascarón que no recibe nada.

**Qué pasa de verdad.** El controlador de `inboxes` tiene lista blanca de tipos de canal y Facebook
no está:

```ruby
def allowed_channel_types
  %w[web_widget api email line telegram whatsapp sms]
end
```

Si el tipo no está en esa lista, `create_channel` devuelve `nil` y la bandeja nace vacía.

**Cómo se arregla.** Hay otro endpoint, que **no figura en la referencia pública de la API** pero
está en las rutas y funciona:

```
POST /api/v1/accounts/{ACCOUNT_ID}/callbacks/register_facebook_page

{
  "page_id": "<FB_PAGE_ID>",
  "user_access_token": "<token de usuario / usuario de sistema>",
  "page_access_token": "<FB_PAGE_TOKEN>",
  "inbox_name": "Messenger de la empresa"
}
```

Chatwoot crea el canal, **deriva solo el `instagram_id` de la página** y le baja el avatar. El
controlador **no tiene chequeo de autorización** propio: le alcanza el token personal de un
usuario de esa cuenta. Ojo con el detalle práctico: ese token **solo se ve si el usuario es
administrador** de la cuenta de Chatwoot, así que en la práctica pedíselo a un administrador.

Los dos tokens salen de `python meta.py messenger` (`GET /me/accounts` sobre el token de usuario de
sistema → guarda `FB_PAGE_ID` y `FB_PAGE_TOKEN`).

**Otros dos endpoints del mismo controlador, por si los necesitás:**

| Endpoint | Para qué |
|---|---|
| `POST /api/v1/accounts/{id}/callbacks/facebook_pages` con `omniauth_token` | Lista las páginas del usuario **y marca cuáles ya están conectadas**. Sirve para armar el selector sin pasar por la interfaz de Chatwoot. |
| `POST /api/v1/accounts/{id}/callbacks/reauthorize_page` con `inbox_id` + `omniauth_token` | Revivir una bandeja cuyo token se venció. |

⚠️ **La ruta del webhook de Messenger es `{FRONTEND_URL}/bot`.** No es `/webhooks/facebook` —
esa no existe.

⚠️ **Lo que Chatwoot no te resuelve: los permisos en Meta.** Messenger necesita
`pages_messaging`, `pages_show_list`, `pages_manage_metadata`, `business_management`,
`pages_read_engagement` y *Business Asset User Profile Access*, y las suscripciones de webhook
`messages`, `messaging_postbacks`, `message_deliveries`, `message_reads` y `message_echoes`. Eso es
100% panel de Meta y **el Acceso Avanzado puede tardar días**. Avisalo ANTES de que arranque el
proyecto, no cuando ya hay gente esperando. (Esta lista sale de la documentación de Chatwoot, no del
código: verificala contra el panel de la app antes de prometerle plazos a nadie.)

⚠️ **Esto aplica a páginas de TERCEROS.** Para tu propia página, Meta dice explícitamente que no
hace falta Acceso Avanzado (*"Not required if you only send and receive messages for your own
Facebook Page"*). La guía de Chatwoot pide el trámite porque asume el caso de agencia. Ver
`references/messenger.md`.

---

## 4. Instagram — este sí o sí pasa por el navegador

**No existe endpoint de creación de bandeja de Instagram.** No lo busques: el canal nace
**únicamente** del retorno de OAuth:

```
GET /instagram/callback
```

Ese controlador recibe `code` + `state`, canjea el código por un token largo y crea el
`Channel::Instagram` junto con la bandeja (nombrada con el usuario de Instagram), todo en una
transacción.

**Lo máximo que se puede automatizar** es pedirle a Chatwoot la dirección de autorización y abrirla:

```
POST /api/v1/accounts/{ACCOUNT_ID}/instagram/authorization
→ {"success": true, "url": "https://www.instagram.com/oauth/authorize?..."}
```

La persona solo aprieta *Permitir*. El `state` es un JWT firmado con `INSTAGRAM_APP_SECRET` y el
`redirect_uri` se arma con `FRONTEND_URL` — otra razón para tenerla bien cargada.

**Los permisos del flujo nuevo son solo dos:**

```
instagram_business_basic
instagram_business_manage_messages
```

Es el flujo de **Instagram Login** (sin página de Facebook), distinto del viejo de "Instagram vía
Facebook Login". Si seguís una guía que te pide seis permisos, es del camino viejo.

- Autorización: `https://www.instagram.com/oauth/authorize`
- Canje del código: `https://api.instagram.com/oauth/access_token`
- Canje a token largo: `https://graph.instagram.com/access_token` con `grant_type=ig_exchange_token`
- Ruta del webhook: `{FRONTEND_URL}/webhooks/instagram` — **sin ID en la ruta**, a diferencia de
  WhatsApp.

> 📌 Todo el circuito de Instagram del lado de Meta —cuál de las dos APIs te toca y cómo darte cuenta
> de que arrancaste por la equivocada, los dos identificadores de una misma cuenta que parecen el
> mismo y no lo son, y el techo del Acceso Avanzado (por el que muchos equipos terminan delegando los
> mensajes automáticos en plataformas de terceros que ya lo tienen aprobado, como GoHighLevel)— está
> en `references/instagram.md`. **Leelo de ahí, no está duplicado acá.**

### ⚠️ El verify del webhook de Instagram acepta DOS tokens distintos

Es la fuente de confusión número uno de este canal. El controlador valida así:

```ruby
token == GlobalConfigService.load('IG_VERIFY_TOKEN', '') ||
  token == GlobalConfigService.load('INSTAGRAM_VERIFY_TOKEN', '')
```

`IG_VERIFY_TOKEN` es el del canal de Instagram vía página de Facebook; `INSTAGRAM_VERIFY_TOKEN` es
el del canal vía login directo de Instagram. **Cualquiera de los dos valida.**

**Cargá los dos con el mismo valor y se terminó el problema.** Lo mismo pasa con la firma del
cuerpo: se valida contra `INSTAGRAM_APP_SECRET` **o** `FB_APP_SECRET`, también acepta los dos.

---

## 5. Los ajustes de super administrador — se cargan por variable de entorno

No hace falta entrar a la consola: `GlobalConfigService` busca primero en la base y, **si el valor
está vacío**, hace `ENV.fetch(<clave>)` y lo persiste. El nombre de la variable de entorno es
**idéntico** al de la clave de configuración.

### La lista completa de claves de Meta

| Clave | Valor por defecto | Para qué |
|---|---|---|
| `FB_APP_ID` | — | App de Meta (Messenger). También lo usa el SDK del navegador. |
| `FB_APP_SECRET` | — | Secreto de la app |
| `FB_VERIFY_TOKEN` | — | Verify token del webhook de Messenger |
| `FACEBOOK_API_VERSION` | `v18.0` | Ver §7 |
| `ENABLE_MESSENGER_CHANNEL_HUMAN_AGENT` | `false` | — |
| `IG_VERIFY_TOKEN` | — | Verify de Instagram (camino vía página de Facebook) |
| `INSTAGRAM_APP_ID` | — | App de Instagram (Instagram Login) |
| `INSTAGRAM_APP_SECRET` | — | Secreto, y con lo que se firma el `state` del OAuth |
| `INSTAGRAM_VERIFY_TOKEN` | — | Verify de Instagram (camino directo) |
| `INSTAGRAM_API_VERSION` | `v22.0` | 🔴 **bloqueado**, ver abajo |
| `ENABLE_INSTAGRAM_CHANNEL_HUMAN_AGENT` | `false` | — |
| `WHATSAPP_APP_ID` | — | Solo para el registro incorporado |
| `WHATSAPP_APP_SECRET` | — | Solo para el registro incorporado |
| `WHATSAPP_CONFIGURATION_ID` | — | Solo para el registro incorporado |
| `WHATSAPP_API_VERSION` | `v22.0` | Versión de Graph que usa el canal de WhatsApp |

⚠️ **El `.env.example` oficial solo trae cuatro** (`FB_VERIFY_TOKEN`, `FB_APP_SECRET`, `FB_APP_ID`,
`IG_VERIFY_TOKEN`). Que las otras no figuren **no significa que no funcionen** — funcionan igual,
porque `GlobalConfigService` lee cualquier clave. Pero si copiás el ejemplo, te faltan: hay que
escribirlas a mano.

### 🔴 Trampa (a): si el valor YA está en la base, la variable de entorno NO lo pisa

`GlobalConfigService` solo cae al entorno cuando el valor de la base **está en blanco**. La base
gana siempre.

**Qué ves.** Cambiaste `FB_APP_ID` en el `.env`, reiniciaste, y Chatwoot sigue usando el viejo.

**Qué pasa.** El valor viejo quedó guardado como `InstallationConfig` la primera vez y ahora el
entorno no lo toca más.

**Cómo se arregla.** Se edita desde la consola de super administrador (URLs abajo) o se vacía el
valor en la base. Reiniciar el contenedor solo no hace nada.

> Nota de vida útil: el propio código marca este mecanismo con un `TODO: deprecate this later down
> the line`. Anda hoy; puede desaparecer en una versión futura.

### 🔴 Trampa (b): `INSTAGRAM_API_VERSION` viene bloqueada

Es la excepción de la lista: viene con `locked: true` **y** con el valor ya sembrado (`v22.0`). Las
dos cosas juntas la vuelven intocable:

- por entorno **no**, porque el valor de la base no está vacío;
- por la consola **tampoco**, porque el listado editable filtra por `locked: false`.

Si alguna vez hace falta cambiarla, es tocar la base a mano (`rails runner` / consola). **No hay
camino soportado.** (Comprobalo en tu instancia antes de dar por hecho que estás trabado: la lista de
claves bloqueadas cambia entre versiones.)

### Las URLs exactas de la consola

| URL | Qué edita |
|---|---|
| `/super_admin/app_config?config=facebook` | `FB_APP_ID` · `FB_VERIFY_TOKEN` · `FB_APP_SECRET` · `IG_VERIFY_TOKEN` · `FACEBOOK_API_VERSION` · `ENABLE_MESSENGER_CHANNEL_HUMAN_AGENT` |
| `/super_admin/app_config?config=instagram` | `INSTAGRAM_APP_ID` · `INSTAGRAM_APP_SECRET` · `INSTAGRAM_VERIFY_TOKEN` · `INSTAGRAM_API_VERSION` · `ENABLE_INSTAGRAM_CHANNEL_HUMAN_AGENT` |
| `/super_admin/app_config?config=whatsapp_embedded` | `WHATSAPP_APP_ID` · `WHATSAPP_APP_SECRET` · `WHATSAPP_CONFIGURATION_ID` · `WHATSAPP_API_VERSION` |

⛔ **No hay API para escribir estos ajustes**: el guardado es un formulario del panel de super
administrador, no un endpoint JSON. Por eso el camino automático es la variable de entorno y la
consola es el plan B.

### Las tres rutas de webhook, para copiar y pegar

```
Messenger    {FRONTEND_URL}/bot
Instagram    {FRONTEND_URL}/webhooks/instagram
WhatsApp     {FRONTEND_URL}/webhooks/whatsapp/{numero}
```

WhatsApp es la única que lleva el número en la ruta. Instagram no lleva ningún ID.

---

## 6. 🔴 LAS ETIQUETAS — la mitad de los "no me contesta"

**Qué ves.** El agente venía contestando bien y de golpe una conversación se queda muda. Sin error,
sin ejecución fallida en n8n, sin nada en los registros. Otras conversaciones sí andan.

**Qué pasa de verdad.** El flujo del agente usa una etiqueta —típicamente **`humano`**— para frenar
al bot y pasarle la conversación a una persona. Y hay dos formas de que eso se te vuelva en contra:

1. **La etiqueta no existe en Chatwoot.** El agente intenta ponerla, la operación no hace nada y la
   conversación queda trabada. Es el más común de los dos, de lejos: el prompt del agente nombra una
   etiqueta que del lado de Chatwoot nunca se creó, y como aplicar una etiqueta inexistente no
   devuelve error visible, no queda rastro en ningún lado.
2. **La etiqueta existe y está puesta.** Entonces la conversación **deja de recibir respuesta a
   propósito** — es exactamente para lo que sirve. El problema es que nadie se acuerda, y el síntoma
   se lee como "se rompió el bot".

**Cómo se arregla.** Las etiquetas que el flujo usa se crean **como parte del despliegue**, antes de
prender nada:

```bash
python chatwoot.py etiquetas --crear humano,presupuesto-armado
```

```
POST /api/v1/accounts/{ACCOUNT_ID}/labels
{ "title": "humano" }
```

Y para destrabar una conversación muda: entrá a la conversación → **Acciones de conversación** →
sacale la etiqueta → volvé a escribir. Contesta de una.

⚠️ **Antes de crear etiquetas, preguntá cuáles usa el flujo de verdad.** El nombre lo decide el
prompt del agente, no Chatwoot: si el prompt dice `humano` y vos creás `Humano` o `handoff`, no
sirve de nada.

⚠️ **Y no confíes en que el agente las pone.** El patrón se repite: una etiqueta de seguimiento
—`presupuesto-armado`, por ejemplo— con la regla escrita clarita en el prompt, y al mirar la cuenta
aparece puesta en un puñado de conversaciones y en el resto no, sin ningún criterio visible.
Etiquetar por prompt es poco confiable: si la etiqueta importa de verdad, va como **herramienta del
agente** —una llamada explícita a la API— y no como una instrucción más en el texto. Contá a mano
sobre las conversaciones reales antes de darlo por bueno.

---

## 7. El webhook de Chatwoot hacia n8n

Es lo que hace que cada mensaje que entra a Chatwoot dispare el flujo del agente.

```bash
python chatwoot.py webhook --url https://n8n.tucliente.com/webhook/xxxxx
```

```
POST /api/v1/accounts/{ACCOUNT_ID}/webhooks

{
  "webhook": {
    "url": "https://n8n.tucliente.com/webhook/xxxxx",
    "subscriptions": ["message_created"]
  }
}
```

Acepta también `name` e `inbox_id`, pero 🔴 **el `inbox_id` NO filtra nada** (ver más abajo).

### ⭐ Suscribí SOLO `message_created`

Los 12 eventos permitidos son: `conversation_status_changed` · `conversation_updated` ·
`conversation_created` · `contact_created` · `contact_updated` · **`message_created`** ·
`message_updated` · `webwidget_triggered` · `inbox_created` · `inbox_updated` ·
`conversation_typing_on` · `conversation_typing_off`. Cualquier valor fuera de esa lista hace
fallar la validación.

**Para un agente de IA, el único que hace falta es `message_created`.** Todo lo demás multiplica las
ejecuciones de n8n al pedo — `conversation_typing_on` solo ya te dispara el flujo cada vez que
alguien empieza a escribir.

⚠️ **Filtrá por `message_type == "incoming"` dentro de n8n.** El cuerpo trae `event`, `id`,
`content`, `created_at` y `message_type` (`incoming` / `outgoing` / `template`). Sin ese filtro, la
respuesta del propio agente vuelve a disparar el flujo y **el bot se contesta a sí mismo**.

🔴 **Con más de una bandeja, el filtro va del lado del que RECIBE, no en el webhook.** Un webhook de
cuenta le manda TODAS las bandejas aunque le cargues `inbox_id`: en la 4.17.1,
`deliver_account_webhooks` recorre `account.webhooks.account_type` sin mirar la bandeja, y el modelo
no cambia el tipo por tener `inbox_id` (verificado en el código el 26/10/2026). Si conectás Instagram
en una cuenta donde un agente atiende WhatsApp, **el agente le contesta a Instagram** salvo que filtre
él. El cuerpo trae los dos datos: `conversation.channel` (`Channel::Whatsapp`, `Channel::Instagram`…)
e `inbox.id`. El corte va antes de cualquier cosa que gaste (transcribir un audio, el modelo).

### Por interfaz

*Ajustes → Integraciones → Webhooks → **Añadir nuevo*** → pegar la URL → evento **"mensaje creado"**.

🔴 **La URL que va es la de PRODUCCIÓN del nodo Webhook de n8n, no la de prueba.** El nodo muestra
las dos, una arriba de la otra, y la de prueba solo funciona mientras tenés la pestaña de n8n
abierta escuchando. Con la de prueba, el despliegue "anda" durante ese rato y deja de andar apenas
cerrás el navegador — que es el peor de todos los errores posibles porque te enterás al día
siguiente. `python despliegue.py webhook-url --flujo <nombre>` la lee de la API de n8n y devuelve la
de producción.

### El "signature" que te devuelve al crear el webhook

Al crear el webhook, Chatwoot devuelve un valor nuevo llamado `signature`. **Es el secreto con el
que Chatwoot firma el cuerpo de cada aviso (HMAC), para que tu lado pueda comprobar que el pedido
vino de Chatwoot y no de cualquiera.**

- **No es una credencial de acceso.** No sirve para llamar a la API ni reemplaza al
  `api_access_token`.
- Guardalo con nombre claro. **Si no vas a validar la firma, se puede ignorar** — el webhook
  funciona igual.
- ⚠️ El nombre exacto de la cabecera con la que viaja la firma **no está confirmado** contra el
  código. Si vas a validarla, miralo en el pedido real que llega a n8n antes de escribir el código.

Lo normal es copiarlo "por las dudas" sin saber qué es y que quede dando vueltas en un archivo suelto
con nombre de token. Ahora ya sabés qué es: anotalo como lo que es —un secreto de firma— y seguí.

---

## 8. Para que n8n conteste DENTRO de Chatwoot

El webhook es de ida nomás: **no hay "responder al webhook"**. Para que la respuesta del agente
aparezca en la conversación hay que volver por la Application API.

```
POST /api/v1/accounts/{ACCOUNT_ID}/conversations/{CONVERSATION_ID}/messages
Cabecera: api_access_token: <Personal Access Token>

{ "content": "el texto de la respuesta" }
```

El `conversation_id` viene en el cuerpo del webhook.

⚠️ **Usá un nodo HTTP Request pelado, no un nodo comunitario de Chatwoot.** Los que circulan
(`@renatoascencio/n8n-nodes-chatwoot`, `@pixelinfinito/n8n-nodes-chatwoot`,
`devlikeapro-n8n-nodes-chatwoot`) son todos de terceros. Meterle a un cliente una dependencia que
mantiene una persona suelta en npm es una bomba de tiempo: el día que no actualiza, el agente del
cliente deja de contestar y vos no tenés de dónde agarrarte. Un HTTP Request con cabecera y cuerpo
es la misma cantidad de trabajo y no se rompe solo.

---

## 9. ⚠️ El botón gris — el aviso que ahorra una hora

**Qué ves.** En un Chatwoot autohosteado, el botón de Messenger o de Instagram aparece **gris** al
querer agregar una bandeja de entrada. Buscás por qué, encontrás la bandera
`DISABLE_META_INBOX_CREATION`, ves que viene en **`true` por defecto desde el 04/08/2026**, y te
convencés de que es eso. Te vas a pasar la hora siguiente peleando con una variable que no hace
nada.

**Qué pasa de verdad.** `DISABLE_META_INBOX_CREATION` y `DISABLE_META_MESSAGE_SENDING` **no afectan
a un autohosteado**. El chequeo que hace la interfaz exige además que el despliegue sea la nube:

```js
isMetaInboxCreationDisabled: $state =>
  $state.deploymentEnv === 'cloud' && $state.disableMetaInboxCreation
```

y `DEPLOYMENT_ENV` viene en `self-hosted` por defecto. El propio anuncio del cambio lo dice textual:
*"Self-hosted installations remain unchanged"*. Tampoco vas a ver esas banderas en la consola de
super administrador de un autohosteado, porque solo se agregan a la lista editable si la instancia
es la nube.

**Cómo se arregla.** La causa es otra: **fijate que falten `FB_APP_ID` o `INSTAGRAM_APP_ID`.** Sin
el ID de la app, Chatwoot no tiene contra qué arrancar el flujo y apaga el botón. Cargalos (§5) y
reiniciá.

---

## 10. Versiones de Graph API que usa Chatwoot hoy

| Ámbito | Versión | Detalle |
|---|---|---|
| Facebook | **v18.0** | **Solo del lado del navegador**, para inicializar el SDK de JavaScript. El backend de Messenger va por la gema Koala y no la usa. Se cambia por `FACEBOOK_API_VERSION` o desde `?config=facebook`. ⚠️ v18.0 ya está fuera de soporte (ver `references/errores.md`): las llamadas se redirigen solas a una versión más nueva y el comportamiento cambia en silencio. |
| Instagram | **v22.0** | Bloqueada (§5, trampa b). |
| WhatsApp | **v22.0** | Editable por `WHATSAPP_API_VERSION`. |

⛔ **No sigas la documentación oficial de Chatwoot en este punto: está vieja.** Habla de v11.0 y
v13.0, y el código dice v18.0 / v22.0. Cada vez que la documentación y el código no coinciden, manda
el código.

📌 **La versión vigente de Graph API a agosto de 2026 es `v26.0`** (verificado contra la API en
vivo: `v27.0` no existe). Si la app de Meta se crea apuntando a una versión mucho más nueva que la
que pide Chatwoot, puede haber roce. No es un problema el día uno, pero es lo primero que hay que
mirar cuando algo "andaba y dejó de andar" sin que nadie tocara nada.

---

## 11. Tabla rápida — síntoma → causa → arreglo

| Qué ves | Qué pasa de verdad | Cómo se arregla |
|---|---|---|
| La bandeja de WhatsApp está creada y no entra ningún mensaje | El **"ID de cuenta de negocio"** tiene el ID del portafolio en vez del **WABA** | `python chatwoot.py estado` compara los dos y te dice cuál va |
| Al guardar la bandeja: `Invalid Credentials` | El token no tiene permiso sobre esa WABA (o no es permanente) | Revisá el usuario de sistema: `references/whatsapp.md`, paso 3 |
| Todas las llamadas: `Invalid access_token` | Cargaste el token de Platform App en vez del **Personal Access Token** | Avatar → Ajustes del perfil → abajo de todo → Token de acceso |
| Todas las llamadas fallan y el token es el correcto | `CHATWOOT_URL` trae el camino completo | Cortala en la primera barra después del dominio |
| Creaste la bandeja pero Meta nunca recibió el webhook | `FRONTEND_URL` mal cargada (local, `http://`, dominio viejo) | Arreglala en el servidor y recreá la bandeja |
| Una conversación puntual se quedó muda, sin error | Tiene la etiqueta de traspaso a humano | Acciones de conversación → sacar la etiqueta |
| El agente "pone" la etiqueta y no pasa nada | La etiqueta no existe | `python chatwoot.py etiquetas --crear humano` |
| El agente se contesta a sí mismo | Falta filtrar `message_type == "incoming"` en n8n | Filtro en el flujo, no en Chatwoot |
| n8n se dispara mil veces | Suscribiste más eventos que `message_created` | Dejá solo `message_created`; filtrá la bandeja en el flujo (`conversation.channel`) |
| Conectaste Instagram y el agente de WhatsApp le contesta a la gente de Instagram | El webhook de cuenta manda todas las bandejas; el `inbox_id` no filtra | Que el agente ignore lo que no sea su canal (`conversation.channel`) |
| Andaba con la pestaña de n8n abierta y a la mañana siguiente no | Pegaste la URL de **prueba** del nodo Webhook | Poné la de **producción** |
| Creaste la bandeja de Facebook y es un cascarón vacío | `POST /inboxes` no acepta el tipo `facebook` | `POST /callbacks/register_facebook_page` |
| Buscás el endpoint de creación de Instagram y no aparece | **No existe.** El canal nace del retorno de OAuth | `POST /instagram/authorization` y abrir la URL |
| El webhook de Instagram no verifica | Cargaste uno solo de los dos verify tokens | Poné el mismo valor en `IG_VERIFY_TOKEN` **y** en `INSTAGRAM_VERIFY_TOKEN` |
| El botón de Messenger/Instagram está gris (autohosteado) | **No** es `DISABLE_META_INBOX_CREATION` | Faltan `FB_APP_ID` / `INSTAGRAM_APP_ID` |
| Cambiaste una variable de entorno y Chatwoot la ignora | El valor ya estaba en la base y la base gana | Editalo en `/super_admin/app_config?config=…` |
| No podés cambiar `INSTAGRAM_API_VERSION` de ninguna forma | Viene bloqueada y con valor sembrado | No hay camino soportado: base a mano |

---

## 12. Lo que Chatwoot NO resuelve

1. **Los permisos y el Acceso Avanzado de Meta.** Messenger e Instagram los necesitan, se piden en
   el panel de Meta y la revisión tarda días. Chatwoot no tiene nada que ver y no hay atajo.
2. **Crear la bandeja de Instagram por API.** No existe el endpoint. Como mucho, generás la URL de
   autorización.
3. **Escribir los ajustes de super administrador por API.** Son formulario o variable de entorno.
4. **Que el agente conteste bien.** Chatwoot entrega el mensaje y publica la respuesta; lo que el
   agente dice es prompt, herramientas y modelo. Son dos problemas distintos y conviene decirlo de
   entrada: cuando el canal está conectado, esta referencia se terminó.
5. **Que la etiqueta se ponga sola.** Crear la etiqueta es una llamada; que el agente la aplique
   cuando corresponde es diseño del flujo.

---

## Referencias cruzadas

| Necesitás | Andá a |
|---|---|
| Sacar el WABA, el ID del número y el token permanente | `references/whatsapp.md` |
| El circuito completo de Instagram del lado de Meta (cuál de las dos APIs, los dos identificadores, el techo del Acceso Avanzado) | `references/instagram.md` |
| n8n, credenciales, host de Redis/Postgres en Coolify, activar flujos | `references/n8n-coolify.md` |
| Un error que no está en la tabla de arriba | `references/errores.md` |

⛔ **Ningún token se pega en el chat.** Todos viven en el `.env` del cliente y en pantalla se
muestran siempre tapados. A Claude Code se le dice *dónde está* el token, no *cuál es*.
