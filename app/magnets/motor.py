"""
Lectura y render de materiales (spec 002, US5; research R10).

Web y correo salen de la MISMA plantilla (tablas, estilos en línea, 600 px: lo que exige el correo también se ve
bien en la web), así el control de marca revisa exactamente lo que se publica. La tarjeta PNG vive en tarjeta.py.
"""

import os

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import control_marca
from .modelos import AutorizacionPruebaSocial, Bloque, BloqueVersion, Material, MaterialVersion

# fondo de sección → (fondo, texto, titulares, acento, botón, texto del botón); todo de la paleta del manual.
FONDOS = {
    "claro": {"fondo": "#FFFFFF", "texto": "#16141D", "titulo": "#85439A", "acento": "#B35E0A",
              "boton": "#85439A", "boton_texto": "#FFFFFF"},
    "oscuro": {"fondo": "#0F0E13", "texto": "#FFFFFF", "titulo": "#B98BCB", "acento": "#F79131",
               "boton": "#F79131", "boton_texto": "#0F0E13"},
    "morado": {"fondo": "#85439A", "texto": "#FFFFFF", "titulo": "#FFFFFF", "acento": "#FFFFFF",
               "boton": "#0F0E13", "boton_texto": "#FFFFFF"},
}
TIPOS = ("portada", "seccion", "precios", "cierre")
_PLANTILLAS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates", "magnets")
_ENTORNO = Environment(loader=FileSystemLoader(_PLANTILLAS), autoescape=select_autoescape(["html"]))


def bloques_de(db, composicion: list[int]) -> list[dict]:
    """Los bloques de una composición, en su orden, con lo necesario para renderizar y congelar."""
    filas = {v.id: (v, b) for v, b in db.query(BloqueVersion, Bloque).join(Bloque, Bloque.id == BloqueVersion.bloque_id)
             .filter(BloqueVersion.id.in_(composicion or [])).all()}
    return [{"id": v.id, "clave": b.clave, "tipo": b.tipo, "version": v.version, "estado": v.estado,
             "contenido": v.contenido} for v, b in (filas[i] for i in composicion if i in filas)]


def ultima(db, material: Material, solo_aprobada: bool = False) -> MaterialVersion | None:
    q = db.query(MaterialVersion).filter(MaterialVersion.material_id == material.id)
    if solo_aprobada:
        q = q.filter(MaterialVersion.estado == "aprobada")
    return q.order_by(MaterialVersion.version.desc()).first()


def render(titulo: str, bloques: list[dict], *, base: str = "", correo: bool = False, cotizacion=None,
           aviso: str = "") -> str:
    return _ENTORNO.get_template("material.html").render(
        titulo=titulo, bloques=bloques, base=base.rstrip("/"), correo=correo, cotizacion=cotizacion, aviso=aviso,
        fondos=FONDOS, firma=control_marca.FIRMA)


def revisar(db, html: str, bloques: list[dict]) -> list[dict]:
    autorizados = {a.anunciante for a in db.query(AutorizacionPruebaSocial).all()}
    return control_marca.revisar(html, bloques, autorizados)


def precios_vigentes(db) -> dict:
    """{linea: desde} del bloque precios_referencia aprobado más reciente; {} si aún no hay ninguno (R9)."""
    v = (db.query(BloqueVersion).join(Bloque, Bloque.id == BloqueVersion.bloque_id)
         .filter(Bloque.clave == "precios_referencia", BloqueVersion.estado == "aprobada")
         .order_by(BloqueVersion.version.desc()).first())
    if v is None:
        return {}
    return {i["linea"]: str(i.get("desde") or "") for i in (v.contenido or {}).get("items", []) if i.get("linea")}
