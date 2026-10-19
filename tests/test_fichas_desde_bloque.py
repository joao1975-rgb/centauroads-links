"""T071 · las fichas del módulo de correos leen los precios del bloque precios_referencia (R9: una sola fuente)."""

import pytest

from app.database import SessionLocal
from app.magnets.modelos import Bloque, BloqueVersion
from tests.util_magnets import cliente


@pytest.fixture()
def precios_aprobados():
    """Aprueba el borrador sembrado de precios_referencia y lo devuelve a borrador al terminar (base compartida)."""
    db = SessionLocal()
    try:
        bloque = db.query(Bloque).filter(Bloque.clave == "precios_referencia").one()
        version = db.query(BloqueVersion).filter(BloqueVersion.bloque_id == bloque.id,
                                                 BloqueVersion.version == 1).one()
        version_id = version.id
    finally:
        db.close()
    r = cliente("admin").post(f"/api/magnets/versiones/{version_id}/aprobar", json={})
    assert r.status_code == 200, r.text
    yield
    db = SessionLocal()
    try:
        db.get(BloqueVersion, version_id).estado = "borrador"
        db.commit()
    finally:
        db.close()


def _ficha(c, linea):
    return next(x for x in c.get("/api/catalogo").json()["lineas"] if x["id"] == linea)["ficha"]


def test_sin_bloque_aprobado_queda_el_precio_de_la_ficha():
    assert _ficha(cliente("comercial"), "mercedes")["desde"] == ""


def test_con_el_bloque_aprobado_las_mercedes_es_1200(precios_aprobados):
    c = cliente("comercial")
    assert _ficha(c, "mercedes")["desde"] == "1.200"
    assert _ficha(c, "led")["desde"] == "1.500" and _ficha(c, "totem")["desde"] == "300"


def test_el_panel_no_pisa_un_precio_que_vive_en_el_bloque(precios_aprobados):
    r = cliente("admin").patch("/api/panel/lineas/mercedes", json={"ficha": {"desde": "999"}})
    assert r.status_code == 409 and "precios de referencia" in r.json()["detail"]
