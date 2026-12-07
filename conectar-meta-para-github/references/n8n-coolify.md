# n8n + Coolify — el despliegue que viene DESPUÉS de conectar Meta

Conectar el número y que los mensajes entren a Chatwoot es la mitad. La otra mitad es que haya
alguien del otro lado contestando: n8n con sus credenciales cargadas, sus flujos apuntados y sus
bases andando.

**Este documento es opcional dentro de la skill** — si el despliegue no usa n8n, no se lee. Pero en
una puesta en producción típica (unas 2 horas para pasar un agente a producción) **más de la mitad
del tiempo se va acá adentro**, y el atasco más largo suele ser una sola cosa: **qué poner en el
campo "host" de Redis**. Media hora, siempre la misma.

Todo lo que sigue está verificado contra la documentación oficial de Coolify y de n8n, y contra lo
que pasa de verdad en un despliegue. Donde la realidad no coincide con la documentación, están las
dos versiones.

**Lo que NO está en este documento:**

| Tema | Dónde está |
|---|---|
| Conectar el número a WhatsApp Cloud API | `references/whatsapp.md` |
| La bandeja de entrada de Chatwoot, la trampa del "ID de cuenta de negocio", el webhook a n8n | `references/chatwoot.md` |
| Instagram (rol de evaluador, los dos IDs, tokens de 60 días) | `references/instagram.md` |
| Tabla maestra de errores de los tres canales | `references/errores.md` |

---

## 0. El orden. No es una sugerencia

Cada paso depende del anterior. Saltearse uno hace perder tiempo en el siguiente, y el error que
vas a ver no va a hablar del paso que te salteaste.

```
1. Versión de n8n        →  si está vieja, el esfuerzo de razonamiento ni aparece
2. Redis y Postgres      →  levantados en Coolify, cada uno como recurso aparte
3. EL HOST               →  el pozo de tiempo nº1 (§1)
4. Credenciales          →  creadas por API desde el .env
5. Nodos                 →  credenciales asignadas + modelo + esfuerzo
6. Etiquetas de Chatwoot →  como mínimo "humano", si no el traspaso no existe
7. Prueba                →  con la memoria reseteada, si no contesta con contexto viejo
8. ACTIVAR               →  a mano, con OK explícito. Nunca automático (§6)
```

---

## 1. 🔴 EL HOST DE REDIS Y POSTGRES — el pozo de tiempo nº1

### Qué ves

Cargás la credencial de Redis en n8n con todo bien —usuario `default`, puerto `6379`, la contraseña
que copiaste de la pantalla de Coolify— apretás guardar, y no conecta. Probás `redis` como host: no
conecta. Probás `host.docker.internal`: no conecta. El error no dice qué está mal, dice que no
llegó. Lo mismo con Postgres.

Esos dos nombres son los primeros que prueba todo el mundo, y los dos fallan. Es normal perder media
hora acá —incluso levantando un Redis propio en otro servidor para comparar configuraciones— antes
de sospechar de la red de Docker, que es donde está el problema.

### Qué pasa de verdad

**Cada recurso que desplegás en Coolify corre en su propia red de Docker.** No están todos en la
misma red. La documentación oficial de Coolify lo dice con estas palabras:

> *"By default, each compose stack is deployed to a separate network, with the name of your resource
> uuid, which will allow each service in your stack to communicate with each other."*

Y en la sección de redes:

> *"Docker Compose applications and service stacks use their own resource-specific network by
> default and do not join the `coolify` network automatically"* · *"Resources on separate Docker
> networks remain isolated unless you connect them to a shared network."*

O sea: n8n está en su red, el Redis está en otra y el Postgres en otra. **El DNS interno de Docker
resuelve `redis` solamente para quien está en la misma red.** Desde n8n, ese nombre no existe.

`host.docker.internal` tampoco: eso apunta a la máquina anfitriona desde adentro de un contenedor,
y en Linux ni siquiera está definido por defecto. No es el camino.

**Tres matices que importan antes de dar esto por diagnosticado:**

1. **El aislamiento es ENTRE recursos, no adentro de uno.** Si el n8n, el Redis y el Postgres viven
   en el mismo `docker-compose` (que es como viene el modelo de n8n con cola), `redis` y `postgres`
   resuelven perfecto y todo esto no aplica. Esta causa raíz vale cuando cada cosa se desplegó como
   un recurso separado de Coolify. **Fijate cómo está desplegado antes de tocar nada.**
2. **Las bases dadas de alta como recurso *Database* de Coolify SÍ quedan en la red del destino.**
   Lo que no se conecta solo son los *service stacks* y los compose: *"Unlike applications or
   databases, service stacks are not by default connected to the assigned destination"*.
3. Si n8n y la base están en el mismo destino, la documentación es tajante sobre qué usar:
   > *"When an application runs on the same Coolify destination network as the database, use the
   > database's Internal URL"* — y agrega *"Do not replace the container name with a server IP for
   > an internal connection"*.
   La conexión pública queda reservada para *"If the application runs on another server or network"*.

### Cómo se arregla — dos salidas

#### (a) Red compartida — la que recomienda la documentación

En la configuración avanzada del servicio, activar **"Connect To Predefined Network"** y **volver a
desplegar**.

⚠️ **Pero eso solo NO alcanza, y la documentación lo avisa en la misma frase:**

> *"you need to enable Connect to Predefined Network option on your Service Stack page, but this
> will make the internal Docker DNS not work as expected"*

Cuando lo activás, Coolify renombra los contenedores para que no choquen entre proyectos:
`postgres` pasa a ser `postgres-<uuid>`, y hay que usar **ese** nombre como host. Textual:
*"you need to use the `postgres-<uuid>` as your database host"*.

Así que la secuencia real de (a) es:

1. Activar *Connect To Predefined Network* en el servicio.
2. Volver a desplegar.
3. **Cambiar el host en n8n al nombre con uuid** (o a la *Internal URL* que muestra Coolify en la
   pantalla de la base). Si dejás `redis` a secas y solo tildaste la opción, sigue sin conectar —
   y ahí es donde se pierde la segunda media hora.

#### (b) Exponer la base a internet — la salida rápida

En la configuración de la base: **"Make it Publicly Available"** + **"Public Port"** → guardar.

Coolify levanta un proxy TCP de Nginx aparte para ese puerto:

> *"Runs a separate Nginx TCP proxy on the selected Public Port"*

⚠️ **Exponer una base de datos a internet tiene un costo de seguridad real. Si se puede, va la (a).**
La propia documentación lo dice: *"A public database port exposes a database protocol to the
network. Use private networking whenever possible"*, y si igual la exponés, *"restrict the port with
your server or provider firewall and use SSL where the engine supports it"*. En la mayoría de los
VPS el puerto **no se abre solo**: hay que abrirlo en el cortafuegos.

Tres cosas más sobre (b) que cuestan tiempo si no las sabés:

- **El "Public Port" NO es el puerto de la base.** Es el puerto **del servidor anfitrión** donde
  escucha el proxy. Poner 5432 y 6379 es una elección cómoda, no un requisito. Acepta cualquier
  valor de 1 a 65535 (el *Proxy Timeout* viene en 3600 segundos).
- **Si ese puerto del anfitrión ya está tomado, el proxy no levanta.** Es un choque documentado en
  el repositorio oficial: dos Postgres no pueden quedar públicos en el mismo puerto.
- **Hay reportes de que la casilla se desmarca sola al reiniciar la base.** Si un día n8n deja de
  conectar de la nada y no tocaste nada, mirá eso primero.

### ⚠️ LA TRAMPA FINAL: la URL pública no se pega tal cual

Vas por (b), exponés las dos bases… **y sigue sin conectar.** Es el segundo pozo de tiempo del
capítulo, y llega justo cuando creés que ya lo resolviste.

**Qué dice la documentación:** al activar el acceso público, Coolify genera una *"Public URL"* y hay
que usar **esa** URL en vez de armar la cadena de conexión a mano.

**Qué pasa de verdad:** esa URL viene **completa** —`redis://:clave@IP:puerto` para Redis,
`postgres://usuario:clave@IP:puerto/base` para Postgres— y en los nodos de n8n **el host, el puerto,
el usuario y la contraseña son campos separados**. Pegar la cadena entera en el campo "Host" no
conecta nunca, y el error tampoco te lo dice.

**Lo que funciona es la IP pelada del servidor** (del estilo `203.0.113.10`) **en el campo Host, y
el puerto público en su propio campo.** El resto de los datos, uno por uno, en el suyo.

> **Regla dura:** con acceso público, el host de Redis/Postgres en n8n es **la IP del servidor**, y
> el puerto va aparte. **Nunca la URL larga que muestra Coolify.**
> Solo esto ahorra 15 minutos por despliegue.

### Las constantes — no son preguntas, se prellenan

| Dato | Valor | De dónde sale |
|---|---|---|
| Redis · usuario | `default` | fijo, no se pregunta |
| Redis · puerto | `6379` | fijo (o el puerto público que elegiste) |
| Redis · contraseña | — | pantalla del servicio en Coolify |
| Redis · host | IP del servidor **o** `nombre-<uuid>` | según (a) o (b) |
| Postgres · puerto | `5432` | fijo (o el puerto público) |
| Postgres · base / usuario / contraseña | — | pantalla del servicio en Coolify |
| Postgres · host | IP del servidor **o** `nombre-<uuid>` | según (a) o (b) |

### Levantar las bases en Coolify — dos precisiones

1. **No es "nuevo proyecto": es un recurso nuevo dentro de un proyecto que ya existe.** La
   documentación: *"Open a project and select Create New Resource. Select a database from the
   database list. Select the server and destination where the database should run."* → *"Select
   Start."* PostgreSQL y Redis son dos entradas distintas: se levantan **por separado**.
   Lo que decide la conectividad no es el proyecto, es el **servidor/destino** (la red de Docker).
2. **Esto no es una regla general de n8n en Coolify.** La lista de servicios de Coolify tiene tres
   variantes: n8n solo (SQLite embebido), *n8n con PostgreSQL* (trae un Postgres 16 adentro) y
   *n8n con PostgreSQL y Worker* (n8n + worker + Postgres 16 + Redis para la cola). Si el
   despliegue es la primera, las bases hay que ponerlas aparte. Si es la tercera, ya están y este
   capítulo entero no aplica.

⚠️ **Precisión de vocabulario que evita un malentendido caro:** las credenciales de Redis y Postgres
que estás cargando son las de **los nodos del flujo** (memoria del agente, cola). **No** son la base
interna de n8n, que se configura por variables de entorno y no se toca desde acá.

---

## 2. La API de n8n

### Crear la clave

*Ajustes → n8n API → Crear una API key.*

- **La expiración viene con un plazo por defecto: hay que cambiarla a mano a "Never".** Si no, meses
  después el despliegue deja de funcionar sin que nadie haya tocado nada. Miralo en la pantalla al
  crearla, que el valor por defecto cambió entre versiones.
- El nombre es texto libre (el campo se llama *Label*). Poné algo que identifique qué la usa, para
  poder revocarla después sin dudar cuál era.
- Los **scopes** (elegir qué puede tocar la clave) solo aparecen en instancias Enterprise. En una
  community ese paso no existe — no lo enseñes como universal.
- La API pública **no está disponible durante la prueba gratuita de n8n Cloud**.

Se usa con el header:

```
X-N8N-API-KEY: <la clave>
```

### En el `.env`

```
N8N_BASE_URL=https://n8n.tucliente.com
N8N_API_KEY=n8n_api_...
CHATWOOT_URL=https://chat.tucliente.com
CHATWOOT_TOKEN=...
```

⚠️ **La variable se llama `N8N_API_KEY`** — es el nombre que leen los scripts de esta skill. Anotarla
de memoria al revés (`API_N8N`) es un error común y caro: ese nombre no existe en ningún lado, así
que la clave nunca se lee y el error que ves habla de autenticación, no de la variable. Y ojo con la
confusión de fondo: **n8n no define ninguna variable de entorno** para su propia clave de API. El
nombre de la variable es una convención del script que la consume; lo único oficial es el header.

El token de Chatwoot sale de: **avatar abajo a la izquierda → *Ajustes del perfil* → abajo de todo →
*Token de acceso***. La URL va **cortada en la primera barra**.

⚠️ **Contra infraestructura ajena, Claude Code va en modo automático, no en permisos totales.**
Tocar un servidor de producción de otro no es lo mismo que tocar el repositorio propio: el modo
automático corta si hay algo peligroso.

### Lo primero que se lee es la versión

```bash
python despliegue.py estado
```

Devuelve versión, cantidad de flujos, cuántos están activos y qué credenciales faltan por nodo.
**La versión decide qué se puede hacer** (§3).

---

## 3. Qué se puede y qué no por la API de n8n

| Acción | ¿Se puede? | Cómo |
|---|---|---|
| Listar credenciales | Sí, en versiones recientes | `GET /credentials` — si tu instancia lo rechaza, es vieja |
| Ver la ficha de una credencial | Sí | `GET /credentials/{id}` — **sin los valores** |
| **Leer los VALORES de una credencial** | 🔴 **NUNCA** | no existe. El campo `data` es de solo escritura |
| Crear una credencial | Sí | `POST /credentials` |
| **Modificar una credencial existente** | Sí, desde n8n **2.4** | `PATCH /credentials/{id}` |
| Saber qué campos manda un tipo de credencial | Sí | `GET /credentials/schema/{tipo}` |
| Probar una credencial sin leerla | Sí | `POST /credentials/{id}/test` |
| Borrar / transferir | Sí | `DELETE /credentials/{id}` · `PUT /credentials/{id}/transfer` |
| Asignar credenciales a los nodos | Sí | es JSON del flujo → `PUT /workflows/{id}` |
| Cambiar modelo y esfuerzo de razonamiento | Sí | ídem, JSON del flujo |
| Activar un flujo | Sí, pero **con OK humano** | `POST /workflows/{id}/activate` (§6) |
| Autorizar un OAuth2 (Google, Meta) | 🔴 No | hay una pantalla de consentimiento (§7) |

### 🔴 CORRECCIÓN a algo que se repite como cierto y ya no lo es

Vas a leer en foros, tutoriales y guías de despliegue que **no se pueden modificar las credenciales
existentes**, y que eso es lo que rompe la automatización completa. **Fue cierto hasta enero de 2026
y hoy ya no.**

El registro de cambios oficial de n8n, entrada *"Update credentials via API"*, versión **2.4**,
**12/01/2026**, textual:

> *"n8n's public API now supports updating existing credentials by ID via a new `PATCH
> /credentials/:id` endpoint."*

Y admite en el mismo párrafo cuál era el límite viejo:

> *"Previously, credentials could only be created through the API so any changes required deleting
> and recreating the credential."*

Encima acepta **reemplazo total o mezcla parcial** con `isPartialData: true`, que *"unredacts and
merges existing credential data with the provided data"* — o sea, podés cambiar un campo sin conocer
el resto. Está pensado justo para rotar secretos de forma automática.

En la especificación oficial: `operationId: updateCredential`, permiso `credential:update`,
*"Updates an existing credential. You must be the owner of the credential."*

⚠️ **Dos salvedades antes de darlo por resuelto:**

1. **Depende de la versión de la instancia.** El endpoint entró en **n8n 2.4**. Si el servidor corre
   una versión anterior, el `PATCH` no existe y ahí sí hay que **borrar y crear de nuevo**.
   Chequear la versión ANTES es parte del paso 1 del orden.
2. **Lo que sigue sin poder hacerse es autorizar un OAuth2.** Podés crear y actualizar el registro
   de la credencial, pero el *"Conectar mi cuenta"* de Google o Meta es una vuelta por el navegador
   con consentimiento humano. Si el argumento de "esto rompe la automatización" apuntaba a eso, el
   argumento se sostiene entero — pero hay que decirlo así, no como "no se pueden modificar
   credenciales".

### 🔴 LÍMITE QUE SÍ SIGUE VIGENTE: los valores no vuelven nunca

La documentación de la API pública dice, palabra por palabra, tanto en `GET /credentials` como en
`GET /credentials/{id}`:

> *"Credential data (secrets) is not included"*

En el esquema, el campo `data` es `writeOnly: true` — se escribe, jamás se devuelve. Lo que sí
vuelve: `id`, `name`, `type`, `isManaged`, `isGlobal`, fechas. Nada más.

**Ojo con cómo se cuenta**: no es que "no se puedan leer las credenciales" — la credencial se lista
y se ve su ficha. Lo que nunca vuelve son **los secretos**.

⭐ **Consecuencia práctica, y es una regla de diseño de la skill:**

> **Todo verificador tiene que traer los valores del `.env` y PROBAR la conexión. Jamás leerlos de
> n8n.** Si querés saber si una credencial anda, `POST /credentials/{id}/test` la prueba con los
> datos guardados sin devolvértelos. Si está mal, se recrea desde el `.env`; no se la interroga.

### `PUT /workflows/{id}` — el cuerpo exacto

```
PUT /api/v1/workflows/{id}
{ "name": ..., "nodes": [...], "connections": {...}, "settings": {...} }
```

⚠️ **Solo esos cuatro campos. Cualquier campo de más devuelve 400.**

⚠️ **`active` es de solo lectura.** No se prende mandándolo en el `PUT`: se prende con
`POST /workflows/{id}/activate`.

Con esto se hacen las dos cosas que sí son automatizables adentro de un flujo:

- **asignar la credencial a cada nodo que la pide** (es un campo del nodo, no una credencial), y
- **fijar el modelo y el esfuerzo de razonamiento** en todos los nodos de modelo de una.

---

## 4. El modelo y el esfuerzo de razonamiento

### ⚠️ Dónde está el campo (no está donde lo buscás)

**No está en el nodo del agente.** Está en el **sub-nodo del modelo** (el *OpenAI Chat Model* que le
cuelga al agente), adentro de **"Options"**, un poco más abajo de *Temperature*. El nodo *AI Agent*
no tiene ese parámetro.

⚠️ **Y solo aparece si el modelo elegido coincide con cierto patrón.** En el código del nodo la
condición es esta expresión regular:

```
(^o1([-\d]+)?$)|(^o[3-9].*)|(^gpt-5.*)
```

Con un modelo fuera de ese patrón, **el campo ni se muestra**. Antes de buscarlo diez minutos,
mirá qué modelo está elegido.

### Los valores: son exactamente tres

El desplegable de *Reasoning Effort* tiene **Low / Medium / High**. Nada más.

🔴 **"max" NO existe en el desplegable.** Se puede intentar el atajo de pasar el campo de *Fixed* a
modo **Expression** y escribir `max` a mano, pero no es un valor que la interfaz ofrezca y no hay
motivo para forzarlo. El tope que vas a poder configurar es **high**, y va en todos los nodos de
modelo. Si alguien busca "max" en la lista, no lo va a encontrar nunca.

Dos precisiones para no contarlo mal:

- **"high" es el tope de la interfaz de n8n, no necesariamente el tope del modelo.** Algunos modelos
  aceptan escalones por arriba de `high`, pero la lista de n8n no los ofrece. Antes de prometerlo,
  mirá qué acepta el modelo que quedó elegido.
- **El valor por defecto del modelo es `medium`.** Dejarlo sin tocar **no** es lo mismo que ponerlo
  en high. Por eso se configura explícitamente en todos los nodos.

### 🔴 EL ERROR "MEDIO ESCONDIDO": el nodo viejo

**Qué ves:** ponés el esfuerzo de razonamiento, ejecutás, y el nodo del modelo tira un error de
parámetros —algo del estilo *"check your parameters… reasoning effort"*— cuando en otro flujo de la
misma instancia el mismo ajuste funciona perfecto. Eso último es lo que despista: si allá anda, acá
tendría que andar.

**Qué pasa de verdad:** ese nodo de OpenAI es **viejo**. Quedó de una versión anterior de n8n y no
conoce el parámetro. Es la misma instancia, el mismo modelo, pero el nodo no es el mismo. El error
está escondido porque el mensaje habla de los parámetros y el problema es el nodo que los recibe.

**Cómo se arregla:** 🔴 **NO se arregla editando las opciones. Hay que BORRAR el nodo y agregar uno
nuevo.** Cuando lo agregás de nuevo se ve distinto — esa diferencia visual es la confirmación de que
ahora sí es el nodo nuevo. Después se le vuelven a conectar el modelo y la credencial.

**Y la causa de fondo: hay que ACTUALIZAR n8n.** Sin actualizar, la opción de esfuerzo de
razonamiento **ni siquiera aparece** para esos modelos (era un problema conocido de n8n, ya
cerrado), y ahí pasa algo peor que un error: el modelo caro corre **sin esfuerzo configurado** y
rinde peor que el barato, sin que nada falle ni avise. Dicho simple: ponés el modelo bueno, el
esfuerzo queda en nada, y termina respondiendo como el modelo chico pero costando como el grande.

> **Por eso actualizar n8n es el paso 0, no una tarea pendiente.** Y en producción, con ventana de
> mantenimiento (§8).

---

## 5. Trampas de diagnóstico

### 🔴 "El agente responde vacío y no tira error"

**Qué ves:** el flujo se ejecuta entero, todo verde, y el nodo del modelo **devuelve vacío**.
Si mirás el detalle dice `empty`, total cero. No hay excepción, no hay nodo rojo, no hay nada que
leer: simplemente no llegó nada a la salida.

**Qué pasa de verdad:** hay tres candidatos distintos que producen exactamente el mismo síntoma. Y
se pueden dar los tres a la vez, que es lo que lo vuelve caro: arreglás uno, sigue vacío, y parece
que ese no era el problema.

**Cómo se arregla — en este orden, sin saltear:**

1. **El formato de respuesta del modelo en `text`.** En el sub-nodo del modelo, arriba de todo,
   poner *Response Format* en **Text**. Con el formato en JSON y sin analizador de salida
   correspondiente, la respuesta se cae y vuelve vacía.
2. **Sacarle los datos fijados al nodo.** Si el nodo tiene datos **fijados** (el pin de una ejecución
   anterior), está devolviendo eso y no ejecutando de verdad. *Unpin* y volver a probar.
3. **La etiqueta que falta en Chatwoot** (abajo).

Recién con los tres descartados el nodo vuelve a responder. Por eso van en ese orden y de corrido:
descartar uno solo no prueba nada.

### 🔴 La etiqueta de traspaso a humano

**Qué ves:** el agente "no contesta". Ni error, ni ejecución rara: la conversación queda muda porque
la etiqueta de traspaso (por ejemplo, `humano`) le tapa la boca al bot a propósito. El caso más
común es todavía más simple: **la etiqueta ni siquiera existe en Chatwoot**, así que el flujo la usa
contra algo que no está creado y el síntoma que ves es un agente mudo.

Crear las etiquetas que el flujo usa es parte del despliegue:

```bash
python chatwoot.py etiquetas --crear humano
```

El detalle completo —por qué el bot se calla, qué pasa cuando la etiqueta no existe y cómo sacársela
a una conversación para volver a probar— está en `references/chatwoot.md` §6.

### Resetear la memoria antes de cada prueba

**Qué ves:** probás de nuevo y el agente arranca a mitad de camino, pide datos que ya tenía, o
contesta como si siguiera la charla anterior. Parece que el cambio que hiciste no tomó.

**Qué pasa de verdad:** el agente tiene memoria en Postgres y sigue la misma conversación. Los
mensajes viejos —los de antes del cambio— siguen ahí.

**Cómo se arregla:** cambiarle el **`sessionId`** en el **nodo de memoria de Postgres del triage**,
agregándole un número al sufijo (`...-1` → `...-2`). Es el paso obligado antes de cada prueba de
cero.

```bash
python despliegue.py reset-memoria --flujo triage
```

### "No puedo publicar el flujo, ni me da la opción"

**Qué ves:** el botón de publicar está deshabilitado. No es que falle al apretarlo: directamente no
te da la opción, y no dice por qué en ningún lado visible.

**Qué pasa de verdad:** un nodo conectado no tiene credencial. La condición en el código de n8n es
`isWorkflowPublishable = containsTrigger && !hasNodeIssues` (está en
`WorkflowHeaderDraftPublishActions.vue` del repositorio de n8n), y una credencial sin cargar entra
como problema de configuración del nodo. El texto que muestra es *"…node has issues, fix them before
publishing"*.

**Cuatro matices para no diagnosticar de más:**

1. Solo bloquea si el nodo está **conectado** al flujo y **no está deshabilitado**. Un nodo suelto o
   apagado sin credencial no frena nada.
2. Es **"falta la credencial"**, no "la credencial está mal". Si está cargada pero es inválida o
   venció, el flujo se publica igual y el error recién aparece en ejecución.
3. Es un bloqueo **de la interfaz**. Por la API se puede activar igual: la validación del servidor
   solo exige que haya un nodo disparador. **Que la API te deje no significa que vaya a andar.**
4. Ojo con confundirlo con el otro motivo: *"este flujo no tiene disparadores que requieran
   publicación"* es un cartel distinto y no habla de credenciales.

⭐ **De acá sale una regla de orden: credenciales primero, activar después.** Y por eso el script
hace **inventario antes de tocar nada**: qué credenciales pide cada flujo y cuáles faltan. El final
típico de un despliegue mal ordenado es descubrir sobre la hora que falta una sola credencial —casi
siempre la de Google— y que era justo lo único que impedía prender el flujo principal. Con el
inventario adelante, eso se sabe en el minuto uno.

```bash
python despliegue.py estado          # inventario: versión, flujos, activos, credenciales faltantes
python despliegue.py credenciales                # lista las que ya existen (nunca los valores)
python despliegue.py credenciales --desde-env    # las crea desde el .env
```

Asignar cada credencial a los nodos que la piden **no es un subcomando**: es editar el JSON del
flujo y mandarlo con `PUT /workflows/{id}` (§3).

---

## 6. 🔴 LA REGLA MÁS IMPORTANTE DE TODO ESTE DOCUMENTO

> **Activar un flujo en producción es empezar a contestarle a gente real, en ese mismo instante, con
> el número que está en producción. No hay modo intermedio, no hay ensayo, no hay "a ver qué pasa".**

Por eso la activación:

- **va SIEMPRE con confirmación humana explícita**,
- **es un paso aparte**, separado del resto del despliegue,
- **nunca se hace automática**, ni siquiera cuando todo lo demás salió perfecto.

```bash
python despliegue.py activar --confirmar                 # todos los que estén apagados
python despliegue.py activar --flujo triage --confirmar  # uno solo
```

Sin `--confirmar` no prende nada: lista los que prendería, hace tres preguntas y espera.

**Un despliegue que llega al final con todo cargado y los flujos APAGADOS no está incompleto: está
bien terminado.** Negarse a activar sin OK explícito es la decisión correcta, aunque a primera vista
parezca trabajo a medias. Así tiene que sonar el reporte de cierre:

```
10 de 10 credenciales
0 de 15 flujos activos
Falta: confirmación explícita. Prender los flujos significa empezar a contestarle
a clientes reales de WhatsApp con tu propio número.
```

Un reporte que diga "listo, todo desplegado" cuando faltan las activaciones **es una mentira que se
paga con un cliente real recibiendo una respuesta equivocada**.

---

## 7. El OAuth de Google (Gmail y Sheets) — a mano, sin vueltas

No se automatiza: hay una pantalla de consentimiento y una sesión humana. Va como guía.

⚠️ **Escribí la URL literal: `cloud.google.com`.** Buscar "Google Cloud" en el buscador te termina
metiendo en las páginas de Gemini y te hace perder minutos dando vueltas por productos que no son.
Cerrá todo eso y entrá derecho por la URL.

1. `cloud.google.com` → consola → **Credenciales**.
2. **Crear credenciales → ID de cliente de OAuth**.
3. Tipo de aplicación: **Aplicación web**. (No Android, no escritorio.)
4. En **URIs de redireccionamiento autorizados**, pegar **el que muestra n8n** en la credencial que
   estás creando (aparece arriba del formulario de la credencial de n8n).
5. Guardar. Google devuelve **ID de cliente** y **secreto de cliente** → van a la credencial de n8n.
6. En n8n, **"Sign in with Google"** e iniciar sesión con la cuenta correcta.

⭐ **El mismo ID de cliente y el mismo secreto sirven para Gmail y para Sheets.** No hace falta
crear dos: se crea una vez y se reusa en las dos credenciales de n8n.

**Guardá el ID y el secreto donde se guarden las credenciales del proyecto** (una planilla alcanza).
La skill arranca comparando esa lista contra lo que los flujos piden: si falta la de Google, se sabe
al minuto uno y no cuando ya no queda nada más por hacer.

---

## 8. Dos entornos y el pase a producción

El despliegue de prueba y el de producción se configuran **igual**, pero no se tratan igual.

| | Prueba | Producción |
|---|---|---|
| Activar flujos | libre | **con OK explícito, siempre** |
| Actualizar n8n | cuando quieras | **ventana de mantenimiento, horario de bajo tráfico** |
| Probar | escribiéndole al número de prueba | nunca "a ver qué pasa" |

El orden que conviene, y que no es negociable si hay un número atendiendo gente: **primero que ande
el de prueba → después actualizar n8n en producción con cuidado, de noche o a la tarde → y recién
ahí pasar todo.** Va en cuotas, no de un saque.

⚠️ **Antes de diagnosticar cualquier "no llega el mensaje", confirmá a qué número le estás
escribiendo** (`python meta.py probar --entrante`). Por qué: `references/errores.md` §A.4.

---

## 9. El cierre honesto

Con la clave de la API de n8n y el token de Chatwoot en el `.env`, **se automatiza gran parte del
despliegue, pero no todo**. Y "no todo" no es "casi nada": se crean las credenciales, se resuelve el
host que traba medio despliegue, quedan los flujos mapeados nodo por nodo y queda dicho, con nombre
y apellido, qué falta.

Lo que no se puede automatizar es dar un consentimiento por una persona ni decidir el momento en que
se empieza a contestarle a gente real.

El modelo que funciona es híbrido:

| El script hace | La persona hace |
|---|---|
| Crear y actualizar credenciales desde el `.env` | Crear la clave de la API de n8n |
| Asignar credenciales a los nodos | Levantar Redis y Postgres en Coolify |
| Fijar modelo y esfuerzo en todos los nodos de modelo | Exponer puertos / conectar la red |
| Leer la URL de producción del webhook | El OAuth de Google |
| Crear etiquetas y webhooks en Chatwoot | Actualizar n8n |
| Resetear la memoria | **Dar el OK para activar** |
| Reportar qué falta, con nombre y apellido | |

**Y la parte que no es de este documento:** este circuito termina cuando el mensaje entra y sale. Lo
que el agente *dice* —prompt, herramientas y modelo— es otra conversación.

---

## Fuentes

- Coolify · redes y compose — https://coolify.io/docs/knowledge-base/docker/compose
- Coolify · bases de datos, acceso público e *Internal URL* — https://next.coolify.io/docs/databases/
- n8n · autenticación de la API — https://docs.n8n.io/connect/n8n-api/authentication
- n8n · recurso *credential* de la API pública — https://docs.n8n.io/connect/n8n-api/credential/
- n8n · registro de cambios (*Update credentials via API*, 2.4, 12/01/2026) — https://docs.n8n.io/changelog/
- n8n · nodo del modelo de OpenAI (patrón y valores del esfuerzo) —
  https://github.com/n8n-io/n8n/blob/master/packages/%40n8n/nodes-langchain/nodes/llms/LMChatOpenAi/LmChatOpenAi.node.ts
- Las trampas de §1, §4 y §5 no están en ninguna documentación: salen de puestas en producción
  reales. Donde la práctica contradice a la documentación, quedan escritas las dos versiones.
