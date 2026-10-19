"""
Revisión de uniones del Leads Hub (spec 002, T043; contrato H4; research R12).

Una sola entrada para el dueño, que es el aprobador: el panel del acortador. Esta pantalla es la cara de
la API del Hub y no decide nada: el Hub une, separa y deshace. Reglas propias de aquí:
- Solo un administrador resuelve o deshace (los comerciales no ven la revisión).
- Quien firma la decisión sale de la SESIÓN, nunca de lo que mande el navegador.
- El Hub se llama de servidor a servidor con la llave del panel (HUB_URL + HUB_TOKEN_PANEL); sin ellas, 503.
- La página escribe nombres, correos y teléfonos como TEXTO (textContent): los teclea gente.
"""

import json
import os
import urllib.error
import urllib.request
from typing import Literal, Optional
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ValidationError

from . import models
from .auth.dependencias import solo_admin, usuario_actual_opcional

router = APIRouter()
PANTALLA = "/panel/revision"
TIEMPO_LIMITE = 5


class HubSinConfigurar(Exception):
    pass


def _url_aceptable(base: str) -> bool:
    """https siempre; http solo dentro de la red interna (nombre de servicio sin puntos o localhost)."""
    partes = urlsplit(base)
    if partes.scheme == "https":
        return bool(partes.hostname)
    host = partes.hostname or ""
    return partes.scheme == "http" and bool(host) and ("." not in host or host in ("127.0.0.1", "localhost"))


def llamar_hub(metodo: str, ruta: str, cuerpo: Optional[dict] = None) -> tuple[int, dict]:
    """Llama al Hub y devuelve (estado, json). Lanza HubSinConfigurar u OSError si no se puede."""
    base, token = os.environ.get("HUB_URL", "").strip(), os.environ.get("HUB_TOKEN_PANEL", "").strip()
    if not base or not token or not _url_aceptable(base):
        raise HubSinConfigurar
    datos = None if cuerpo is None else json.dumps(cuerpo).encode()
    peticion = urllib.request.Request(base.rstrip("/") + ruta, data=datos, method=metodo, headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(peticion, timeout=TIEMPO_LIMITE) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {"detail": "respuesta no válida del Hub"}


def _reenviar(metodo: str, ruta: str, cuerpo: Optional[dict] = None) -> JSONResponse:
    try:
        estado, datos = llamar_hub(metodo, ruta, cuerpo)
    except HubSinConfigurar:
        return _sin_cache(JSONResponse(status_code=503, content={"detail": "El Hub no está configurado en este panel"}))
    except (OSError, ValueError):
        return _sin_cache(JSONResponse(status_code=502, content={"detail": "No se pudo hablar con el Hub"}))
    if estado in (401, 403):  # la llave del panel ante el Hub está mal: no es la sesión de quien mira
        return _sin_cache(JSONResponse(status_code=502, content={"detail": "El panel no tiene acceso al Hub"}))
    return _sin_cache(JSONResponse(status_code=estado, content=datos))


def _sin_cache(respuesta):
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


class Decision(BaseModel):
    resolucion: Literal["unir", "separar"]


@router.get("/api/panel/revision/candidatos")
def candidatos(_: models.PanelUser = Depends(solo_admin)):
    return _reenviar("GET", "/v1/candidatos?estado=pendiente")


@router.post("/api/panel/revision/candidatos/{candidato_id}")
def resolver(candidato_id: int, cuerpo: dict, quien: models.PanelUser = Depends(solo_admin)):
    try:
        decision = Decision.model_validate({"resolucion": cuerpo.get("resolucion")})
    except ValidationError:
        return JSONResponse(status_code=400, content={"detail": "La resolución debe ser «unir» o «separar»"})
    return _reenviar("POST", f"/v1/candidatos/{candidato_id}/resolver",
                     {"resolucion": decision.resolucion, "usuario": quien.email})


@router.post("/api/panel/revision/uniones/{union_id}/deshacer")
def deshacer(union_id: int, quien: models.PanelUser = Depends(solo_admin)):
    return _reenviar("POST", f"/v1/uniones/{union_id}/deshacer", {"usuario": quien.email})


@router.get("/api/panel/revision/contactos/{contacto_id}/historia")
def historia(contacto_id: int, _: models.PanelUser = Depends(solo_admin)):
    return _reenviar("GET", f"/v1/contactos/{contacto_id}/historia")


@router.get(PANTALLA)
def pantalla(usuario: Optional[models.PanelUser] = Depends(usuario_actual_opcional)):
    if usuario is None:
        respuesta = RedirectResponse(url="/panel/entrar?destino=" + quote(PANTALLA, safe=""), status_code=307)
    elif usuario.rol != "admin":
        respuesta = HTMLResponse("<!DOCTYPE html><title>Sin acceso</title><p>La revisión de uniones es solo para "
                                 "administradores.</p>", status_code=403)
    else:
        respuesta = HTMLResponse(_PAGINA)
    respuesta.headers["Cache-Control"] = "no-store"
    return respuesta


_PAGINA = """<!DOCTYPE html>
<html lang="es"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Revisión de uniones · Centauro ADS</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin:0; background:#14111A; color:#EEEDF2;
         font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; }
  .caja { max-width:860px; margin:0 auto; padding:28px 16px 64px; }
  .marca { font-size:11px; font-weight:800; letter-spacing:.24em; text-transform:uppercase; color:#B98FC7; }
  h1 { font-size:28px; line-height:1.2; letter-spacing:-.02em; margin:14px 0 6px; }
  p.sub { color:#9A93A6; margin:0 0 28px; font-size:14px; }
  .tarjeta { border:1px solid #2E2838; border-radius:10px; padding:18px; margin:0 0 16px; background:#1A1622; }
  .motivo { font-size:12px; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:#F79131; }
  .lados { display:grid; grid-template-columns:1fr 1fr; gap:14px; margin:12px 0; }
  .lado { background:#14111A; border-radius:8px; padding:12px; font-size:14px; }
  .lado h3 { margin:0 0 6px; font-size:13px; color:#B98FC7; }
  .lado ul { margin:0; padding-left:18px; }
  .acciones { display:flex; gap:10px; flex-wrap:wrap; }
  button { font:inherit; font-weight:700; border:0; border-radius:8px; padding:9px 16px; cursor:pointer; }
  button.unir { background:#85439A; color:#fff; }
  button.separar { background:#2E2838; color:#EEEDF2; }
  button:focus-visible { outline:2px solid #F79131; outline-offset:2px; }
  button:disabled { opacity:.5; cursor:default; }
  .estado { color:#9A93A6; font-size:14px; }
  .error { color:#FF8A80; }
  @media (max-width:640px) { .lados { grid-template-columns:1fr; } }
</style></head>
<body><main class="caja">
  <div class="marca">Centauro ADS · Leads Hub</div>
  <h1>Revisión de uniones</h1>
  <p class="sub">Posibles duplicados que el sistema no unió solo. Une solo si estás seguro de que es la misma
     persona; cada decisión queda registrada con tu usuario y se puede deshacer.</p>
  <p id="estado" class="estado" role="status">Cargando…</p>
  <div id="lista"></div>
</main>
<script>
const MOTIVOS = { ref_code_en_disputa: 'Mismo código, distinto teléfono', email_generico: 'Mismo correo genérico' };
const $estado = document.getElementById('estado');
const $lista = document.getElementById('lista');

function el(tag, clase, texto) {
  const n = document.createElement(tag);
  if (clase) n.className = clase;
  if (texto !== undefined) n.textContent = texto;
  return n;
}

function lado(datos, titulo) {
  const caja = el('div', 'lado');
  caja.appendChild(el('h3', '', titulo + ' · contacto ' + datos.contacto_id));
  const ul = el('ul');
  for (const i of datos.identificadores) ul.appendChild(el('li', '', i.tipo + ': ' + i.valor));
  caja.appendChild(ul);
  return caja;
}

function avisoError(texto) {
  $estado.textContent = texto;
  $estado.className = 'estado error';
}

async function decidir(id, resolucion, botones) {
  botones.forEach((b) => { b.disabled = true; });
  let r;
  try {
    r = await fetch('/api/panel/revision/candidatos/' + id, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ resolucion }) });
  } catch (e) {
    avisoError('Sin conexión: no se guardó la decisión. Inténtalo de nuevo.');
    botones.forEach((b) => { b.disabled = false; });
    return;
  }
  if (!r.ok) {
    const d = await r.json().catch(() => ({}));
    $estado.textContent = 'No se pudo guardar: ' + (d.detail || r.status);
    $estado.className = 'estado error';
    botones.forEach((b) => { b.disabled = false; });
    return;
  }
  cargar();
}

async function cargar() {
  $estado.className = 'estado';
  let r;
  try {
    r = await fetch('/api/panel/revision/candidatos');
  } catch (e) {
    avisoError('Sin conexión con el panel. Recarga la página.');
    return;
  }
  const d = await r.json().catch(() => ({}));
  $lista.replaceChildren();
  if (!r.ok) {
    $estado.textContent = d.detail || ('Error ' + r.status);
    $estado.className = 'estado error';
    return;
  }
  const candidatos = d.candidatos || [];
  $estado.textContent = candidatos.length ? candidatos.length + ' por revisar' : 'No hay nada por revisar.';
  for (const c of candidatos) {
    const t = el('article', 'tarjeta');
    t.appendChild(el('div', 'motivo', MOTIVOS[c.motivo] || c.motivo));
    const lados = el('div', 'lados');
    lados.appendChild(lado(c.lados[0], 'A'));
    lados.appendChild(lado(c.lados[1], 'B'));
    t.appendChild(lados);
    const acciones = el('div', 'acciones');
    const unir = el('button', 'unir', 'Es la misma persona: unir');
    const separar = el('button', 'separar', 'Son distintas: mantener separadas');
    unir.addEventListener('click', () => decidir(c.id, 'unir', [unir, separar]));
    separar.addEventListener('click', () => decidir(c.id, 'separar', [unir, separar]));
    acciones.append(unir, separar);
    t.appendChild(acciones);
    $lista.appendChild(t);
  }
}
cargar();
</script>
</body></html>
"""
