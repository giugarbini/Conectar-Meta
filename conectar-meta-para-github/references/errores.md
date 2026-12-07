# La tabla maestra de errores — qué ves, qué pasa de verdad, cómo se arregla

Este archivo se lee **cuando algo falla**, no antes. Está ordenado **por síntoma**, porque el
síntoma es lo único que tenés cuando algo no anda: nadie empieza sabiendo el código de error.

**Antes de leer nada, corré esto:**

```bash
python meta.py diagnostico
```

No escribe nada, solo lee, y en 10 segundos te dice dónde estás parado. La mitad de lo que hay acá
abajo lo detecta solo y te imprime el comando del arreglo al lado.

## Buscá tu síntoma acá

| Lo que ves | Andá a |
|---|---|
| Conecté todo y no llega ningún mensaje | [A](#a-conecté-todo-y-no-llega-ningún-mensaje) |
| El token no anda / "no tenés permisos" / "does not exist" | [B](#b-token-y-permisos) |
| "Rate limit", "límite alcanzado", empezó a fallar de a ratos | [C](#c-límites-y-reintentos) |
| "Cuenta restringida", "policy violation" | [D](#d-cuenta-restringida-esto-no-se-arregla-con-código) |
| Instagram: rol de evaluador, token vencido, dos IDs | [E](#e-instagram) |
| Copié un tutorial y los parámetros no existen | [F](#f-documentación-vieja-el-mejor-detector-de-tutoriales-muertos) |
| El bot dejó de responder, "John Doe", el botón está gris | [G](#g-chatwoot-y-n8n) |

---

## A) "Conecté todo y no llega ningún mensaje"

Es el más común de todos y el más frustrante, porque **no hay error en ningún lado**: el número
figura Conectado, el webhook figura verificado, y no entra nada.

Chequealas **en este orden**. Las causas 1, 2 y 3 las detecta `meta.py diagnostico` solo; las
causas 4 y 5 las tenés que confirmar vos, y son las dos que más minutos hacen perder porque no
están rotas.

### A.1 — La app no está suscrita a la cuenta de WhatsApp (la causa número uno)

**Qué ves.** El número dice `CONNECTED`. Podés mandar mensajes desde la API. No vuelve ninguno.
Cero errores.

**Qué pasa de verdad.** Falta `POST /{WABA_ID}/subscribed_apps`. Meta lo dice con todas las letras:
*"You must individually subscribe to every WABA for which you want to receive webhooks"*. Y **no se
hace solo**: verificar la callback URL no suscribe nada.

⚠️ Si alguna vez te pareció que era automático, mirá si la app ya venía suscrita desde una bandeja de
entrada anterior. Cuando se reutiliza la misma app de Meta sobre una cuenta que ya tenía otra bandeja
conectada, la suscripción sigue viva y cambiar la callback URL no pide nada más — de ahí sale la
creencia de que este paso no existe. Con una app nueva, ese mismo camino no trae un solo mensaje.

**Cómo se arregla.**

```bash
python meta.py whatsapp --suscribir
python meta.py diagnostico          # tiene que decir: [ok] la app esta suscrita a la cuenta
```

⚠️ Postear a `subscribed_apps` **sin parámetros borra** el callback alternativo que tenía esa cuenta.
Si usás `override_callback_uri`, volvé a mandarlo.

### A.2 — El webhook verificó, pero el campo `messages` no está suscrito

**Qué ves.** El panel de Meta dice que la URL está verificada. Todo verde. No llega nada.

**Qué pasa de verdad.** Son **tres cosas distintas** que la gente funde en una:

1. **Verificar la URL** — Meta le pega un GET y tu servidor devuelve el `hub.challenge`.
2. **Tildar el campo `messages`** — es un tilde aparte, en el mismo panel.
3. **Suscribir la app a la WABA** — es lo de A.1.

El tutorial oficial del echo bot lo dice en ese orden: *"click Verify and save"* → *"Subscribe to the
messages webhook field if you haven't already"*. Sin tildar el campo, la URL queda verificada y no
entra un solo mensaje.

**Cómo se arregla.**

```bash
python meta.py webhook --estado      # lista objeto, callback URL y campos activos
```

Si `messages` no está en `active_fields`, tildalo en *Meta Developers → tu app → WhatsApp →
Configuration*.

⚠️ **No lo busques como "el paso 2".** Meta renombra y mueve ese panel seguido (con el caso de uso
"Connect with customers through WhatsApp" queda en *Use cases → Customize → Configuration*). Buscá
los dos campos: **Callback URL** y **Verify token**.

> **Nota de honestidad sobre poner el webhook por API.** No se puede: el enum de `object` de
> `POST /{APP_ID}/subscriptions` acepta solo `user`, `page`, `permissions` y `payments`, y la
> referencia de la v26.0 manda los webhooks de WhatsApp e Instagram al panel de apps. Hay otra
> página de Meta que sugiere lo contrario y por eso circula el mito. El script **no lo intenta**:
> te imprime la ruta del panel. Detalle en `references/webhooks.md` §3.

### A.3 — La app está en modo Desarrollo

**Qué ves.** Todo configurado y ni un aviso. O, si estás mandando: `(#131030) Recipient phone number
not in allowed list`.

**Qué pasa de verdad.** En modo Desarrollo los webhooks **no llegan, o llegan solo a quien tiene un
rol en la app**. La doc de la plataforma de Instagram dice lo primero, textual: *"Apps must be set to
Live in the App Dashboard to receive webhook notifications"*. En Messenger, en la práctica, entran
los mensajes de quien tiene rol (administrador, desarrollador, evaluador) y de nadie más. **En los
dos casos el arreglo es el mismo: pasar la app a Activo antes de decir que algo está roto.** Y para
mandar, solo podés escribirle a los números que cargaste a mano en la lista de destinatarios de
prueba.

**Cómo se arregla.** *App Dashboard → arriba, el interruptor de Desarrollo/Activo* → pasalo a
**Activo (Live)**. No hay API para esto: es un interruptor de la web.

### A.4 — 🔴 Le estás escribiendo AL NÚMERO VIEJO

**Qué ves.** Mandás el mensaje de prueba y no pasa nada. Empezás a revisar el webhook.

**Qué pasa de verdad.** Le estás escribiendo a otro número. Es lo que pasa **siempre** que conviven
dos bandejas de entrada: la vieja y la que acabás de montar. El número anterior quedó en el historial
del teléfono, se manda ahí sin mirar, y se diagnostica durante media hora un webhook que estaba sano.
Apenas el mensaje va al número correcto, entra a la primera.

**Cómo se arregla.** Antes de declarar nada roto, **confirmá a qué número estás escribiendo**:

```bash
python meta.py probar --entrante
```

Imprime el número exacto de la cuenta que configuraste y un enlace `https://wa.me/<numero>` para
tocar, y después se queda esperando a que el mensaje entre (mira Chatwoot o las ejecuciones de n8n).
No te deja elegir de memoria a propósito.

Si tenés más de una bandeja de entrada de WhatsApp en Chatwoot, listalas todas antes de probar:

```bash
python chatwoot.py estado
```

### A.5 — Recién conectaste el número: esperá cerca de una hora

**Qué ves.** Le escribís al número recién conectado y WhatsApp te muestra la pantalla de **"invitar
a WhatsApp"**, como si el número no existiera.

**Qué pasa de verdad.** Meta todavía está propagando el cambio. **No falló nada.** Aparece sobre todo
cuando el número que se conecta es uno que la empresa ya venía usando, y no está documentado en
ningún lado: la pantalla de "invitar" es la respuesta por defecto de WhatsApp mientras el alta se
termina de propagar.

**Cómo se arregla.** Esperar. Cerca de una hora. Y recién ahí probar de nuevo.

Es exactamente el tipo de error que hace desarmar una conexión que estaba perfecta.

---

## B) Token y permisos

Los códigos son de Meta y están verificados contra su tabla oficial de errores. `meta.py` los
traduce solo cuando una llamada falla (función `explicar()`), pero conviene tenerlos acá porque el
mensaje que devuelve Meta casi nunca dice cuál es el problema real.

| Código | Lo que dice Meta | Lo que pasa de verdad | Cómo se arregla |
|---|---|---|---|
| **190** | `Application has been deleted` | La app se borró. **El token no se arregla.** | Crear la app de nuevo y rehacer el System User. |
| **190** | `Invalid OAuth access token - Cannot parse` | Estás usando un token de **Instagram Login** (empieza con `IG`) contra `graph.facebook.com`, o al revés. Son dos mundos. | Usá el token que corresponde al host: `graph.instagram.com` ↔ token IG · `graph.facebook.com` ↔ token de System User / usuario. |
| **190** subcode **463** | `Your access token has expired` | El token venció. | Regeneralo. En Instagram Login es el paso del login; en WhatsApp/Messenger, el System User. |
| **190** (a secas) | token inválido o vencido | Cualquiera de las de arriba, sin detalle. | `python meta.py diagnostico` te dice cuál de las tres es. |
| **10** | permiso no otorgado o removido | La app no tiene ese permiso. Si es Instagram: **agregaste el permiso pero no regeneraste el token** — el token viejo se queda con los permisos viejos. | Agregar el permiso en la app **y volver a generar el token**. |
| **3** | problema de capacidad o permisos | Lo mismo que el 10, con otro nombre. | Verificar los permisos reales del token (ver abajo). |
| **100** | `does not exist, cannot be loaded due to missing permissions` | 🔴 **Casi NUNCA es el ID.** Al System User no le asignaron ese recurso: la cuenta de WhatsApp (WABA) o la página. Se asigna la app y se olvida el resto. | *business.facebook.com → Usuarios del sistema → Asignar activos* → **la WABA con control total** (y la página, si es Messenger). |
| **200-299** | permiso no otorgado o removido | Falta un permiso en el token. | Regenerar el token con los permisos que hacen falta. |
| **0** | no se pudo autenticar | Token vencido o invalidado. Es el 190 sin diagnóstico. | Regenerar el token. |
| **2500** | — | Falta el `access_token` en la llamada. Error de armado, no de permisos. | Revisar que el `.env` tenga la clave y que el script la esté leyendo. |

### Cómo saber qué permisos tiene el token DE VERDAD

En vez de adivinar, preguntale a Meta:

```
GET /debug_token?input_token={TOKEN}&access_token={APP_ID}|{APP_SECRET}
```

Devuelve `scopes` (los permisos reales), `expires_at` (**0 = no vence nunca**) y `granular_scopes`
(a qué recursos aplica cada permiso). Es el chequeo que más tiempo ahorra: dice de una si falta
`whatsapp_business_management`, si el token vence, y si la WABA está en el alcance. `meta.py
diagnostico` lo hace solo.

⚠️ **`debug_token` NO funciona contra `graph.instagram.com`** — verificado en vivo: devuelve
code 10 *"Application does not have permission for this action"*. Los permisos de Instagram Login
hay que sondearlos endpoint por endpoint (una llamada sin efectos por permiso, que es lo que hace el
diagnóstico). Contra `graph.facebook.com` sí funciona.

### Trampas de token que no dan error claro

| Qué ves | Qué pasa de verdad | Cómo se arregla |
|---|---|---|
| La app recién asignada **no aparece** en el desplegable de generar token | No es un bug: la concesión del permiso **tarda unos minutos en propagarse**. La doc oficial lo dice: *"It may take a few minutes for the permissions to be granted, so reload the page after a few minutes"*. | Esperar unos minutos y recargar. Confirmar en el panel de Usuarios del sistema que la app figure como recurso asignado con **Control total**. |
| El token sale con vencimiento cuando lo querías eterno | Al generarlo hay que **elegir** la expiración: "Never expires" o "Valid for 60 days". No sale infinito solo. | Regenerarlo eligiendo *Never*. ⚠️ Meta recomienda lo contrario (*"Expiring tokens are a security best practice"*) y a algunos negocios les fuerza los 60 días. Un flujo montado sobre un token eterno tiene fecha de vencimiento aunque el token no la tenga. |
| Tildaste TODOS los permisos y sigue faltando uno | Tildar todo no otorga nada extra. Los permisos sin App Review quedan en **Acceso Estándar**, que solo alcanza para recursos de tu propio negocio o de quien tenga un rol en la app. | Para tocar datos de otras empresas hace falta **Acceso Avanzado con App Review aprobado**. Marcar la casilla no lo reemplaza. |
| La app no aparece para asignar al System User | La app tiene que estar en el **mismo Business Manager** que el usuario del sistema. Si se creó en una cuenta personal sin portafolio comercial, no aparece. | Reclamar la app en el portafolio correcto, o crear el System User en el portafolio donde vive la app. |
| El mensaje de prueba rebota pidiendo crédito | Falta medio de pago cargado en Meta. ⚠️ **No es que el token esté mal** — es lo primero que uno piensa y hace desarmar una conexión que funciona. | Cargar el medio de pago en Meta, o dejar la prueba para después. No toques la conexión. |

---

## C) Límites y reintentos

Lo importante no es el número del error: es **si conviene reintentar o no**. Reintentar el
equivocado empeora las cosas.

### Los que se recuperan solos — esperá y volvé a intentar

| Código | Qué es | Qué hacer |
|---|---|---|
| **4** | `App reached API call rate limit` — la app llegó a su límite de llamadas. | Espera exponencial. Es transitorio. |
| **4** subcode **1349210** | `Application request limit reached`. Es límite de **LLAMADAS por hora**, no de publicaciones. Viene con `is_transient: true`. | Se recupera solo en ~1 hora. En Instagram el script sube la espera con la escalera `5, 5, 8, 10, 15, 20, 30, 30, 45, 45, 60` segundos antes de rendirse. |
| **80007** | La cuenta de WhatsApp (WABA) llegó a su límite. | Espera exponencial y espaciar las consultas de estado. |
| **130429** (subcode **2494055**) | Se alcanzó el caudal de mensajes de Cloud API. Por defecto son **80 mensajes por segundo por número**. | Bajar la frecuencia de envío. La capacidad se puede ampliar, pero eso es un trámite aparte. |
| **500** en `subscribed_apps` | Error del servidor de Meta, posiblemente transitorio. | Reintentar una vez. Si se repite, no es tuyo. |

### 🔴 Los que NO hay que reintentar

| Código | Qué es | Por qué reintentar empeora |
|---|---|---|
| **131048** | **No es un problema técnico: es CALIDAD DE LA CUENTA.** Meta restringió los envíos porque hay mensajes bloqueados o denunciados. | **Reintentar la empeora.** Cada intento suma. Se mira el estado de calidad en WhatsApp Manager y se arregla el contenido y la frecuencia de lo que estás mandando, no el código. |
| **131056** | Demasiados mensajes al **MISMO destinatario** en poco tiempo (límite del par cuenta-de-negocio ↔ persona). | Insistir contra la misma persona es exactamente lo que el límite castiga. Espaciá los mensajes a ese contacto. |

### ⚠️ El límite del `register`: 10 pedidos por número cada 72 horas

Es una **ventana móvil de 72 horas** y es un límite duro de Meta. **Quemarlos deja el número
bloqueado tres días enteros.**

Por eso `meta.py whatsapp --registrar` **frena solo a los 3 intentos** y nunca reintenta en bucle.
Si falla dos veces seguidas, el problema no se arregla insistiendo: leé el error.

Y antes de llamar al `register`, el número tiene que estar **verificado** (`code_verification_status
== VERIFIED`). Son dos estados que se confunden todo el tiempo:

- **"no verificado"** → falta la verificación del número por SMS o por llamada. Es a mano, en
  WhatsApp Manager.
- **"verificado pero no registrado"** → falta el `register`. Lo hace el script.

⚠️ Si el número vino del registro incorporado (*Embedded Signup*), hay **14 días** para registrarlo
o hay que rehacer el alta.

### ⚠️ La trampa de los 200 por hora

Los límites de la Business Management API son:

- **200 pedidos por hora**, por app, por cuenta de WhatsApp (el valor por defecto).
- **5.000 pedidos por hora** si la cuenta está **ACTIVA**, o sea con al menos un número registrado.

La trampa: **durante el alta, ANTES de registrar el número, estás en 200/hora** — que es justo el
momento en que más llamadas de descubrimiento se hacen (buscar la WABA, listar números, chequear
estados, reintentar). Cacheá lo que ya trajiste y no hagas consultas de estado en bucle en esa
ventana.

---

## D) Cuenta restringida — esto NO se arregla con código

| Código | Qué es |
|---|---|
| **368** | Cuenta de negocio restringida o deshabilitada por violación de política. |
| **130497** | La cuenta está restringida para mandar mensajes a ciertos países. |
| **131031** | Cuenta restringida, o falló la verificación de datos. |

**Qué ves.** Las llamadas empiezan a fallar de golpe con uno de estos códigos, cuando todo venía
andando.

**Qué pasa de verdad.** Meta tomó una decisión sobre la cuenta. No es el token, no es el ID, no es
el webhook, no es la versión de la API.

**Cómo se arregla.** En **WhatsApp Manager** y en el soporte de Meta (*Business Support Home*).
Hay que mirar el estado de la cuenta, ver la notificación de la restricción y apelar si corresponde.

🔴 **No des vueltas técnicas.** Regenerar el token, rehacer el System User o volver a suscribir la
app no cambia nada y te come la tarde. Si el diagnóstico devuelve uno de estos tres, la skill frena
y te manda a la web: es lo correcto.

---

## E) Instagram

El circuito completo de **API con Instagram Login** (`graph.instagram.com`) ya está escrito con todo
el detalle en **`references/instagram.md`**: el rol de evaluador con sus dos lados, los dos IDs de
usuario, la escalera de esperas del límite de llamadas, y qué hace falta de verdad para recibir los
avisos de comentarios.

Acá van solo los síntomas, para que los encuentres desde este archivo.

### "insufficient developer role"

**Qué ves.** Cualquier llamada de Instagram devuelve `insufficient developer role`. O "Agregar
cuenta" en el panel de la app no genera ningún token.

**Qué pasa de verdad.** Falta **aceptar la invitación de evaluador DESDE INSTAGRAM**. Son dos lados
y el segundo no lo hace casi nadie:

- **A) En Meta:** *Roles de la app → Roles → Más → Evaluadores de Instagram* → agregar el usuario
  (sin arroba). Queda en **Pendiente**.
- **B) En Instagram:** *Configuración → Apps y sitios web → Invitaciones de evaluador → Aceptar*.

**Cómo se arregla.** Hacer el paso B. **Por API no se puede**: el rol de evaluador de Instagram no
se agrega por Graph, y aceptar la invitación es un consentimiento de la persona dueña de la cuenta,
en instagram.com.

La única sonda válida es intentar generar el token: si sigue diciendo `insufficient developer role`,
todavía no aceptó. **Nunca asumas que aceptó porque pasaron 30 segundos.**

Otra causa del mismo síntoma: **la cuenta está en modo personal**. Tiene que estar en modo
profesional (`account_type` distinto de `PERSONAL`).

### Meta rechaza el nombre de la app

**Qué ves.** Creás la app y Meta no te deja guardar el nombre.

**Qué pasa de verdad.** El nombre **no puede contener la palabra "instagram"**.

**Cómo se arregla.** Poné otro nombre. No hay vuelta.

### El token dejó de andar de golpe

**Qué ves.** Venía andando hace meses y un día todas las llamadas fallan con 190.

**Qué pasa de verdad.** Pasaron los **60 días**. El token largo de Instagram Login se renueva con
`GET /refresh_access_token?grant_type=ig_refresh_token`, pero tiene condiciones: tiene que tener al
menos 24 horas de vida, estar **vigente** (no vencido), y la cuenta tiene que seguir otorgando
`instagram_business_basic`.

🔴 **Si pasaron los 60 días sin renovar, se murió y NO se puede recuperar renovando.** Hay que
rehacer el login a mano.

**Cómo se arregla.**

```bash
python meta.py instagram --renovar
```

El script renueva cuando quedan **20 días o menos** y escribe `IG_TOKEN_VENCE` en el `.env`, así la
fecha de vencimiento vive en un solo lugar y cualquier otro proceso que use ese token la lee de ahí
en vez de calcularla por su cuenta. ⚠️ Si la máquina estuvo apagada y el token quedó a menos de 5
días, avisá: pasado el vencimiento no hay renovación posible.

### La trampa de los dos IDs de usuario

**Qué ves.** Todas las llamadas fallan por permisos, y los permisos están bien.

**Qué pasa de verdad.** Estás usando el ID equivocado. `GET /me?fields=id,user_id` devuelve **dos**:

- **`id`** → el de **Instagram Login**. Es el que va en todas las llamadas contra
  `graph.instagram.com`.
- **`user_id`** → el de **Facebook Login**. Es el que muestran las plataformas que conectan Instagram
  a través de una página de Facebook, así que es el que vas a ver si copiás el ID desde ahí.

Son dos identificadores distintos **de la misma cuenta** y **no son intercambiables**.

**Cómo se arregla.** `python meta.py diagnostico` imprime los dos, etiquetados, y marca cuál va.
Comparalo contra `IG_USER_ID` del `.env`.

### El aviso de comentarios nunca llega

**Qué ves.** La automatización que dispara con un comentario no corre nunca. No falla, no deja
error: la bandeja queda vacía.

**Qué pasa de verdad.** Para recibir los avisos de `comments` y `live_comments` hace falta **Acceso
Avanzado, sí o sí**. La doc lo dice dos veces y **sin excepción por ser tu propia cuenta**. Y como
el Acceso Avanzado exige **App Review + verificación del negocio**, arrastra dos trámites más. Más
la app en modo **Activo**.

**Cómo se arregla.** No se arregla con código. Es la razón estructural por la que **muchos equipos no
automatizan los mensajes directos con su propia app** y los delegan en plataformas de terceros
—GoHighLevel, ManyChat y parecidas—: esas ya pasaron el App Review y tienen el Acceso Avanzado
aprobado, así que heredás el permiso en vez de tramitarlo. Si querés hacerlo con tu app, el camino
es App Review + verificación del negocio, y no hay atajo.

> El aviso de **mensajes** (`messages`) es otra cosa: la doc **no le pone el cartel** de Acceso
> Avanzado, pero tampoco lo confirma por escrito. Probalo con la cuenta propia **antes** de
> prometérselo a un cliente.

---

## F) Documentación vieja — el mejor detector de tutoriales muertos

Si lo que estás leyendo (un tutorial, un video, un fragmento de código, una librería, una respuesta
de un modelo) menciona **cualquiera** de estas cosas, es de la **API On-Premises**, que **murió el
23 de octubre de 2025**:

- `POST /v1/account`
- un **`cert`** en base64 (el "certificado" que había que copiar del WhatsApp Manager)
- docker de `whatsapp-business-api`, `coreapp`, `webapp`
- los campos **`cc`**, **`phone_number`** o **`method`** en el `register`

**Cloud API es la única plataforma de WhatsApp Business API que queda**, y los números solo se
pueden registrar para Cloud API.

**El `register` de hoy tiene exactamente estos campos:**

| Campo | Obligatorio | Qué es |
|---|---|---|
| `messaging_product` | sí | siempre `whatsapp` |
| `pin` | sí | 6 dígitos que **elegís vos** (verificación en dos pasos). Cuatro no alcanza. |
| `backup` (`data`, `password`) | no | solo para migrar una cuenta |
| `data_localization_region` | no | código ISO de 2 letras. **No lo mandes por defecto.** |

⚠️ Sobre `data_localization_region` hay contradicción entre dos páginas oficiales: la referencia del
endpoint lo marca como deprecado en v21+, la guía de registro lo sigue documentando como válido. Si
un cliente lo necesita (banco, salud, empresa europea), mandalo y **verificá la respuesta** con un
GET del número mirando `storage_configuration`, en vez de asumir que quedó aplicado. Argentina no
está en la lista de regiones; Brasil sí.

**Si el `register` te da `(#100) Invalid parameter`**, casi seguro estás mandando campos de más.

### Versiones de Graph API — y por qué el vencimiento es lo más traicionero que hay

| Versión | Salió | Se muere |
|---|---|---|
| **v26.0** (la vigente) | 29/07/2026 | a definir |
| v25.0 | 18/02/2026 | 29/07/2028 |
| v24.0 | 08/10/2025 | 18/02/2028 |
| v23.0 | 29/05/2025 | 08/10/2027 |
| v22.0 (**la que usa Chatwoot**) | 21/01/2025 | 20/05/2027 |
| v21.0 | 02/10/2024 | **21/01/2027** |
| v20.0 | 21/05/2024 | **24/09/2026** |
| v19.0 | 23/01/2024 | **venció el 21/05/2026** |
| v18.0 y anteriores | — | muertas |

**A agosto de 2026 la vigente es `v26.0`.** Verificado contra la API en vivo: **`v27.0` no existe**
(devuelve `Object with ID 'v27.0' does not exist`). No la subas a mano sin comprobarlo — el
diagnóstico lo chequea solo en cada corrida.

Si el código del cliente apunta a **v17.0 a v20.0**, está roto o por romperse.

🔴 **Y acá está lo peor:** cuando una versión vence, **las llamadas NO fallan con un error claro**.
Meta las **redirige sola a la versión anterior más reciente** y el comportamiento cambia **en
silencio**. La política es de dos años mínimo de soporte y el apagón es una fecha, no un aviso.

**Qué ves.** "Andaba y de golpe dejó de andar" / "se comporta distinto" / "empezó a devolver otros
campos".

**Cómo se arregla.** Fijar una versión explícita en **todas** las URLs (nunca armar la URL sin
versión), anotar la fecha de vencimiento de la que elegiste, y separar la versión de
`graph.facebook.com` de la de `graph.instagram.com` — son versionados distintos.

---

## G) Chatwoot y n8n

El detalle completo vive en **`references/chatwoot.md`** y **`references/n8n-coolify.md`**. Acá van
los síntomas que más se buscan, para que los encuentres desde este archivo.

### G.1 — "El bot dejó de responder EN UNA conversación" (y en las otras sí)

**Qué ves.** El agente contesta bien en todas las conversaciones menos en una. Sin error.

**Qué pasa de verdad.** Esa conversación tiene la **etiqueta de traspaso a humano** (`humano`) y el
bot deja de responder a propósito. Sacale la etiqueta y volvé a escribir.

El detalle —el problema gemelo de que la etiqueta no exista, cómo se crean y por qué el traspaso hay
que probarlo— está en **`references/chatwoot.md` §6**.

### G.2 — "El remitente aparece como John Doe"

**Qué ves.** Las conversaciones entran, pero el contacto figura con un nombre genérico en vez del
nombre real.

**Qué pasa de verdad.** Falta el dominio en la configuración del SDK. El identificador del contacto
no viaja y Chatwoot lo da de alta como anónimo.

**Cómo se arregla.** Ver `references/chatwoot.md`. ⚠️ Este síntoma viene de la experiencia de campo,
no está verificado contra la doc oficial de Chatwoot: si al leerlo el detalle no coincide con lo que
tenés en pantalla, confiá en lo que ves.

### G.3 — "El agente responde vacío" (error `empty`, total cero)

**Qué ves.** El flujo se ejecuta, no tira error rojo, y el agente devuelve nada.

**Qué pasa de verdad.** Tres candidatos, en este orden. Los tres dan **exactamente el mismo síntoma**
y pueden estar los tres a la vez, así que se revisan en orden y no a ojo:

1. El **response format** del sub-nodo del modelo no está en `text`.
2. Hay datos **fijados** (*pinned*) en un nodo, que le están tapando la entrada real.
3. La conversación tiene la **etiqueta de traspaso a humano** (G.1).

**Cómo se arregla.** Chequealos en ese orden. Y antes de cada prueba, **reseteá la memoria**, si no
el agente contesta con contexto viejo:

```bash
python despliegue.py reset-memoria --flujo triage
```

(le incrementa el sufijo del `sessionId` del nodo de memoria).

### G.4 — "El botón de publicar está gris / no me deja prender el flujo"

**Qué ves.** El botón de publicar deshabilitado y un cartel del tipo *"N node has issues, fix them
before publishing"*.

**Qué pasa de verdad.** Un **nodo conectado** no tiene credencial cargada. Tres matices que importan:

- Solo bloquea si el nodo está **conectado y habilitado**. Un nodo suelto o apagado no frena nada.
- Es **"falta la credencial"**, no "la credencial está mal": si está cargada pero es inválida o
  vencida, el flujo publica igual y el error aparece recién en ejecución.
- Es un bloqueo **de la interfaz**. Por la API pública **se puede activar igual**, y ahí el error
  aparece en caliente, contra clientes reales.

⚠️ Ojo: **"no hay trigger"** es un motivo **distinto** del de credenciales, con otro cartel.

**Cómo se arregla.** Inventario primero, siempre:

```bash
python despliegue.py estado
```

Lista qué credenciales pide cada flujo y cuáles faltan, **antes** de tocar nada. Son diez segundos
que te ahorran el clásico: pelearle una hora a un flujo que no publica, para descubrir al final que
faltaba una credencial que el inventario mostraba desde el arranque.

### G.5 — Otras trampas de n8n y Coolify que valen tiempo

| Qué ves | Qué pasa de verdad | Cómo se arregla |
|---|---|---|
| El modelo tira error al ponerle **esfuerzo de razonamiento** | El nodo de OpenAI es **viejo**. No se arregla editando opciones. | **Borrar el nodo y agregarlo de nuevo.** Y actualizar n8n: en versiones viejas la opción ni aparece, y el modelo caro rinde peor que el barato porque no toma el parámetro. |
| Claude Code dice "no puedo modificar credenciales por API" | **Desactualizado.** `PATCH /credentials/{id}` existe desde **n8n 2.4 (12/01/2026)**, con `isPartialData` para combinar sin conocer el resto. Y **listar** credenciales también se puede en versiones recientes. | Chequear la versión de la instancia primero. Por debajo de 2.4, sí hay que borrar y recrear. |
| "No puedo leer los valores de una credencial" | **Es cierto y no tiene vuelta**: el campo `data` es de solo escritura, la API **nunca** devuelve los secretos. | Los valores salen del `.env`. Si una credencial está mal, se recrea. Nunca se "lee para comparar". |
| El OAuth de Google (Gmail/Sheets) no se completa | El "conectar mi cuenta" es un redirect por navegador con pantalla de consentimiento. **No se automatiza.** | A mano: `cloud.google.com` (escribí la URL a mano; buscar "Google Cloud" en el buscador te deja en el resumen de IA en vez de la consola) → *Credenciales → Crear credenciales → ID de cliente de OAuth → **Aplicación web*** → pegar el URI de redireccionamiento que da n8n. El mismo id/secreto sirve para Gmail y Sheets. |
| Puse el host `redis` o `host.docker.internal` y no conecta | En Coolify **cada recurso corre en su propia red de Docker**. Si n8n y la base son recursos separados, no se ven por nombre. (Si viven en el mismo compose, sí se ven — ahí la causa es otra.) | Usar la **URL interna** que muestra Coolify (el nombre del contenedor), no una IP. ⚠️ Si activás *Connect To Predefined Network*, el DNS interno cambia y el host pasa a ser `nombre-<uuid>`: hay que cambiarlo también, tildar la casilla sola no alcanza. |
| Expusiste la base al público y sigue sin conectar | El **"puerto público" es el puerto del HOST** donde escucha el proxy, no el de la base: es arbitrario y **choca si ya está ocupado**. Y en la mayoría de los VPS el puerto **no se abre solo**: falta el firewall. | Abrir el puerto en el firewall. Y en los nodos de n8n, host y puerto van en **campos separados**: pegar la URL entera de Coolify en "host" no conecta. Exponer al público es el último recurso — la doc oficial recomienda la URL interna. |
| Un día n8n deja de conectar a la base, de la nada | Hay bugs reportados donde la casilla **"Make it publicly available" se desmarca sola** al reiniciar la base. | Mirar eso **primero**, antes de tocar credenciales. |

### G.6 — Chatwoot: los campos que se llenan mal

| Qué ves | Qué pasa de verdad | Cómo se arregla |
|---|---|---|
| La bandeja de WhatsApp no recibe nada y los datos "están bien" | 🔴 **El campo "ID de cuenta de negocio" NO es el ID del portafolio: es el WABA** (el que Meta muestra como "ID de la cuenta de WhatsApp"). Es la trampa de nombre número uno de esta integración: se pega el ID del portafolio, la bandeja se crea sin quejarse, todo parece "bien cargado" y no entra un solo mensaje. | `python chatwoot.py estado` compara `provider_config.business_account_id` contra `WHATSAPP_WABA_ID` y te dice los dos números en pantalla. |
| Elegís "Nube de WhatsApp" y **no aparecen los 5 campos** | Si la instancia tiene el registro incorporado de Meta configurado, sale el flujo de "Conectar con WhatsApp Business". Los campos manuales aparecen **recién al tocar el enlace de configuración manual**. | Tocar ese enlace. Los 5 campos son: nombre de la bandeja · número · ID de número de teléfono · ID de cuenta de negocio · clave de API. |
| "Invalid Credentials" al crear la bandeja | La **clave de API** tiene que ser el token **permanente del System User**, no el token temporal de 24 h del panel de desarrolladores. | Usar el token del System User, con permisos sobre esa WABA. |
| Todas las llamadas a la API devuelven `Invalid access_token` | Cargaste el token equivocado. El que va es el **Personal Access Token** del perfil (header `api_access_token`), **no** el de Platform App. | *Avatar abajo a la izquierda → Ajustes del perfil → abajo de todo → Token de acceso.* Y `CHATWOOT_URL` va cortada en la primera barra, sin el `/app/accounts/...`. |
| El número no se guarda | Va en E.164: con `+`, con código de país, **sin espacios, guiones ni paréntesis**. | `chatwoot.py` lo normaliza solo. |
| Los mensajes entran pero la callback quedó mal armada | Al crear la bandeja de WhatsApp Cloud, **Chatwoot suscribe la WABA solo** a su propia URL (`{FRONTEND_URL}/webhooks/whatsapp/{numero}`). Si `FRONTEND_URL` está mal cargada o no es pública con HTTPS, la callback nace rota. | Revisar `FRONTEND_URL` de la instancia. Con Chatwoot no hace falta configurar el webhook a mano en Meta. |
| El webhook de Instagram no verifica | Chatwoot acepta **dos** tokens distintos: `IG_VERIFY_TOKEN` (Instagram vía página de Facebook) o `INSTAGRAM_VERIFY_TOKEN` (Instagram Login directo). Cualquiera de los dos valida, y por eso se confunden. | Cargar los dos con el mismo valor y se acabó el problema. |
| Chatwoot devolvió un "signature" al crear el webhook y no sabés qué es | Es el **secreto para validar el HMAC del cuerpo** de los avisos. **No es una credencial de acceso.** | Guardalo si vas a validar la firma. Si no, ignoralo — no hace falta para que ande. |

---

## Cuando nada de esto aplica: buscá el eslabón, no el error

La cadena completa es:

```
la persona escribe  →  Meta  →  webhook  →  Chatwoot  →  n8n  →  el agente responde
```

Casi siempre el problema no es "el sistema": es **un eslabón**. El comando que te lo dice:

```bash
python meta.py probar --entrante
```

Imprime a qué número escribir y después espera, mirando dónde aparece el mensaje. Si llega a
Chatwoot pero no hay ejecución en n8n, el problema está en el webhook de Chatwoot. Si hay ejecución
y el agente devuelve vacío, es G.3. Si nunca entra a Chatwoot, es la sección A.

**Y la última, que no es un error:** conectar el canal y que el agente **responda bien** son dos
problemas distintos. Esta skill termina cuando el mensaje entra y sale. Lo que el agente dice es
prompt, herramientas y modelo — no lo busques acá.
