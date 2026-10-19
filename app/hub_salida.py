"""
Cola de avisos hacia el Leads Hub (spec 002, T065; contratos H1 y H8).

Cada clic se encola en la misma transacción en que se guarda (id_en_canal único: nunca dos veces). Un hilo,
solo si HUB_URL y HUB_TOKEN_ACORTADOR están definidos, envía lo pendiente cada minuto y manda el latido con el
tamaño de la cola y las fallas de escritura. El Hub deduplica: reenviar es seguro.
"""

import json
import logging
import os
import threading
import urllib.request
from datetime import datetime, timezone

from . import models

log = logging.getLogger("centaurads.hub")
INTERVALO = 60


def encolar(db, sobre: dict) -> None:
    db.add(models.HubSalida(tipo=sobre["tipo"], id_en_canal=sobre["id_en_canal"],
                            carga=json.dumps(sobre, ensure_ascii=False)))


def sobre(fila) -> dict:
    return json.loads(fila.carga)


def _configuracion():
    base, token = os.environ.get("HUB_URL", "").strip(), os.environ.get("HUB_TOKEN_ACORTADOR", "").strip()
    if not base or not token:
        return None
    from .hub_revision import _url_aceptable

    return (base.rstrip("/"), token) if _url_aceptable(base) else None


def _enviar_http(ruta: str, cuerpo: dict) -> None:
    conf = _configuracion()
    if conf is None:
        raise OSError("Hub sin configurar")
    peticion = urllib.request.Request(conf[0] + ruta, data=json.dumps(cuerpo).encode(), method="POST", headers={
        "Authorization": "Bearer " + conf[1], "Content-Type": "application/json"})
    with urllib.request.urlopen(peticion, timeout=5):
        pass


def enviar_pendientes(sesiones, enviar=None, lote: int = 100) -> int:
    enviar = enviar or _enviar_http
    db = sesiones()
    try:
        filas = (db.query(models.HubSalida).filter(models.HubSalida.enviado_en.is_(None))
                 .order_by(models.HubSalida.id).limit(lote).all())
        enviados = 0
        for fila in filas:
            try:
                enviar("/v1/eventos", sobre(fila))
                fila.enviado_en = datetime.now(timezone.utc)
                enviados += 1
            except Exception as e:  # noqa: BLE001 - se reintenta en la próxima vuelta
                fila.intentos = (fila.intentos or 0) + 1
                log.warning("aviso al Hub pendiente (%s)", type(e).__name__)
        db.commit()
        return enviados
    finally:
        db.close()


def latido(sesiones, enviar=None) -> None:
    from .redirect_clics import fallas_escritura

    enviar = enviar or _enviar_http
    db = sesiones()
    try:
        pendientes = db.query(models.HubSalida).filter(models.HubSalida.enviado_en.is_(None)).count()
    finally:
        db.close()
    enviar("/v1/latidos/acortador", {"cola_pendiente": pendientes, "fallas_escritura_24h": fallas_escritura()})


def iniciar_si_configurado(sesiones) -> threading.Thread | None:
    if _configuracion() is None:
        return None

    def bucle():
        parar = threading.Event()
        while not parar.wait(INTERVALO):
            try:
                enviar_pendientes(sesiones)
                latido(sesiones)
            except Exception as e:  # noqa: BLE001 - el hilo no muere por una caída del Hub
                log.error("envío al Hub: %s", type(e).__name__)

    hilo = threading.Thread(target=bucle, name="hub-salida", daemon=True)
    hilo.start()
    return hilo
