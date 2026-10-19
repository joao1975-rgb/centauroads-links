"""
Registro de clics fuera del camino del redirect (spec 002, FR-017/018).

El redirect resuelve el destino con una lectura y responde. Guardar el clic (con su versión, el código de
contacto y la marca de robot) y encolarlo hacia el Hub lo hace un único hilo escritor con una cola limitada: si
falla o la cola se llena, la persona ya llegó a su destino y la falla se cuenta (la ve el Hub en el latido).
"""

import ipaddress
import logging
import queue
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone

from sqlalchemy import update

from . import hub_salida, models, robots
from .auth.intentos import direccion
from .database import SessionLocal

log = logging.getLogger("centaurads.clics")
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_fallas = deque(maxlen=100_000)
_cola = queue.Queue(maxsize=5000)  # un único escritor: el redirect nunca compite por conexiones ni hilos
_candado = threading.Lock()
DIA = 86400

PAGINA_NEUTRA = """<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Centauro ADS</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0F0E13;color:#EEEDF2;
font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;text-align:center;padding:24px}
.marca{font-weight:800;letter-spacing:.2em;font-size:12px;color:#B98BCB;text-transform:uppercase}
h1{font-size:24px;margin:12px 0 6px}a{color:#F79131}</style></head><body><main>
<div class="marca">Centauro ADS</div><h1>Este enlace ya no está disponible</h1>
<p>Conoce nuestras pantallas en <a href="https://centauroads.com">centauroads.com</a></p>
<p style="color:#9A93A6;font-size:13px">Visibilidad que conecta · PHYGITAL DOOH + Digital</p></main></body></html>"""


def token_valido(valor) -> bool:
    """Solo códigos opacos (FR-021): nunca un correo, un teléfono ni texto libre."""
    return bool(valor) and bool(_TOKEN.fullmatch(str(valor)))  # fullmatch: «$» aceptaría un salto de línea final


def fallas_escritura() -> int:
    """Clics que no se pudieron guardar en las últimas 24 horas."""
    ahora = time.time()
    with _candado:
        while _fallas and ahora - _fallas[0] > DIA:
            _fallas.popleft()
        return len(_fallas)


def _falla() -> None:
    with _candado:
        _fallas.append(time.time())


def datos_del_clic(request, link_id: int) -> dict | None:
    """Nunca lanza: si algo falla al leer la petición, el clic se cuenta como falla y el redirect sigue."""
    try:
        return _datos(request, link_id)
    except Exception as e:  # noqa: BLE001
        log.error("no se pudieron leer los datos del clic: %s", type(e).__name__)
        _falla()
        return None


def ip_de(request) -> str:
    """La ÚLTIMA dirección de X-Forwarded-For (la añade nuestro proxy; las de delante las escribe quien llama y
    servirían para saltarse los límites), y solo si es una IP de verdad: nunca texto libre hacia el Hub."""
    try:
        return str(ipaddress.ip_address(direccion(request)))
    except ValueError:
        return request.client.host if request.client else "unknown"


def _datos(request, link_id: int) -> dict:
    ip = ip_de(request)
    ua = request.headers.get("user-agent", "")
    token = request.query_params.get("c")
    return {
        "ip": ip, "user_agent": ua, "referer": request.headers.get("referer", ""),
        "token": token if token_valido(token) else None,
        "es_robot": robots.es_robot(ua) or robots.RAFAGAS.es_rafaga((ip, link_id)),
        "cuando": datetime.now(timezone.utc),
    }


def _guardar(link_id: int, slug: str, version: int, datos: dict) -> None:
    db = SessionLocal()
    try:
        clic = models.Click(link_id=link_id, ip=datos["ip"], user_agent=datos["user_agent"], referer=datos["referer"],
                            contact_token=datos["token"], version=version, es_robot=datos["es_robot"],
                            clicked_at=datos["cuando"])
        db.add(clic)
        if not datos["es_robot"]:  # FR-019: los robots no cuentan en las métricas
            db.execute(update(models.Link).where(models.Link.id == link_id).values(
                click_count=models.Link.click_count + 1, last_clicked_at=datos["cuando"]))
        db.flush()
        if hub_salida.configurado():  # sin Hub no se acumula nada que nadie va a enviar
            hub_salida.encolar(db, {
                "canal": "acortador", "id_en_canal": f"clic:{clic.id}", "tipo": "clic",
                "ocurrido_en": datos["cuando"].isoformat(),
                "identificadores": [{"tipo": "contact_token", "valor": datos["token"]}] if datos["token"] else [],
                "datos": {"slug": slug, "version": version, "es_robot": bool(datos["es_robot"])},
                "red": {"ip": datos["ip"], "user_agent": datos["user_agent"][:1000]},
            })
        db.commit()
    finally:
        db.close()


def registrar(link_id: int, slug: str, version: int, datos: dict) -> None:
    try:
        _guardar(link_id, slug, version, datos)
    except Exception as e:  # noqa: BLE001 - la persona ya fue redirigida; se cuenta y se registra el tipo
        _falla()
        log.error("no se pudo guardar el clic de %s: %s", slug, type(e).__name__)


def encolar(link_id: int, slug: str, version: int, datos: dict | None) -> None:
    """Lo llama el redirect: no espera nunca. Si la cola está llena, el clic se descarta y se cuenta."""
    if datos is None:
        return
    try:
        _cola.put_nowait((link_id, slug, version, datos))
    except queue.Full:
        _falla()


def _escritor() -> None:
    while True:
        tarea = _cola.get()
        try:
            registrar(*tarea)
        finally:
            _cola.task_done()


def esperar_cola() -> None:
    """Para pruebas y apagado: espera a que se guarde lo encolado."""
    _cola.join()


threading.Thread(target=_escritor, name="escritor-clics", daemon=True).start()
