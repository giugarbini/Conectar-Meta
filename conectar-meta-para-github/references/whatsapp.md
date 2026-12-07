# WhatsApp Cloud API — de cero a un número CONECTADO

Esto reemplaza al circuito de Postman. Los cuatro pedidos que antes se hacían a mano en Postman
son cuatro llamadas que el script hace solo; lo único que queda a mano es lo que Meta no expone
por API, que está marcado con **[A MANO]** y es siempre lo mismo: crear la app, crear el System
User y generar el token.

> Todo lo que sigue está verificado contra la API de Meta en agosto de 2026. Donde el circuito real
> difiere de lo que dicen las guías que circulan por internet, está marcado con un ⚠️ y explicado.

---

## Antes de arrancar — tres condiciones que no se negocian

1. **Cuenta de Facebook con antigüedad.** Ideal +1 año y con uso real. Con una cuenta recién
   creada el proceso falla seguido, y falla con mensajes que hablan de otra cosa (restricciones,
   verificaciones, permisos).
2. **Un Business Portfolio (Business Manager)** — y **el mismo en TODA la configuración**.
   Mezclar portafolios es la causa número uno de "hice todo bien y los mensajes no llegan".
3. **Un número de teléfono real que reciba SMS.** Un chip de kiosco alcanza. El chip solo hace
   falta para recibir el código; después el número vive en la nube de Meta.

### 🔴 Paso 0 — borrar la cuenta de WhatsApp de ese número, en el celular

**Esto va antes que todo lo demás y no se puede automatizar.** Si el número todavía tiene WhatsApp
normal o WhatsApp Business instalado, hay que eliminar la cuenta desde la app:

> *WhatsApp → Configuración → Cuenta → Eliminar mi cuenta*

Y después **esperar unos minutos** hasta que Meta lo libere. Si te salteás esto, el código de
verificación del paso 2 **no llega nunca** o el número queda en un estado raro, y vas a estar media
hora buscando el problema en la app de Meta cuando estaba en el teléfono.

### ⚠️ ¿Es el número de prueba o el que usa la empresa?

Preguntátelo **antes**, no después. Registrar el número productivo lo saca de WhatsApp normal en
el momento: nadie del equipo puede volver a usarlo desde el celular. Lo sano en una primera puesta
en producción es conectar a propósito un número de prueba y dejar intacto el que está publicado en
la web y en las campañas, hasta que el circuito entero esté andando.

Y ojo con el **nombre visible** que cargás: **lo ve el cliente final** en el chat, no es un nombre
interno.

---

## Los valores que vas a ir juntando

El script los guarda solo en el `.env` a medida que los consigue. Nunca los copies de la interfaz
de Meta: **pedíselos a la API**, porque Meta muestra IDs parecidos en pantallas distintas y no son
el mismo.

| En el `.env` | Qué es | De dónde sale |
|---|---|---|
| `META_BUSINESS_ID` | ID del Business Portfolio | de la URL del Business Manager **[A MANO]** |
| `META_TOKEN` | Token permanente del System User | Business Settings **[A MANO]** |
| `META_APP_ID` | ID de la app | panel de la app **[A MANO]** |
| `META_APP_SECRET` | Secreto de la app — lo piden el token de app (`APP_ID\|APP_SECRET`) y `debug_token` | *Configuración → Básica* de la app **[A MANO]** |
| `WHATSAPP_WABA_ID` | WhatsApp Business Account ID | **lo trae el script** (llamada 1) |
| `WHATSAPP_PHONE_ID` | Phone Number ID | **lo trae el script** (llamada 2) |
| `WHATSAPP_PIN` | PIN de verificación en dos pasos, 6 dígitos | lo elegís vos |

⚠️ **El certificado ya no existe.** Las guías viejas piden copiar un "CERTIFICADO" del WhatsApp
Manager para el registro. Meta lo sacó: el `register` de hoy no lo pide. Si una guía te lo pide,
está desactualizada.

---

## Paso 1 — Crear la app **[A MANO]**

`developers.facebook.com` → *My Apps* → *Create App* → **Other** → **Business**.

- Nombre cualquiera (ej: `WhatsApp API`). Es interno: no lo ve nadie del otro lado.
- Elegí el Business Portfolio correcto. Si no tenés, te deja crearlo ahí.

⚠️ **Si no ves "Other" ni "Business", no está roto: Meta viene reemplazando los tipos de app por
"casos de uso".** En esa pantalla elegí el caso de uso de mensajería con WhatsApp — es lo mismo con
otro nombre, y la app te queda igual de servible. Las guías (esta incluida) todavía hablan de la
pantalla vieja porque el cambio no llegó a todas las cuentas al mismo tiempo.

**Por qué a mano:** Meta no tiene API para crear apps. Es a propósito — la app es la identidad de
quien va a mandar mensajes, y Meta quiere una persona detrás.

---

## Paso 2 — Agregar WhatsApp y el número **[A MANO]**

Dentro de la app: buscá **WhatsApp** → *Setup*. Ahí agregás el número y lo verificás por SMS.

Después de esto el número queda en **"Pendiente"** en el WhatsApp Manager. **Es normal.** Pasarlo a
Conectado lo hace el script con el `register` — es la llamada 3 del paso 5.

---

## Paso 3 — System User + token permanente **[A MANO]**

`business.facebook.com/settings/system-users` → mismo Business Portfolio → *Crear System User*
tipo **Admin**.

1. **Assign assets** → tu App → **Full control**.
2. **Assign assets** → tu cuenta de WhatsApp (WABA) → **Full control**.
   ⚠️ Este segundo paso se olvida siempre. Sin él, el token ve la app pero no ve el número, y
   todas las llamadas fallan con "does not exist" — que suena a que pusiste mal el ID.
3. *Generate new token* → elegí tu App → **expiración: Never** → marcá **todos** los permisos que
   te deje (como mínimo `whatsapp_business_management` y `whatsapp_business_messaging`).
4. Copialo. **Te lo muestra una sola vez.**

Guardalo: `META_TOKEN=EAA...` en el `.env`.

**Por qué a mano:** existe `POST /{business-id}/access_token` para generar tokens de System User,
pero necesita un token que ya tenga permiso sobre el negocio. Es el problema del huevo y la
gallina: el primer token siempre sale de la interfaz.

---

## Paso 4 — El Business ID **[A MANO]**

Está en la URL del Business Manager: `business.facebook.com/settings/...?business_id=XXXXXX`.

`META_BUSINESS_ID=XXXXXX`

---

## Paso 5 — Acá arranca lo automático

Son las cuatro llamadas que antes se hacían a mano en Postman, y van **de a una, en este orden**:

```bash
python meta.py whatsapp --descubrir     # llamadas 1 y 2: la cuenta y el número
python meta.py whatsapp --registrar     # llamada 3: activar el número
python meta.py whatsapp --suscribir     # llamada 4: que empiecen a llegar mensajes
```

⚠️ **`python meta.py whatsapp` sin ninguna opción hace SOLO el descubrimiento**, y después te dice
cuál es el próximo paso. No registra ni suscribe nada.

No es un olvido: **registrar un número es irreversible en caliente** —lo saca de WhatsApp normal en
el momento— y por eso nunca puede ser lo que pasa por defecto cuando alguien tipea un comando corto.
Es la regla dura número 2 de la skill.

Con `--guia` te imprime el camino entero sin tocar nada.

### Llamada 1 — la cuenta de WhatsApp (WABA ID)

```
GET /{META_BUSINESS_ID}/owned_whatsapp_business_accounts
```

Devuelve las cuentas de WhatsApp que el negocio **posee**. Si el número es de un cliente y vos
sos la agencia, la cuenta no la posee tu negocio sino el del cliente: ahí va
`client_whatsapp_business_accounts`. El script prueba las dos.

→ guarda `WHATSAPP_WABA_ID`

### Llamada 2 — el número (Phone Number ID)

```
GET /{WABA_ID}/phone_numbers
    ?fields=id,display_phone_number,verified_name,code_verification_status,quality_rating,status
```

→ guarda `WHATSAPP_PHONE_ID`

El campo que importa es `status`: mientras diga algo distinto de `CONNECTED`, el número no manda
ni recibe nada.

### Llamada 3 — activar el número (register)

```
POST /{PHONE_ID}/register
     messaging_product=whatsapp
     pin=123456
```

El `pin` son **6 dígitos que elegís vos** — es la verificación en dos pasos del número, no un
código que te llega. Tener la verificación en dos pasos activada es **requisito** para usar Cloud
API. **Anotalo**: si después querés mover el número a otra cuenta te lo van a pedir.

⚠️ Seis dígitos exactos. Cuatro no alcanza (es la costumbre de todo el mundo y Meta lo rechaza).

🔴 **El `register` tiene un límite duro de 10 pedidos por número cada 72 horas** y quemarlos deja el
número bloqueado tres días enteros: por eso el script frena solo a los 3 intentos y nunca reintenta
en bucle. Qué hacer si ya los quemaste: `references/errores.md` §C.

Respuesta buena: `{"success": true}`. Recargá el WhatsApp Manager y el número figura
**Conectado**.

⚠️ Antes de llamar al `register`, el número tiene que estar **verificado** (el `code_verification_status`
tiene que decir `VERIFIED`). El diagnóstico lo chequea y distingue los dos estados, que se confunden
todo el tiempo: **"no verificado"** es el SMS que falta (se hace a mano) y **"verificado pero no
registrado"** es este paso (lo hace el script).

### Llamada 4 — suscribir la app a la cuenta

```
POST /{WABA_ID}/subscribed_apps
```

Sin esto el número queda activo, podés mandar mensajes desde la API y **no llega ninguno de vuelta**,
sin un solo error en ningún lado. Comprobalo:

```bash
python meta.py diagnostico
```

Tiene que decir: `[ok] la app esta suscrita a la cuenta`. Si no lo dice, arrancá por ahí: es la causa
número uno de "no llega nada" y está desarmada entera en `references/errores.md` §A.1.

---

## Paso 6 — El webhook

Es lo que hace que los mensajes lleguen a tu sistema (n8n, Chatwoot, lo que sea).

🔴 **Acá hay un límite de Meta que conviene saber antes de perder una tarde: la callback URL de la
app NO se puede poner por API.** La referencia oficial de la v26.0 lo dice con todas las letras —
*"No se admite Webhooks de WhatsApp. Los webhooks de WhatsApp deben configurarse mediante el panel
de apps"* — y el `object` de `POST /{app-id}/subscriptions` solo acepta `user`, `page`,
`permissions` y `payments`. Es el mismo caso de Instagram. Solo Messenger (`object=page`) entra por
esa puerta.

Así que este paso es **a mano, una sola vez**:

> *Meta Developers → tu app → WhatsApp → Configuración* → pegar **Callback URL** y **Verify token**
> → *Verificar y guardar* → y después **suscribir el campo `messages`**, que es un tilde aparte.

Antes de apretar *Verificar*, comprobá que tu servidor conteste bien:

```bash
python meta.py webhook --simular --url https://tu-servidor/webhook --token EL_QUE_ELEGISTE
```

Le pega a tu URL igual que le pega Meta y te dice qué está mal **antes** de que Meta te rechace con
un error que no explica nada. Este chequeo, solo él, se lleva puesto el atasco más largo de toda la
conexión: el de la pantalla de *WhatsApp → Configuración*. Qué exige el endpoint y qué significa cada
respuesta: `references/webhooks.md` §2.

⚠️ El `verify_token` lo **inventás vos** y tiene que ser **idéntico** en los dos lados. Sin espacios
al final — es el error más tonto y el más frecuente.

⚠️ **Verificar la URL NO suscribe los campos.** Son dos cosas distintas y esta confusión es la
causa número dos de "verifiqué todo y no llega nada". Sin el campo `messages` tildado, la URL queda
en verde y no entra un solo mensaje.

### Lo que sí es automático: la URL por cuenta

Lo que **no** te obliga al panel es apuntar una cuenta de WhatsApp concreta a su propia URL:

```bash
python meta.py webhook --override --url https://tu-servidor/webhook --token EL_QUE_ELEGISTE
```

Hace `POST /{WABA_ID}/subscribed_apps` con `override_callback_uri` y `verify_token`. Sirve para
tener **una sola app con muchos clientes**, cada uno con su URL, sin tocar la configuración global.
La precedencia que aplica Meta es: **número → cuenta de WhatsApp → callback por defecto de la app**.

⚠️ **El override tiene dos formas de romperse solo** — los mensajes de un cliente dejan de llegar de
golpe sin que nadie haya tocado el panel, y los avisos de "tu plantilla fue aprobada" no aparecen
nunca. Las dos, con el síntoma y el arreglo: `references/webhooks.md` §4.5.

> Si el canal lo maneja **Chatwoot**, este paso te lo ahorrás entero: al crear la bandeja de entrada
> de "Nube de WhatsApp", Chatwoot suscribe la cuenta solo, con su propia URL y su verify token. Ver
> `references/chatwoot.md`.

---

## Probar que anda de punta a punta

```bash
python meta.py probar --saliente --a 5491122334455
```

Manda la plantilla `hello_world` (la que viene de fábrica en toda cuenta nueva) al número que le
pases.

⚠️ **Por qué una plantilla y no un mensaje suelto:** a un número que nunca te escribió solo le
podés mandar plantillas aprobadas. El mensaje libre solo se puede dentro de las **24 horas**
posteriores a que esa persona te haya escrito. Si probás con un mensaje de texto común a tu
propio celular, te va a rebotar y vas a pensar que la conexión está rota cuando está perfecta.

---

## Los errores reales y qué significan de verdad

| Lo que dice Meta | Lo que pasa en realidad |
|---|---|
| `Application has been deleted` (code 190) | La app se borró. El token no se arregla: hay que crear la app de nuevo. |
| `Invalid OAuth access token - Cannot parse` (190) | Estás usando un token de Instagram Login (empieza con `IG`) contra `graph.facebook.com`. Son mundos distintos. |
| `does not exist, cannot be loaded due to missing permissions` (100) | Casi nunca es el ID: es que al System User **no le asignaste la WABA** (paso 3.2). |
| El número queda en "Pendiente" para siempre | Falta la llamada 3 (`register`). |
| El número está Conectado pero no llega ningún mensaje | Falta la llamada 4 (`subscribed_apps`), o el webhook. |
| `(#131030) Recipient phone number not in allowed list` | La app está en modo desarrollo: solo le podés escribir a números que hayas cargado a mano en la lista de destinatarios de prueba. |
| El webhook no verifica | Tu servidor no estaba arriba, o el `verify_token` no coincide exactamente. |
| `(#100) Invalid parameter` en el register | Estás mandando `cc` y `phone_number` de más. Hoy el `register` solo quiere `messaging_product` y `pin`. |

---

## 🔴 Recién conectado: esperá una hora antes de decir que está roto

Es el error que más se repite y el más frustrante, porque todo está bien.

Después de conectar un número que la empresa ya usaba, **hay que esperar cerca de una hora** antes
de poder escribirle. Si probás antes, WhatsApp muestra la pantalla de **"invitar a WhatsApp"** —
como si el número no existiera— y la conclusión natural es que algo falló. No falló nada: Meta
todavía está propagando el cambio.

Es exactamente el tipo de cosa que hace desarmar una conexión que estaba perfecta: se revisa el
token, se revisan los permisos, se rehace el webhook — y lo único que faltaba era esperar. Antes de
tocar nada, mirá cuánto hace que registraste el número.

⚠️ **Y antes de diagnosticar nada, confirmá a qué número le estás escribiendo**
(`python meta.py probar --entrante` te imprime el número exacto y un link de `wa.me` para tocar, en
vez de dejarte elegir de memoria). Por qué: `references/errores.md` §A.4.

---

## Lo que este circuito NO resuelve

- **Mandar mensajes masivos.** Cada plantilla nueva hay que someterla a aprobación de Meta y cada
  conversación se paga. Esto conecta el número; lo que mandás después tiene sus propias reglas.
- **El primer mensaje de prueba puede pedir medio de pago.** Pasa seguido: el `register` sale
  perfecto, el número queda Conectado, y el mensaje de prueba falla porque Meta pide cargar una
  tarjeta en la cuenta. ⚠️ **Ese error no significa que el token esté mal** — es lo primero que uno
  piensa y hace desarmar una conexión que funciona.
- **El caudal y los límites de mensajería.** Una cuenta nueva arranca con un tope de conversaciones
  por día que sube solo con el uso y con la verificación del negocio. El `messaging_limit_tier` del
  número te dice en cuál estás; lo muestra el diagnóstico.
- **La verificación del negocio.** Hace falta para subir de tope, para el tilde verde y para Acceso
  Avanzado. Es un trámite con documentación de la empresa, tarda días y no tiene atajo por API.
- **Conectar el WhatsApp de un cliente sin entrar a su Business Manager.** Para eso existe *Embedded
  Signup*, que pide ser Tech Provider o Solution Partner con revisión de Meta aprobada. Ver
  `references/errores.md`. Mientras tanto, el camino real es que el cliente te agregue como socio en
  su portafolio.
