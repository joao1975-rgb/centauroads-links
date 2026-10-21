"""
Panel de encuestas: contratos, etapa inicial y ficha de Instagram (spec 007, US1; T028/T029; contrato E1).

El panel es la cara del Hub y no decide nada: el Hub registra, valida y aplica los permisos por rol. Reglas de aquí:
- Solo entra quien tiene sesión, con rol admin o comercial; la identidad que recibe el Hub sale de la SESIÓN.
- Los POST solo aceptan JSON (regla anti-CSRF del panel) y traen la Idempotency-Key que el formulario generó al
  abrirse; se valida que sea un UUID y se reenvía tal cual. Del cuerpo solo viaja lo que define E1.
- Las páginas (templates/encuestas/*.html) escriben los datos como TEXTO (textContent): los teclea gente.
"""

import json
import os
import uuid
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from . import hub_encuestas, models
from .auth.dependencias import usuario_actual, usuario_actual_opcional
from .hub_revision import _sin_cache
from .magnets.rutas import solo_json

router = APIRouter()
PANTALLA = "/panel/contratos"
ROLES = ("admin", "comercial")
_PLANTILLAS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "encuestas")
CAMPOS_CONTRATO = ("empresa", "responsable", "tipo", "inicio", "fin", "servicios", "consentimiento_servicio",
                   "contrato_anterior_id", "kommo_lead_id")
# Sin `asistida`: el panel solo llena la etapa inicial y la ficha IG; la entrega asistida no entra por aquí.
CAMPOS_RESPUESTA = ("contrato_id", "etapa", "encuesta_id", "items", "reemplaza_a")
ETAPAS = ("inicio", "ficha_ig")
MAX_CUERPO = 64 * 1024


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
        demasiado = int(request.headers.get("content-length") or 0) > MAX_CUERPO
    except ValueError:
        demasiado = False
    datos = b"" if demasiado else await request.body()
    if demasiado or len(datos) > MAX_CUERPO:
        raise HTTPException(status_code=413, detail="El formulario es demasiado grande")
    try:
        cuerpo = json.loads(datos)
    except ValueError:
        cuerpo = None
    if not isinstance(cuerpo, dict):
        raise HTTPException(status_code=400, detail="Se espera un objeto JSON")
    return {k: cuerpo[k] for k in campos if k in cuerpo}, clave


# --- API ------------------------------------------------------------------------------------------

@router.get("/api/panel/encuestas/catalogo")
def catalogo(quien: tuple[str, str] = Depends(vendedor)):
    return hub_encuestas.reenviar("GET", "/v1/encuestas/catalogo", quien)


@router.get("/api/panel/contratos")
def contratos_incompletos(quien: tuple[str, str] = Depends(vendedor)):
    return hub_encuestas.reenviar("GET", "/v1/contratos?estado=activo&incompletos=1", quien)


@router.post("/api/panel/contratos")
async def registrar_contrato(request: Request, quien: tuple[str, str] = Depends(vendedor)):
    cuerpo, clave = await _cuerpo_y_clave(request, CAMPOS_CONTRATO)
    return hub_encuestas.reenviar("POST", "/v1/contratos", quien, cuerpo, clave)


@router.get("/api/panel/contratos/{contrato_id}/encuesta/{etapa}")
def encuesta(contrato_id: int, etapa: str, quien: tuple[str, str] = Depends(vendedor)):
    if etapa not in ETAPAS:
        return _sin_cache(JSONResponse(status_code=404, content={"detail": "Etapa no disponible en el panel"}))
    return hub_encuestas.reenviar("GET", f"/v1/contratos/{contrato_id}/encuesta/{etapa}", quien)


@router.post("/api/panel/respuestas")
async def guardar_respuesta(request: Request, quien: tuple[str, str] = Depends(vendedor)):
    cuerpo, clave = await _cuerpo_y_clave(request, CAMPOS_RESPUESTA)
    if cuerpo.get("etapa") not in ETAPAS:
        raise HTTPException(status_code=400, detail="Desde el panel solo se llenan la etapa inicial y la ficha IG")
    return hub_encuestas.reenviar("POST", "/v1/respuestas/panel", quien, cuerpo, clave)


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
