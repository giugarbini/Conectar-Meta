"""meta.py - conectarse a Meta desde la terminal, sin Postman y sin adivinar.

Hace TODO lo que Meta permite hacer por API (que es mas de lo que la mayoria
cree) y, para lo que solo se puede tocar a mano en la web, dice exactamente
donde ir y despues VERIFICA que se hizo, para poder seguir solo.

Cubre los tres canales:
    WhatsApp Cloud API  ·  Instagram  ·  Facebook Messenger

Uso:
    python meta.py diagnostico                 # donde estas parado, en 10 segundos
    python meta.py diagnostico --json          # lo mismo, para que Claude Code decida
    python meta.py whatsapp                    # el circuito completo de WhatsApp
    python meta.py whatsapp --guia             # el camino entero escrito, sin tocar nada
    python meta.py instagram                   # Instagram (API con Instagram Login)
    python meta.py messenger                   # Messenger + pagina de Facebook
    python meta.py webhook --simular --url ... --token ...
    python meta.py probar --entrante           # la prueba honesta de punta a punta

REGLAS DE ESTE ARCHIVO (no las saques):

1. Todo sale por curl y no por `requests`: la pila TLS de este Python se cuelga
   contra las APIs de Google/Meta sin respetar el timeout (mismo criterio que
   otras integraciones que hablan con Google y Meta).
2. Las credenciales SIEMPRE salen del .env y NUNCA se imprimen enteras.
3. El diagnostico NO ESCRIBE NADA. Solo lee.
4. Ninguna accion irreversible sin confirmacion explicita.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

# En Windows, que curl no abra una ventana de consola cuando el script corre sin
# una (una tarea programada, otro programa). Fuera de Windows el flag no existe.
_SIN_VENTANA = {"creationflags": 0x08000000} if sys.platform == "win32" else {}

# --------------------------------------------------------------------------- version
# v26.0 es la ultima version viva a agosto de 2026. Verificado contra la API en
# vivo: v27.0 devuelve "Object with ID 'v27.0' does not exist".
#
# Van SEPARADAS a proposito: graph.facebook.com y graph.instagram.com versionan
# distinto y algun dia van a dejar de coincidir.
#
# Ojo con la trampa mas traicionera de Meta: cuando una version vence, las
# llamadas NO fallan con un error claro -- Meta las redirige solas a la version
# anterior y el comportamiento cambia EN SILENCIO. Por eso `diagnostico`
# comprueba en cada corrida que la version siga viva.
VERSION_FB = "v26.0"
VERSION_IG = "v26.0"

GRAPH_FB = f"https://graph.facebook.com/{VERSION_FB}"    # WhatsApp, Messenger, Paginas
GRAPH_IG = f"https://graph.instagram.com/{VERSION_IG}"   # Instagram con Instagram Login

OK, MAL, OJO, PASO = "[ok]", "[MAL]", "[ojo]", "[  ]"

# el register esta limitado a 10 pedidos por numero cada 72 horas moviles.
# Quemarlos deja el numero bloqueado 3 dias, asi que frenamos MUY antes.
MAX_REGISTER = 3


# --------------------------------------------------------------------------- env
def _raiz(desde: Path | None = None) -> Path:
    # Primero la carpeta donde se trabaja. Con la skill instalada para todos los
    # proyectos (~/.claude/skills), subir desde el script encontraba un .env de
    # la carpeta personal antes que el del proyecto.
    if desde is None and (Path.cwd() / ".env").exists():
        return Path.cwd()
    p = (desde or Path(__file__)).resolve()
    for padre in [p] + list(p.parents):
        if (padre / ".env").exists():
            return padre
    return Path.cwd()


ENV_PATH: Path = _raiz() / ".env"


def env() -> dict:
    d = {}
    if ENV_PATH.exists():
        for line in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def env_set(clave: str, valor: str, callado: bool = False):
    """Escribe una clave del .env sin tocar el resto del archivo."""
    lineas = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    for i, line in enumerate(lineas):
        if line.startswith(f"{clave}="):
            if line.split("=", 1)[1].strip() == valor:
                return
            lineas[i] = f"{clave}={valor}"
            break
    else:
        lineas.append(f"{clave}={valor}")
    ENV_PATH.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    if not callado:
        print(f"  {OK} .env <- {clave}")


def tapado(valor: str) -> str:
    """Un token nunca se imprime entero: ni en pantalla ni en un log."""
    if not valor:
        return "(vacio)"
    if len(valor) < 14:
        return "(demasiado corto, revisa que este completo)"
    return f"{valor[:6]}...{valor[-4:]} ({len(valor)} caracteres)"


def normalizar_numero(n: str) -> str:
    """+54 9 11 2233-4455 -> 5491122334455.

    El formato del numero fue un error real: se cargo con espacios y guiones y
    no andaba. Se saca todo lo que no sea digito.
    """
    return re.sub(r"\D", "", n or "")


# --------------------------------------------------------------------------- http
def pedir(url: str, method: str = "GET", data: list | None = None,
          intentos: int = 3, timeout: int = 60) -> tuple[dict | None, dict | None]:
    """Una llamada a Meta. Devuelve (data, error). Nunca lanza una excepcion.

    Reintenta SOLO lo que se recupera solo: 4 (limite de llamadas por hora),
    2 (temporal de Meta) y 341 (limite de la app). Un 190 o un 100 no se
    reintentan porque no cambian solos: es el token o es la llamada.

    NUNCA reintenta 131048 (calidad de cuenta): insistir la empeora.
    """
    for n in range(intentos):
        cmd = ["curl", "-s", "--max-time", str(timeout)]
        if method != "GET":
            cmd += ["-X", method]
        for d in (data or []):
            cmd += ["-d", d]
        cmd.append(url)
        out = subprocess.run(cmd, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", **_SIN_VENTANA).stdout
        try:
            d = json.loads(out)
        except Exception:
            if n == intentos - 1:
                return None, {"message": f"respuesta ilegible: {out[:200]}"}
            time.sleep(2 * (n + 1))
            continue
        if isinstance(d, dict) and d.get("error"):
            err = d["error"]
            if err.get("code") in (4, 2, 341) and n < intentos - 1:
                espera = 20 * (n + 1)
                print(f"  {OJO} Meta pidio esperar (code {err.get('code')}), "
                      f"reintento en {espera}s")
                time.sleep(espera)
                continue
            return None, err
        return d, None
    return None, {"message": "sin respuesta"}


def app_token(e: dict) -> str | None:
    """El token de aplicacion se arma solo: APP_ID|APP_SECRET. No pide OAuth."""
    aid, sec = e.get("META_APP_ID"), e.get("META_APP_SECRET")
    return f"{aid}|{sec}" if aid and sec else None


def appsecret_proof(token: str, secret: str) -> str:
    """HMAC-SHA256 del token con el app secret como clave.

    Lo pide POST /{system-user-id}/access_tokens y es el paso donde mas gente
    se traba haciendolo a mano.
    """
    return hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()


def explicar(err: dict) -> str:
    """Traduce el error de Meta a lo que de verdad pasa.

    Meta miente por omision: casi ningun mensaje dice cual es el problema real.
    Esta tabla salio de chocarse con cada uno.
    """
    code = err.get("code")
    sub = err.get("error_subcode")
    msg = err.get("message", "")
    if code == 190 and "has been deleted" in msg:
        return ("la APP de Meta esta borrada. El token no se arregla: hay que crear "
                "la app de nuevo.")
    if code == 190 and "Cannot parse" in msg:
        return ("token del otro mundo. Un token de Instagram Login (empieza con IG) NO "
                "sirve en graph.facebook.com, y al reves tampoco.")
    if code == 190 and sub == 463:
        return "el token vencio. Generalo de nuevo."
    if code == 190:
        return "token invalido o vencido."
    if code == 10:
        return ("la app no tiene ese permiso. Si es Instagram: agregar el permiso NO alcanza, "
                "hay que volver a generar el token (el viejo se queda con los permisos viejos).")
    if code == 4 and sub == 1349210:
        return ("limite de LLAMADAS por hora (no de publicaciones). Es transitorio: se "
                "recupera solo en ~1 hora.")
    if code == 4:
        return "la app llego a su limite de llamadas. Es transitorio, se recupera solo."
    if code == 80007:
        return "la cuenta de WhatsApp llego a su limite de llamadas. Transitorio."
    if code == 131048:
        return ("NO es un problema tecnico: es la CALIDAD de la cuenta. Reintentar la "
                "empeora. Se mira en WhatsApp Manager.")
    if code == 131056:
        return "demasiados mensajes al MISMO destinatario en poco tiempo."
    if code == 130429:
        return "se alcanzo el caudal de mensajes de Cloud API. Bajá la frecuencia de envio."
    if code in (368, 130497, 131031):
        return ("la cuenta esta RESTRINGIDA por Meta. Esto no se arregla con codigo: se "
                "resuelve en WhatsApp Manager / soporte de Meta.")
    if code == 100 and "does not exist" in msg:
        return ("el ID no existe para ESTE token. Casi nunca es el ID: es que al System "
                "User no le asignaron ese recurso (la cuenta de WhatsApp o la pagina).")
    if code == 100:
        return "parametro invalido. Fijate que no estes mandando campos de mas."
    if code in (200, 3) or (isinstance(code, int) and 200 <= code <= 299):
        return "faltan permisos en el token. Regeneralo con TODOS los permisos marcados."
    if code == 2500:
        return "falta el access_token en la llamada."
    if code == 0:
        return "no se pudo autenticar, casi siempre token vencido."
    return msg or "sin detalle"


def morir(err: dict, contexto: str = ""):
    print(f"\n  {MAL} {contexto}")
    print(f"       Meta dijo: {err.get('message', '')[:170]}")
    print(f"       code={err.get('code')} subcode={err.get('error_subcode')}")
    print(f"       Lo que pasa de verdad: {explicar(err)}")
    sys.exit(1)


def preguntar(texto: str, defecto: str = "") -> str:
    try:
        r = input(f"  >> {texto}{f' [{defecto}]' if defecto else ''}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        sys.exit(130)
    return r or defecto


# =========================================================================== diagnostico
def cmd_diagnostico(args):
    """Donde estas parado. Se corre SIEMPRE antes de tocar nada y DESPUES de
    cada paso hecho a mano. No cambia nada: solo lee."""
    e = env()
    r = {"env": str(ENV_PATH), "version_fb": VERSION_FB, "version_ig": VERSION_IG,
         "whatsapp": {}, "instagram": {}, "messenger": {}, "higiene": {},
         "proximo_paso": None, "bloqueado_por_humano": []}
    hum = not args.json

    if hum:
        print("=" * 74)
        print(" DIAGNOSTICO DE LA CONEXION A META")
        print(f" .env: {ENV_PATH}")
        print("=" * 74)

    # 1 --- la version sigue viva?
    _, err = pedir(f"{GRAPH_FB}/me", intentos=1)
    viva = not (err and "Unknown path" in err.get("message", ""))
    r["version_fb_viva"] = viva
    if hum:
        print(f"\n· Version de Graph API: {VERSION_FB}")
        if viva:
            print(f"  {OK} responde")
        else:
            print(f"  {MAL} {VERSION_FB} ya no existe: Meta la deprecó.")
            for v in ("v27.0", "v28.0", "v29.0"):
                _, e2 = pedir(f"https://graph.facebook.com/{v}/me", intentos=1)
                if e2 and "Unknown path" not in e2.get("message", ""):
                    print(f"       Subí VERSION_FB a {v} en este archivo: responde.")
                    break

    # 2 --- higiene: el .env no puede estar versionado
    r["higiene"] = _diag_higiene(hum)

    # 3 --- WhatsApp / Messenger
    if hum:
        print("\n" + "-" * 74)
        print(" WHATSAPP CLOUD API / MESSENGER   (graph.facebook.com)")
        print("-" * 74)
    tok = e.get("META_TOKEN") or ""
    if not tok:
        r["whatsapp"] = {"token": "falta"}
        r["proximo_paso"] = "meta.py whatsapp --guia"
        r["bloqueado_por_humano"].append("generar el token permanente del System User")
        if hum:
            print(f"  {PASO} no hay META_TOKEN en el .env todavia.")
            print("       Corré: python meta.py whatsapp --guia")
    else:
        if hum:
            print(f"  · token: {tapado(tok)}")
        d, err = pedir(f"{GRAPH_FB}/me?fields=id,name&access_token={tok}")
        if err:
            r["whatsapp"] = {"token": "roto", "motivo": explicar(err),
                             "code": err.get("code")}
            r["proximo_paso"] = "meta.py whatsapp --guia"
            if hum:
                print(f"  {MAL} el token no sirve -> {explicar(err)}")
        else:
            r["whatsapp"]["token"] = "ok"
            if hum:
                print(f"  {OK} token vivo -> {d.get('name') or d.get('id')}")
            _diag_permisos(e, tok, r, hum)
            _diag_whatsapp(e, tok, r, hum)
            _diag_messenger(e, tok, r, hum)

    # 4 --- Instagram
    if hum:
        print("\n" + "-" * 74)
        print(" INSTAGRAM   (API con Instagram Login · graph.instagram.com)")
        print("-" * 74)
    itok = e.get("IG_ACCESS_TOKEN", "")
    if not itok:
        r["instagram"] = {"token": "falta"}
        if hum:
            print(f"  {PASO} no hay IG_ACCESS_TOKEN en el .env todavia.")
            print("       Corré: python meta.py instagram")
    else:
        if hum:
            print(f"  · token: {tapado(itok)}")
        _diag_instagram(e, itok, r, hum)

    if not r["proximo_paso"]:
        r["proximo_paso"] = _proximo(r)

    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("\n" + "=" * 74)
        print(f" PROXIMO PASO: {r['proximo_paso'] or 'nada, esta todo conectado'}")
        if r["bloqueado_por_humano"]:
            print(" FRENADO ESPERANDO A UNA PERSONA:")
            for b in r["bloqueado_por_humano"]:
                print(f"   - {b}")
        print("=" * 74)

    # 0 todo bien · 1 error duro · 2 falta un paso a mano
    if r["whatsapp"].get("token") == "roto":
        sys.exit(1)
    sys.exit(2 if r["bloqueado_por_humano"] else 0)


def _proximo(r: dict) -> str | None:
    w = r.get("whatsapp", {})
    if w.get("token") == "falta":
        return "meta.py whatsapp --guia"
    if w.get("token") == "ok":
        if not w.get("waba"):
            return "meta.py whatsapp --descubrir"
        nu = w.get("numero") or {}
        conectado = nu.get("status") == "CONNECTED"
        if not conectado and nu.get("code_verification_status") not in (None, "VERIFIED"):
            return "verificar el numero por SMS en el panel de Meta (a mano)"
        if nu.get("status") and not conectado:
            return "meta.py whatsapp --registrar"
        if w.get("suscrito") is False:
            return "meta.py whatsapp --suscribir"
        return "meta.py probar --entrante"
    return None


def _diag_higiene(hum: bool) -> dict:
    """El .env con credenciales adentro de un repo PUBLICO es una cuenta
    comprometida. Adentro de uno privado puede ser una decision valida (es como
    viajan las credenciales entre dos maquinas). El chequeo distingue las dos
    cosas: gritar por un repo privado es una alarma falsa, y las alarmas falsas
    hacen que se ignoren las de verdad.
    """
    raiz = ENV_PATH.parent
    try:
        dentro = subprocess.run(["git", "-C", str(raiz), "rev-parse", "--git-dir"],
                                capture_output=True, text=True).returncode == 0
    except OSError:  # sin git instalado no hay repositorio que revisar
        dentro = False
    if not dentro:
        return {"git": False}

    ignorado = subprocess.run(["git", "-C", str(raiz), "check-ignore", "-q", ".env"],
                              capture_output=True, text=True).returncode == 0
    seguido = subprocess.run(["git", "-C", str(raiz), "ls-files", "--error-unmatch", ".env"],
                             capture_output=True, text=True).returncode == 0
    r = {"git": True, "env_ignorado": ignorado, "env_versionado": seguido}

    if ignorado and not seguido:
        if hum:
            print(f"\n  {OK} el .env está fuera de git")
        return r

    if not seguido:
        # Ni ignorado ni versionado: todavia no se subio. Decir "esta commiteado"
        # seria justo la alarma falsa de la que habla el docstring.
        if hum:
            print(f"\n  {OJO} el .env no está en el .gitignore. Todavía no se subió,")
            print("       pero el próximo `git add .` lo mete. Agregalo al .gitignore")
            print("       antes de cargar una sola credencial.")
        return r

    # Esta versionado: la pregunta que importa es si el repositorio es publico.
    publico = None
    try:
        out = subprocess.run(["gh", "repo", "view", "--json", "isPrivate"],
                             cwd=str(raiz), capture_output=True, text=True)
    except OSError:  # sin `gh` instalado: se avisa abajo que no se pudo ver
        out = None
    if out is not None and out.returncode == 0:
        try:
            publico = not json.loads(out.stdout).get("isPrivate", True)
        except Exception:
            publico = None
    r["repo_publico"] = publico

    if hum:
        if publico is True:
            print(f"\n  {MAL} EL .env ESTÁ COMMITEADO Y EL REPOSITORIO ES PÚBLICO.")
            print("       Pará todo. Las credenciales ya están expuestas: no alcanza")
            print("       con borrar el archivo, hay que ROTARLAS todas (el historial")
            print("       de git las conserva) y recién después sacarlo del repo.")
        elif publico is False:
            print(f"\n  {OJO} el .env está commiteado, pero el repositorio es privado.")
            print("       Es una decisión válida si así viajan las credenciales entre")
            print("       tus máquinas. Lo que NO puede pasar nunca: que ese repo se")
            print("       vuelva público, ni que se le dé acceso a un cliente.")
        else:
            print(f"\n  {OJO} el .env está commiteado y no pude ver si el repositorio")
            print("       es público (no hay `gh` o no hay sesión). Confirmalo a mano.")
    return r


def _diag_permisos(e: dict, tok: str, r: dict, hum: bool):
    """debug_token dice de una que permisos tiene el token, cuando vence y sobre
    que assets aplica. Es el chequeo que mas tiempo ahorra.

    Ojo: esto SOLO funciona contra graph.facebook.com. En graph.instagram.com
    devuelve code 10 (verificado), por eso los permisos de Instagram se sondean
    endpoint por endpoint mas abajo."""
    at = app_token(e)
    if not at:
        if hum:
            print(f"  {OJO} sin META_APP_ID + META_APP_SECRET no puedo leer los permisos")
            print("       del token. Cargalos en el .env y este diagnostico dice mucho mas.")
        return
    d, err = pedir(f"{GRAPH_FB}/debug_token?input_token={tok}&access_token={at}")
    if err:
        if hum:
            print(f"  {OJO} no pude leer los permisos -> {explicar(err)}")
        return
    dd = (d or {}).get("data", {})
    scopes = dd.get("scopes") or []
    exp = dd.get("expires_at")
    r["whatsapp"]["permisos"] = scopes
    r["whatsapp"]["vence"] = exp

    if hum:
        print(f"  · permisos del token: {', '.join(scopes) or '(ninguno)'}")
        if exp in (0, None):
            print(f"  {OK} el token no vence (expiración Never)")
        else:
            f = datetime.fromtimestamp(exp)
            dias = (f.date() - datetime.now().date()).days
            marca = OK if dias > 30 else MAL
            print(f"  {marca} el token vence el {f:%d/%m/%Y} (en {dias} dias)")
            print("       Un token de System User deberia tener expiración Never.")
            print("       Regeneralo eligiendo 'Never' y no 60 dias.")

    faltan = [p for p in ("whatsapp_business_management", "whatsapp_business_messaging")
              if p not in scopes]
    r["whatsapp"]["permisos_faltantes"] = faltan
    if faltan and hum:
        print(f"  {MAL} al token le faltan permisos: {', '.join(faltan)}")
        print("       No alcanza con tildarlos en la app: hay que REGENERAR el token.")


def _diag_whatsapp(e: dict, tok: str, r: dict, hum: bool):
    biz = e.get("META_BUSINESS_ID", "")
    waba = e.get("WHATSAPP_WABA_ID", "")

    if not waba and biz:
        for edge in ("owned_whatsapp_business_accounts", "client_whatsapp_business_accounts"):
            d, err = pedir(f"{GRAPH_FB}/{biz}/{edge}?access_token={tok}")
            if not err and (d or {}).get("data"):
                if hum:
                    quien = "propias" if edge.startswith("owned") else "de clientes"
                    print(f"  {OJO} el negocio ve {len(d['data'])} cuenta(s) de WhatsApp "
                          f"{quien} y ninguna guardada en el .env:")
                    for w in d["data"][:6]:
                        print(f"       - {w.get('id')}  {w.get('name', '')}")
                    print("       Corré: python meta.py whatsapp --descubrir")
                break

    if not waba:
        r["whatsapp"]["waba"] = None
        if hum and biz:
            print(f"  {PASO} falta WHATSAPP_WABA_ID.")
        elif hum:
            print(f"  {PASO} falta META_BUSINESS_ID (está en la URL del Business Manager).")
        return

    r["whatsapp"]["waba"] = waba
    d, err = pedir(f"{GRAPH_FB}/{waba}/phone_numbers"
                   f"?fields=id,display_phone_number,verified_name,status,"
                   f"code_verification_status,quality_rating,messaging_limit_tier"
                   f"&access_token={tok}")
    if err:
        r["whatsapp"]["numeros"] = {"error": explicar(err)}
        if hum:
            print(f"  {MAL} no puedo leer los numeros -> {explicar(err)}")
            if err.get("code") == 100:
                print("       Traducido: al System User NO le asignaron la cuenta de")
                print("       WhatsApp. Es lo que mas se olvida. Business Settings ->")
                print("       Usuarios del sistema -> Asignar activos -> la WABA.")
        return

    nums = (d or {}).get("data", [])
    guardado = e.get("WHATSAPP_PHONE_ID", "")
    r["whatsapp"]["numeros"] = nums
    if hum:
        print(f"  {OK} la cuenta de WhatsApp tiene {len(nums)} numero(s):")
    for nu in nums:
        estado = (nu.get("status") or "?").upper()
        verif = (nu.get("code_verification_status") or "?").upper()
        if nu.get("id") == guardado or len(nums) == 1:
            r["whatsapp"]["numero"] = nu
        if not hum:
            continue
        marca = OK if estado == "CONNECTED" else OJO
        print(f"    {marca} {nu.get('display_phone_number')}  "
              f"({nu.get('verified_name', 'sin nombre')})"
              f"{'   <- el del .env' if nu.get('id') == guardado else ''}")
        print(f"         id={nu.get('id')}  estado={estado}  verificacion={verif}"
              f"  calidad={nu.get('quality_rating', '?')}"
              f"  tope={nu.get('messaging_limit_tier', '?')}")
        # Con el numero CONNECTED, que la verificacion por SMS figure EXPIRED es
        # normal (caduca sola) y no frena nada: solo cuenta para registrarlo de
        # nuevo. Leerlo como "falta el SMS" es diagnosticar un numero sano.
        if estado == "CONNECTED":
            if verif not in ("VERIFIED", "?"):
                print(f"         (verificacion={verif}: con el numero conectado es normal.")
                print("          Solo importa si algun dia hay que volver a registrarlo.)")
        elif verif not in ("VERIFIED", "?"):
            print("         -> el numero NO esta verificado: falta el codigo por SMS.")
            print("            Eso es a mano, en el panel de Meta.")
        else:
            print("         -> verificado pero SIN REGISTRAR. Eso si es automatico:")
            print("            python meta.py whatsapp --registrar")

    # la app suscrita a la cuenta: sin esto NO llega ni un mensaje
    d, err = pedir(f"{GRAPH_FB}/{waba}/subscribed_apps?access_token={tok}")
    if err:
        r["whatsapp"]["suscrito"] = None
        if hum:
            print(f"  {OJO} no pude leer las apps suscritas -> {explicar(err)}")
    elif (d or {}).get("data"):
        apps = [a.get("whatsapp_business_api_data", {}).get("name", "?")
                for a in d["data"]]
        r["whatsapp"]["suscrito"] = True
        r["whatsapp"]["apps"] = apps
        if hum:
            print(f"  {OK} la app está suscrita a la cuenta: {', '.join(apps)}")
    else:
        r["whatsapp"]["suscrito"] = False
        if hum:
            print(f"  {MAL} NINGUNA app suscrita a la cuenta de WhatsApp.")
            print("       Es LA causa número uno de 'el número está activo y no llega")
            print("       ningún mensaje'. No da error en ningún lado: no pasa nada.")
            print("       Arreglo: python meta.py whatsapp --suscribir")


def _diag_messenger(e: dict, tok: str, r: dict, hum: bool):
    d, err = pedir(f"{GRAPH_FB}/me/accounts?fields=id,name&access_token={tok}")
    if err:
        r["messenger"] = {"paginas": None}
        return
    pgs = (d or {}).get("data", [])
    r["messenger"]["paginas"] = [{"id": p.get("id"), "name": p.get("name")} for p in pgs]
    if not hum:
        return
    if not pgs:
        print(f"  {PASO} el token no ve ninguna página de Facebook.")
        print("       Si querés Messenger: asignale la página al System User.")
        return
    print(f"  {OK} páginas que ve el token: "
          f"{', '.join(p.get('name', '?') for p in pgs[:4])}")
    pid = e.get("FB_PAGE_ID", "")
    ptok = e.get("FB_PAGE_TOKEN", "")
    if pid and ptok:
        d2, err2 = pedir(f"{GRAPH_FB}/{pid}/subscribed_apps?access_token={ptok}")
        if not err2 and (d2 or {}).get("data"):
            print(f"  {OK} la página {pid} está suscrita a la app")
            r["messenger"]["suscrito"] = True
        else:
            print(f"  {MAL} la página {pid} NO está suscrita a la app.")
            print("       Arreglo: python meta.py messenger --suscribir")
            r["messenger"]["suscrito"] = False


def _diag_instagram(e: dict, itok: str, r: dict, hum: bool):
    d, err = pedir(f"{GRAPH_IG}/me?fields=id,user_id,username,account_type,"
                   f"media_count,followers_count&access_token={itok}")
    if err:
        r["instagram"] = {"token": "roto", "motivo": explicar(err)}
        if hum:
            print(f"  {MAL} el token no sirve -> {explicar(err)}")
        return

    r["instagram"] = {"token": "ok", "id": d.get("id"), "user_id": d.get("user_id"),
                      "username": d.get("username"), "tipo": d.get("account_type")}
    if hum:
        print(f"  {OK} conectado como @{d.get('username')} "
              f"({d.get('account_type')}, {d.get('media_count')} piezas, "
              f"{d.get('followers_count')} seguidores)")
        print(f"       id      = {d.get('id')}      <- el de Instagram Login.")
        print("                                        ESTE va en todas las llamadas.")
        print(f"       user_id = {d.get('user_id')}  <- el de Facebook Login. Es el que")
        print("                                        muestran las herramientas de")
        print("                                        terceros y los CRM de mensajería.")

    guardado = e.get("IG_USER_ID", "")
    if guardado and guardado != str(d.get("id")) and hum:
        print(f"  {MAL} el IG_USER_ID del .env ({guardado}) no es el que devuelve /me.")
        print(f"       Arreglo: IG_USER_ID={d.get('id')}")

    if (d.get("account_type") or "").upper() == "PERSONAL":
        if hum:
            print(f"  {MAL} la cuenta está en modo PERSONAL. Nada de esto va a andar.")
            print("       Instagram -> Configuración -> Tipo de cuenta -> profesional.")
        r["instagram"]["tipo_ok"] = False

    # debug_token NO existe en graph.instagram.com (code 10, verificado).
    # La unica forma de saber que permisos tiene es tocar un endpoint de cada
    # uno con una llamada que no cambia nada.
    sondas = [
        ("instagram_business_basic",
         f"{GRAPH_IG}/me/media?limit=1&fields=id&access_token={itok}",
         "leer la cuenta. Sin este no anda nada más."),
        ("instagram_business_manage_insights",
         f"{GRAPH_IG}/me/insights?metric=reach&period=day&metric_type=total_value"
         f"&access_token={itok}",
         "las métricas: alcance, guardados, compartidos."),
        ("instagram_business_manage_messages",
         f"{GRAPH_IG}/me/conversations?access_token={itok}",
         "leer y responder mensajes directos."),
    ]
    tiene = []
    if hum:
        print("\n  · permisos del token (probados uno por uno, sin efectos):")
    for permiso, url, para_que in sondas:
        _, err = pedir(url, intentos=1)
        if err:
            if hum:
                print(f"    {MAL} {permiso}")
                print(f"         ({para_que})  {explicar(err)}")
        else:
            tiene.append(permiso)
            if hum:
                print(f"    {OK} {permiso}  - {para_que}")
    r["instagram"]["permisos"] = tiene
    if hum:
        print(f"    {OJO} instagram_business_content_publish (publicar) no se puede probar")
        print("         sin crear un contenedor. `meta.py instagram --probar-publicar`")
        print("         lo hace sin publicar nada: un contenedor NO es una publicación")
        print("         y se borra solo a las 24 horas.")

    vence = e.get("IG_TOKEN_VENCE", "")
    if vence:
        try:
            faltan = (datetime.fromisoformat(vence).date() - datetime.now().date()).days
            r["instagram"]["dias_restantes"] = faltan
            if hum:
                if faltan <= 0:
                    print(f"\n  {MAL} el token venció el {vence}. Hay que rehacerlo a mano:")
                    print("       un token vencido YA NO se puede renovar.")
                elif faltan <= 20:
                    print(f"\n  {OJO} al token le quedan {faltan} días (vence {vence}).")
                    print("       Corré: python meta.py instagram --renovar")
                else:
                    print(f"\n  {OK} al token le quedan {faltan} días (vence {vence}).")
        except ValueError:
            pass
    elif hum:
        print(f"\n  {OJO} no hay IG_TOKEN_VENCE: nadie sabe cuándo vence.")
        print("       Corré: python meta.py instagram --renovar")


# =========================================================================== whatsapp
GUIA_WHATSAPP = """
CONECTAR UN NÚMERO A WHATSAPP CLOUD API — el camino completo

Lo que hace el script está marcado [AUTO]. Lo que Meta obliga a hacer en la web
está marcado [VOS], y después el script comprueba que lo hiciste para seguir solo.

[VOS] PASO 0 — Borrá la cuenta de WhatsApp de ese número, EN EL CELULAR
      WhatsApp -> Configuración -> Cuenta -> Eliminar mi cuenta. Esperá unos minutos.
      Si te lo salteas, el código del paso 2 no llega nunca y vas a buscar el
      problema en Meta cuando estaba en el teléfono.
      ⚠️ Decidí ahora si es un número de PRUEBA o el que usa la empresa. Registrar
      el productivo lo saca de WhatsApp normal en el momento.

[VOS] PASO 1 — Creá la app
      https://developers.facebook.com/apps -> Crear app -> "Otro" -> "Negocios"
      -> elegí el portafolio correcto.
      El cartel que dice que la va a borrar es un falso susto: no la borra.
      Guardá el ID de la app y la clave secreta en el .env:
          META_APP_ID=...
          META_APP_SECRET=...

[VOS] PASO 2 — Agregá WhatsApp y el número
      En la app: WhatsApp -> Configuración -> Agregar número.
      ⚠️ El "nombre visible" LO VE EL CLIENTE FINAL en el chat. No es un nombre interno.
      Verificá por SMS. El SMS puede tardar varios minutos: no lo des por roto en
      el primer intento, reenvialo antes de probar por llamada.
      Que después quede en "Pendiente" es NORMAL. Eso lo arregla el script.

[VOS] PASO 3 — System User + token permanente
      https://business.facebook.com/settings/system-users -> mismo portafolio
      -> Crear -> tipo Admin -> Asignar activos:
          · la App                  -> control total
          · la cuenta de WhatsApp   -> control total   <- ESTE SE OLVIDA SIEMPRE
      Sin el segundo, el token ve la app pero NO ve el número, y todo falla con
      "does not exist", que suena a que pusiste mal un ID.
      -> Generar token -> expiracion: NEVER (no sale infinito solo, hay que elegirlo)
      -> marcá todos los permisos, uno por uno (no hay "seleccionar todos").
      Si la app recién asignada no aparece en el desplegable: RECARGÁ la página.
      Guardalo:  META_TOKEN=...

[VOS] PASO 4 — El Business ID
      Está en la URL del Business Manager: ...?business_id=XXXXX
      Guardalo:  META_BUSINESS_ID=...

[AUTO] PASO 5 — Descubrir la cuenta y el número     python meta.py whatsapp --descubrir
[AUTO] PASO 6 — Registrar el número (activarlo)     python meta.py whatsapp --registrar
[AUTO] PASO 7 — Suscribir la app a la cuenta        python meta.py whatsapp --suscribir

[VOS] PASO 8 — La callback URL del webhook
      Meta NO deja hacer esto por API (lo dice su propia referencia de la v26.0).
      App -> WhatsApp -> Configuración -> Callback URL + Verify token
      -> Verificar y guardar -> y después TILDAR el campo "messages", que es aparte.
      Antes de apretar Verificar, probá que tu servidor conteste bien:
          python meta.py webhook --simular --url <tu-url> --token <tu-verify-token>
      Si el canal lo maneja Chatwoot, este paso te lo ahorrás: lo hace solo.

[AUTO] PASO 9 — Probar de punta a punta            python meta.py probar --entrante

⚠️ Recién conectado, esperá ~1 hora antes de decir que está roto. Antes de eso
   WhatsApp puede mostrar "invitar a WhatsApp" y parece que falló. No falló nada.
"""


def cmd_whatsapp(args):
    if args.guia:
        print(GUIA_WHATSAPP)
        return
    e = env()
    tok = e.get("META_TOKEN", "")
    if not tok:
        print(f"{MAL} falta META_TOKEN en el .env.\n")
        print(GUIA_WHATSAPP)
        sys.exit(2)

    # El comando pelado SOLO descubre. Registrar es irreversible en caliente
    # (saca el numero de WhatsApp normal en el momento), asi que no puede ser
    # lo que pasa por defecto cuando alguien tipea un comando corto.
    solo_descubrir = not (args.registrar or args.suscribir)

    if args.descubrir or solo_descubrir:
        _wa_descubrir(e, tok, args)
        e = env()
    if args.registrar:
        _wa_registrar(e, tok, args)
        e = env()
    if args.suscribir:
        _wa_suscribir(e, tok)

    if solo_descubrir:
        print("\n  Descubrí la cuenta y el número, y NO toqué nada más.")
        print("  Los dos pasos que siguen van de a uno, en este orden:\n")
        print("     python meta.py whatsapp --registrar     activa el número")
        print("                                             (irreversible: lo saca de")
        print("                                              WhatsApp normal)")
        print("     python meta.py whatsapp --suscribir     hace que lleguen los mensajes")
    print("\n  Para ver cómo quedó: python meta.py diagnostico")


def _wa_descubrir(e: dict, tok: str, args):
    """Descubre la cuenta de WhatsApp y el numero, y los guarda en el .env.

    Consulta las DOS aristas: owned_ (las cuentas propias) y client_ (las que un
    cliente te compartio). Un consultor que busque la cuenta de su cliente solo
    en owned_ no la va a encontrar nunca y va a parecer que algo se rompio.
    """
    biz = e.get("META_BUSINESS_ID", "")
    if not biz:
        print(f"{MAL} falta META_BUSINESS_ID. Está en la URL del Business Manager,")
        print("     el parámetro ?business_id=XXXXX")
        sys.exit(2)

    waba = e.get("WHATSAPP_WABA_ID", "")
    if not waba:
        cuentas = []
        for edge in ("owned_whatsapp_business_accounts",
                     "client_whatsapp_business_accounts"):
            d, err = pedir(f"{GRAPH_FB}/{biz}/{edge}?access_token={tok}")
            if err:
                if edge.startswith("owned"):
                    morir(err, "no pude listar las cuentas de WhatsApp del negocio")
                continue
            for w in (d or {}).get("data", []):
                w["_origen"] = "propia" if edge.startswith("owned") else "de un cliente"
                cuentas.append(w)
        if not cuentas:
            print(f"{MAL} el negocio {biz} no tiene ninguna cuenta de WhatsApp.")
            print("     Falta el paso 2: agregar WhatsApp a la app y cargar el número.")
            sys.exit(2)
        if len(cuentas) == 1:
            waba = cuentas[0]["id"]
            print(f"  {OK} cuenta de WhatsApp: {waba}  "
                  f"({cuentas[0].get('name', '')}, {cuentas[0]['_origen']})")
        else:
            print("  Hay más de una cuenta de WhatsApp. Elegí:")
            for i, w in enumerate(cuentas, 1):
                print(f"    {i}) {w['id']}  {w.get('name', '')}  ({w['_origen']})")
            i = preguntar(f"número (1-{len(cuentas)})", "1")
            waba = cuentas[int(i) - 1]["id"]
        env_set("WHATSAPP_WABA_ID", waba)

    d, err = pedir(f"{GRAPH_FB}/{waba}/phone_numbers"
                   f"?fields=id,display_phone_number,verified_name,status,"
                   f"code_verification_status&access_token={tok}")
    if err:
        morir(err, "no pude listar los números de la cuenta de WhatsApp")
    nums = (d or {}).get("data", [])
    if not nums:
        print(f"{MAL} la cuenta {waba} no tiene ningún número cargado.")
        sys.exit(2)

    elegido = None
    if args.elegir:
        elegido = next((n for n in nums if n["id"] == args.elegir), None)
    elif len(nums) == 1:
        elegido = nums[0]
    else:
        # NUNCA elegir solo cuando hay varios: uno de estos puede ser el numero
        # productivo de la empresa y registrarlo es irreversible en caliente.
        print("  Hay más de un número. Elegí con cuidado — registrar el número")
        print("  productivo lo saca de WhatsApp normal en el momento:")
        for i, n in enumerate(nums, 1):
            print(f"    {i}) {n.get('display_phone_number')}  "
                  f"({n.get('verified_name', 'sin nombre')})  "
                  f"estado={n.get('status')}  verificacion={n.get('code_verification_status')}")
        i = preguntar(f"número (1-{len(nums)})")
        elegido = nums[int(i) - 1]

    if not elegido:
        print(f"{MAL} no encontré ese número en la cuenta.")
        sys.exit(2)
    env_set("WHATSAPP_PHONE_ID", elegido["id"])
    env_set("WHATSAPP_NUMERO", normalizar_numero(elegido.get("display_phone_number", "")))
    print(f"  {OK} número: {elegido.get('display_phone_number')} "
          f"(id {elegido['id']}, estado {elegido.get('status')})")


def _wa_registrar(e: dict, tok: str, args):
    """POST /{phone-number-id}/register.

    Hoy solo pide messaging_product y pin. NO lleva cert, ni cc, ni phone_number,
    ni method: todo eso era de la API On-Premises, que murio el 23/10/2025. Si un
    tutorial te los pide, esta muerto.
    """
    pid = e.get("WHATSAPP_PHONE_ID", "")
    if not pid:
        print(f"{MAL} falta WHATSAPP_PHONE_ID. Corré primero: meta.py whatsapp --descubrir")
        sys.exit(2)

    d, err = pedir(f"{GRAPH_FB}/{pid}?fields=display_phone_number,status,"
                   f"code_verification_status&access_token={tok}")
    if err:
        morir(err, "no pude leer el estado del número")
    if (d or {}).get("status") == "CONNECTED":
        print(f"  {OK} el número {d.get('display_phone_number')} ya está CONECTADO. "
              f"No hago nada.")
        return
    verif = (d or {}).get("code_verification_status", "")
    if verif and verif != "VERIFIED":
        print(f"  {MAL} el número está en '{verif}': todavía no verificaste la propiedad.")
        print("       Eso es a mano, con el código por SMS, en el panel de Meta:")
        print("       App -> WhatsApp -> Configuración -> el número -> verificar.")
        print("       ⚠️ El SMS puede tardar varios minutos. Reenvialo antes de")
        print("          probar por llamada.")
        sys.exit(2)

    pin = args.pin or e.get("WHATSAPP_PIN") or preguntar(
        "PIN de verificación en dos pasos, 6 dígitos (lo elegís vos, anotalo)")
    if not re.fullmatch(r"\d{6}", pin or ""):
        print(f"  {MAL} el PIN tiene que ser exactamente 6 dígitos. Cuatro no alcanza.")
        sys.exit(2)

    print(f"\n  Voy a REGISTRAR el número {d.get('display_phone_number')} (id {pid}).")
    print("  Esto lo activa en Cloud API y lo saca de WhatsApp normal.")
    if not args.si and preguntar("¿Sigo? (si/no)", "no").lower() not in ("si", "sí", "s"):
        print("  Cancelado.")
        return

    for intento in range(1, MAX_REGISTER + 1):
        d2, err = pedir(f"{GRAPH_FB}/{pid}/register", "POST", [
            f"access_token={tok}", "messaging_product=whatsapp", f"pin={pin}",
        ], intentos=1)
        if not err:
            env_set("WHATSAPP_PIN", pin)
            print(f"  {OK} número registrado. Debería figurar CONNECTED en WhatsApp Manager.")
            return
        print(f"  {MAL} intento {intento}/{MAX_REGISTER} -> {explicar(err)}")
        print(f"       ({err.get('message', '')[:130]})")
        if err.get("code") in (190, 100, 368, 131031) or intento == MAX_REGISTER:
            break
        time.sleep(5)
    print("\n  Freno acá a propósito. El register admite 10 pedidos por número cada")
    print("  72 horas: quemarlos deja el número BLOQUEADO tres días. Leé el error")
    print("  de arriba en vez de reintentar.")
    sys.exit(1)


def _wa_suscribir(e: dict, tok: str):
    """POST /{waba-id}/subscribed_apps.

    Sin esto el numero queda activo, se pueden MANDAR mensajes, y no llega
    ninguno de vuelta. No da error en ningun lado: simplemente no pasa nada.
    Es la causa numero uno de "conecte todo y el bot no contesta".
    """
    waba = e.get("WHATSAPP_WABA_ID", "")
    if not waba:
        print(f"{MAL} falta WHATSAPP_WABA_ID. Corré: meta.py whatsapp --descubrir")
        sys.exit(2)
    _, err = pedir(f"{GRAPH_FB}/{waba}/subscribed_apps?access_token={tok}", "POST")
    if err:
        morir(err, "no pude suscribir la app a la cuenta de WhatsApp")
    d, err = pedir(f"{GRAPH_FB}/{waba}/subscribed_apps?access_token={tok}")
    if err or not (d or {}).get("data"):
        print(f"  {MAL} el POST salió bien pero el GET no muestra ninguna app.")
        print("       No lo des por hecho: revisá en el panel.")
        sys.exit(1)
    apps = [a.get("whatsapp_business_api_data", {}).get("name", "?") for a in d["data"]]
    print(f"  {OK} app suscrita y verificada: {', '.join(apps)}")


# =========================================================================== instagram
def cmd_instagram(args):
    e = env()
    tok = e.get("IG_ACCESS_TOKEN", "")
    if args.renovar:
        if not tok:
            print(f"{MAL} no hay IG_ACCESS_TOKEN para renovar.")
            sys.exit(2)
        return _ig_renovar(tok)
    if args.probar_publicar:
        return _ig_probar_publicar(e, tok, args.video_url)
    if not tok:
        print(GUIA_INSTAGRAM)
        sys.exit(2)
    _diag_instagram(e, tok, {"instagram": {}}, True)


def _ig_renovar(tok: str):
    """Los tokens de Instagram Login duran 60 dias y se renuevan MIENTRAS se
    usen al menos una vez en esos 60 dias. Un token abandonado dos meses no se
    renueva: hay que rehacer el login a mano.

    Renovar NO invalida el token anterior: los dos andan hasta que el viejo
    vence. Verificado en vivo.
    """
    d, err = pedir(f"{GRAPH_IG}/refresh_access_token"
                   f"?grant_type=ig_refresh_token&access_token={tok}")
    if err:
        morir(err, "no se pudo renovar el token de Instagram")
    nuevo = (d or {}).get("access_token")
    segs = (d or {}).get("expires_in") or 0
    if not nuevo:
        print(f"  {MAL} Meta no devolvió token nuevo.")
        sys.exit(1)
    vence = (datetime.now() + timedelta(seconds=segs)).date().isoformat()
    env_set("IG_ACCESS_TOKEN", nuevo)
    env_set("IG_TOKEN_VENCE", vence)
    print(f"  {OK} token renovado. Vence el {vence} ({segs // 86400} días).")


def _ig_probar_publicar(e: dict, tok: str, video_url: str | None):
    """La unica prueba honesta del permiso de publicacion: crear un contenedor
    y NO publicarlo. Un contenedor no es una publicacion y vence solo a las 24 h.
    """
    uid = e.get("IG_USER_ID", "")
    if not (tok and uid):
        print(f"{MAL} faltan IG_ACCESS_TOKEN o IG_USER_ID.")
        sys.exit(2)
    if not video_url:
        print(f"{OJO} pasame --video-url con la dirección PÚBLICA de un mp4.")
        print("     La API de Instagram NO acepta que le subas el archivo: pide una")
        print("     URL pública. Es el punto donde más gente se traba, y donde Claude")
        print("     Code va a intentar cosas que no existen (subir por multipart,")
        print("     mandar el archivo en el cuerpo, pasarle una ruta local). No se puede.")
        sys.exit(2)
    d, err = pedir(f"{GRAPH_IG}/{uid}/media", "POST", [
        f"access_token={tok}", "media_type=REELS",
        f"video_url={video_url}", "caption=prueba de permisos",
    ])
    if err:
        print(f"  {MAL} no pude crear el contenedor -> {explicar(err)}")
        sys.exit(1)
    print(f"  {OK} contenedor creado: {(d or {}).get('id')}")
    print("       El permiso de publicación ANDA y no salió nada al aire.")
    print("       El contenedor se borra solo a las 24 horas.")


GUIA_INSTAGRAM = """
CONECTAR INSTAGRAM — API con Instagram Login (graph.instagram.com)

Sin página de Facebook y sin portafolio comercial. Si tu Claude Code te está
pidiendo crear una página o buscar un "Page ID", está yendo por el camino de
Facebook Login y te va a hacer perder dos horas. Frenalo.

[VOS] 1. La cuenta tiene que estar en modo PROFESIONAL (Empresa o Creador).
[VOS] 2. developers.facebook.com/apps -> Crear app -> Otro -> Negocios.
         ⚠️ El nombre NO puede contener la palabra "instagram": Meta lo rechaza
            con un error genérico que no explica por qué.
         Agregar producto -> Instagram -> "API con Instagram Login".
[VOS] 3. Permisos: instagram_business_basic + instagram_business_content_publish
         + instagram_business_manage_insights.
[VOS] 4. EL PASO QUE TRABA A TODO EL MUNDO — son DOS lugares distintos:
         A) Meta: Roles de la app -> Roles -> Más -> Evaluadores de Instagram
            -> agregar tu usuario (sin arroba). Queda "Pendiente".
         B) Instagram: Configuración -> Apps y sitios web -> Invitaciones de
            evaluador -> ACEPTAR.
         El B no lo hace casi nadie y es el que hace que el paso 5 no haga nada.
         Síntoma: "insufficient developer role", o apretás "Agregar cuenta" y no
         pasa nada. Por API no se puede: es un consentimiento de la persona.
[VOS] 5. Instagram -> Generar tokens de acceso -> Agregar cuenta -> Generar token.
         Te lo muestra UNA sola vez. Copialo entero (empieza con IG).
         Guardalo:  IG_ACCESS_TOKEN=...

Después:  python meta.py diagnostico

El detalle completo (los dos caminos, los dos identificadores, los tokens y por
qué los mensajes directos necesitan otro permiso) está en:
    references/instagram.md
"""


# =========================================================================== messenger
def cmd_messenger(args):
    e = env()
    tok = e.get("META_TOKEN", "")
    if not tok:
        print(f"{MAL} falta META_TOKEN (el del System User).")
        sys.exit(2)

    d, err = pedir(f"{GRAPH_FB}/me/accounts?fields=id,name,access_token"
                   f"&access_token={tok}")
    if err:
        morir(err, "no pude listar las páginas")
    pgs = (d or {}).get("data", [])
    if not pgs:
        print(f"{MAL} el token no ve ninguna página de Facebook.")
        print("     Traducido: al System User NO le asignaron la página.")
        print("     business.facebook.com -> Usuarios del sistema -> Asignar activos")
        print("     -> Páginas -> control total. Y RECARGÁ la página después.")
        sys.exit(2)

    pg = None
    if args.pagina:
        pg = next((p for p in pgs if p["id"] == args.pagina), None)
    elif len(pgs) == 1:
        pg = pgs[0]
    else:
        print("  Páginas que ve el token:")
        for i, p in enumerate(pgs, 1):
            print(f"    {i}) {p['id']}  {p.get('name')}")
        i = preguntar(f"número (1-{len(pgs)})", "1")
        pg = pgs[int(i) - 1]
    if not pg:
        print(f"{MAL} no encontré esa página.")
        sys.exit(2)

    # El token de pagina que sale de un System User NO VENCE.
    env_set("FB_PAGE_ID", pg["id"])
    env_set("FB_PAGE_TOKEN", pg["access_token"], callado=True)
    print(f"  {OK} página: {pg.get('name')} (id {pg['id']})")
    print(f"  {OK} .env <- FB_PAGE_TOKEN  {tapado(pg['access_token'])}")
    print("       Sale del System User, así que no vence.")

    if args.suscribir:
        campos = args.campos or "messages,messaging_postbacks,message_deliveries"
        # OJO: va con el token DE PAGINA, no con el del usuario.
        _, err = pedir(f"{GRAPH_FB}/{pg['id']}/subscribed_apps", "POST", [
            f"access_token={pg['access_token']}", f"subscribed_fields={campos}",
        ])
        if err:
            morir(err, "no pude suscribir la app a la página")
        d2, err2 = pedir(f"{GRAPH_FB}/{pg['id']}/subscribed_apps"
                         f"?access_token={pg['access_token']}")
        if err2 or not (d2 or {}).get("data"):
            print(f"  {MAL} el POST salió bien pero el GET no lo confirma.")
            sys.exit(1)
        print(f"  {OK} app suscrita a la página y verificado. Campos: {campos}")
        print("\n  ⚠️ Mientras la app está en Desarrollo, Messenger solo responde a")
        print("     personas con rol en la app. Probá con la cuenta del administrador,")
        print("     no con un tercero.")


# =========================================================================== webhook
def cmd_webhook(args):
    e = env()
    if args.simular:
        return _wh_simular(args.url, args.token)
    if args.estado:
        return _wh_estado(e)
    if args.override:
        return _wh_override(e, args.url, args.token)
    print("Elegí qué hacer:")
    print("  --simular --url URL --token VERIFY   probar tu servidor ANTES de Meta")
    print("  --estado                             qué webhooks tiene puesta la app")
    print("  --override --url URL --token VERIFY  apuntar ESTA cuenta a esa URL")
    print("\nLa callback URL de la APP se pone a mano: Meta no lo deja por API.")
    print("Ver: references/webhooks.md")


def _wh_simular(url: str | None, token: str | None):
    """Le pega a la URL igual que Meta y exige el challenge PELADO.

    Esto solo evita el atasco mas caro del circuito. Meta le pega a tu URL en el
    momento en que apretas "Verificar y guardar": si tu servidor no esta arriba,
    devuelve HTML, o el token no coincide, Meta rechaza con un mensaje que no
    dice cual de las tres cosas fue.
    """
    if not (url and token):
        print(f"{MAL} necesito --url y --token.")
        sys.exit(2)
    if not url.lower().startswith("https://"):
        print(f"  {MAL} Meta solo acepta HTTPS. Tu URL empieza con "
              f"'{url.split('://')[0]}'.")
        sys.exit(1)

    reto = "1158201953"
    prueba = (f"{url}{'&' if '?' in url else '?'}hub.mode=subscribe"
              f"&hub.challenge={reto}&hub.verify_token={token}")
    print("  · le pego a tu URL como lo haría Meta...")
    r = subprocess.run(
        ["curl", "-s", "-o", "-", "-w", "\n__CODIGO__%{http_code}",
         "--max-time", "20", prueba],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        **_SIN_VENTANA)
    cuerpo, _, codigo = r.stdout.rpartition("\n__CODIGO__")
    cuerpo = cuerpo.strip()
    codigo = (codigo or "").strip()

    if codigo != "200":
        print(f"  {MAL} no obtuve un 200 de tu URL "
              f"(HTTP {codigo if codigo not in ('', '000') else 'sin respuesta'}).")
        # curl distingue la causa por su codigo de salida, y decir cual de las
        # tres es ahorra el rato de probar a ciegas.
        causas = {
            6: "el dominio NO RESUELVE. Revisá el DNS o si escribiste bien la URL.",
            7: "el dominio resuelve pero NADIE ATIENDE en ese puerto. ¿El servicio está levantado?",
            28: "TARDÓ DEMASIADO. Meta no espera: si tu servidor tarda, va a rechazar igual.",
            35: "falló el TLS. Suele ser un certificado vencido o mal armado.",
            51: "el CERTIFICADO no es válido para ese dominio.",
            60: "el CERTIFICADO no es de confianza (¿autofirmado?). Meta lo va a rechazar.",
        }
        detalle = causas.get(r.returncode)
        if detalle:
            print(f"       Causa: {detalle}")
        elif codigo in ("", "000"):
            print("       No contestó: está caído, la URL está mal, o el certificado")
            print("       no es válido. Meta exige HTTPS que resuelva de verdad.")
        elif codigo in ("301", "302", "307", "308"):
            print("       Está REDIRIGIENDO. Meta no sigue redirecciones en la")
            print("       verificación: la URL tiene que responder directo.")
        elif codigo == "404":
            print("       Esa ruta no existe en tu servidor. ¿Le pusiste el path correcto?")
        print("       Arreglá esto ANTES de apretar Verificar en Meta.")
        sys.exit(1)
    if cuerpo != reto:
        print(f"  {MAL} contestó 200 pero el cuerpo no es el challenge.")
        print(f"       Esperaba exactamente: {reto}")
        print(f"       Devolvió: {cuerpo[:120]}")
        if cuerpo.lstrip().startswith("<"):
            print("       Está devolviendo HTML: la URL apunta a una página, no al webhook.")
        else:
            print("       Casi siempre es que el verify token no coincide, o que el")
            print("       servidor devuelve el challenge adentro de un JSON. Meta lo")
            print("       quiere PELADO, sin comillas ni envoltorio.")
        sys.exit(1)
    print(f"  {OK} tu servidor devolvió el challenge correcto. Meta lo va a aceptar.")
    print("       Ahora sí: pegá la URL y el token en el panel y apretá Verificar.")
    print("       ⚠️ Y después TILDÁ el campo 'messages': verificar la URL NO")
    print("          suscribe los campos, y sin ese tilde no entra ni un mensaje.")


def _wh_estado(e: dict):
    at = app_token(e)
    if not at:
        print(f"{MAL} necesito META_APP_ID y META_APP_SECRET en el .env.")
        sys.exit(2)
    aid = e["META_APP_ID"]
    d, err = pedir(f"{GRAPH_FB}/{aid}/subscriptions?access_token={at}")
    if err:
        morir(err, "no pude leer los webhooks de la app")
    subs = (d or {}).get("data", [])
    if not subs:
        print(f"  {MAL} la app no tiene NINGÚN webhook configurado.")
        return
    for s in subs:
        campos = [f.get("name") for f in s.get("fields", [])]
        print(f"  · objeto: {s.get('object')}")
        print(f"    URL:    {s.get('callback_url')}")
        print(f"    activo: {s.get('active')}")
        print(f"    campos: {', '.join(campos) or '(NINGUNO)'}")
        if s.get("object") in ("whatsapp_business_account", "instagram") \
                and "messages" not in campos:
            print(f"    {MAL} falta el campo 'messages'. La URL está verificada y NO")
            print("         va a llegar un solo mensaje. Es el 'verifiqué todo y no")
            print("         llega nada'. Tildalo en el panel.")

    waba = e.get("WHATSAPP_WABA_ID")
    tok = e.get("META_TOKEN")
    if waba and tok:
        d2, err2 = pedir(f"{GRAPH_FB}/{waba}/subscribed_apps?access_token={tok}")
        if not err2:
            for a in (d2 or {}).get("data", []):
                info = a.get("whatsapp_business_api_data", {})
                ov = a.get("override_callback_uri")
                print(f"\n  · cuenta de WhatsApp {waba} -> app {info.get('name', '?')}")
                if ov:
                    print(f"    URL propia de esta cuenta: {ov}")


def _wh_override(e: dict, url: str | None, token: str | None):
    """POST /{waba-id}/subscribed_apps con override_callback_uri.

    Esta es la parte de webhooks que SI es automatizable, y es la jugada del
    consultor con varios clientes: una sola app, y cada cuenta de WhatsApp
    apuntando a su propia URL, sin tocar la configuracion global.

    Precedencia de Meta: numero -> cuenta de WhatsApp -> callback de la app.
    """
    waba, tok = e.get("WHATSAPP_WABA_ID"), e.get("META_TOKEN")
    if not (waba and tok):
        print(f"{MAL} faltan WHATSAPP_WABA_ID o META_TOKEN.")
        sys.exit(2)
    if not (url and token):
        print(f"{MAL} necesito --url y --token.")
        sys.exit(2)
    print("  · primero compruebo que tu servidor conteste bien...")
    _wh_simular(url, token)
    _, err = pedir(f"{GRAPH_FB}/{waba}/subscribed_apps", "POST", [
        f"access_token={tok}", f"override_callback_uri={url}", f"verify_token={token}",
    ])
    if err:
        if err.get("code") == 100 or "422" in str(err.get("message", "")):
            print(f"  {MAL} Meta rechazó la URL -> {err.get('message', '')[:140]}")
            print("       Suele ser que no la alcanza desde afuera (aunque a vos te")
            print("       funcione desde tu red).")
            sys.exit(1)
        morir(err, "no pude poner la URL propia de esta cuenta")
    print(f"  {OK} la cuenta {waba} ahora manda sus webhooks a {url}")
    print("       ⚠️ Los avisos de estado de plantillas NO respetan este override:")
    print("          siguen yendo a la URL de la app.")


# =========================================================================== probar
def cmd_probar(args):
    e = env()
    if args.saliente:
        return _probar_saliente(e, args.a)
    _probar_entrante(e, args.minutos)


def _probar_entrante(e: dict, minutos: int):
    """La prueba honesta y gratis: que una persona le escriba al numero.

    Nacio de un error que se repite: se diagnostica un webhook sano durante minutos
    porque los mensajes van AL NUMERO VIEJO -- pasa siempre que quedan dos bandejas
    conviviendo. Por eso esto imprime el numero exacto y el link para tocar, en vez
    de dejarte elegir de memoria.
    """
    num = e.get("WHATSAPP_NUMERO", "")
    if not num:
        print(f"{MAL} falta WHATSAPP_NUMERO. Corré: meta.py whatsapp --descubrir")
        sys.exit(2)
    print("=" * 74)
    print(" PRUEBA DE PUNTA A PUNTA")
    print("=" * 74)
    print(f"\n  Escribile a ESTE número, y a ningún otro:\n")
    print(f"      +{num}")
    print(f"      https://wa.me/{num}\n")
    print("  ⚠️ Si hay un número viejo dando vueltas, este es el error más caro del")
    print("     circuito: se diagnostica durante minutos un webhook que estaba sano.")
    print("\n  ⚠️ Si acabás de conectar el número, esperá cerca de una hora. Antes de")
    print("     eso WhatsApp puede mostrar 'invitar a WhatsApp' y parece roto.")

    cw_url, cw_tok = e.get("CHATWOOT_URL"), e.get("CHATWOOT_TOKEN")
    cw_acc = e.get("CHATWOOT_ACCOUNT_ID")
    if not (cw_url and cw_tok and cw_acc):
        print("\n  (Sin CHATWOOT_URL / CHATWOOT_TOKEN / CHATWOOT_ACCOUNT_ID en el .env")
        print("   no puedo esperar el mensaje solo. Miralo vos en tu sistema.)")
        return

    print(f"\n  Espero el mensaje hasta {minutos} minutos...")
    fin = time.time() + minutos * 60
    base = cw_url.rstrip("/")
    visto = None
    while time.time() < fin:
        out = subprocess.run(
            ["curl", "-s", "--max-time", "20", "-H", f"api_access_token: {cw_tok}",
             f"{base}/api/v1/accounts/{cw_acc}/conversations?status=all"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            **_SIN_VENTANA).stdout
        try:
            d = json.loads(out)
            convs = (d.get("data") or {}).get("payload") or []
        except Exception:
            convs = []
        if convs:
            c = convs[0]
            ident = c.get("id")
            if ident != visto:
                visto = ident
                ult = (c.get("messages") or [{}])[-1]
                print(f"\n  {OK} LLEGÓ. Conversación {ident} en Chatwoot.")
                print(f"       de: {(c.get('meta') or {}).get('sender', {}).get('name', '?')}")
                print(f"       texto: {(ult.get('content') or '')[:90]}")
                print("\n  La cadena Meta -> webhook -> Chatwoot está entera.")
                return
        time.sleep(10)
    print(f"\n  {MAL} no llegó nada en {minutos} minutos. Mirá, en este orden:")
    print("     1. ¿Le escribiste al número de arriba y no a otro?")
    print("     2. python meta.py diagnostico  -> ¿la app está suscrita a la cuenta?")
    print("     3. python meta.py webhook --estado  -> ¿está el campo 'messages'?")
    print("     4. ¿La app está en modo Activo? En Desarrollo no llega ningún webhook.")
    print("     5. Si recién lo conectaste: esperá una hora y volvé a probar.")


def _probar_saliente(e: dict, a: str | None):
    """Manda la plantilla hello_world, la que viene de fabrica.

    Va una PLANTILLA y no un mensaje suelto porque a un numero que nunca te
    escribio solo se le pueden mandar plantillas. El mensaje libre es solo dentro
    de las 24 horas posteriores a que esa persona te escriba. Probar con un texto
    comun a tu propio celular rebota y te hace pensar que la conexion esta rota.
    """
    pid, tok = e.get("WHATSAPP_PHONE_ID"), e.get("META_TOKEN")
    if not (pid and tok):
        print(f"{MAL} faltan WHATSAPP_PHONE_ID o META_TOKEN.")
        sys.exit(2)
    if not a:
        print(f"{MAL} pasame --a con el número destino (con código de país).")
        sys.exit(2)
    destino = normalizar_numero(a)
    print(f"  · mando la plantilla hello_world a +{destino}")
    print("    ⚠️ Si Meta pide cargar un medio de pago, el error NO significa que el")
    print("       token esté mal. Es el malentendido más caro de este paso: se")
    print("       desarma una conexión que funcionaba.")
    d, err = pedir(f"{GRAPH_FB}/{pid}/messages", "POST", [
        f"access_token={tok}", "messaging_product=whatsapp", f"to={destino}",
        "type=template",
        'template={"name":"hello_world","language":{"code":"en_US"}}',
    ])
    if err:
        print(f"  {MAL} {explicar(err)}")
        print(f"       ({err.get('message', '')[:150]})")
        if err.get("code") == 131030:
            print("       Traducido: la app está en modo DESARROLLO y solo le podés")
            print("       escribir a números cargados a mano en la lista de prueba.")
        sys.exit(1)
    ident = ((d or {}).get("messages") or [{}])[0].get("id")
    print(f"  {OK} mensaje aceptado por Meta (id {ident}).")
    print("       Que Meta lo acepte NO garantiza que llegue: fijate el celular.")


# =========================================================================== cli
def main():
    p = argparse.ArgumentParser(
        description="Conectarse a Meta desde la terminal (WhatsApp / Instagram / Messenger)")
    p.add_argument("--env", help="ruta a otro .env (por cliente)")
    sub = p.add_subparsers(dest="cmd")

    d = sub.add_parser("diagnostico", help="dónde estás parado, sin cambiar nada")
    d.add_argument("--json", action="store_true", help="salida para que la lea un agente")
    d.set_defaults(func=cmd_diagnostico)

    w = sub.add_parser("whatsapp", help="WhatsApp Cloud API")
    w.add_argument("--guia", action="store_true", help="el camino entero, sin tocar nada")
    w.add_argument("--descubrir", action="store_true", help="encontrar la cuenta y el número")
    w.add_argument("--registrar", action="store_true", help="activar el número")
    w.add_argument("--suscribir", action="store_true", help="suscribir la app a la cuenta")
    w.add_argument("--pin", help="PIN de 6 dígitos para la verificación en dos pasos")
    w.add_argument("--elegir", help="phone_number_id, si hay más de un número")
    w.add_argument("--si", action="store_true", help="no preguntar antes de registrar")
    w.set_defaults(func=cmd_whatsapp)

    i = sub.add_parser("instagram", help="Instagram (API con Instagram Login)")
    i.add_argument("--renovar", action="store_true", help="renueva el token de 60 días")
    i.add_argument("--probar-publicar", action="store_true",
                   help="prueba el permiso de publicar SIN publicar nada")
    i.add_argument("--video-url", help="URL pública de un mp4, para --probar-publicar")
    i.set_defaults(func=cmd_instagram)

    m = sub.add_parser("messenger", help="Facebook Messenger")
    m.add_argument("--pagina", help="page_id, si hay más de una")
    m.add_argument("--suscribir", action="store_true", help="suscribir la app a la página")
    m.add_argument("--campos", help="subscribed_fields, separados por coma")
    m.set_defaults(func=cmd_messenger)

    h = sub.add_parser("webhook", help="webhooks de Meta")
    h.add_argument("--simular", action="store_true",
                   help="pegarle a tu URL como lo hace Meta, ANTES de verificar")
    h.add_argument("--estado", action="store_true", help="qué webhooks tiene la app")
    h.add_argument("--override", action="store_true",
                   help="apuntar esta cuenta de WhatsApp a su propia URL")
    h.add_argument("--url")
    h.add_argument("--token", help="el verify token que elegís vos")
    h.set_defaults(func=cmd_webhook)

    t = sub.add_parser("probar", help="probar la conexión de punta a punta")
    t.add_argument("--entrante", action="store_true", help="esperar un mensaje real")
    t.add_argument("--saliente", action="store_true", help="mandar la plantilla hello_world")
    t.add_argument("--a", help="número destino de --saliente")
    t.add_argument("--minutos", type=int, default=3)
    t.set_defaults(func=cmd_probar)

    args = p.parse_args()
    if args.env:
        global ENV_PATH
        ENV_PATH = Path(args.env).resolve()
    if not getattr(args, "func", None):
        p.print_help()
        return
    args.func(args)


if __name__ == "__main__":
    main()
