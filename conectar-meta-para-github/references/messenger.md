# Facebook Messenger — el único canal que se monta ENTERO hoy, sin pedirle permiso a Meta

De los tres canales (WhatsApp, Instagram, Messenger), **Messenger sobre tu propia página de
Facebook es el único que se termina el mismo día**. Sin revisión de app, sin verificación del
negocio, sin esperar días a que un humano de Meta te conteste.

La documentación de Meta lo dice textual, hablando del Acceso Avanzado:

> *"Not required if you only send and receive messages for your own Facebook Page."*
> — `developers.facebook.com/docs/messenger-platform/overview`

Y la segunda buena noticia, que es operativa: **el token de página de larga duración no vence.**

> *"Long-lived Page access tokens do not have an expiration date and only expire or are
> invalidated under certain conditions."*
> — `developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived`

O sea: no hay tarea de renovación cada 60 días como en Instagram. Lo conectás una vez y se queda.

---

## Los tres canales, uno al lado del otro

| | WhatsApp Cloud | Instagram | **Messenger (página propia)** |
|---|---|---|---|
| ¿Revisión de Meta para arrancar? | No para el número propio, sí para servir a terceros | **Sí** para el aviso de comentarios | **No** |
| ¿Verificación del negocio? | Para subir el tope de conversaciones | Arrastrada por el Acceso Avanzado | **No** |
| Vida del token | System User: no vence | 60 días, hay que renovarlo o se muere | **No vence** |
| Webhook por API | ❌ el panel, sí o sí | ❌ el panel | ✅ `object=page` |
| Bandeja de entrada de Chatwoot por API | ✅ endpoint estándar | ❌ solo por OAuth en el navegador | ✅ endpoint no documentado |
| Lo que te frena de arranque | El SMS al número + borrar su WhatsApp del celular | El consentimiento del rol de evaluador, que se acepta desde Instagram | **Nada: es todo tuyo y ya lo tenés** |

**Si te hace falta un canal de mensajería andando YA, es este.** No depende de WhatsApp ni de
Instagram: se monta solo.

---

## Antes de arrancar — tres requisitos, todos en el navegador

Ninguno de los tres se puede hacer por API. Son 10 minutos, una sola vez.

### 1. La página de Facebook, con los datos completos

Página real, con nombre, foto, categoría y descripción. Una página vacía recién creada pasa igual,
pero es la clase de cosa que después aparece como un rechazo raro cuando quieras crecer (Acceso
Avanzado, tilde verde, cualquier trámite).

### 2. La app y la página, en el MISMO portafolio de negocios

⚠️ **Esto es lo que rompe el paso 4.** La app tiene que estar en el mismo Business Manager que el
usuario del sistema y que la página. La doc de Meta lo pide con todas las letras: *"Both system user
and app should belong to a same Business Manager"*.

Si la app se creó desde una cuenta personal sin portafolio comercial, **no aparece en la lista para
asignar activos** y no hay forma de arreglarlo desde la API: se reclama la app al portafolio o se
crea de nuevo.

`business.facebook.com/settings` → *Cuentas → Páginas* y *Cuentas → Apps*: las dos tienen que estar
listadas ahí, en el mismo portafolio.

### 3. El producto Messenger, agregado a la app

`developers.facebook.com/apps` → tu app → *Agregar producto* → **Messenger**.

**No hay API para esto.** Meta lo confirma para todos los productos: agregar un producto o caso de
uso a la app es panel, no llamada. Y ojo con el vocabulario: Meta viene renombrando "productos" a
"casos de uso", así que si no ves la palabra *Messenger* como producto, buscá el caso de uso de
mensajería.

Sin este paso, el paso 5 (suscribir la app a la página) falla, y falla con un error de permisos que
no menciona a Messenger en ningún lado.

---

## Los permisos — y la dependencia que te hace perder un día

Estos cinco van marcados al generar el token del System User (o en la pantalla de autorización, si
usás el inicio de sesión con Facebook):

| Permiso | Para qué |
|---|---|
| `pages_show_list` | Que `GET /me/accounts` liste la página |
| `pages_messaging` | Mandar y recibir mensajes |
| `pages_manage_metadata` | Suscribir la app a la página (`subscribed_apps`) |
| `pages_read_engagement` | Leer los datos de la página |
| **`business_management`** | **Dependencia de los otros dos, ver abajo** |

**Esta tabla es la lista canónica de la skill: son estos cinco.** Si en `references/chatwoot.md` ves
**seis**, el que sobra es *Business Asset User Profile Access*: sale de la guía de configuración de
Chatwoot, no de la doc de Messenger Platform que respalda esta tabla, y allá mismo está marcado con
confianza media. Tratalo así: no lo des por obligatorio, y si el panel te lo reclama al pedir
Acceso Avanzado, agregalo ahí.

### 🔴 `business_management` no es opcional, y el error aparece TARDE

La doc de Messenger Platform lo dice: `business_management` es *"a dependency for `pages_messaging`,
`pages_show_list`"*.

**Qué ves:** marcaste `pages_messaging` y `pages_show_list`, guardaste, y todo parece bien. Días
después las llamadas fallan por permisos, o la revisión te vuelve rechazada.

**Qué pasa de verdad:** sin `business_management`, esos dos permisos **no se otorgan**. No es que
den error al marcarlos: se marcan y no quedan. El error sale recién cuando los usás o cuando Meta
revisa.

**Cómo se arregla:** marcá `business_management` junto con los otros, y **verificalo por API** antes
de seguir, que es gratis:

```bash
python meta.py diagnostico
```

Por dentro hace `GET /debug_token?input_token=<TOKEN>&access_token=<APP_ID>|<APP_SECRET>` y te
imprime los `scopes` reales del token, no los que creés que marcaste. Si `business_management` no
está en esa lista, volvé a generar el token: es más rápido que descubrirlo dentro de tres días.

⚠️ **Marcar TODOS los permisos "por las dudas" no sirve.** Meta siempre pide permisos específicos, y
los que no pasaron por revisión quedan en Acceso Estándar igual — que alcanza solo para activos
propios o de gente con rol en la app. Tildar de más no reemplaza al Acceso Avanzado.

---

## Paso 4 — Sacar el token de página **[AUTO]**

```bash
python meta.py messenger
```

**Sin ninguna opción, `messenger` descubre la página y guarda el token.** Por dentro es una sola
llamada, con el token del System User (`META_TOKEN`):

```
GET https://graph.facebook.com/v26.0/me/accounts?fields=id,name,access_token
```

Devuelve, por cada página que el token ve, su `id` y su `access_token` propio. El script guarda:

```
FB_PAGE_ID=...
FB_PAGE_TOKEN=...
```

⚠️ **Si ves más de una página, el script te muestra la lista y pregunta.** Nunca elige solo. Es la
misma regla que en WhatsApp con los números: elegir mal acá significa conectarle el bot a la página
equivocada de la empresa. Si ya sabés cuál es, se la pasás directo: `python meta.py messenger
--pagina PAGE_ID`.

### Verificación (que cuesta una llamada y evita media hora)

```
GET https://graph.facebook.com/v26.0/{PAGE_ID}?fields=name
```
…con el **token de página**, no con el del System User. Si devuelve el nombre de la página, el token
sirve.

### 💎 Si la página NO aparece en `/me/accounts`

**Este diagnóstico vale oro, porque el síntoma engaña.**

**Qué ves:** `GET /me/accounts` devuelve `{"data": []}` o una lista donde tu página no está. O peor,
usás el ID de la página que copiaste de la URL de Facebook y te devuelve
`(#100) ... does not exist, cannot be loaded due to missing permissions`.

**Qué pasa de verdad:** **al System User no le asignaron la página.** Casi nunca es que el ID esté
mal. Es exactamente la misma trampa que en WhatsApp, donde se asigna la app y se olvida la WABA:
acá se asigna la app y se olvida la **página**. El token ve la app, no ve la página, y Meta responde
como si el objeto no existiera.

**Cómo se arregla — [A MANO], y es un minuto:**

> `business.facebook.com/settings/system-users` → tu usuario del sistema → **Asignar activos** →
> **Páginas** → tu página → **Control total** → *Asignar activos*.

Después **recargá la página del navegador y esperá unos minutos**. La doc de Meta documenta la
demora textualmente: *"It may take a few minutes for the permissions to be granted, so reload the
page after a few minutes if your app doesn't appear as an assigned asset."* No es un error de la
interfaz: es propagación. Y volvé a correr `python meta.py messenger`.

> Existe `POST /{page_id}/assigned_users` (con `user` y `tasks`) para asignar por API, pero pide un
> **token de página** de alguien que ya tenga la tarea MANAGE, más `pages_manage_metadata`. Si
> estás en este problema es justamente porque no tenés ese token todavía. Sirve para agregar un
> segundo usuario, no para salir del huevo y la gallina.

### Sobre el token que no vence

El token de página que sale de un token de System User hereda su condición: **no vence por tiempo**.
Se invalida solo por hechos puntuales — que el administrador cambie la contraseña, que se le quite
la app, que se le saquen permisos, que se elimine el usuario del sistema.

⚠️ **Honestidad sobre el "token infinito":** sigue existiendo y funciona, pero la doc actual de Meta
recomienda lo contrario — *"Expiring tokens are a security best practice"* y *"All integrations
should adopt expiring tokens"*, y a algunos negocios directamente se lo fuerza a 60 días. Un
circuito montado sobre un token eterno tiene fecha de vencimiento aunque el token no la tenga.
Anotá de dónde salió y quién lo generó.

---

## Paso 5 — Suscribir la app a la página **[AUTO]**

**Este es el paso que hace que los mensajes lleguen.** Es el equivalente exacto de
`subscribed_apps` en WhatsApp, y se olvida igual de seguido: sin él, todo está verde, se pueden
mandar mensajes desde la API, y **no entra ni uno solo de vuelta**. No hay error en ningún lado.

```bash
python meta.py messenger --suscribir
```

Por dentro:

```
POST https://graph.facebook.com/v26.0/{PAGE_ID}/subscribed_apps
     subscribed_fields=messages,messaging_postbacks,message_deliveries
```

Esos tres son el valor por defecto. **Los campos se eligen con `--campos`**, separados por coma:

```bash
python meta.py messenger --suscribir \
  --campos messages,messaging_postbacks,message_deliveries,message_reads,message_echoes
```

Después de postear, el script hace el `GET` de vuelta y **solo canta "listo" si el GET lo
confirma**. Si el POST sale bien y el GET vuelve vacío, te avisa y corta.

🔴 **Va con el TOKEN DE PÁGINA, no con el del usuario ni con el del System User.** Es el error
número uno de este endpoint. La doc pide: *"A Page access token requested by a person who can
perform CREATE_CONTENT, MANAGE, or MODERATE task on the Page"*, más `pages_manage_metadata` y
`pages_show_list`.

### Qué campos suscribir

| Campo | Qué trae |
|---|---|
| `messages` | **El mensaje entrante. Sin esto no hay canal.** |
| `messaging_postbacks` | Los toques a botones y menús |
| `message_deliveries` | Confirmación de entrega |
| `message_reads` | Confirmación de lectura |
| `message_echoes` | Eco de lo que sale desde la página por otro lado |

Con los tres primeros alcanza para un agente que contesta, y son los que van por defecto. **Si el
canal va a Chatwoot, poné los cinco** con `--campos`: es la lista que pide su guía de configuración
de Facebook (`message_reads` y `message_echoes` incluidos), y son los que mantienen la conversación
sincronizada cuando alguien contesta desde la página.

### Verificación — barata y definitiva

```
GET https://graph.facebook.com/v26.0/{PAGE_ID}/subscribed_apps
```

Devuelve las apps suscritas con sus `subscribed_fields`. **Si `messages` no está en esa lista, el
canal no existe todavía**, por más que la URL del webhook figure verificada. Es la regla de siempre
con cualquier integración: después de escribir, leé de vuelta. Dos segundos de `GET` valen más que
media hora de suponer que quedó guardado.

Para desconectar: `DELETE` al mismo endpoint.

---

## Paso 6 — El webhook

Acá está la diferencia grande con los otros dos canales, y por eso Messenger es el único que no
obliga a pasar por el panel:

🟢 **Messenger SÍ se puede configurar por API.** El `object` de `POST /{app-id}/subscriptions`
acepta exactamente cuatro valores: `user`, **`page`**, `permissions` y `payments`. WhatsApp e
Instagram no están en esa lista (la referencia de la v26.0 los manda al panel de apps con todas las
letras). **`page` sí está.**

```bash
curl -s -X POST "https://graph.facebook.com/v26.0/{APP_ID}/subscriptions" \
  -d "object=page" \
  -d "callback_url=https://tu-servidor/bot" \
  -d "verify_token=EL_VERIFY_TOKEN_QUE_ELEGISTE" \
  -d "fields=messages,messaging_postbacks,message_deliveries" \
  -d "access_token={APP_ID}|{APP_SECRET}"
```

Se hace con **token de app** (`APP_ID|APP_SECRET`), no con el de página.

⚠️ **Este paso el script no lo hace por vos**: `meta.py webhook` simula, muestra el estado y pone el
override de WhatsApp, nada más. Lo que sí te da es la comprobación, que es lo que manda —
`GET /{APP_ID}/subscriptions` con objeto, URL y campos:

```bash
python meta.py webhook --estado
```

⚠️ **Y antes de mandarle esa URL a Meta, simulá.** El script le pega a tu URL igual que Meta
(`?hub.mode=subscribe&hub.challenge=...&hub.verify_token=...`) y exige un **200 con el cuerpo
exactamente igual al challenge**:

```bash
python meta.py webhook --simular --url https://tu-servidor/bot --token EL_VERIFY_TOKEN
```

Servidor caído, HTML de respuesta, certificado autofirmado, un espacio de más en el `verify_token`:
**qué síntoma es cada cosa y cómo se arregla está en `references/webhooks.md` §2.**

**El detalle completo de webhooks (verificación, campos, firma del cuerpo, overrides) está en
`references/webhooks.md`.** Acá alcanza con saber que para Messenger no hace falta ir al panel.

---

## Paso 7 — Conectarlo a Chatwoot

### ⛔ Lo que NO funciona (para no perder la tarde buscándolo)

`POST /api/v1/accounts/{id}/inboxes` — el endpoint estándar de bandejas de entrada — **no acepta
Facebook**. El
controlador tiene una lista blanca de tipos de canal: `web_widget`, `api`, `email`, `line`,
`telegram`, `whatsapp` y `sms`. Facebook e Instagram no están. No es un permiso ni un parámetro mal
puesto: no existe ese camino.

### ✅ El endpoint que sí existe (no está en la referencia pública)

```
POST {CHATWOOT_URL}/api/v1/accounts/{ACCOUNT_ID}/callbacks/register_facebook_page
```

Cuatro campos, exactamente:

| Campo | De dónde sale |
|---|---|
| `page_id` | `FB_PAGE_ID` del `.env` (paso 4) |
| `page_access_token` | `FB_PAGE_TOKEN` del `.env` (paso 4) |
| `user_access_token` | El token de usuario / System User (`META_TOKEN`) |
| `inbox_name` | Lo elegís vos: es el nombre que ven los agentes |

```bash
curl -sS -X POST "$CHATWOOT_URL/api/v1/accounts/$CHATWOOT_ACCOUNT_ID/callbacks/register_facebook_page" \
  -H "api_access_token: $CHATWOOT_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"page_id":"...","user_access_token":"...","page_access_token":"...","inbox_name":"Messenger"}'
```

Chatwoot crea el canal y la bandeja de entrada, **deriva solo el `instagram_id` de la página** y le
baja el avatar. El controlador **no tiene control de autorización propio**: le alcanza el Personal
Access Token de un usuario de esa cuenta, no hace falta super admin. Ojo: ese token se muestra en
*Ajustes del perfil → Token de acceso* solo si el usuario es administrador de la cuenta de Chatwoot.

> El curl de arriba es la fuente de verdad **y hoy es el único camino**: `chatwoot.py inbox --crear`
> arma la bandeja de WhatsApp, no la de Messenger. El `id` que devuelve la respuesta es el que va al
> `.env` como `CHATWOOT_INBOX_ID`.

### El endpoint hermano: listar las páginas desde Chatwoot

```
POST {CHATWOOT_URL}/api/v1/accounts/{ACCOUNT_ID}/callbacks/facebook_pages
     { "omniauth_token": "<token de usuario de Meta>" }
```

Chatwoot hace `GET /me/accounts` por vos (con la gema Koala, cambiando el token por uno de larga
duración con `FB_APP_ID`/`FB_APP_SECRET`) y devuelve las páginas **ya marcadas cuáles están
conectadas**. Sirve para armar el selector sin pasar por la interfaz, y para confirmar del lado de
Chatwoot que ve la misma página que vos.

Y para cuando un token se invalida:

```
POST {CHATWOOT_URL}/api/v1/accounts/{ACCOUNT_ID}/callbacks/reauthorize_page
     { "inbox_id": ..., "omniauth_token": "..." }
```

### La URL del webhook de Chatwoot para Messenger

```
{FRONTEND_URL}/bot
```

**Es `/bot`, a secas.** No es `/webhooks/facebook` — esa ruta no existe. En el código está montado
como `mount Facebook::Messenger::Server, at: 'bot'`.

Las tres rutas de webhook de Chatwoot (Messenger `/bot`, Instagram `/webhooks/instagram`, WhatsApp
`/webhooks/whatsapp/{numero}`) están en `references/chatwoot.md` §5, con las trampas de cada una.

El token de verificación de Messenger es `FB_VERIFY_TOKEN`, una variable de la instalación de
Chatwoot (no del `.env` de la skill).

### Lo que hay que cargar en el servidor de Chatwoot

| Clave | Valor |
|---|---|
| `FB_APP_ID` | El de tu app de Meta |
| `FB_APP_SECRET` | El secreto de la app |
| `FB_VERIFY_TOKEN` | Lo inventás vos. **Idéntico al que pusiste en Meta.** |
| `FACEBOOK_API_VERSION` | `v18.0` por defecto |
| `ENABLE_MESSENGER_CHANNEL_HUMAN_AGENT` | `false` por defecto (ver abajo) |

⚠️ **El `.env.example` oficial de Chatwoot solo trae `FB_VERIFY_TOKEN`, `FB_APP_SECRET`, `FB_APP_ID`
e `IG_VERIFY_TOKEN`.** Las demás existen igual y funcionan por variable de entorno; simplemente no
están en el ejemplo. Copiar el ejemplo y creer que está completo es un clásico.

⚠️ **`FACEBOOK_API_VERSION` (`v18.0`) solo la usa el navegador** para inicializar el SDK JS de
Facebook. El backend de Messenger va por la gema Koala y no la mira. Si el canal no anda, este valor
casi nunca es la causa — no pierdas tiempo ahí.

---

## Las trampas de Chatwoot — síntoma primero

### 🔴 El remitente aparece como "John Doe" o sin nombre

**Qué ves:** el canal anda, los mensajes entran, pero el contacto no tiene nombre real: sale
"John Doe", vacío, o con un identificador.

**Qué pasa de verdad:** falta la configuración del **inicio de sesión con Facebook para Empresas** y,
sobre todo, **cargar el dominio de Chatwoot en "Dominios personalizados para el SDK"** dentro de la
app de Meta. Sin el dominio autorizado, Meta no le entrega a Chatwoot el perfil de la persona: te
manda el mensaje y no el nombre.

**Cómo se arregla:** en la app de Meta, agregá el producto **Inicio de sesión con Facebook para
Empresas** y cargá el dominio de tu Chatwoot en *Dominios personalizados para el SDK* (o en el campo
de dominios de la app, según cómo te lo muestre el panel). Después reconectá la bandeja de entrada
con `reauthorize_page`.

> ⚠️ Esto sale de la guía de configuración de Facebook de Chatwoot y del comportamiento reportado;
> **no está confirmado en la documentación de Meta**. Aplica al camino de
> la interfaz de Chatwoot ("Conectar con Facebook"). Si conectaste por el endpoint
> `register_facebook_page` de arriba, pasándole vos los dos tokens, este paso te lo salteás.

### El botón de Messenger aparece gris en Chatwoot

**Qué ves:** en *Ajustes → Entradas → Añadir*, Facebook está deshabilitado.

**Qué pasa de verdad:** falta `FB_APP_ID` (y `FB_APP_SECRET`) en la instalación.

**Lo que NO es:** `DISABLE_META_INBOX_CREATION`, que es donde todo el mundo pierde la hora. Por qué
no es esa bandera, con el fragmento de código que lo demuestra: `references/chatwoot.md` §9.

### Cambiaste la variable de entorno, reiniciaste, y sigue igual

**Qué pasa de verdad:** Chatwoot lee primero la base de datos y **solo si el valor está vacío** cae
a la variable de entorno. Si ese ajuste ya se cargó alguna vez, **el entorno no lo pisa: la base
gana siempre.**

**Cómo se arregla:** editalo desde la consola de Super Admin, que es la URL exacta:

```
{CHATWOOT_URL}/super_admin/app_config?config=facebook
```

Esa pantalla edita `FB_APP_ID`, `FB_VERIFY_TOKEN`, `FB_APP_SECRET`, `IG_VERIFY_TOKEN`,
`FACEBOOK_API_VERSION` y `ENABLE_MESSENGER_CHANNEL_HUMAN_AGENT`. No hay API para escribir estos
ajustes: es un formulario del panel.

---

## 🔴 La trampa propia de Messenger: la app en modo desarrollo

**Qué ves:** conectaste todo, el diagnóstico da verde, le pedís a alguien que le escriba a la página
para probar… y no llega nada. Ningún error, ninguna pista.

**Qué pasa de verdad:** 🔴 **en modo Desarrollo los webhooks no llegan, o llegan solo a quien tiene
rol en la app.** La doc de la plataforma de Instagram dice lo primero, textual: *"Apps must be set
to Live in the App Dashboard to receive webhook notifications"*. En Messenger, en la práctica,
entran los mensajes de quien tiene rol (administrador, desarrollador, evaluador) y de nadie más. Es
el mismo mecanismo del Acceso Estándar: alcanza para activos propios y para gente con rol, nadie
más.

**Cómo se arregla — en los dos casos es lo mismo: pasar la app a Activo (Live) antes de decir que algo está
roto.** Mientras tanto, **probá con la cuenta del administrador de la app, no con un tercero**: que
le escriba a la página el mismo Facebook desde el que la creaste. Si con ese entra y con el amigo
no, no hay nada roto, es el modo de la app. Y si no entra nada **ni siquiera** con la cuenta del
administrador, es la otra mitad de la regla: no busques más, poné la app en Activo (Live).

Para tu propia página, pasar a Activo (Live) no necesita revisión — solo que la app tenga los datos
obligatorios cargados (política de privacidad, categoría, ícono).

---

## La ventana de 24 horas

Un agente automático contesta **dentro de las 24 horas** desde que la persona escribió. Eso es lo
normal y no necesita nada especial.

Para responder **después** de esa ventana (hasta 7 días) existe la funcionalidad **Human Agent**,
y ahí sí se cae el "sin trámite": pide **revisión de app Y verificación del negocio**. En Chatwoot
es el interruptor `ENABLE_MESSENGER_CHANNEL_HUMAN_AGENT`, que viene en `false`, y prenderlo del lado
de Chatwoot no te otorga nada del lado de Meta.

**Regla práctica:** no diseñes ningún circuito que dependa de contestar pasadas las 24 horas. Si
tiene que responder tarde, es un mail o un WhatsApp con plantilla, no Messenger.

> ⚠️ Dato con confianza media, tomado del registro de cambios de Messenger: **desde el 27/04/2026 las
> etiquetas de mensaje `CONFIRMED_EVENT_UPDATE`, `ACCOUNT_UPDATE` y `POST_PURCHASE_UPDATE` quedaron
> deprecadas** y las llamadas que las usen devuelven error 100. No afecta a un agente que contesta
> dentro de la ventana. Reconfirmalo antes de apoyarte en eso.

---

## Probar de punta a punta

```bash
python meta.py diagnostico
```

Para Messenger chequea dos cosas y las dos importan:

1. `GET /me/accounts` → qué páginas ve el token.
2. `GET /{PAGE_ID}/subscribed_apps` con el token de página → si la app está suscrita y con qué
   campos.

Después, la prueba honesta: **escribile a la página desde el Facebook del administrador** y mirá que
la conversación aparezca en Chatwoot (o la ejecución en n8n).

⚠️ **Antes de diagnosticar nada, confirmá a qué página le estás escribiendo**: con dos páginas
parecidas conviviendo (la vieja y la nueva, o la de otra sucursal) vas a diagnosticar un canal sano
durante media hora. Por qué esto está primero: `references/errores.md` §A.4.

Cuando no entra nada, el orden para buscar es este y no otro:

1. ¿`messages` está en `subscribed_apps`? → el 80% de las veces es esto.
2. ¿La app está en modo Desarrollo? Probá con la cuenta del administrador; si ni así entra, pasala
   a Activo (Live).
3. ¿El webhook verifica? (`webhook --simular`)
4. ¿La página que probás es la que conectaste?

---

## Lo que este circuito NO resuelve

1. **Servir páginas de TERCEROS.** Conectar la página de un cliente que no sos vos necesita **Acceso
   Avanzado**, que se pide permiso por permiso desde la revisión de app, exige tener el negocio
   verificado antes, y tarda días. La excepción del titular es literal: *tu propia página*.
   - ⚠️ Por eso la guía de Chatwoot pide Acceso Avanzado para Messenger: asume que vas a conectar
     páginas ajenas. Para la tuya, Meta dice explícitamente que no hace falta. Las dos cosas son
     ciertas: cambia el caso.
2. **Crear la app y agregarle el producto Messenger.** No hay API. Son los dos únicos pasos de
   navegador de todo este documento.
3. **Responder pasadas las 24 horas** (Human Agent): revisión + verificación del negocio.
4. **Crear la bandeja de entrada de Messenger con el endpoint estándar de bandejas de Chatwoot.** No
   existe: va por `callbacks/register_facebook_page`.
5. **Elegir por vos qué página conectar.** Si hay más de una, el script muestra y pregunta.
6. **Que el agente conteste bien.** Esta skill termina cuando el mensaje entra y sale. Lo que el
   agente dice es prompt, herramientas y modelo — otro problema.

---

## Lo que queda en el `.env`

| Clave | Quién la escribe | Qué es |
|---|---|---|
| `META_APP_ID` | a mano | ID de la app |
| `META_APP_SECRET` | a mano | Para el token de app (`APP_ID\|APP_SECRET`) y `debug_token` |
| `META_TOKEN` | a mano | Token del System User (`graph.facebook.com`) |
| `FB_PAGE_ID` | **el script** | ID de la página, salido de `/me/accounts` |
| `FB_PAGE_TOKEN` | **el script** | Token de página. **No vence.** |
| `CHATWOOT_URL` · `CHATWOOT_TOKEN` · `CHATWOOT_ACCOUNT_ID` | a mano | Chatwoot |
| `CHATWOOT_INBOX_ID` | **el script** | La bandeja de entrada creada |

**Ningún ID se copia de una pantalla: se le pide a la API.** Meta muestra identificadores parecidos
en pantallas distintas y no son el mismo.

---

## Y si además querés los mensajes directos de Instagram

Tener la página conectada habilita el **otro** camino de Instagram: los mensajes directos por
Facebook Login, que se manejan con la API de mensajería de Instagram de Messenger Platform. Ese
camino pide **cinco** permisos, no dos: `instagram_basic`, `instagram_manage_messages`,
`pages_manage_metadata`, `pages_read_engagement` y `pages_show_list`. Es, por dentro, el camino que
usan las plataformas de mensajería de terceros (GoHighLevel y parecidas) — y es la razón de que el
identificador de cuenta de Instagram que muestran esas plataformas no sea el mismo que devuelve
`graph.instagram.com`. Son dos identificadores distintos de la misma cuenta y no son
intercambiables.

**No lo mezcles con el camino de Instagram Login** (`graph.instagram.com`, sin página de Facebook),
que es el que se usa para métricas y publicación.

- El circuito completo de Instagram Login (el rol de evaluador, los dos identificadores, la escalera
  de esperas del límite de llamadas, y por qué los mensajes directos suelen delegarse en una
  plataforma que ya tenga aprobado el Acceso Avanzado en vez de pedirlo uno mismo), más el resumen
  de las diferencias entre los dos caminos, está en **`references/instagram.md`**. No está repetido
  acá a propósito.

---

## Referencias cruzadas

| Si necesitás… | Andá a |
|---|---|
| Verificar la URL, los campos, la firma del cuerpo, los overrides | `references/webhooks.md` |
| El circuito de WhatsApp Cloud (register, PIN, `subscribed_apps`) | `references/whatsapp.md` |
| Instagram (los dos caminos y cuál usar) | `references/instagram.md` |
| Bandeja de entrada, etiquetas y webhook de Chatwoot hacia n8n | `references/chatwoot.md` |
| Un error concreto de Meta y qué significa de verdad | `references/errores.md` |
| Conectar la cuenta de un cliente sin entrar a su Business Manager | `references/whatsapp.md`, al final |
