"""chatwoot.py - enchufar los canales de Meta a un Chatwoot autohosteado.

Chatwoot es HTTP con un header, no es Meta: por eso vive en un archivo aparte.
Quien no use Chatwoot no lo abre nunca.

Uso:
    python chatwoot.py estado                       # que inboxes hay y si estan bien
    python chatwoot.py inbox --crear                # crea el inbox de WhatsApp Cloud
    python chatwoot.py etiquetas --crear humano
    python chatwoot.py webhook --url https://n8n.../webhook/xxxx
    python chatwoot.py callback                     # la URL y el verify token del inbox

En el .env:
    CHATWOOT_URL=https://chat.tucliente.com     (cortada en la primera barra)
    CHATWOOT_TOKEN=...                          (Ajustes del perfil -> Token de acceso)
    CHATWOOT_ACCOUNT_ID=1

⚠️ EL TOKEN QUE VA ACA es el Personal Access Token del usuario, el que se manda
en el header `api_access_token` y sirve para /api/v1/accounts/{id}/...
NO es el token de Platform App (el del super admin, que habilita /platform/api/v1/).
Si cargas el equivocado, nada de esto anda y el error no dice cual es.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

OK, MAL, OJO, PASO = "[ok]", "[MAL]", "[ojo]", "[  ]"

# En Windows, que curl no abra una ventana de consola cuando el script corre sin
# una (una tarea programada, otro programa). Fuera de Windows el flag no existe.
_SIN_VENTANA = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def _raiz() -> Path:
    # Primero la carpeta donde se trabaja. Con la skill instalada para todos los
    # proyectos (~/.claude/skills), subir desde el script encontraba un .env de
    # la carpeta personal antes que el del proyecto.
    if (Path.cwd() / ".env").exists():
        return Path.cwd()
    p = Path(__file__).resolve()
    for padre in [p] + list(p.parents):
        if (padre / ".env").exists():
            return padre
    return Path.cwd()


ENV_PATH = _raiz() / ".env"


def env() -> dict:
    d = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def env_set(clave: str, valor: str):
    lineas = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    for i, line in enumerate(lineas):
        if line.startswith(f"{clave}="):
            lineas[i] = f"{clave}={valor}"
            break
    else:
        lineas.append(f"{clave}={valor}")
    ENV_PATH.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print(f"  {OK} .env <- {clave}")


def e164(n: str) -> str:
    """+54 9 11 2233-4455 -> 5491122334455.

    Chatwoot valida el numero en formato E.164 y lo rechaza con espacios o
    guiones. Cargarlo con espacios o guiones es de los errores mas frecuentes, y el
    mensaje de Chatwoot no dice que el problema es el formato.
    """
    d = re.sub(r"\D", "", n or "")
    return f"+{d}" if d else ""


def cw(ruta: str, method: str = "GET", body: dict | None = None,
       timeout: int = 45) -> tuple[dict | list | None, str | None]:
    e = env()
    base = (e.get("CHATWOOT_URL") or "").rstrip("/")
    tok = e.get("CHATWOOT_TOKEN") or ""
    acc = e.get("CHATWOOT_ACCOUNT_ID") or ""
    if not (base and tok and acc):
        return None, ("faltan CHATWOOT_URL / CHATWOOT_TOKEN / CHATWOOT_ACCOUNT_ID "
                      "en el .env")
    url = f"{base}/api/v1/accounts/{acc}/{ruta.lstrip('/')}"
    cmd = ["curl", "-s", "--max-time", str(timeout),
           "-H", f"api_access_token: {tok}"]
    if method != "GET":
        cmd += ["-X", method, "-H", "Content-Type: application/json",
                "--data-raw", json.dumps(body or {}, ensure_ascii=False)]
    cmd.append(url)
    out = subprocess.run(cmd, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", **_SIN_VENTANA).stdout
    if not out.strip():
        return None, "Chatwoot no contestó (¿la URL es la correcta y responde por HTTPS?)"
    try:
        d = json.loads(out)
    except Exception:
        if out.lstrip().startswith("<"):
            return None, ("Chatwoot devolvió HTML, no JSON. Casi siempre es que la URL "
                          "apunta a la página y no a la API, o que el token no sirve.")
        return None, f"respuesta ilegible: {out[:180]}"
    if isinstance(d, dict) and (d.get("error") or d.get("errors")):
        return None, str(d.get("error") or d.get("errors"))[:220]
    return d, None


# --------------------------------------------------------------------------- estado
def cmd_estado(args):
    e = env()
    print("=" * 74)
    print(" CHATWOOT")
    print("=" * 74)
    d, err = cw("inboxes")
    if err:
        print(f"  {MAL} {err}")
        sys.exit(1)
    inboxes = (d or {}).get("payload", []) if isinstance(d, dict) else []
    print(f"  {OK} conectado. {len(inboxes)} inbox(es).")

    waba = e.get("WHATSAPP_WABA_ID", "")
    pid = e.get("WHATSAPP_PHONE_ID", "")
    hubo_wa = False

    for ib in inboxes:
        tipo = ib.get("channel_type", "")
        print(f"\n  · [{ib.get('id')}] {ib.get('name')}   ({tipo})")
        if "Whatsapp" not in tipo:
            continue
        hubo_wa = True
        print(f"       número: {ib.get('phone_number')}")
        cfg = ib.get("provider_config") or {}
        cw_pid = str(cfg.get("phone_number_id") or "")
        cw_waba = str(cfg.get("business_account_id") or "")
        print(f"       ID de número de teléfono: {cw_pid or '(vacío)'}")
        print(f"       ID de cuenta de negocio:  {cw_waba or '(vacío)'}")

        # ⭐ LA VERIFICACION ESTRELLA. Este campo se llena mal casi siempre: se le
        # carga el ID del portafolio de negocios en vez del de la cuenta de
        # WhatsApp. Es el atasco mas caro de toda la integracion con Chatwoot.
        if waba and cw_waba and cw_waba != waba:
            print(f"  {MAL} EL CAMPO 'ID de cuenta de negocio' ESTÁ MAL.")
            print(f"       tiene:    {cw_waba}")
            print(f"       debería:  {waba}")
            print("       Ese campo se llama 'ID de cuenta de negocio' pero NO se llena")
            print("       con el ID del portafolio: se llena con el de la CUENTA DE")
            print("       WHATSAPP (el WABA, el que Meta muestra como 'ID de la cuenta")
            print("       de WhatsApp'). Es la trampa de nombre número uno de esta")
            print("       integración y hace que no llegue ningún mensaje.")
        elif waba and cw_waba == waba:
            print(f"  {OK} el ID de cuenta de negocio coincide con la WABA")
        if pid and cw_pid and cw_pid != pid:
            print(f"  {OJO} el ID de número de teléfono no coincide con el del .env")
            print(f"       ({cw_pid} contra {pid}). ¿Estás mirando el inbox VIEJO?")

    if not hubo_wa:
        print(f"\n  {PASO} no hay ningún inbox de WhatsApp. Corré: chatwoot.py inbox --crear")
    elif len([i for i in inboxes if "Whatsapp" in i.get("channel_type", "")]) > 1:
        print(f"\n  {OJO} hay MÁS DE UN inbox de WhatsApp conviviendo.")
        print("       Antes de decir que algo no llega, confirmá a cuál de los números")
        print("       le estás escribiendo. Ese error costó minutos de diagnóstico")
        print("       sobre un webhook que estaba sano.")

    # etiquetas: sin la de traspaso a humano, el flujo del agente queda trabado
    d, err = cw("labels")
    if not err:
        labels = [l.get("title") for l in (d or {}).get("payload", [])]
        print(f"\n  · etiquetas: {', '.join(labels) or '(ninguna)'}")
        if "humano" not in labels:
            print(f"  {OJO} no existe la etiqueta 'humano'.")
            print("       Si el flujo del agente la usa para pasarle la conversación a")
            print("       una persona, la va a intentar poner y no va a pasar nada.")
            print("       Corré: python chatwoot.py etiquetas --crear humano")

    d, err = cw("webhooks")
    if not err:
        whs = (d or {}).get("payload", [])
        whs = [w for w in whs if isinstance(w, dict)]  # la API a veces devuelve strings sueltos
        if whs:
            for w in whs:
                print(f"\n  · webhook -> {w.get('url')}")
                print(f"    eventos: {', '.join(w.get('subscriptions') or [])}")
        else:
            print(f"\n  {PASO} no hay ningún webhook saliente (el que avisa a n8n).")


# --------------------------------------------------------------------------- inbox
def cmd_inbox(args):
    e = env()
    if not args.crear:
        return cmd_estado(args)

    numero = e164(args.numero or e.get("WHATSAPP_NUMERO", ""))
    pid = args.phone_id or e.get("WHATSAPP_PHONE_ID", "")
    waba = args.waba or e.get("WHATSAPP_WABA_ID", "")
    token = args.token or e.get("META_TOKEN", "")
    nombre = args.nombre or "WhatsApp"

    faltan = [n for n, v in (("número", numero), ("phone_number_id", pid),
                             ("business_account_id (WABA)", waba),
                             ("token de Meta", token)) if not v]
    if faltan:
        print(f"{MAL} me faltan: {', '.join(faltan)}")
        print("     Corré antes: python meta.py whatsapp --descubrir")
        sys.exit(2)

    print(f"  · creo el inbox '{nombre}' para {numero}")
    print(f"    phone_number_id     = {pid}")
    print(f"    business_account_id = {waba}   <- la WABA, NO el portafolio")
    d, err = cw("inboxes", "POST", {
        "name": nombre,
        "channel": {
            "type": "whatsapp",
            "phone_number": numero,
            "provider": "whatsapp_cloud",
            "provider_config": {
                "api_key": token,
                "phone_number_id": pid,
                "business_account_id": waba,
            },
        },
    })
    if err:
        print(f"  {MAL} no pude crear el inbox: {err}")
        print("\n       Si tu Chatwoot lo rechaza, hacelo por la interfaz:")
        print("       Ajustes -> Entradas -> Añadir -> 'Nube de WhatsApp'")
        print("       y cargá, en este orden: nombre · número (con código de país,")
        print("       sin espacios ni guiones) · ID de número de teléfono ·")
        print("       ID de cuenta de negocio (¡la WABA!) · clave API (el token).")
        sys.exit(1)
    ident = (d or {}).get("id")
    env_set("CHATWOOT_INBOX_ID", str(ident))
    print(f"  {OK} inbox creado (id {ident}).")
    print("\n       Chatwoot suscribe SOLO el webhook del lado de Meta: no hace falta")
    print("       ir a configurar la callback URL al panel. Comprobalo con:")
    print("           python meta.py diagnostico")
    print("       Tiene que decir que la app está suscrita a la cuenta.")


# --------------------------------------------------------------------------- callback
def cmd_callback(args):
    """Imprime la URL de callback y el verify token que le corresponden al canal,
    para pegarlos en el panel de Meta cuando haga falta hacerlo a mano."""
    e = env()
    base = (e.get("CHATWOOT_URL") or "").rstrip("/")
    if not base:
        print(f"{MAL} falta CHATWOOT_URL.")
        sys.exit(2)
    num = re.sub(r"\D", "", e.get("WHATSAPP_NUMERO", ""))
    print("  Rutas de webhook de Chatwoot (son distintas por canal):\n")
    print(f"    WhatsApp   {base}/webhooks/whatsapp/+{num}" if num else
          f"    WhatsApp   {base}/webhooks/whatsapp/+<numero>")
    print(f"    Instagram  {base}/webhooks/instagram")
    print(f"    Messenger  {base}/bot")
    print("\n  ⚠️ Messenger es /bot. No existe /webhooks/facebook: es el error de")
    print("     ruta más común y no da un error claro, simplemente no llega nada.")

    ib = e.get("CHATWOOT_INBOX_ID")
    if ib:
        d, err = cw(f"inboxes/{ib}")
        if not err and isinstance(d, dict):
            cfg = d.get("provider_config") or {}
            vt = cfg.get("webhook_verify_token")
            if vt:
                print(f"\n  Verify token de este inbox: {vt}")
                print("  Ese es el que va en el panel de Meta, idéntico, sin espacios.")


# --------------------------------------------------------------------------- etiquetas
def cmd_etiquetas(args):
    """Crea las etiquetas que el flujo del agente necesita.

    La de traspaso a humano ('humano') es la mas importante: si el flujo la usa
    para frenar al bot y la etiqueta NO EXISTE en Chatwoot, la conversacion queda
    trabada y el bot deja de responder sin decir por que. Es de las fallas mas
    dificiles de diagnosticar, porque no hay ningun error en ningun lado.
    """
    if not args.crear:
        d, err = cw("labels")
        if err:
            print(f"{MAL} {err}")
            sys.exit(1)
        for l in (d or {}).get("payload", []):
            print(f"  · {l.get('title')}")
        return

    d, err = cw("labels")
    ya = {l.get("title") for l in (d or {}).get("payload", [])} if not err else set()
    for nombre in [x.strip() for x in args.crear.split(",") if x.strip()]:
        if nombre in ya:
            print(f"  {OK} '{nombre}' ya existía")
            continue
        _, err = cw("labels", "POST", {"title": nombre, "show_on_sidebar": True})
        if err:
            print(f"  {MAL} '{nombre}': {err}")
        else:
            print(f"  {OK} etiqueta '{nombre}' creada")
    print("\n  ⚠️ Una conversación con la etiqueta de traspaso a humano deja de recibir")
    print("     respuesta del bot A PROPÓSITO. Eso explica la mitad de los")
    print("     'no me contesta' que en realidad no son fallas.")


# --------------------------------------------------------------------------- webhook
def cmd_webhook(args):
    """El webhook saliente de Chatwoot: el que le avisa a n8n que entro un mensaje."""
    if not args.url:
        d, err = cw("webhooks")
        if err:
            print(f"{MAL} {err}")
            sys.exit(1)
        for w in (d or {}).get("payload", []):
            print(f"  · {w.get('url')}  -> {', '.join(w.get('subscriptions') or [])}")
        return

    if "webhook-test" in args.url:
        print(f"  {MAL} esa es la URL de PRUEBA de n8n, no la de producción.")
        print("       La de prueba solo escucha mientras tenés el editor abierto.")
        print("       Copiá la que dice 'Production URL' del nodo Webhook.")
        sys.exit(2)

    eventos = [x.strip() for x in (args.evento or "message_created").split(",")]
    d, err = cw("webhooks", "POST", {
        "webhook": {"url": args.url, "subscriptions": eventos}})
    if err:
        print(f"  {MAL} {err}")
        sys.exit(1)
    w = (d or {}).get("payload") or d or {}
    print(f"  {OK} webhook creado -> {args.url}")
    print(f"       eventos: {', '.join(eventos)}")
    if isinstance(w, dict) and w.get("signature"):
        print(f"\n  · Chatwoot devolvió un 'signature'. Es el secreto para validar por")
        print("    HMAC que el cuerpo vino de Chatwoot y no de un tercero. Si no vas a")
        print("    validar la firma, se puede ignorar: NO es una credencial de acceso.")
    print("\n  ⚠️ Para un agente de IA suscribí SOLO message_created. Cualquier otro")
    print("     evento multiplica las ejecuciones de n8n sin darte nada.")


# --------------------------------------------------------------------------- cli
def main():
    p = argparse.ArgumentParser(description="Chatwoot: inboxes, etiquetas y webhooks")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("estado", help="qué hay y qué está mal")
    s.set_defaults(func=cmd_estado)

    i = sub.add_parser("inbox", help="el inbox de WhatsApp Cloud")
    i.add_argument("--crear", action="store_true")
    i.add_argument("--nombre")
    i.add_argument("--numero")
    i.add_argument("--phone-id", dest="phone_id")
    i.add_argument("--waba")
    i.add_argument("--token")
    i.set_defaults(func=cmd_inbox)

    c = sub.add_parser("callback", help="las URLs de webhook y el verify token")
    c.set_defaults(func=cmd_callback)

    l = sub.add_parser("etiquetas", help="las etiquetas que usa el flujo")
    l.add_argument("--crear", help="separadas por coma, ej: humano,presupuesto-armado")
    l.set_defaults(func=cmd_etiquetas)

    w = sub.add_parser("webhook", help="el webhook saliente hacia n8n")
    w.add_argument("--url", help="la URL de PRODUCCIÓN del nodo Webhook de n8n")
    w.add_argument("--evento", help="por defecto message_created")
    w.set_defaults(func=cmd_webhook)

    args = p.parse_args()
    if not getattr(args, "func", None):
        p.print_help()
        return
    args.func(args)


if __name__ == "__main__":
    main()
