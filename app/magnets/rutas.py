"""
Rutas del motor de lead magnets (spec 002, US5, T075/T080/T110; contratos A3, A4 y A5).

Públicas (sin sesión): `/m/{slug_fijo}` sirve la última versión aprobada (web o `?formato=tarjeta`), registra la
vista y la avisa al Hub; `/c/{token}` sirve una cotización congelada. Ambas con límite de 60 peticiones por minuto
por IP y la misma página neutra ante cualquier cosa que no exista (no revelan qué tokens existen).

Panel: crear versiones y emitir cotizaciones (cualquier sesión del equipo); aprobar o rechazar y ver el estado
(solo administradores: el dueño es el aprobador, principio VII). Quien firma sale de la sesión.
"""

import json
import logging
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import hub_salida, models, redirect_clics, robots
from ..auth.dependencias import solo_admin, usuario_actual, usuario_actual_opcional
from ..database import get_db
from . import aprobacion, motor, tarjeta
from .modelos import Aprobacion, Bloque, BloqueVersion, Cotizacion, Material, MaterialVersion, VistaMaterial

log = logging.getLogger("centaurads.magnets")
router = APIRouter()
PANTALLA = "/panel/magnets"
# Dirección pública fija: el enlace de la tarjeta y las imágenes del correo no dependen del Host que mande quien llama.
URL_PUBLICA = (os.getenv("URL_PUBLICA", "").strip() or "https://links.centauroads.com").rstrip("/")
LIMITE = robots.Rafagas(limite=60)
CARACAS = timezone(timedelta(hours=-4))
_TOKEN_COTIZACION = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
_PANEL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates", "magnets",
                      "panel.html")


def _sin_cache(respuesta):
    respuesta.headers["Cache-Control"] = "no-store"
    respuesta.headers["X-Robots-Tag"] = "noindex"
    respuesta.headers["Referrer-Policy"] = "no-referrer"  # /c/{token} lleva el token en la ruta
    return respuesta


def solo_json(request: Request) -> None:
    """Contra CSRF desde otro subdominio: un POST sin Content-Type JSON es una petición «simple» que el navegador
    envía con la cookie sin preguntar; con JSON exige preflight y el CORS lo corta. El panel siempre lo envía."""
    if not request.headers.get("content-type", "").lower().startswith("application/json"):
        raise HTTPException(status_code=415, detail="Se espera Content-Type: application/json")


def _neutra(estado: int = 404):
    return _sin_cache(HTMLResponse(redirect_clics.PAGINA_NEUTRA, status_code=estado))


def _utc(momento: datetime) -> datetime:
    return momento.replace(tzinfo=timezone.utc) if momento.tzinfo is None else momento  # SQLite devuelve sin zona


def _con_errores(funcion):
    try:
        return funcion()
    except aprobacion.ControlFallido as e:
        return JSONResponse(status_code=422, content={"reglas_incumplidas": e.reglas})
    except aprobacion.Rechazo as e:
        return JSONResponse(status_code=e.codigo, content={"detail": e.detalle})
    except IntegrityError:
        return JSONResponse(status_code=409, content={"detail": "Otro cambio se guardó a la vez; recarga e inténtalo de nuevo"})


# --- Públicas ------------------------------------------------------------------------------------

@lru_cache(maxsize=32)
def _png(version_id: int, titulo: str, bloques_json: str, enlace: str) -> bytes:
    return tarjeta.generar(titulo, json.loads(bloques_json), enlace)


def _registrar_vista(db, request, material, version, formato) -> None:
    """La página sale aunque esto falle: se registra el tipo de error y sigue."""
    try:
        ua = request.headers.get("user-agent", "")
        token = request.query_params.get("c")
        vista = VistaMaterial(material_version_id=version.id, formato=formato, es_robot=robots.es_robot(ua),
                              contacto_token=token if redirect_clics.token_valido(token) else None)
        db.add(vista)
        db.flush()
        if hub_salida.configurado():
            hub_salida.encolar(db, {
                "canal": "acortador", "id_en_canal": f"vista:{vista.id}", "tipo": "material.visto",
                "ocurrido_en": _utc(vista.vista_en).isoformat(),
                "identificadores": [{"tipo": "contact_token", "valor": vista.contacto_token}] if vista.contacto_token else [],
                "datos": {"material": material.clave, "version": version.version, "formato": formato,
                          "es_robot": vista.es_robot},
                "red": {"ip": redirect_clics.ip_de(request), "user_agent": ua[:1000]},
            })
        db.commit()
    except Exception as e:  # noqa: BLE001
        db.rollback()
        log.error("no se pudo registrar la vista de %s: %s", material.clave, type(e).__name__)


@router.get("/m/{slug}")
def material_publico(slug: str, request: Request, formato: str = "web", db: Session = Depends(get_db)):
    if LIMITE.es_rafaga(("m", redirect_clics.ip_de(request))):
        return _neutra(429)
    material = db.query(Material).filter(Material.slug_fijo == slug).first()
    publicada = motor.ultima(db, material, solo_aprobada=True) if material else None
    if publicada is None:
        return _neutra()
    datos = motor.bloques_de(db, publicada.composicion)
    formato = "tarjeta" if formato == "tarjeta" else "web"
    _registrar_vista(db, request, material, publicada, formato)
    if formato == "tarjeta":
        enlace = URL_PUBLICA.split("://", 1)[-1] + f"/m/{slug}"
        png = _png(publicada.id, material.titulo, json.dumps(datos, ensure_ascii=False), enlace)
        return _sin_cache(Response(png, media_type="image/png"))
    return _sin_cache(HTMLResponse(motor.render(material.titulo, datos)))


@router.get("/c/{token}")
def cotizacion_publica(token: str, request: Request, db: Session = Depends(get_db)):
    if LIMITE.es_rafaga(("c", redirect_clics.ip_de(request))):
        return _neutra(429)
    cot = db.query(Cotizacion).filter(Cotizacion.token == token).first() if _TOKEN_COTIZACION.fullmatch(token) else None
    if cot is None:
        return _neutra()
    hasta = _utc(cot.vigente_hasta)
    c = cot.contenido_congelado
    return _sin_cache(HTMLResponse(motor.render(c["titulo"], c["bloques"], cotizacion={
        "vigente_hasta": hasta.astimezone(CARACAS).strftime("%d/%m/%Y"),
        "vencida": hasta < datetime.now(timezone.utc)})))


# --- Panel ---------------------------------------------------------------------------------------

class NuevaVersion(BaseModel):
    contenido: dict


class NuevaCotizacion(BaseModel):
    contacto_token: Optional[str] = None
    vigente_hasta: date


@router.post("/api/magnets/bloques/{clave}/versiones", status_code=201, dependencies=[Depends(solo_json)])
def crear_version(clave: str, cuerpo: NuevaVersion, db: Session = Depends(get_db),
                  quien: models.PanelUser = Depends(usuario_actual)):
    def hacer():
        v = aprobacion.crear_version(db, clave, cuerpo.contenido, quien.email)
        db.commit()
        return JSONResponse(status_code=201, content={"id": v.id, "version": v.version, "estado": v.estado})
    return _con_errores(hacer)


@router.get("/api/magnets/versiones/{version_id}/control")
def ver_control(version_id: int, db: Session = Depends(get_db), _: models.PanelUser = Depends(solo_admin)):
    v = db.get(BloqueVersion, version_id)
    if v is None:
        return JSONResponse(status_code=404, content={"detail": "Versión no encontrada"})
    reglas = aprobacion.control_de_bloque(db, v, db.get(Bloque, v.bloque_id))
    return _sin_cache(JSONResponse({"reglas_incumplidas": reglas}))


@router.post("/api/magnets/versiones/{version_id}/aprobar", dependencies=[Depends(solo_json)])
def aprobar(version_id: int, db: Session = Depends(get_db), quien: models.PanelUser = Depends(solo_admin)):
    def hacer():
        resultado = aprobacion.aprobar(db, version_id, quien.email)
        db.commit()
        return resultado
    respuesta = _con_errores(hacer)
    if isinstance(respuesta, JSONResponse):
        db.rollback()
    return respuesta


@router.post("/api/magnets/versiones/{version_id}/rechazar", dependencies=[Depends(solo_json)])
def rechazar(version_id: int, db: Session = Depends(get_db), quien: models.PanelUser = Depends(solo_admin)):
    def hacer():
        aprobacion.rechazar(db, version_id, quien.email)
        db.commit()
        return {"estado": "rechazada"}
    return _con_errores(hacer)


@router.post("/api/magnets/materiales/{clave}/cotizaciones", status_code=201, dependencies=[Depends(solo_json)])
def emitir(clave: str, cuerpo: NuevaCotizacion, db: Session = Depends(get_db),
           quien: models.PanelUser = Depends(usuario_actual)):
    if cuerpo.contacto_token is not None and not redirect_clics.token_valido(cuerpo.contacto_token):
        return JSONResponse(status_code=400, content={"detail": "El código de contacto no es válido"})

    def hacer():
        fin_del_dia = datetime.combine(cuerpo.vigente_hasta, time(23, 59, 59), CARACAS)
        cot = aprobacion.emitir_cotizacion(db, clave, cuerpo.contacto_token, fin_del_dia, quien.email)
        db.commit()
        return JSONResponse(status_code=201, content={"token": cot.token, "url": f"/c/{cot.token}"})
    return _con_errores(hacer)


def _material_por_clave(db, clave):
    return db.query(Material).filter(Material.clave == clave).first()


@router.get("/api/magnets/materiales/{clave}/vista-previa")
def vista_previa(clave: str, db: Session = Depends(get_db), _: models.PanelUser = Depends(solo_admin)):
    material = _material_por_clave(db, clave)
    ultima = motor.ultima(db, material) if material else None
    if ultima is None:
        return JSONResponse(status_code=404, content={"detail": "Material no encontrado"})
    aviso = "" if ultima.estado == "aprobada" else f"Vista previa · versión {ultima.version} en borrador, no publicada"
    return _sin_cache(HTMLResponse(motor.render(material.titulo, motor.bloques_de(db, ultima.composicion), aviso=aviso)))


@router.get("/api/magnets/materiales/{clave}/correo")
def correo(clave: str, request: Request, db: Session = Depends(get_db), _: models.PanelUser = Depends(usuario_actual)):
    """El material en formato de correo (imágenes con dirección completa), para el módulo de correos."""
    material = _material_por_clave(db, clave)
    publicada = motor.ultima(db, material, solo_aprobada=True) if material else None
    if publicada is None:
        return JSONResponse(status_code=404, content={"detail": "Sin versión aprobada"})
    html = motor.render(material.titulo, motor.bloques_de(db, publicada.composicion), base=URL_PUBLICA, correo=True)
    return _sin_cache(HTMLResponse(html))


@router.get("/api/magnets")
def estado(db: Session = Depends(get_db), _: models.PanelUser = Depends(solo_admin)):
    aprobadas = {(a.objeto, a.objeto_id): (a.aprobado_por, _utc(a.aprobado_en).isoformat())
                 for a in db.query(Aprobacion).all()}
    bloques = []
    for b in db.query(Bloque).order_by(Bloque.clave).all():
        versiones = (db.query(BloqueVersion).filter(BloqueVersion.bloque_id == b.id)
                     .order_by(BloqueVersion.version.desc()).limit(10).all())
        bloques.append({"clave": b.clave, "tipo": b.tipo, "versiones": [
            {"id": v.id, "version": v.version, "estado": v.estado, "autor": v.autor, "contenido": v.contenido,
             "decision": aprobadas.get(("bloque_version", v.id))} for v in versiones]})
    materiales = []
    for m in db.query(Material).order_by(Material.id).all():
        versiones = (db.query(MaterialVersion).filter(MaterialVersion.material_id == m.id)
                     .order_by(MaterialVersion.version.desc()).limit(10).all())
        materiales.append({"clave": m.clave, "titulo": m.titulo, "slug_fijo": m.slug_fijo, "versiones": [
            {"version": v.version, "estado": v.estado, "motivo": v.motivo,
             "bloques": [f"{d['clave']} v{d['version']} ({d['estado']})" for d in motor.bloques_de(db, v.composicion)]}
            for v in versiones]})
    return _sin_cache(JSONResponse({"bloques": bloques, "materiales": materiales}))


@router.get(PANTALLA)
def pantalla(usuario: Optional[models.PanelUser] = Depends(usuario_actual_opcional)):
    if usuario is None:
        return _sin_cache(RedirectResponse(url="/panel/entrar?destino=" + quote(PANTALLA, safe=""), status_code=307))
    if usuario.rol != "admin":
        return _sin_cache(HTMLResponse("<!DOCTYPE html><title>Sin acceso</title><p>Los lead magnets se aprueban "
                                       "solo con rol de administrador.</p>", status_code=403))
    with open(_PANEL, encoding="utf-8") as f:
        return _sin_cache(HTMLResponse(f.read()))
