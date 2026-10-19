"""T069 · una cotización conserva sus precios tras 3 cambios aprobados (FR-026, SC-008, V12)."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from app.database import engine
from tests.util_magnets import PRECIOS, aprobar_todo, cliente, material_propio


def _emitir(c, clave, **cuerpo):
    cuerpo.setdefault("vigente_hasta", (date.today() + timedelta(days=15)).isoformat())
    return c.post(f"/api/magnets/materiales/{clave}/cotizaciones", json=cuerpo)


def test_la_cotizacion_no_cambia_tras_tres_cambios_de_precio():
    admin = cliente("admin")
    mat = material_propio()
    aprobar_todo(admin, mat)
    r = _emitir(cliente("comercial"), mat["clave"], contacto_token="tok_Cot12345")
    assert r.status_code == 201
    url = r.json()["url"]
    for precio in ("2.000", "3.000", "4.000"):
        v = admin.post(f"/api/magnets/bloques/{mat['precios']['clave']}/versiones",
                       json={"contenido": {**PRECIOS, "items": [{"formato": "Pantalla X", "desde": precio}]}}).json()
        assert admin.post(f"/api/magnets/versiones/{v['id']}/aprobar", json={}).status_code == 200
    pagina = cliente().get(url).text
    assert "1.000" in pagina and "4.000" not in pagina and "vigente hasta el" in pagina
    assert "4.000" in cliente().get(f"/m/{mat['slug']}").text


def test_la_base_rechaza_modificar_una_cotizacion():
    admin = cliente("admin")
    mat = material_propio()
    aprobar_todo(admin, mat)
    token = _emitir(admin, mat["clave"]).json()["token"]
    with pytest.raises(DatabaseError), engine.begin() as con:
        con.execute(text("UPDATE magnet_cotizaciones SET vigente_hasta = '2099-01-01' WHERE token = :t"), {"t": token})


def test_reglas_de_emision():
    admin = cliente("admin")
    mat = material_propio()
    assert _emitir(admin, mat["clave"]).status_code == 409  # sin versión aprobada
    aprobar_todo(admin, mat)
    assert _emitir(admin, mat["clave"], vigente_hasta=(date.today() - timedelta(days=1)).isoformat()).status_code == 400
    assert _emitir(admin, mat["clave"], vigente_hasta=(date.today() + timedelta(days=400)).isoformat()).status_code == 400
    assert _emitir(admin, mat["clave"], contacto_token="juan@correo.com").status_code == 400
    assert _emitir(admin, "no-existe").status_code == 404
    assert _emitir(cliente(), mat["clave"]).status_code == 401
    token = _emitir(admin, mat["clave"]).json()["token"]
    assert len(token) >= 32  # ≥ 128 bits
