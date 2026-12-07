# Instagram — los dos caminos, el paso que traba a todo el mundo, y los tokens

Instagram es el canal con más vueltas de los tres, y casi todas salen de dos cosas: arrancar por la
API equivocada, y un paso de permisos que hay que hacer en **dos lugares distintos** —donde el
segundo no lo hace casi nadie.

Este documento cubre las dos.

---

## Los dos caminos, y cómo saber cuál te toca

Meta tiene **dos APIs distintas para Instagram** y el 90% de las vueltas salen de arrancar por la
equivocada.

| | Instagram API **con Instagram Login** | Instagram API **con Facebook Login** |
|---|---|---|
| Servidor | `graph.instagram.com` | `graph.facebook.com` |
| ¿Página de Facebook? | **No hace falta** | Obligatoria, y vinculada a la cuenta |
| ¿Portafolio comercial? | No | Sí |
| Permisos | `instagram_business_*` | `instagram_*` + `pages_*` |
| El token | 60 días, se renueva solo | El de página no vence |
| Publicar y medir | Sí | Sí |
| Ver cuentas ajenas, etiquetas, anuncios | No | Sí |

**Elegí Instagram Login** salvo que necesites algo de la última fila. Es gratis, no pide página de
Facebook y no pide portafolio comercial.

🔴 **Cómo darte cuenta de que te fuiste por el camino equivocado:** si te están pidiendo crear una
página de Facebook, vincular un portafolio comercial o buscar un "Page ID", estás en Facebook Login.
Frená y volvé. Son dos horas de diferencia.

> Ojo con las plataformas de mensajería de terceros (GoHighLevel, ManyChat y compañía): por dentro
> usan Facebook Login. Por eso **el identificador de cuenta que te muestran no sirve** en
> `graph.instagram.com`, aunque sea la misma cuenta de Instagram.

---

## Los dos identificadores de una misma cuenta

`GET /me?fields=id,user_id` devuelve **los dos**, y no son intercambiables:

```json
{"id": "17841400000000001", "user_id": "17841499999999999"}
```

- **`id`** → el de Instagram Login. **Este va en todas las llamadas** de este camino.
- **`user_id`** → el de Facebook Login. Es el que muestran las plataformas de mensajería de
  terceros.

**Nunca lo copies de otra herramienta: pedíselo a `/me`.** `python meta.py diagnostico` te muestra
los dos y te dice cuál es cuál.

**Qué ves cuando usás el equivocado:** todas las llamadas fallan con errores que hablan de permisos y
te mandan a revisar cosas que están bien. Podés perder una tarde entera revisando la app cuando el
problema es un número copiado de la pantalla equivocada.

---

## El alta, paso a paso

Tres de estos cinco pasos son en el navegador, y no hay API que los reemplace.

### 1 · La cuenta en modo profesional **[A MANO]**

*Instagram → Configuración → Tipo de cuenta y herramientas → Cambiar a cuenta profesional*
(Empresa o Creador, cualquiera de las dos sirve).

Con una cuenta personal la app no la va a ver nunca, **y el mensaje de error no lo dice**.

### 2 · Crear la app **[A MANO]**

`developers.facebook.com/apps` → *Crear app* → **Otro** → **Negocios**.

⚠️ **El nombre de la app no puede contener la palabra "instagram".** Meta lo rechaza con un error
genérico que no explica por qué, y es de las cosas que más tiempo hacen perder al principio. Poné
algo como `Metricas Contenido` o `Panel Redes`.

⚠️ Dejá el **portafolio comercial sin asignar**. Para leer y publicar en tu propia cuenta no hace
falta, y pedirlo te mete en una verificación que no necesitás. Se puede agregar después sin rehacer
nada.

Después: *Agregar producto* → **Instagram** → *Configurar* → **API con Instagram Login**.

Ahí aparece un segundo identificador, el **ID de app de Instagram**, distinto al ID de la app. Son
dos números diferentes y en algún momento vas a necesitar saber cuál es cuál.

### 3 · Los permisos **[A MANO]**

| Permiso | Para qué |
|---|---|
| `instagram_business_basic` | **Obligatorio siempre.** Sin este no funciona nada más. |
| `instagram_business_manage_insights` | Las métricas: alcance, guardados, compartidos, tiempo visto. |
| `instagram_business_content_publish` | Publicar. |
| `instagram_business_manage_messages` | Leer y responder mensajes directos. |
| `instagram_business_manage_comments` | Comentarios. **Ojo: ver el techo, al final.** |

En modo desarrollo estos permisos funcionan **sin ningún trámite ni revisión de Meta**, siempre que
la cuenta tenga un rol en la app. Ese es el paso que sigue, y es EL paso.

### 4 · 🔴 EL PASO QUE TRABA A TODO EL MUNDO **[A MANO, EN DOS LUGARES]**

**Qué ves:** hacés todo bien, apretás *"Agregar cuenta"* para generar el token y **no pasa nada**. O
la API te contesta `insufficient developer role`.

**Qué pasa de verdad:** una app en modo desarrollo solo puede tocar cuentas que tengan **un rol
asignado en la app**. Tu propia cuenta de Instagram no lo tiene por defecto, aunque la app sea tuya.

Son **dos movimientos, en dos lugares distintos**, y el segundo es el que nadie hace:

**A) En el panel de Meta** — *Roles de la app → Roles → botón **Más** → **Evaluadores de Instagram**
→ Agregar personas* → escribí el usuario de Instagram (sin la arroba) → *Agregar*.

Va a quedar en estado **Pendiente**. Ahí es donde la mayoría cierra la pestaña pensando que ya está.

**B) En Instagram** — la invitación **hay que aceptarla**:
*Configuración → Apps y sitios web → **Invitaciones de evaluador** → Aceptar*.

En el celular el camino es *Configuración y privacidad → Apps y sitios web*. Si no ves la sección,
entrá desde `instagram.com`, que aparece más rápido.

Cuando aceptás, el estado en el panel pasa de *Pendiente* a activo. **Recién ahí el paso 5 hace algo.**

> ⚠️ Por API no se puede: es un consentimiento de la persona dueña de la cuenta y se aprieta a mano
> en los dos lados. Si tu asistente está dando vueltas acá intentando resolverlo con una llamada,
> frenalo.

### 5 · Generar el token **[A MANO]**

*Instagram → Configuración de la API con Instagram Login →* sección **"Generar tokens de acceso"**
→ *Agregar cuenta* → iniciás sesión, aceptás los permisos, y al lado de la cuenta aparece
**Generar token**.

**Copialo entero, ya.** Te lo muestra **una sola vez** y empieza con `IG`. Si cerrás la ventana sin
copiarlo, hay que generarlo de nuevo.

Guardalo en el `.env`:

```
IG_ACCESS_TOKEN=IGAA...
IG_APP_ID=...
```

Después corré `python meta.py diagnostico`, que resuelve solo el `IG_USER_ID` correcto.

---

## Publicar: el detalle que frena a todo el mundo

⚠️⚠️ **La API no acepta que le subas el archivo. Pide una dirección pública en internet.**

Es el punto donde más gente se traba, y donde un asistente va a intentar cosas que no existen: subir
por *multipart*, mandar el archivo en el cuerpo, pasarle una ruta local. **No se puede.** El video
tiene que estar hospedado antes, en cualquier lado que devuelva un enlace directo al `.mp4`.

Publicar son **tres llamadas**, no una:

1. `POST /{IG_USER_ID}/media` con `video_url` → devuelve un **contenedor**.
2. `GET /{creation_id}?fields=status_code,status` hasta que diga `FINISHED`.
3. `POST /{IG_USER_ID}/media_publish` con el `creation_id`.

**Un contenedor NO es una publicación.** Si el paso 1 devuelve un `id` y no aparece nada publicado,
está bien: falta el paso 3. Los contenedores sin publicar **se borran solos a las 24 horas**, y por
eso son la mejor prueba que existe para comprobar el permiso de publicación sin riesgo:

```bash
python meta.py instagram --probar-publicar --video-url https://.../prueba.mp4
```

### 🔴 El error caro del paso 2: no consultes cada 5 segundos

Un video largo tarda minutos en procesar. Preguntando cada 5 segundos se van decenas de llamadas por
pieza, y con varias publicaciones seguidas la siguiente muere con:

```
Application request limit reached   ·   code 4 · subcode 1349210 · is_transient: true
```

**No es el límite de publicaciones** (ese es de 100 por día): es el límite de **llamadas por hora**,
y lo quema la consulta repetida. La solución es una escalera de esperas crecientes —
`5, 5, 8, 10, 15, 20, 30, 30, 45, 45, 60…`— que baja de ~60 llamadas a ~12 por pieza y sigue siendo
rápida cuando el video ya está listo.

`is_transient: true` significa que **se recupera solo**, típicamente en una hora. Lo ya publicado
queda perfecto.

⚠️ Si el video no termina de procesar nunca, mirá el campo `status`, no solo `status_code`. Si dice
`ERROR`, el problema es el archivo: codificá en H.264 **yuv420p** (con `yuv444p` hay reproductores
que ni lo abren).

---

## Lo que hace el script

```bash
python meta.py instagram                    # estado + qué permisos tiene el token de verdad
python meta.py instagram --renovar          # renueva el token de 60 días
python meta.py instagram --probar-publicar --video-url https://...   # prueba sin publicar nada
```

⚠️ **`debug_token` no existe en `graph.instagram.com`** (devuelve código 10). Por eso los permisos se
sondean tocando un endpoint de cada uno con una llamada que no cambia nada. Contra
`graph.facebook.com` sí funciona.

⚠️ **El token dura 60 días y se renueva solo mientras se use al menos una vez en ese período.** Si
se vence, **no se puede renovar**: hay que rehacer el login a mano.

Por eso conviene guardar la fecha de vencimiento en el `.env` (`IG_TOKEN_VENCE`) y chequearla en
cada corrida, en vez de depender de acordarse. `python meta.py instagram --renovar` renueva y
reescribe las dos claves solo.

---

## El techo que no se corre con código

Para **recibir el aviso de comentarios** (lo que dispararía un "comentá la palabra y te mando el
mensaje" con app propia) hace falta **Acceso Avanzado**, y el Acceso Avanzado exige la
**verificación del negocio**. Sin eso, Meta no emite el aviso: la automatización corre en el vacío,
no falla y no deja error. El síntoma es una bandeja vacía y cero pistas.

Por eso ese circuito se suele delegar en plataformas de mensajería que ya tienen ese acceso
aprobado, en vez de pelearlo con una app propia. El camino largo, si lo querés propio, es:
verificar el negocio → pedir Acceso Avanzado para ese permiso → grabar el video que pide la
revisión. Mientras tanto se puede reemplazar el aviso por consulta periódica
(`GET /{media-id}/comments` cada 1-2 minutos), que además sirve para grabar ese video.

Errores concretos de Instagram con su síntoma: `references/errores.md` §E.
