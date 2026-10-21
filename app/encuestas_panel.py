"""
Panel de encuestas: contratos, etapa inicial y ficha de Instagram (spec 007, US1; T028/T029; contrato E1).

El panel es la cara del Hub y no decide nada: el Hub registra, valida y aplica los permisos por rol. Reglas de aquí:
- Solo entra quien tiene sesión, con rol admin o comercial; la identidad que recibe el Hub sale de la SESIÓN.
- Los POST solo aceptan JSON (regla anti-CSRF del panel) y traen la Idempotency-Key que el formulario generó al
  abrirse; se valida que sea un UUID y se reenvía tal cual. Del cuerpo solo viaja lo que define E1.
- Las páginas (templates/encuestas/*.html) escriben los datos como TEXTO (textContent): los teclea gente.
- La llamada al Hub bloquea (urllib): desde una ruta async va al pool de hilos, nunca en el bucle de eventos.
- Respuestas: inicio y ficha IG como en US1; una entrega solo como respuesta asistida atada a su invitación (FR-017).
"""

import json
import os
import uuid
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import hub_encuestas, models
from .auth.dependencias import usuario_actual, usuario_actual_opcional
from .encuestas_publicas import CuerpoGrande, leer_cuerpo
from .hub_revision import _sin_cache
from .magnets.rutas import solo_json

router = APIRouter()
PANTALLA = "/panel/contratos"
ROLES = ("admin", "comercial")
_PLANTILLAS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "encuestas")
CAMPOS_CONTRATO = ("empresa", "responsable", "tipo", "inicio", "fin", "servicios", "consentimiento_servicio",
                   "contrato_anterior_id", "kommo_lead_id")
CAMPOS_RESPUESTA = ("contrato_id", "etapa", "encuesta_id", "items", "reemplaza_a", "asistida", "invitacion_id")
ETAPAS = ("inicio", "ficha_ig")
ENTREGAS = ("entrega_b1", "entrega_b2", "entrega_b3")
MAX_CUERPO = 64 * 1024
CAMPOS_HITO = ("tipo", "ocurrido_en")
HITOS = ("arte_aprobado", "salida_al_aire")


def vendedor(usuario: models.PanelUser = Depends(usuario_actual)) -> tuple[str, str]:
    """(correo, rol) de la sesión, que es lo único que el Hub recibe como identidad."""
    if usuario.rol not in ROLES:
        raise HTTPException(status_code=403, detail="Tu rol no tiene acceso a los contratos")
    return usuario.email, usuario.rol


async def _cuerpo_y_clave(request: Request, campos: tuple[str, ...]) -> tuple[dict, str]:
    solo_json(request)
    clave = request.headers.get("idempotency-key", "")
    try:
        uuid.UUID(clave)
    except ValueError:
        raise HTTPException(status_code=400, detail="Falta la Idempotency-Key del formulario (UUID)")
    try:
        datos = await leer_cuerpo(request, MAX_CUERPO)
    except CuerpoGrande:
        raise HTTPException(status_code=413, detail="El formulario es demasiado grande")
    try:
        cuerpo = json.loads(datos)
    except ValueError:
        cuerpo = None
    if not isinstance(cuerpo, dict):
        raise HTTPException(status_code=400, detail="Se espera un objeto JSON")
    return {k: cuerpo[k] for k in campos if k in cuerpo}, clave


async def _reenviar(*args):
    return await run_in_threadpool(hub_encuestas.reenviar, *args)


def _respuesta_admitida(cuerpo: dict) -> dict:
    """Inicio y ficha IG, sin marca de asistida; una entrega, solo asistida y con su invitación (FR-017)."""
    etapa = cuerpo.get("etapa")
    if etapa in ETAPAS:
        return {k: v for k, v in cuerpo.items() if k not in ("asistida", "invitacion_id")}
    if etapa in ENTREGAS and cuerpo.get("asistida") is True and type(cuerpo.get("invitacion_id")) is int:
        return cuerpo
    raise HTTPException(status_code=400, detail="Desde el panel se llenan la etapa inicial, la ficha IG y la "
                                                "entrega asistida de una invitación")


# --- API ------------------------------------------------------------------------------------------

@router.get("/api/panel/encuestas/catalogo")
def catalogo(quien: tuple[str, str] = Depends(vendedor)):
    return hub_encuestas.reenviar("GET", "/v1/encuestas/catalogo", quien)


@router.get("/api/panel/contratos")
def contratos_activos(incompletos: int = 1, quien: tuple[str, str] = Depends(vendedor)):
    """Por defecto, los que faltan por completar (US1); con incompletos=0, todos los activos (hitos de US2)."""
    ruta = "/v1/contratos?estado=activo" + ("&incompletos=1" if incompletos else "")
    return hub_encuestas.reenviar("GET", ruta, quien)


@router.post("/api/panel/contratos")
async def registrar_contrato(request: Request, quien: tuple[str, str] = Depends(vendedor)):
    cuerpo, clave = await _cuerpo_y_clave(request, CAMPOS_CONTRATO)
    return await _reenviar("POST", "/v1/contratos", quien, cuerpo, clave)


@router.get("/api/panel/contratos/{contrato_id}/encuesta/{etapa}")
def encuesta(contrato_id: int, etapa: str, quien: tuple[str, str] = Depends(vendedor)):
    if etapa not in ETAPAS:
        return _sin_cache(JSONResponse(status_code=404, content={"detail": "Etapa no disponible en el panel"}))
    return hub_encuestas.reenviar("GET", f"/v1/contratos/{contrato_id}/encuesta/{etapa}", quien)


@router.post("/api/panel/respuestas")
async def guardar_respuesta(request: Request, quien: tuple[str, str] = Depends(vendedor)):
    cuerpo, clave = await _cuerpo_y_clave(request, CAMPOS_RESPUESTA)
    return await _reenviar("POST", "/v1/respuestas/panel", quien, _respuesta_admitida(cuerpo), clave)


# --- Pantallas ------------------------------------------------------------------------------------

def _pagina(usuario: Optional[models.PanelUser], destino: str, plantilla: str):
    if usuario is None:
        respuesta = RedirectResponse(url="/panel/entrar?destino=" + quote(destino, safe=""), status_code=307)
    elif usuario.rol not in ROLES:
        respuesta = HTMLResponse("<!DOCTYPE html><title>Sin acceso</title><p>Tu rol no tiene acceso a los "
                                 "contratos.</p>", status_code=403)
    else:
        with open(os.path.join(_PLANTILLAS, plantilla), encoding="utf-8") as f:
            respuesta = HTMLResponse(f.read())
    return _sin_cache(respuesta)


@router.get(PANTALLA)
def pantalla_contratos(usuario: Optional[models.PanelUser] = Depends(usuario_actual_opcional)):
    return _pagina(usuario, PANTALLA, "contratos.html")


@router.get(PANTALLA + "/{contrato_id}/{etapa}")
def pantalla_llenar(contrato_id: int, etapa: str,
                    usuario: Optional[models.PanelUser] = Depends(usuario_actual_opcional)):
    if etapa not in ETAPAS:
        return _sin_cache(HTMLResponse("<!DOCTYPE html><title>No encontrada</title><p>Esa etapa no se llena "
                                       "desde el panel.</p>", status_code=404))
    return _pagina(usuario, f"{PANTALLA}/{contrato_id}/{etapa}", "llenar.html")


# --- US2: hitos e invitaciones (T042) -------------------------------------------------------------

@router.post("/api/panel/contratos/{contrato_id}/hitos")
async def marcar_hito(contrato_id: int, request: Request, quien: tuple[str, str] = Depends(vendedor)):
    cuerpo, clave = await _cuerpo_y_clave(request, CAMPOS_HITO)
    if cuerpo.get("tipo") not in HITOS:
        raise HTTPException(status_code=400, detail="El hito es «arte_aprobado» o «salida_al_aire»")
    return await _reenviar("POST", f"/v1/contratos/{contrato_id}/hitos", quien, cuerpo, clave)


@router.post("/api/panel/invitaciones/{invitacion_id}/codigo-nuevo")
async def recordatorio(invitacion_id: int, request: Request, quien: tuple[str, str] = Depends(vendedor)):
    _, clave = await _cuerpo_y_clave(request, ())
    return await _reenviar("POST", f"/v1/invitaciones/{invitacion_id}/codigo-nuevo", quien, {}, clave)


@router.get("/api/panel/invitaciones/{invitacion_id}/encuesta")
def encuesta_de_invitacion(invitacion_id: int, quien: tuple[str, str] = Depends(vendedor)):
    """Para la respuesta asistida de una entrega (FR-017): la encuesta congelada de esa invitación."""
    return hub_encuestas.reenviar("GET", f"/v1/invitaciones/{invitacion_id}/encuesta", quien)


@router.get(PANTALLA + "/{contrato_id}/invitaciones/{invitacion_id}")
def pantalla_asistida(contrato_id: int, invitacion_id: int,
                      usuario: Optional[models.PanelUser] = Depends(usuario_actual_opcional)):
    return _pagina(usuario, f"{PANTALLA}/{contrato_id}/invitaciones/{invitacion_id}", "llenar.html")
