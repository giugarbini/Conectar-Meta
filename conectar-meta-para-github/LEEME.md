# conectar-meta

Una skill de Claude Code para conectar una cuenta a Meta de punta a punta: **WhatsApp (la API oficial), Instagram y
Facebook Messenger**, y dejar el canal recibiendo mensajes, enchufado a Chatwoot y a n8n si los usás. Reemplaza el
circuito de Postman: lo que Meta deja hacer por API lo hace sola, y donde Meta obliga a entrar a la web te dice la
pantalla y el botón exacto, y después **verifica** que se hizo para poder seguir.

## Cómo se instala

Copiá la carpeta `conectar-meta` entera (con `SKILL.md`, `references/` y `scripts/` adentro) a una de estas dos:

- `.claude/skills/` de tu proyecto, si la querés solo ahí.
- `~/.claude/skills/` (en Windows, `C:\Users\<tu usuario>\.claude\skills\`), si la querés en todos lados.

Abrí Claude Code de nuevo y ya aparece.

## Qué necesitás

- **Claude Code** con tu cuenta, **Python 3** y **curl** (en Windows 10 y 11 ya viene).
- **Un archivo `.env` en la carpeta del proyecto** (el del cliente, si es para un cliente). Ahí van los datos de la
  cuenta: el token de Meta, el de Instagram, los de Chatwoot y n8n si los usás. No hace falta que los sepas de
  memoria: la skill te dice cuál falta y de dónde se saca cada uno. Un `.env` por cuenta: la misma skill sirve para
  todos tus clientes.
- 🔴 **El `.env` nunca va a un repositorio público.** Si lo guardás en GitHub, que sea privado (el diagnóstico lo
  revisa y te avisa). Un token que llegó a un repo público no se arregla borrando el archivo: hay que cambiar todas
  las claves.

## Cómo arrancar

En Claude Code, decile: **«conectame el WhatsApp de este cliente a Meta»** (o Instagram, o Messenger). Lo primero
que hace, siempre, es el diagnóstico: no cambia nada, solo lee, y en 10 segundos te dice qué está conectado, qué
permisos tiene el token, en qué estado está cada número y cuál es el próximo paso.

```bash
python .claude/skills/conectar-meta/scripts/meta.py diagnostico
```

(Si la instalaste en `~/.claude/skills/`, la ruta es esa.)

## Lo que no puede hacer (y te lo dice de entrada)

- **Crear la app de Meta**, verificar el número por SMS o poner la dirección del webhook de WhatsApp: Meta no lo deja
  hacer por API. Son pocos clics y te dice cuáles.
- **La verificación del negocio**: es un trámite con documentación y tarda días.
- Nada que no tenga vuelta atrás sin preguntarte antes: activar un número lo saca del WhatsApp del celular en el
  momento, y prender un flujo de n8n es empezar a contestarle a clientes reales.
