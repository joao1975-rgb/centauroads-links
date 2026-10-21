"""
Formulario público de encuestas (spec 007, US2; T040; contratos U1 y E2).

Lo único público de la feature. El código de la encuesta es la credencial, así que:
- Límite por IP (la última de X-Forwarded-For, regla de `auth/intentos.py`) en TODAS las rutas /e: 30 por minuto
  para teclear, abrir y dar de baja; 10 para enviar. Un 404 de código inexistente cuenta doble.
- Turnstile se valida en el servidor solo al ENVIAR. Sin TURNSTILE_SECRET el envío responde 503: no hay ningún
  interruptor que lo salte. Para probar a mano se usan las claves de prueba públicas de Cloudflare (siempre pasa:
  sitio 1x00000000000000000000AA, secreto 1x0000000000000000000000000000000AA); las pruebas automáticas
  sustituyen `verificar_turnstile`.
- La baja (RFC 8058) es un POST sin Turnstile: lo manda el cliente de correo con un clic.
- Cabeceras no-store, no-referrer (el código va en la ruta) y noindex en todo /e*.
- Los avisos de «respondida» y «caducada» no nombran a la empresa. Nada del código ni de las respuestas va al log.
- El Hub se llama con HUB_TOKEN_ENCUESTAS (mínimo privilegio), nunca con el token del panel.
"""

import html
import json
import os
import re
import urllib.request
from typing import Optional
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import hub_encuestas, robots
from .auth.intentos import direccion
from .hub_salida import _ABRIR  # abre sin seguir redirecciones

router = APIRouter()
LIMITE_ABRIR = robots.Rafagas(limite=30)
LIMITE_ENVIAR = robots.Rafagas(limite=10)
ESPERA = 60
MAX_CUERPO = 64 * 1024
TURNSTILE_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
_CROCKFORD = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")
_TRADUCE = str.maketrans({"O": "0", "I": "1", "L": "1"})
# Solo lo que la página usa: Turnstile (script e iframe) y Google Fonts. Ningún script en línea.
CSP = ("default-src 'self'; script-src 'self' https://challenges.cloudflare.com; "
       "frame-src https://challenges.cloudflare.com; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'")
_FORMULARIO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "encuestas", "formulario.html")


class TurnstileSinConfigurar(Exception):
    pass


def reinicia() -> None:
    """Para las pruebas: todas llegan desde la misma dirección."""
    for limite in (LIMITE_ABRIR, LIMITE_ENVIAR):
        with limite._candado:
            limite._marcas.clear()


def normalizar(tecleado: str) -> Optional[str]:
    """Mayúsculas, sin guiones ni espacios, O→0 e I/L→1 (base32 de Crockford). None si no puede ser un código."""
    codigo = re.sub(r"[\s-]+", "", (tecleado or "").upper()).translate(_TRADUCE)
    return codigo if _CROCKFORD.match(codigo) else None


def verificar_turnstile(token: str, ip: str) -> bool:
    """Pregunta a Cloudflare si el token es bueno. Sin red o con respuesta rara, no: el envío se puede reintentar."""
    secreto = os.environ.get("TURNSTILE_SECRET", "").strip()
    if not secreto:
        raise TurnstileSinConfigurar
    if not token:
        return False
    datos = urlencode({"secret": secreto, "response": token, "remoteip": ip}).encode()
    try:
        with _ABRIR(urllib.request.Request(TURNSTILE_URL, data=datos, method="POST"), timeout=5) as r:
            return json.loads(r.read()).get("success") is True
    except (OSError, ValueError, AttributeError):
        return False


# --- Respuestas -------------------------------------------------------------------------------------

def _privada(respuesta: Response) -> Response:
    respuesta.headers["Cache-Control"] = "no-store"
    respuesta.headers["Referrer-Policy"] = "no-referrer"
    respuesta.headers["X-Robots-Tag"] = "noindex"
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    respuesta.headers["Content-Security-Policy"] = CSP
    return respuesta


def _pagina(titulo: str, parrafos: list[str], estado: int = 200, extra: str = "") -> Response:
    """Página corta con la marca. Solo lleva textos nuestros; aun así se escapan."""
    cuerpo = "".join(f"<p>{html.escape(p)}</p>" for p in parrafos)
    return _privada(HTMLResponse(f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{html.escape(titulo)} · Centauro ADS</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat:wght@700;800&amp;display=swap">
<link rel="stylesheet" href="/static/encuestas_publico.css"></head>
<body><main class="caja aviso"><div class="marca">Centauro ADS</div><h1>{html.escape(titulo)}</h1>{cuerpo}{extra}
<p class="firma">Visibilidad que conecta · PHYGITAL DOOH + Digital</p></main></body></html>""", status_code=estado))


def _demasiadas(json_: bool = False) -> Response:
    if json_:
        r = JSONResponse(status_code=429, content={"detail": "demasiadas_peticiones"})
    else:
        r = _pagina("Espera un minuto", ["Recibimos demasiadas peticiones desde tu conexión.",
                                         "Espera un minuto y vuelve a intentarlo."], 429)
    r.headers["Retry-After"] = str(ESPERA)
    return _privada(r)


def _no_encontrada(request: Request) -> Response:
    LIMITE_ABRIR.es_rafaga(direccion(request))  # el 404 cuenta doble: frena a quien prueba códigos
    return _pagina("No encontramos esa encuesta", [
        "Revisa que el código esté completo. Si lo copiaste de un mensaje, ábrelo desde el enlace original.",
        "Si sigue sin funcionar, contacta a tu asesor de Centauro ADS."], 404, _FORM_CODIGO)


def _sin_servicio(estado: int = 503) -> Response:
    return _pagina("Encuestas no disponibles", ["No pudimos abrir la encuesta en este momento.",
                                                "Inténtalo de nuevo en unos minutos."], estado)


_AVISOS_410 = {
    "respondida": ("Esta encuesta ya fue respondida", ["Gracias: la respuesta de este enlace ya quedó registrada.",
                                                        "Si crees que es un error, contacta a tu asesor de Centauro ADS."]),
    "caducada": ("Esta encuesta caducó", ["El enlace ya no está vigente.",
                                          "Si todavía quieres darnos tu opinión, pídele uno nuevo a tu asesor de "
                                          "Centauro ADS."]),
}

_FORM_CODIGO = """<form class="codigo" method="post" action="/e">
<label for="codigo">Código de la encuesta</label>
<input id="codigo" name="codigo" required autocomplete="off" autocapitalize="characters" spellcheck="false"
       placeholder="K7P2-9XQM-4TRE-B8NW-H3CD-6VJA-PZ" maxlength="40">
<button type="submit" class="principal">Abrir encuesta</button></form>"""


def _limitada(request: Request, limite: robots.Rafagas) -> bool:
    return limite.es_rafaga(direccion(request))


def _hub(ruta: str, codigo: str, extra: Optional[dict] = None) -> tuple[int, dict]:
    """(estado, datos) del Hub; 503 si no está configurado y 502 si no responde o la llave no sirve."""
    try:
        estado, datos = hub_encuestas.llamar_formulario(ruta, {"codigo": codigo, **(extra or {})})
    except hub_encuestas.HubSinConfigurar:
        return 503, {}
    except (OSError, ValueError):
        return 502, {}
    if estado in (401, 403) or estado >= 500 or 300 <= estado < 400:
        return 502, {}
    return estado, datos if isinstance(datos, dict) else {}


class CuerpoGrande(Exception):
    pass


async def leer_cuerpo(request: Request, maximo: int = MAX_CUERPO) -> bytes:
    """Lee el cuerpo sin pasar de `maximo`: mira Content-Length antes y corta el stream en cuanto lo pasa (también
    sin Content-Length, con envío por trozos). Lanza CuerpoGrande."""
    declarado = request.headers.get("content-length", "")
    if declarado.isdigit() and int(declarado) > maximo:
        raise CuerpoGrande
    partes, total = [], 0
    async for trozo in request.stream():
        total += len(trozo)
        if total > maximo:
            raise CuerpoGrande
        partes.append(trozo)
    return b"".join(partes)


def _grande(json_: bool = True) -> Response:
    if json_:
        return _privada(JSONResponse(status_code=413, content={"detail": "demasiado_grande"}))
    return _pagina("Demasiados datos", ["La petición es demasiado grande."], 413)


async def _formulario_codificado(request: Request) -> dict:
    datos = await leer_cuerpo(request)
    return {k: v[0] for k, v in parse_qs(datos.decode("utf-8", "replace")).items()}


# --- Rutas ------------------------------------------------------------------------------------------

@router.get("/e")
def teclear(request: Request):
    if _limitada(request, LIMITE_ABRIR):
        return _demasiadas()
    return _pagina("Responde tu encuesta", ["Escribe el código que recibiste. Da igual si usas mayúsculas, "
                                            "minúsculas o guiones."], extra=_FORM_CODIGO)


@router.post("/e")
async def teclear_enviar(request: Request):
    if _limitada(request, LIMITE_ABRIR):
        return _demasiadas()
    try:
        codigo = normalizar((await _formulario_codificado(request)).get("codigo", ""))
    except CuerpoGrande:
        return _grande(json_=False)
    if codigo is None:
        return _pagina("Revisa el código", ["Ese código no tiene la forma correcta: son 26 letras y números, "
                                            "en grupos de 4."], 400, _FORM_CODIGO)
    return _privada(RedirectResponse(url="/e/" + codigo, status_code=303))


@router.get("/e/{tecleado}")
def abrir(tecleado: str, request: Request):
    if _limitada(request, LIMITE_ABRIR):
        return _demasiadas()
    codigo = normalizar(tecleado)
    if codigo is None:
        return _no_encontrada(request)
    estado, datos = _hub("/v1/encuestas/abrir", codigo)
    if estado == 404:
        return _no_encontrada(request)
    if estado == 410:
        titulo, parrafos = _AVISOS_410.get(datos.get("motivo"), _AVISOS_410["caducada"])
        return _pagina(titulo, parrafos, 410)
    if estado != 200:
        return _sin_servicio(estado if estado in (502, 503) else 502)
    pagina = {"codigo": codigo, "encuesta": datos, "sitio_turnstile": os.environ.get("TURNSTILE_SITE_KEY", "").strip()}
    # JSON dentro de <script type="application/json">: sin «<», «>» ni «&» literales no puede cerrar la etiqueta.
    seguro = json.dumps(pagina, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    with open(_FORMULARIO, encoding="utf-8") as f:
        return _privada(HTMLResponse(f.read().replace("<!--DATOS-->", seguro)))


@router.post("/e/{tecleado}")
async def enviar(tecleado: str, request: Request):
    if _limitada(request, LIMITE_ENVIAR):
        return _demasiadas(json_=True)
    codigo = normalizar(tecleado)
    if not request.headers.get("content-type", "").lower().startswith("application/json"):
        return _privada(JSONResponse(status_code=415, content={"detail": "Se espera JSON"}))
    try:
        datos = await leer_cuerpo(request)
    except CuerpoGrande:
        return _grande()
    try:
        cuerpo = json.loads(datos)
    except ValueError:
        cuerpo = None
    if codigo is None or not isinstance(cuerpo, dict) or not isinstance(cuerpo.get("items"), list):
        return _privada(JSONResponse(status_code=400, content={"detail": "envio_invalido"}))
    try:
        valido = await run_in_threadpool(verificar_turnstile, str(cuerpo.get("turnstile") or ""),
                                         direccion(request))
    except TurnstileSinConfigurar:
        return _privada(JSONResponse(status_code=503, content={"detail": "verificacion_no_disponible"}))
    if not valido:
        return _privada(JSONResponse(status_code=403, content={"detail": "verificacion_fallida"}))
    estado, respuesta = await run_in_threadpool(
        _hub, "/v1/encuestas/enviar", codigo, {"items": cuerpo["items"], "iniciada_en": cuerpo.get("iniciada_en")})
    if estado == 404:
        LIMITE_ABRIR.es_rafaga(direccion(request))
    if estado == 201:
        respuesta = {"ok": True}
    elif estado != 422:
        respuesta = {"detail": {409: "respondida", 410: "caducada", 404: "no_encontrada"}.get(estado, "no_disponible")}
    return _privada(JSONResponse(status_code=estado, content=respuesta))


@router.get("/e/{tecleado}/baja")
def baja_pregunta(tecleado: str, request: Request):
    if _limitada(request, LIMITE_ABRIR):
        return _demasiadas()
    if normalizar(tecleado) is None:
        return _no_encontrada(request)
    boton = '<form method="post"><button type="submit" class="principal">Sí, no quiero recibir más</button></form>'
    return _pagina("¿Dejar de recibir encuestas de Centauro?", [
        "Si confirmas, no te enviaremos más encuestas sobre los servicios que tienes con nosotros."], extra=boton)


@router.post("/e/{tecleado}/baja")
async def baja(tecleado: str, request: Request):
    """RFC 8058: el cliente de correo lo llama con un clic (List-Unsubscribe=One-Click). Sin Turnstile. El cuerpo no
    se usa, pero se lee con tope para no aceptar envíos sin fin."""
    if _limitada(request, LIMITE_ABRIR):
        return _demasiadas()
    try:
        await leer_cuerpo(request)
    except CuerpoGrande:
        return _grande(json_=False)
    codigo = normalizar(tecleado)
    if codigo is None:
        return _no_encontrada(request)
    estado, _ = await run_in_threadpool(_hub, "/v1/encuestas/baja", codigo)
    if estado == 404:
        return _no_encontrada(request)
    if estado != 200:
        return _sin_servicio(estado if estado in (502, 503) else 502)
    return _pagina("Listo", ["No te enviaremos más encuestas de Centauro ADS.",
                             "Si cambias de opinión, avísale a tu asesor."])
