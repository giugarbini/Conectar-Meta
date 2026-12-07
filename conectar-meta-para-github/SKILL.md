---
name: conectar-meta
description: Conecta una cuenta a Meta de punta a punta — WhatsApp Cloud API, Instagram y Facebook Messenger — haciendo por API todo lo que Meta permite y guiando con la URL y el botón exacto solo donde Meta obliga a la web, verificando después que se hizo para poder seguir sola. Reemplaza el circuito de Postman. Incluye enchufar los canales a Chatwoot y a n8n. Usar SIEMPRE que se diga "conectame a Meta", "conectá el WhatsApp del cliente", "activar el número de WhatsApp", "el número quedó pendiente", "conectá Instagram", "conectá el Messenger", "no me llegan los mensajes al bot", "el bot no contesta", "armá la inbox de Chatwoot", "el webhook no verifica", "sacar el token de Meta", "token infinito", "WABA", "phone number id", o cuando haya que dejar andando un agente de WhatsApp. Es para CONECTAR el canal y dejarlo recibiendo mensajes: no cubre publicar contenido con un token que ya existe, ni armar automatizaciones de mensajería sobre un canal ya conectado.
---

# Conectar a Meta

Esto reemplaza el circuito de Postman: los cuatro pedidos que se hacían a mano ahora son cuatro
llamadas del script. Pero **hay un piso de clics en la web que no se puede saltear**, porque Meta
directamente no expone esos pasos por API. Decirlo de entrada ahorra la mitad del tiempo.

**La regla que ordena todo:**

> Todo lo que es **configuración de la app** (que la app exista, qué productos tiene, el modo, los
> roles, la revisión) vive **solo en el panel web**.
> Todo lo que es **operación sobre recursos** (negocio, usuarios de sistema, cuenta de WhatsApp,
> números, suscripciones) **tiene API completa**.

## Lo primero, siempre

```bash
python .claude/skills/conectar-meta/scripts/meta.py diagnostico
```

**No cambia nada: solo lee.** Dice en 10 segundos qué está conectado, qué permisos tiene el token de
verdad, en qué estado está cada número y cuál es el próximo paso. Corrélo **antes de tocar nada y
otra vez después de cada paso hecho a mano** — así el sistema se entera solo de que puede seguir.

Con `--json` devuelve `proximo_paso` y `bloqueado_por_humano`, que es lo que te deja decidir sin
preguntarle nada a la persona. Códigos de salida: `0` todo bien · `1` error duro · `2` falta un
paso a mano.

## El orden del trabajo

Este es el orden real, sacado de puestas en producción reales. Saltearlo es lo que hace perder horas.

```
0. borrar la cuenta de WhatsApp del celular      [A MANO, y va primero]
1. crear la app + agregar el número + SMS        [A MANO]
2. System User + token permanente                [A MANO]
3. descubrir la cuenta de WhatsApp y el número   [AUTOMÁTICO]
4. registrar el número (activarlo)               [AUTOMÁTICO]
5. suscribir la app a la cuenta                  [AUTOMÁTICO]
6. la callback URL del webhook                   [A MANO — Meta no lo deja por API]
7. Chatwoot: inbox + etiquetas + webhook a n8n   [AUTOMÁTICO]
8. n8n: credenciales, y recién al final activar  [AUTOMÁTICO / la activación con OK humano]
9. probar de punta a punta                       [AUTOMÁTICO]
```

Para ver el camino escrito, sin tocar nada: `python meta.py whatsapp --guia`.

## Los comandos

| Qué querés | Comando |
|---|---|
| Ver dónde estás | `meta.py diagnostico [--json]` |
| El camino de WhatsApp escrito | `meta.py whatsapp --guia` |
| Encontrar la cuenta y el número | `meta.py whatsapp --descubrir` |
| Activar el número | `meta.py whatsapp --registrar --pin 123456` |
| Que empiecen a llegar mensajes | `meta.py whatsapp --suscribir` |
| Instagram | `meta.py instagram` · `--renovar` · `--probar-publicar` |
| Messenger | `meta.py messenger --suscribir` |
| Probar tu URL antes de que la vea Meta | `meta.py webhook --simular --url ... --token ...` |
| Qué webhooks tiene la app | `meta.py webhook --estado` |
| Una URL propia por cliente | `meta.py webhook --override --url ... --token ...` |
| La prueba honesta | `meta.py probar --entrante` |
| Chatwoot | `chatwoot.py estado` · `inbox --crear` · `etiquetas --crear humano` · `webhook --url ...` |
| n8n | `despliegue.py estado` · `webhook-url --flujo X` · `reset-memoria --flujo X` |

## Las seis reglas duras

1. **Nunca copies un ID de una pantalla.** Meta muestra identificadores parecidos en pantallas
   distintas y **no son el mismo**. Pedíselos siempre a la API. Es lo que hace perder
   media hora en cada puesta en producción.
2. **Ninguna acción irreversible sin confirmación.** Registrar un número lo saca de WhatsApp normal
   en el momento. Activar un flujo de n8n es **empezar a contestarle a clientes reales en ese
   instante**: no hay modo intermedio. Si hay más de un número, se muestra la lista y se pregunta.
   Nunca se elige solo.
3. **Verificar con un GET, no con el "ok" del POST.** Que una llamada no falle no significa que
   haya quedado. Todos los pasos automáticos comprueban el resultado antes de cantar victoria.
4. **El token nunca se imprime entero ni se pega en el chat.** Va al `.env` y a Claude Code se le
   dice dónde está, nada más.
5. **No reintentar en bucle.** El `register` admite 10 pedidos por número cada 72 horas y quemarlos
   deja el número **bloqueado tres días**. Y el error `131048` no es técnico: es calidad de cuenta,
   y reintentar la empeora.
6. **Antes de decir que algo está roto, confirmá a qué número le estás escribiendo** y, si recién
   lo conectaste, **esperá una hora**. Los dos errores más caros del circuito son diagnósticos sobre
   una conexión que estaba sana.

## Las trampas que más tiempo cuestan

Cada una con el síntoma exacto, que es lo único que la persona tiene cuando algo falla.

| Lo que ves | Lo que pasa de verdad |
|---|---|
| El número quedó **"Pendiente"** para siempre | Falta el `register`. Es automático: `meta.py whatsapp --registrar`. |
| **El número está activo y no llega ningún mensaje** | La app no está suscrita a la cuenta. No da error en ningún lado: no pasa nada. `meta.py whatsapp --suscribir`. |
| Verificaste el webhook y **igual no llega nada** | Verificar la URL **no** suscribe los campos. Falta tildar `messages`, que es un paso aparte. |
| `does not exist, cannot be loaded due to missing permissions` | Casi nunca es el ID: al System User **no le asignaron la cuenta de WhatsApp**. Es lo que más se olvida. |
| En Chatwoot cargaste todo bien y no anda | El campo **"ID de cuenta de negocio" se llena con el WABA**, no con el ID del portafolio. Es la trampa de nombre número uno. |
| El bot dejó de responder en una conversación | Tiene puesta la etiqueta de traspaso a humano. Es a propósito. Y si esa etiqueta **no existe** en Chatwoot, el flujo queda trabado. |
| `insufficient developer role` (Instagram) | Falta **aceptar la invitación de evaluador desde Instagram** — el segundo paso, el que no hace casi nadie. |
| El SMS de verificación no llega | Puede tardar varios minutos. Reenvialo antes de probar por llamada. Y fijate que hayas borrado la cuenta de WhatsApp del celular. |
| El mensaje de prueba falla y todo lo demás está verde | Meta puede estar pidiendo un medio de pago. **Ese error no significa que el token esté mal.** |
| Recién conectado y WhatsApp dice "invitar a WhatsApp" | Esperá cerca de una hora. No falló nada. |
| El token de Instagram dejó de andar de golpe | Pasaron los 60 días. Un token vencido **ya no se puede renovar**: hay que rehacerlo a mano. |

## Dónde está cada cosa

Leé estos archivos **bajo demanda**, uno por vez. No los cargues todos.

| Si el tema es | Leé |
|---|---|
| WhatsApp Cloud API, de cero a conectado | `references/whatsapp.md` |
| Webhooks: verificación, campos, URL por cliente | `references/webhooks.md` |
| Facebook Messenger y páginas | `references/messenger.md` |
| Chatwoot: inbox, etiquetas, webhook a n8n | `references/chatwoot.md` |
| n8n, Coolify, el host de Redis, activar flujos | `references/n8n-coolify.md` |
| Instagram: cuál de los dos caminos, tokens, permisos | `references/instagram.md` |
| **Algo falló** | `references/errores.md` |

## Qué NO puede hacer esta skill

Decilo de frente antes de empezar, no cuando la persona ya invirtió una tarde:

- **Crear la app de Meta.** No existe API. Es el piso irreductible.
- **Poner la callback URL del webhook de WhatsApp o de Instagram.** La referencia oficial de la
  v26.0 lo dice textual: hay que hacerlo desde el panel de apps. Solo Messenger entra por API.
- **Verificar el número por SMS**, ni **aceptar la invitación de evaluador de Instagram**: son
  consentimientos de una persona.
- **La verificación del negocio ni el Acceso Avanzado.** Son trámites con documentación y tardan
  días. Y tiene una consecuencia concreta: sin Acceso Avanzado **no llega el aviso de comentarios
  de Instagram**, así que el circuito "comentá la palabra y te mando un mensaje" con app propia no
  se puede armar. Por eso ese caso se suele delegar en plataformas de mensajería que ya tienen ese
  acceso aprobado.
- **Conectar el WhatsApp de un cliente sin entrar a su Business Manager.** Para eso existe
  *Embedded Signup*, que pide ser Tech Provider o Solution Partner con revisión aprobada. Mientras
  tanto, el camino real es que el cliente te agregue como socio en su portafolio.

## Trabajar con varias cuentas

La skill funciona con **un `.env` por cuenta**: `python meta.py --env <ruta> diagnostico`. Nada
queda escrito en el código, así que la misma instalación sirve para todas.

Las cuatro cosas que conviene decir de entrada a quien la va a usar, porque evitan la mitad de las
vueltas:

> Instagram va por **API con Instagram Login**, `graph.instagram.com`, sin página de Facebook y sin
> portafolio comercial. WhatsApp va por `graph.facebook.com` con un token de usuario de sistema con
> expiración **Never**. Un video se sube por **URL pública**, nunca por archivo. Y el primer comando
> es siempre `diagnostico`.

⚠️ Si el `.env` va a vivir en un repositorio, que sea **privado**. El diagnóstico lo chequea y
avisa. Un token que llegó a un repositorio público no se arregla borrando el archivo: hay que rotar
todas las credenciales, porque el historial de git las conserva.
