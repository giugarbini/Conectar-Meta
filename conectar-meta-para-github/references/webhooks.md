# Webhooks de Meta — lo que comparten WhatsApp, Instagram y Messenger

Este es el paso donde se traba todo el mundo. No es que sea difícil: es que Meta no te dice qué
está mal. Apretás *Verificar y guardar*, no pasa nada, y no hay ningún mensaje de error que sirva.
Perder horas acá la primera vez es lo normal, y casi siempre es por dos o tres cosas que se
repiten en todas las puestas en producción.

Este documento es para que eso no vuelva a pasar. Está verificado contra la referencia oficial de
la **v26.0** (la versión vigente a agosto de 2026) y contra el código de Chatwoot.

---

## 1. Qué es un webhook de Meta, en dos minutos

Un webhook es Meta pegándole a **tu** servidor cuando pasa algo. Al revés de lo normal: vos no
preguntás "¿hay mensajes nuevos?", Meta te avisa.

Tiene **dos fases distintas** y confundirlas es el 80% del problema:

```
FASE 1 — VERIFICACIÓN (una sola vez, cuando apretás "Verificar y guardar")
   Meta  ── GET  https://tu-servidor/webhook?hub.mode=subscribe
                                            &hub.challenge=1158201444
                                            &hub.verify_token=EL_QUE_VOS_INVENTASTE ──►  vos
   vos   ── 200 OK · cuerpo: 1158201444 ────────────────────────────────────────────►  Meta
                              ↑ el challenge PELADO, sin comillas, sin JSON, sin HTML

FASE 2 — ENTREGA (para siempre, cada vez que alguien te escribe)
   Meta  ── POST https://tu-servidor/webhook  {"entry":[...]} ──►  vos
   vos   ── 200 OK ─────────────────────────────────────────────►  Meta
```

**La fase 1 es la que se traba.** Meta le pega a tu URL **en el momento exacto en que apretás el
botón**. Si tu servidor no está arriba en ese segundo, no hay reintento, no hay cola, no hay
segunda oportunidad automática: Meta directamente **no guarda los cambios** y te deja la pantalla
igual que antes.

### Los tres parámetros del GET

| Parámetro | Qué trae | Qué tenés que hacer |
|---|---|---|
| `hub.mode` | siempre `subscribe` | ignoralo o chequealo, da igual |
| `hub.verify_token` | el texto que vos escribiste en el campo *Verify token* | compararlo con el tuyo. Si no coincide, devolvé 403 |
| `hub.challenge` | un número al azar que inventa Meta | **devolvelo tal cual, con 200** |

### Los requisitos del endpoint (los pide Meta, no son opinión)

- **HTTPS obligatorio**, con *"valid TLS or SSL digital security certificate, correctly configured
  and installed"*.
- 🔴 **Certificados autofirmados NO se admiten.** Está escrito así en la doc. Si estás probando con
  un certificado casero, esto no va a andar nunca y el error no te lo va a decir.
- **El servidor tiene que estar respondiendo EN ESE MOMENTO.** Si el contenedor está reiniciando,
  si el túnel se cayó, si el dominio todavía no propagó: falla.
- La URL de `override_callback_uri` (ver §4) tiene un **tope de 200 caracteres**.

---

## 2. Simulá el GET antes de apretar Verificar

Esta es la única cosa de todo el documento que hay que hacer siempre. Cuesta 5 segundos y se lleva
puesto el atasco entero.

### Con la skill

```bash
python meta.py webhook --simular --url https://TU-SERVIDOR/webhook --token EL_QUE_ELEGISTE
```

Le pega a tu URL exactamente como lo haría Meta y exige **200 con el cuerpo exactamente igual al
challenge**. Si el servidor está caído, si devuelve HTML, si el token no coincide o si el
certificado es autofirmado, te lo dice ahí y **no llama a Meta**.

### A mano, con curl

```bash
curl -s -w '\n--- HTTP %{http_code}\n' \
  "https://TU-SERVIDOR/webhook?hub.mode=subscribe&hub.challenge=1234&hub.verify_token=EL_QUE_ELEGISTE"
```

Lo que TIENE que salir:

```
1234
--- HTTP 200
```

Nada más que eso. Ni un espacio de más, ni comillas, ni `{"challenge":"1234"}`, ni una página HTML.

| Lo que ves | Qué pasa de verdad | Cómo se arregla |
|---|---|---|
| `curl: (7) Failed to connect` | El servidor no está arriba o el puerto no está abierto | Levantalo. Meta no reintenta. |
| `curl: (60) SSL certificate problem` | Certificado autofirmado o mal instalado | Certificado real. **No uses `-k` para "arreglarlo"**: Meta no ignora certificados, así que lo estarías tapando. |
| Código `301` / `302` | La URL que estás por pegar no es la que responde | Pegá la URL final, la de después de la redirección. `curl` no sigue redirecciones salvo con `-L`. |
| Código `200` pero sale HTML | Le estás pegando a la web, no al endpoint | Revisá la ruta (ver §8 para las de Chatwoot). |
| Código `403` | El `verify_token` no coincide | §9. Casi siempre es un espacio al final. |
| Sale `1234` pero también otras cosas | Tu servidor imprime de más | El cuerpo tiene que ser el challenge y nada más. |

⚠️ **En PowerShell, `curl` es un alias de `Invoke-WebRequest` y no acepta estos parámetros.** Usá
`curl.exe` con el punto exe, o corré el comando desde Git Bash.

---

## 3. 🔴 EL HALLAZGO QUE DEFINE TODO: la callback URL de la app va A MANO

Esto es lo primero que hay que saber, porque define qué puede prometer la skill y qué no.

**Los webhooks de WhatsApp y de Instagram NO se configuran con `POST /{app-id}/subscriptions`.**

La referencia oficial de la v26.0 lo dice con estas palabras, para los dos:

> *"No se admite Webhooks de WhatsApp. Los webhooks de WhatsApp deben configurarse mediante el panel
> de apps."*

Y el propio endpoint lo confirma desde otro lado: el parámetro `object` de
`POST /{app-id}/subscriptions` es un enum que **solo acepta cuatro valores**:

```
object: user | page | permissions | payments
```

No existe `whatsapp_business_account`. No existe `instagram`. El endpoint funciona perfecto —
recibe `object`, `callback_url`, `fields`, `verify_token`, `include_values`, pide **app access
token** (no el de usuario ni el de System User) y devuelve `{"success": true}`— pero **solo para
esos cuatro objetos**.

**Traducido a lo que hacés:** poner la **Callback URL** y el **Verify token** de la app es un paso
de navegador, sí o sí. Punto. Si alguien te promete una skill que configura el webhook de WhatsApp
por API, te está mintiendo o no lo probó.

### Dónde está esa pantalla (y por qué no le digas "el paso 2")

> *App Dashboard → tu app → **WhatsApp → Configuration*** → campo **Callback URL** + campo
> **Verify token** → botón **Verify and save** → y después tildar el campo de webhook **`messages`**,
> que es un tilde aparte.

Con el caso de uso nuevo, la ruta es *App Dashboard → Use cases → Customize → Configuration*.

⚠️ **No le digas "el paso 2 de la izquierda".** Es como termina nombrándolo casi todo el mundo
mientras lo está haciendo, y es una etiqueta que no existe: Meta no numera los paneles del menú
(Quickstart / API Setup / Configuration) y los viene renombrando y moviendo a "Use cases". De
hecho, en el Get Started oficial el webhook es el paso 4 y el paso 2 es *"Start using the API"*, así
que el apodo además apunta a otra cosa. Decí siempre **"WhatsApp → Configuration, donde dice
Callback URL y Verify token"**, que eso no cambia y se encuentra igual aunque Meta mueva el menú.

### La contradicción que hay en la propia doc de Meta, dicha de frente

Hay otra página oficial de Meta que sugiere que esto **sí** se puede configurar por la Application
Subscriptions API con un app access token. O sea: Meta se contradice a sí misma, y de ahí sale el
mito que circula en los tutoriales.

**Cómo se resuelve sin perder una tarde:** no lo intentes. Y si heredás un script que dice haberlo
hecho, comprobalo con el GET — es lo único que manda:

```bash
curl -s "https://graph.facebook.com/v26.0/{APP_ID}/subscriptions?access_token={APP_ID}|{APP_SECRET}"
```

Si el GET no devuelve tu objeto con tu URL y con `messages` entre los `active_fields`, **no quedó
configurado**, por más que el script te haya dicho que sí. Ahí vas al panel y listo.

**Regla dura de la skill: nunca reportar "listo" sin el GET de confirmación.**

> El único de los tres canales que entra por esa puerta es **Messenger**, con `object=page`. Ese sí.

---

## 4. Lo que SÍ es automatizable: la salida elegante

Acá está la parte buena, y es más potente de lo que parece.

### 4.1 Suscribir la app a la cuenta de WhatsApp

```
POST /v26.0/{WABA_ID}/subscribed_apps
```

Sin cuerpo. Suscribe la app a esa cuenta de WhatsApp, usando la callback por defecto de la app.

🔴 **Verificar la callback URL no suscribe nada, y esto no se hace solo.** Sin este POST el número
queda `CONNECTED`, mandás mensajes desde la API y **no te llega ninguno de vuelta**, sin un error en
ningún lado: es el clásico "está todo verde y el bot no contesta". Por qué es la causa número uno, y
por qué a veces parece que se suscribió automáticamente: `references/errores.md` §A.1.

Con la skill es `python meta.py whatsapp --suscribir`. Y verificalo siempre:

```bash
curl -s "https://graph.facebook.com/v26.0/{WABA_ID}/subscribed_apps?access_token={META_TOKEN}"
```

### 4.2 El override por cuenta — UNA app, muchos clientes

El mismo endpoint acepta dos parámetros **opcionales**:

```bash
curl -s -X POST "https://graph.facebook.com/v26.0/{WABA_ID}/subscribed_apps" \
  -H "Authorization: Bearer {META_TOKEN}" \
  -d '{"override_callback_uri":"https://cliente-1.tu-servidor.com/webhook",
       "verify_token":"el-que-vos-elegiste-para-ese-cliente"}'
```

| Parámetro | Qué hace |
|---|---|
| `override_callback_uri` | URL de webhook propia para ESA cuenta de WhatsApp (máx. 200 caracteres) |
| `verify_token` | el token de verificación de esa URL |

**Para qué sirve de verdad — el caso del consultor con varios clientes:**

Sin esto, cada cliente nuevo te obliga a crear una app de Meta aparte (con su verificación, su
panel, su configuración) porque la callback URL es **una sola por app**. Con esto:

```
UNA app de Meta
├── WABA del cliente A  → https://tu-servidor/webhooks/whatsapp/+5491111111111
├── WABA del cliente B  → https://tu-servidor/webhooks/whatsapp/+5492222222222
└── WABA del cliente C  → https://n8n-del-cliente-c.com/webhook/xxxx
```

Cada cliente recibe sus mensajes en su propia URL, **sin tocar la configuración global de la app**
— o sea, sin volver a pasar por el paso de navegador de §3 nunca más. Este es el único paso de la
skill que escala a 20 clientes sin que se te vuelva un trabajo manual.

### 4.3 El override por número

Todavía más fino: se puede poner a nivel de **número**, no de cuenta.

```bash
curl -s -X POST "https://graph.facebook.com/v26.0/{PHONE_NUMBER_ID}" \
  -H "Authorization: Bearer {META_TOKEN}" \
  -d '{"webhook_configuration": {
         "override_callback_uri": "https://ventas.tu-servidor.com/webhook",
         "verify_token": "el-token-de-esa-url"}}'
```

Sirve cuando un mismo cliente tiene dos números que van a sistemas distintos (ventas y soporte, por
ejemplo).

### 4.4 La precedencia — el orden en que Meta decide

```
número  →  cuenta de WhatsApp (WABA)  →  callback por defecto de la app
```

Textual de la doc: *"The system checks in this order: business phone number override → WABA
override → app default."*

O sea: si un número tiene override, gana el del número. Si no, el de la WABA. Si no, la URL de la
app (la que pusiste a mano en §3).

### 4.5 ⚠️ Las dos trampas del override

**Trampa 1 — postear sin parámetros BORRA el override.**

- **Qué ves:** los mensajes de un cliente dejan de llegar de golpe, sin que nadie haya tocado nada
  en el panel de Meta.
- **Qué pasa de verdad:** alguien (o un script tuyo, o Chatwoot al recrear una bandeja) hizo
  `POST /{WABA_ID}/subscribed_apps` **sin cuerpo** para "asegurarse de que estaba suscrita". Eso
  suscribe la app **y le borra el callback alternativo**: los webhooks vuelven a irse a la URL por
  defecto de la app, que probablemente sea la de otro cliente o ninguna.
- **Cómo se arregla:** volver a mandar el POST **con** `override_callback_uri` + `verify_token`. Y
  en el código: nunca llamar a `subscribed_apps` "por las dudas" — primero `GET`, y si ya está
  suscrita, no toques nada.

**Trampa 2 — los webhooks de estado de plantillas NO respetan el override.**

- **Qué ves:** los mensajes llegan perfecto a la URL del cliente, pero los avisos de "tu plantilla
  fue aprobada / rechazada" no aparecen nunca en ese sistema.
- **Qué pasa de verdad:** el override solo aplica a un conjunto de eventos: `messages`,
  `message_echoes`, `calls`, `consumer_profile`, `messaging_handovers`, actualizaciones de grupo,
  `smb_message_echoes`, `smb_app_state_sync`, `history` y `account_settings_update`. Los webhooks
  **de plantillas y de cuenta siempre van a la callback por defecto de la app**.
- **Cómo se arregla:** no se arregla, se diseña. Si vas a manejar aprobaciones de plantillas, ese
  circuito escucha en la URL de la app, no en la del cliente. Si armaste toda la arquitectura
  asumiendo que todo respeta el override, esos eventos se te pierden en silencio.

### 4.6 Chatwoot ya hace esto solo (verificado en el código)

Si el canal lo maneja **Chatwoot**, el paso a mano de §3 te lo podés ahorrar: al crear el canal de
WhatsApp Cloud hace por vos el override de §4.2 (arma la callback, genera el verify token y suscribe
los campos). Cómo lo hace, cuáles suscribe y el requisito duro de `FRONTEND_URL` bien cargada:
`references/chatwoot.md` §2.

⚠️ **No lo des por hecho.** No todas las versiones lo hacen y no vas a ver ningún error: mirá
`GET /{WABA_ID}/subscribed_apps` y fijate si la callback que aparece es la de Chatwoot. Si no está,
el flujo manual de Chatwoot te da la URL y el verify token para que los pegues vos en Meta.

---

## 5. Los campos (fields): qué suscribir en cada canal

### La confusión madre: son TRES cosas distintas

```
1. VERIFICAR LA URL          → Meta te pega el GET y vos devolvés el challenge   (§2)
2. TILDAR EL CAMPO messages  → un tilde aparte, en el mismo panel                (§5)
3. SUSCRIBIR LA APP A LA CUENTA → POST /{WABA_ID}/subscribed_apps                (§4.1)
```

Hacer 1 no hace 2. Hacer 1 y 2 no hace 3. Y ninguna de las tres tira error si falta otra.

🔴 **La URL verificada SIN el campo `messages` es exactamente el "verifiqué todo y no llega
nada".** La pantalla queda en verde, el diagnóstico da bien, y no entra un solo mensaje. Es la causa
número dos de todo este documento.

### Tabla por canal

| Canal | Campos a suscribir | Dónde |
|---|---|---|
| **WhatsApp** | `messages` · `message_template_status_update` (si te importan las aprobaciones de plantillas) | tilde en *WhatsApp → Configuration*, o en el `fields` del override |
| **WhatsApp por Chatwoot** | `messages` · `smb_message_echoes` (+ `calls` si aplica) | lo pone Chatwoot solo (§4.6) |
| **Instagram** | `messages` (el de mensajes directos) | tilde en el panel del producto Instagram |
| **Messenger** | `messages` · `messaging_postbacks` · `message_deliveries` · `message_reads` · `message_echoes` | `subscribed_fields` del POST (§6) o tilde en el panel |

⚠️ **Instagram — el campo de "visto".** La doc de Chatwoot y el panel muestran, al lado de
`messages`, un campo para los mensajes vistos. **El nombre exacto no está confirmado en el material
verificado** (aparece como `messages_seen` en unos lados y `messaging_seen` en otros según la
versión). Tildalo desde el panel y **copiá el nombre que muestre tu panel**; no lo escribas fijo en
un script sin haberlo mirado.

⚠️ **Messenger — los nombres.** La lista de arriba es la que da la documentación de Chatwoot
textual. Si en tu panel figuran como `messaging_reads` / `messaging_echoes`, son los mismos eventos
con el nombre que usa esa versión del panel: tildá los que estén, no inventes nombres.

### Instagram: el techo que no se corre con nada

- `messages` (mensajes directos) por Instagram Login pide `instagram_business_basic` +
  `instagram_business_manage_messages`. **La doc no le pone el cartel de Acceso Avanzado**, pero
  tampoco lo confirma por escrito: probalo con la cuenta propia antes de prometerlo.
- 🔴 **`comments` y `live_comments` piden Acceso Avanzado sí o sí.** La doc lo dice dos veces y sin
  excepción por ser tu propia cuenta: *"Advanced Access is required to receive comments and
  live_comments webhook notifications."* Y Acceso Avanzado arrastra **App Review + verificación del
  negocio**: tres trámites, no uno.
- Consecuencia concreta, y es la que más sorprende: **el clásico auto-DM del "comentá LA PALABRA y
  te lo mando" no se puede armar con la API propia sin pasar antes por App Review.** La respuesta
  privada al comentario (`POST /{IG_ID}/messages`, ventana de 7 días) es técnicamente perfecta y no
  es el problema; el problema es **el disparador**, que es el webhook de comentarios, y ese está
  detrás del Acceso Avanzado. Por eso las plataformas de terceros que ya tienen ese acceso aprobado
  (GoHighLevel, ManyChat y similares) siguen siendo el camino corto para ese automatismo: no es que
  hagan algo que la API no hace, es que ellas ya pasaron el trámite. Si lo querés propio, el costo
  no es programarlo: es App Review + verificación del negocio.

> El circuito completo de Instagram Login (el rol de evaluador y cómo se acepta, los dos IDs
> distintos que tiene la misma cuenta, y la escalera de esperas del límite de llamadas) está en
> `references/instagram.md`. No se repite acá.

---

## 6. Messenger: suscribir la PÁGINA

Messenger es el único de los tres canales que se monta entero por API, y encima **sobre tu propia
página no necesita Acceso Avanzado**: *"Not required if you only send and receive messages for your
own Facebook Page."*

```bash
# 1. sacar el token DE PÁGINA (sale del System User, así que no vence)
curl -s "https://graph.facebook.com/v26.0/me/accounts?fields=id,name,access_token&access_token={META_TOKEN}"

# 2. suscribir la app a la página — OJO: con el PAGE TOKEN, no el de usuario
curl -s -X POST "https://graph.facebook.com/v26.0/{PAGE_ID}/subscribed_apps" \
  -d "subscribed_fields=messages,messaging_postbacks,message_deliveries" \
  -d "access_token={PAGE_TOKEN}"

# 3. verificar
curl -s "https://graph.facebook.com/v26.0/{PAGE_ID}/subscribed_apps?access_token={PAGE_TOKEN}"
```

O con la skill:

```bash
python meta.py messenger                 # guarda FB_PAGE_ID y FB_PAGE_TOKEN en el .env
python meta.py messenger --suscribir     # y suscribe la app a la página
```

⚠️ **El token de PÁGINA, no el de usuario.** Es el error más común de este paso: con el token de
usuario la llamada te la rechaza, o peor, te suscribe otra cosa y creés que quedó hecho.

Requisitos: permisos `pages_manage_metadata` + `pages_show_list`, y la persona que pidió el token
tiene que tener la tarea `CREATE_CONTENT`, `MANAGE` o `MODERATE` en la página.

⚠️ **La callback URL de Messenger sí se puede poner por API**: es el único `object` de los tres que
existe en el enum (`object=page`, §3).

---

## 7. La app tiene que estar en modo Activo (Live)

- 🔴 **En modo Desarrollo los webhooks no llegan, o llegan solo a quien tiene rol en la app.** La
  doc de la plataforma de Instagram dice lo primero, textual: *"Apps must be set to Live in the App
  Dashboard to receive webhook notifications"*. En Messenger, en la práctica, entran los mensajes de
  quien tiene rol (administrador, desarrollador, evaluador) y de nadie más. **En los dos casos el
  arreglo es el mismo: pasar la app a Activo (Live) antes de decir que algo está roto.**
- Se cambia con el interruptor de arriba del App Dashboard. **No hay API para esto**: no existe
  ningún endpoint publicado para cambiar el modo, es un paso de navegador.
- Todas las apps nuevas nacen en Desarrollo.

**Cómo detectarlo sin entrar al panel:** pedile a alguien SIN rol en la app que le escriba al número
o a la página. Si su mensaje entra, ya está en Activo. Si entra solo el tuyo, es el modo de la app y
no el webhook.

---

## 8. Las rutas de webhook de Chatwoot

Las tres rutas que se pegan del lado de Meta cuando el sistema del cliente es Chatwoot (Messenger
`{URL}/bot`, Instagram `{URL}/webhooks/instagram`, WhatsApp `{URL}/webhooks/whatsapp/{numero}`)
están en `references/chatwoot.md` §5, con las trampas de cada una.

Lo que importa acá: **las tres responden GET** (la verificación de la fase 1) **y POST** (los
eventos de la fase 2), así que las podés simular con el curl de §2 tal cual antes de apretar
*Verificar y guardar*.

---

## 9. El verify_token

**Lo inventás vos.** No es un dato que te dé Meta ni que tengas que buscar en ningún lado. Es una
cadena arbitraria que sirve para que tu servidor sepa que el GET que le llegó es de Meta y no de
cualquiera.

Las reglas:

1. **Tiene que ser IDÉNTICO en los dos lados**: el que ponés en el campo *Verify token* de Meta y el
   que tu servidor compara.
2. 🔴 **Sin espacios al final.** Es el error más tonto y el más frecuente: se copia de un chat o de
   un documento y se lleva un espacio o un salto de línea pegado. Meta manda el token limpio, tu
   servidor compara contra uno con espacio, no coincide, devuelve 403, y la pantalla de Meta no te
   dice nada.
3. Que no tenga tildes, ñ, ni espacios en el medio. Letras, números y guiones.
4. No es una credencial de acceso: no da permisos sobre nada. Si se filtra, no pasa gran cosa. Aun
   así, va al `.env` como todo lo demás.

**Quién lo elige, según el caso:**

| Situación | Quién inventa el token |
|---|---|
| Servidor propio (n8n, un endpoint tuyo) | vos, y lo ponés en los dos lados |
| Chatwoot, canal de WhatsApp | **lo genera Chatwoot solo** y no te lo pide en el formulario. Lo sacás con `python chatwoot.py callback` |
| Chatwoot, Instagram | está en la configuración de la instalación (`IG_VERIFY_TOKEN` **o** `INSTAGRAM_VERIFY_TOKEN`) |
| Chatwoot, Messenger | `FB_VERIFY_TOKEN` de la instalación |

⚠️ **Chatwoot acepta DOS tokens distintos para Instagram** (`IG_VERIFY_TOKEN` e
`INSTAGRAM_VERIFY_TOKEN`) y es fuente número uno de confusión. **La salida limpia es poner el mismo
valor en los dos.** Cuál valida cada canal y de dónde sale: `references/chatwoot.md` §4.

---

## 10. Tabla de errores propios de webhooks

| Código | Lo que dice Meta | Qué pasa de verdad | Cómo se arregla |
|---|---|---|---|
| **422** | `Webhook callback URL is not reachable or invalid` | Meta le pegó a tu URL y no le contestó bien: servidor caído, no devuelve el challenge, certificado autofirmado, o el `verify_token` no coincide | `webhook --simular` **antes** de apretar *Verificar y guardar* o de mandar el override (§2). Este error es 100% evitable. |
| **400** | `Invalid URI format or malformed request` | La URL está mal escrita (le falta `https://`, tiene espacios, pasa los 200 caracteres) | Pegala del navegador, no la escribas a mano |
| **401** | `Missing/invalid access token` | Token vencido, o estás usando el que no es (un token de Instagram Login contra `graph.facebook.com`) | `python meta.py diagnostico` te dice cuál tenés |
| **403** | `Insufficient permissions for this WABA` | El token existe y vive, pero **al System User no le asignaron esa cuenta de WhatsApp** — solo la app | Business Settings → System Users → *Asignar activos* → la WABA con control total |
| **404** | `WABA not found` | El ID que estás mandando no es el de la cuenta de WhatsApp (casi siempre es el del portafolio) | Pediselo a la API: `GET /{BUSINESS_ID}/owned_whatsapp_business_accounts` |
| **500** | `Server error` | De Meta, y suele ser transitorio | Reintentar con espera. No cambies nada de tu lado todavía. |

⚠️ El **403 y el 404 se confunden todo el tiempo** porque los dos parecen "puse mal el ID". El 403
es de permisos y el 404 es de existencia. Si el ID lo sacaste de la API y aun así da 403, es
asignación de activos, no el número.

---

## 11. "No me llega nada" — el orden exacto para revisar

Cuando el síntoma es *"está todo verde y el bot no contesta"*, revisá en este orden. Está ordenado
por cuántas veces fue cada uno, no por cuál es más fácil.

```
1. ¿A qué número le estás escribiendo?
   → El síntoma clásico: el webhook está sano, los mensajes entran perfecto, pero la prueba se hizo
     contra el número viejo y caen en la bandeja de antes. Antes de tocar nada de Meta, confirmá
     contra qué número estás probando: `python meta.py probar --entrante` imprime el exacto.

2. ¿La app está en modo Activo (Live)?                                          (§7)
   → En Desarrollo no llega nada, o llega solo lo de quien tiene rol en la app.
     Sin error en ningún lado, en los dos casos.

3. ¿La app está suscrita a la cuenta de WhatsApp?                      (§4.1)
   → GET /{WABA_ID}/subscribed_apps. Si viene vacío, es esto.

4. ¿Está tildado el campo `messages`?                                  (§5)
   → GET /{APP_ID}/subscriptions → mirá `active_fields`.
     La URL verificada sin `messages` es el "verifiqué todo y no llega nada".

5. ¿Tu URL contesta el challenge AHORA mismo?                          (§2)
   → El curl de §2. Puede haber verificado hace un mes y estar caída hoy.

6. ¿La callback que ve Meta es la que vos creés?                       (§4.5)
   → Un POST a subscribed_apps sin parámetros le borra el override a la WABA.

7. ¿El número está CONNECTED?
   → GET /{WABA_ID}/phone_numbers → campo `status`. Si dice PENDING, falta el register.
     Ver references/whatsapp.md.

8. Recién ahora: mirá el sistema que recibe (Chatwoot, n8n).
```

O de una:

```bash
python meta.py diagnostico
```

Los chequeos 3 y 4 de esa lista —"¿está suscrita la app?" y "¿está el campo `messages`?"— son los
dos que el diagnóstico chequea por vos, y son justo los que nunca dan error por su cuenta.

---

## En una línea

**Lo que va a mano:** la Callback URL y el Verify token de la app, en *WhatsApp → Configuration*
(WhatsApp e Instagram), el tilde del campo `messages`, y pasar la app a Activo (Live).

**Lo que hace el script:** simular el GET antes de que lo haga Meta, suscribir la app a la cuenta,
los overrides por cuenta y por número, suscribir la página de Messenger, y verificar cada una de
esas cosas con su GET.

**Lo que nunca se hace:** reportar "listo" sin el GET de confirmación.
