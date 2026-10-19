"""Ayudas de prueba para US5 (spec 002): sesiones del panel y materiales propios de cada prueba."""

import uuid

from fastapi.testclient import TestClient

from app import main as app_main
from app import models
from app.auth import sesion
from app.database import SessionLocal
from app.magnets.modelos import Bloque, BloqueVersion, Material, MaterialVersion

PORTADA = {"titulo": "Material de prueba", "subtitulo": "Para las pruebas automáticas", "fondo": "oscuro"}
PRECIOS = {"titulo": "Precios desde", "fondo": "claro", "vigencia": "hasta nuevo aviso",
           "fuente": "Tarifario de prueba", "items": [{"linea": "x", "formato": "Pantalla X", "desde": "1.000"}]}


def cliente(rol: str | None = None) -> TestClient:
    """Cliente con IP propia (el límite de /m y /c es por IP) y, si se pide, sesión con ese rol."""
    c = TestClient(app_main.app, headers={"X-Forwarded-For": "10.77.%d.%d" % tuple(uuid.uuid4().bytes[:2])})
    if rol:
        db = SessionLocal()
        try:
            email = f"{rol}.{uuid.uuid4().hex[:8]}@ejemplo.test"
            u = models.PanelUser(email=email, nombre=rol, rol=rol, activo=True)
            db.add(u)
            db.commit()
            c.cookies.set(sesion.COOKIE, sesion.crear(u.id, u.email))
        finally:
            db.close()
    return c


def material_propio(portada=None, precios=None) -> dict:
    """Un material con dos bloques en borrador (v1), con claves y enlace fijo únicos."""
    sufijo = uuid.uuid4().hex[:8]
    db = SessionLocal()
    try:
        ids = {}
        for nombre, tipo, contenido in (("portada", "portada", portada or PORTADA),
                                        ("precios", "precios", precios or PRECIOS)):
            b = Bloque(clave=f"{nombre}_{sufijo}", tipo=tipo)
            db.add(b)
            db.flush()
            v = BloqueVersion(bloque_id=b.id, version=1, contenido=contenido, autor="prueba")
            db.add(v)
            db.flush()
            ids[nombre] = {"clave": b.clave, "version_id": v.id}
        m = Material(clave=f"material-{sufijo}", titulo="Material de prueba", slug_fijo=f"mat-{sufijo}")
        db.add(m)
        db.flush()
        db.add(MaterialVersion(material_id=m.id, version=1, estado="borrador", motivo="prueba",
                               composicion=[ids["portada"]["version_id"], ids["precios"]["version_id"]]))
        db.commit()
        return {"clave": m.clave, "slug": m.slug_fijo, **ids}
    finally:
        db.close()


def aprobar_todo(c, mat: dict) -> None:
    for nombre in ("portada", "precios"):
        r = c.post(f"/api/magnets/versiones/{mat[nombre]['version_id']}/aprobar", json={})
        assert r.status_code == 200, r.text


def versiones_material(clave: str) -> list:
    db = SessionLocal()
    try:
        m = db.query(Material).filter(Material.clave == clave).one()
        return [(v.version, v.estado, v.motivo) for v in
                db.query(MaterialVersion).filter(MaterialVersion.material_id == m.id).order_by(MaterialVersion.version)]
    finally:
        db.close()
