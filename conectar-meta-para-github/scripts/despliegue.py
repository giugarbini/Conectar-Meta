"""despliegue.py - la parte de n8n: credenciales, flujos y la activacion.

Va aparte de meta.py por dos razones. La primera es que n8n no es Meta y quien
no lo use no lo abre nunca. La segunda es mas importante: este es el UNICO
script de la skill que tiene una accion IRREVERSIBLE EN CALIENTE.

    ⛔ ACTIVAR UN FLUJO EN PRODUCCION ES EMPEZAR A CONTESTARLE A CLIENTES
       REALES EN ESE MISMO INSTANTE. No existe un modo intermedio para "ver
       como responde". Por eso `activar` exige --confirmar y lo dice con todas
       las letras.

Uso:
    python despliegue.py estado                      # version, flujos, que credenciales faltan
    python despliegue.py webhook-url --flujo triage  # la URL de PRODUCCION del nodo Webhook
    python despliegue.py credenciales --desde-env
    python despliegue.py reset-memoria --flujo triage
    python despliegue.py activar --flujo triage --confirmar

En el .env:
    N8N_BASE_URL=https://n8n.tucliente.com
    N8N_API_KEY=...     (Ajustes -> n8n API -> Crear, expiracion "Never")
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


def n8n(ruta: str, method: str = "GET", body: dict | None = None,
        timeout: int = 45) -> tuple[dict | list | None, str | None]:
    e = env()
    base = (e.get("N8N_BASE_URL") or "").rstrip("/")
    key = e.get("N8N_API_KEY") or ""
    if not (base and key):
        return None, "faltan N8N_BASE_URL / N8N_API_KEY en el .env"
    url = f"{base}/api/v1/{ruta.lstrip('/')}" if not ruta.startswith("/rest") \
        else f"{base}{ruta}"
    cmd = ["curl", "-s", "--max-time", str(timeout), "-H", f"X-N8N-API-KEY: {key}"]
    if method != "GET":
        cmd += ["-X", method, "-H", "Content-Type: application/json",
                "--data-raw", json.dumps(body or {}, ensure_ascii=False)]
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", **_SIN_VENTANA)
    out = r.stdout
    if not out.strip():
        # decir A QUE URL le pego y por que fallo; "no contesto" a secas hace
        # perder tiempo mirando la API key cuando el problema es el DNS.
        causas = {6: "el dominio NO RESUELVE (revisá el DNS o si la URL está bien escrita)",
                  7: "el dominio resuelve pero nadie atiende (¿el servicio está levantado?)",
                  28: "tardó demasiado",
                  35: "falló el TLS", 60: "el certificado no es de confianza"}
        detalle = causas.get(r.returncode, "no contestó")
        return None, f"n8n en {base} — {detalle}"
    try:
        d = json.loads(out)
    except Exception:
        if out.lstrip().startswith("<"):
            return None, "n8n devolvió HTML: revisá la URL base"
        return None, f"respuesta ilegible: {out[:180]}"
    if isinstance(d, dict) and d.get("message") and not d.get("data"):
        return None, str(d.get("message"))[:200]
    return d, None


def _version() -> str | None:
    e = env()
    base = (e.get("N8N_BASE_URL") or "").rstrip("/")
    if not base:
        return None
    out = subprocess.run(["curl", "-s", "--max-time", "20", f"{base}/rest/settings"],
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace", **_SIN_VENTANA).stdout
    try:
        return (json.loads(out).get("data") or {}).get("versionCli")
    except Exception:
        return None


def _cmp(v: str | None, minimo: str) -> bool:
    """versionCli >= minimo, comparando de a numeros."""
    if not v:
        return False
    a = [int(x) for x in re.findall(r"\d+", v)][:3]
    b = [int(x) for x in re.findall(r"\d+", minimo)][:3]
    return a + [0] * 3 >= b + [0] * 3


# --------------------------------------------------------------------------- estado
def cmd_estado(args):
    print("=" * 74)
    print(" n8n")
    print("=" * 74)
    v = _version()
    d, err = n8n("workflows?limit=250")
    if err:
        print(f"  {MAL} {err}")
        sys.exit(1)
    flujos = (d or {}).get("data", [])
    activos = [f for f in flujos if f.get("active")]
    print(f"  {OK} responde. Versión {v or '(no la pude leer)'}")
    print(f"  · {len(flujos)} flujos · {len(activos)} activos")

    if v and not _cmp(v, "2.4.0"):
        print(f"\n  {OJO} versión {v}: por debajo de 2.4 (12/01/2026) NO existe")
        print("       PATCH /credentials/{id}, así que una credencial mal cargada no")
        print("       se puede corregir por API: hay que borrarla y crearla de nuevo.")

    # el inventario ANTES de tocar nada: descubrir a mitad del despliegue que falta
    # una credencial cuesta el despliegue entero.
    faltan = {}
    for f in flujos:
        d2, err2 = n8n(f"workflows/{f['id']}")
        if err2:
            continue
        for nodo in (d2 or {}).get("nodes", []):
            if nodo.get("credentials"):
                continue
            tipo = nodo.get("type", "")
            if any(x in tipo for x in ("Openai", "openAi", "postgres", "redis",
                                       "gmail", "googleSheets", "chatwoot")):
                faltan.setdefault(f.get("name", f["id"]), []).append(
                    f"{nodo.get('name')} ({tipo.split('.')[-1]})")
    if faltan:
        print(f"\n  {MAL} nodos SIN credencial asignada:")
        for flujo, nodos in list(faltan.items())[:12]:
            print(f"    · {flujo}")
            for n in nodos[:6]:
                print(f"        - {n}")
        print("\n       Un flujo con un nodo sin credencial NO se puede publicar:")
        print("       n8n deshabilita el botón. El orden es obligatorio —")
        print("       credenciales primero, activar después.")
    else:
        print(f"\n  {OK} todos los nodos que necesitan credencial la tienen")

    print(f"\n  · flujos activos: {len(activos)} de {len(flujos)}")
    for f in flujos[:20]:
        print(f"    {'[ON ]' if f.get('active') else '[off]'} {f.get('name')}  ({f['id']})")


# --------------------------------------------------------------------------- webhook-url
def cmd_webhook_url(args):
    """La URL de PRODUCCION del nodo Webhook.

    Es la que hay que pegar en Chatwoot. La de prueba (webhook-test) solo escucha
    mientras el editor esta abierto: si se pega esa, el agente contesta durante la
    demo y deja de contestar cuando cerras la pestana.
    """
    e = env()
    base = (e.get("N8N_BASE_URL") or "").rstrip("/")
    d, err = n8n("workflows?limit=250")
    if err:
        print(f"{MAL} {err}")
        sys.exit(1)
    flujos = (d or {}).get("data", [])
    if args.flujo:
        flujos = [f for f in flujos
                  if args.flujo.lower() in (f.get("name") or "").lower()]
    if not flujos:
        print(f"{MAL} no encontré ningún flujo que coincida con '{args.flujo}'.")
        sys.exit(2)

    hubo = False
    for f in flujos:
        d2, err2 = n8n(f"workflows/{f['id']}")
        if err2:
            continue
        for nodo in (d2 or {}).get("nodes", []):
            if "webhook" not in (nodo.get("type") or "").lower():
                continue
            path = (nodo.get("parameters") or {}).get("path") or nodo.get("webhookId")
            if not path:
                continue
            hubo = True
            print(f"\n  · flujo: {f.get('name')}   nodo: {nodo.get('name')}")
            print(f"    PRODUCCIÓN: {base}/webhook/{path}")
            print(f"    prueba:     {base}/webhook-test/{path}   <- NO uses esta")
            if not f.get("active"):
                print(f"    {OJO} el flujo está APAGADO: la URL de producción no")
                print("         responde hasta que se active.")
    if not hubo:
        print(f"{MAL} no encontré ningún nodo Webhook en esos flujos.")


# --------------------------------------------------------------------------- credenciales
def cmd_credenciales(args):
    """Crea credenciales desde el .env.

    ⚠️ LIMITE QUE SIGUE VIGENTE: los VALORES de una credencial NUNCA se pueden
    leer. La doc de n8n dice "Credential data (secrets) is not included" y el
    campo `data` es de solo escritura. O sea que verificar que una credencial
    quedo bien cargada leyendola es IMPOSIBLE: hay que probar la conexion.
    """
    v = _version()
    print(f"  · n8n {v or '?'}")
    if not args.desde_env:
        d, err = n8n("credentials?limit=100")
        if err:
            print(f"{MAL} {err}")
            print("     (Listar credenciales por API existe recién desde principios de")
            print("      2026. En versiones viejas hay que mirarlas en la interfaz.)")
            sys.exit(1)
        for c in (d or {}).get("data", []):
            print(f"  · [{c.get('id')}] {c.get('name')}  ({c.get('type')})")
        print("\n  ⚠️ Los valores no se muestran nunca: la API no los devuelve. Si")
        print("     sospechás que una está mal, no la leas — probá la conexión.")
        return
    print(f"{OJO} La creación automática de credenciales depende del tipo exacto de")
    print("     cada una. Pedile a Claude Code que lea el esquema con")
    print("     GET /api/v1/credentials/schema/{tipo} y arme el POST, en vez de")
    print("     adivinar los campos: cambian entre versiones de n8n.")


# --------------------------------------------------------------------------- reset-memoria
def cmd_reset_memoria(args):
    """Cambia el sessionId del nodo de memoria para probar de cero.

    Sin esto el agente arrastra la conversacion anterior y las pruebas mienten:
    parece que entendio algo cuando en realidad lo tenia del intento previo.
    """
    d, err = n8n("workflows?limit=250")
    if err:
        print(f"{MAL} {err}")
        sys.exit(1)
    flujos = [f for f in (d or {}).get("data", [])
              if args.flujo.lower() in (f.get("name") or "").lower()]
    if not flujos:
        print(f"{MAL} no encontré ningún flujo con '{args.flujo}'.")
        sys.exit(2)

    for f in flujos:
        wf, err = n8n(f"workflows/{f['id']}")
        if err:
            continue
        toco = False
        for nodo in (wf or {}).get("nodes", []):
            if "memory" not in (nodo.get("type") or "").lower():
                continue
            par = nodo.get("parameters") or {}
            for clave in ("sessionKey", "sessionIdExpression", "sessionId"):
                val = par.get(clave)
                if not isinstance(val, str) or not val:
                    continue
                m = re.search(r"_v(\d+)$", val)
                par[clave] = (val[:m.start()] + f"_v{int(m.group(1)) + 1}") if m \
                    else val + "_v2"
                toco = True
                print(f"  · {f.get('name')} / {nodo.get('name')}: {clave} -> {par[clave]}")
        if not toco:
            continue
        if args.seco:
            print(f"  {OJO} (en seco: no guardé nada)")
            continue
        # PUT solo acepta estos 4 campos; cualquier extra da 400 y `active` es de
        # solo lectura.
        _, err = n8n(f"workflows/{f['id']}", "PUT", {
            "name": wf.get("name"), "nodes": wf.get("nodes"),
            "connections": wf.get("connections"), "settings": wf.get("settings") or {},
        })
        print(f"  {MAL} no pude guardar: {err}" if err
              else f"  {OK} memoria reseteada en '{f.get('name')}'")


# --------------------------------------------------------------------------- activar
def cmd_activar(args):
    """⛔ La única acción irreversible en caliente de toda la skill."""
    d, err = n8n("workflows?limit=250")
    if err:
        print(f"{MAL} {err}")
        sys.exit(1)
    flujos = (d or {}).get("data", [])
    if args.flujo:
        flujos = [f for f in flujos
                  if args.flujo.lower() in (f.get("name") or "").lower()]
    flujos = [f for f in flujos if not f.get("active")]
    if not flujos:
        print(f"  {OK} no hay nada para activar (o ya están todos activos).")
        return

    print("\n" + "!" * 74)
    print(" ACTIVAR ESTOS FLUJOS ES EMPEZAR A CONTESTARLE A CLIENTES REALES,")
    print(" EN ESTE MISMO INSTANTE. No hay modo intermedio para 'ver cómo responde'.")
    print("!" * 74)
    for f in flujos:
        print(f"   · {f.get('name')}  ({f['id']})")
    print(f"\n  Son {len(flujos)} flujo(s).")

    if not args.confirmar:
        print(f"\n  {MAL} No activo nada sin --confirmar.")
        print("       Antes de activar, respondé estas tres:")
        print("         1. ¿Es el entorno de PRUEBA o el número que atiende clientes?")
        print("         2. ¿Están todas las credenciales cargadas? (despliegue.py estado)")
        print("         3. ¿Probaste el flujo con un mensaje real de punta a punta?")
        sys.exit(2)

    hechos = 0
    for f in flujos:
        _, err = n8n(f"workflows/{f['id']}/activate", "POST")
        if err:
            print(f"  {MAL} {f.get('name')}: {err}")
        else:
            hechos += 1
            print(f"  {OK} activado: {f.get('name')}")
    print(f"\n  {hechos} de {len(flujos)} flujos activos.")


def main():
    p = argparse.ArgumentParser(description="n8n: flujos, credenciales y activación")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("estado", help="versión, flujos y qué credenciales faltan")
    s.set_defaults(func=cmd_estado)

    w = sub.add_parser("webhook-url", help="la URL de PRODUCCIÓN del nodo Webhook")
    w.add_argument("--flujo", help="parte del nombre del flujo")
    w.set_defaults(func=cmd_webhook_url)

    c = sub.add_parser("credenciales", help="listar o crear credenciales")
    c.add_argument("--desde-env", action="store_true")
    c.set_defaults(func=cmd_credenciales)

    r = sub.add_parser("reset-memoria", help="probar el agente de cero")
    r.add_argument("--flujo", required=True)
    r.add_argument("--seco", action="store_true", help="mostrar sin guardar")
    r.set_defaults(func=cmd_reset_memoria)

    a = sub.add_parser("activar", help="⛔ prender flujos (irreversible en caliente)")
    a.add_argument("--flujo")
    a.add_argument("--confirmar", action="store_true")
    a.set_defaults(func=cmd_activar)

    args = p.parse_args()
    if not getattr(args, "func", None):
        p.print_help()
        return
    args.func(args)


if __name__ == "__main__":
    main()
