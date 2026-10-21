"""
Cliente del panel hacia el Leads Hub para encuestas (spec 007, T017; contrato E1).

Mismo patrón que la revisión de uniones (`hub_revision.py`), con lo que E1 añade:
- Servidor a servidor con HUB_URL + HUB_TOKEN_PANEL; sin ellas, 503.
- La identidad viaja en X-Usuario (correo de la SESIÓN) y X-Rol (admin | comercial): el Hub aplica los permisos.
- Todo POST lleva Idempotency-Key, la que generó el formulario al abrirse; se reenvía tal cual.
- Sin seguir redirecciones (copiarían el token a otro destino) y con tiempo límite corto.
- Nada de los cuerpos va a los logs: llevan nombres, correos y teléfonos.
"""

import json
import os
import urllib.error
import urllib.request
from typing import Optional

from fastapi.responses import JSONResponse

from .hub_revision import HubSinConfigurar, _sin_cache, _url_aceptable
from .hub_salida import _ABRIR  # abre sin seguir redirecciones

TIEMPO_LIMITE = 5


def llamar(metodo: str, ruta: str, quien: tuple[str, str], cuerpo: Optional[dict] = None,
           clave: Optional[str] = None) -> tuple[int, dict]:
    """Llama al Hub como (correo, rol) y devuelve (estado, json). Lanza HubSinConfigurar u OSError."""
    base, token = os.environ.get("HUB_URL", "").strip(), os.environ.get("HUB_TOKEN_PANEL", "").strip()
    if not base or not token or not _url_aceptable(base):
        raise HubSinConfigurar
    if metodo == "POST" and not clave:
        raise ValueError("todo POST al Hub lleva Idempotency-Key")
    cabeceras = {"Authorization": "Bearer " + token, "Content-Type": "application/json",
                 "X-Usuario": quien[0], "X-Rol": quien[1]}
    if clave:
        cabeceras["Idempotency-Key"] = clave
    datos = None if cuerpo is None else json.dumps(cuerpo).encode()
    peticion = urllib.request.Request(base.rstrip("/") + ruta, data=datos, method=metodo, headers=cabeceras)
    try:
        with _ABRIR(peticion, timeout=TIEMPO_LIMITE) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {"detail": "respuesta no válida del Hub"}


def reenviar(metodo: str, ruta: str, quien: tuple[str, str], cuerpo: Optional[dict] = None,
             clave: Optional[str] = None) -> JSONResponse:
    """La respuesta del Hub para el navegador, sin caché. Los fallos propios del enlace con el Hub son 502/503."""
    try:
        estado, datos = llamar(metodo, ruta, quien, cuerpo, clave)
    except HubSinConfigurar:
        return _sin_cache(JSONResponse(status_code=503, content={"detail": "El Hub no está configurado en este panel"}))
    except (OSError, ValueError):
        return _sin_cache(JSONResponse(status_code=502, content={"detail": "No se pudo hablar con el Hub"}))
    if estado == 401:  # la llave del panel ante el Hub está mal: no es la sesión de quien mira
        return _sin_cache(JSONResponse(status_code=502, content={"detail": "El panel no tiene acceso al Hub"}))
    if 300 <= estado < 400:  # redirección no seguida
        return _sin_cache(JSONResponse(status_code=502, content={"detail": "No se pudo hablar con el Hub"}))
    return _sin_cache(JSONResponse(status_code=estado, content=datos))
