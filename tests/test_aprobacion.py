"""T068 · sin aprobación nada se publica; aprobar un bloque propaga a los materiales con registro (FR-023/027)."""

from app.database import SessionLocal
from app.magnets.modelos import Aprobacion
from tests.util_magnets import PRECIOS, aprobar_todo, cliente, material_propio, versiones_material


def test_sin_aprobacion_el_enlace_fijo_es_neutro():
    mat = material_propio()
    r = cliente().get(f"/m/{mat['slug']}")
    assert r.status_code == 404 and "ya no está disponible" in r.text


def test_solo_un_administrador_aprueba():
    mat = material_propio()
    assert cliente().post(f"/api/magnets/versiones/{mat['portada']['version_id']}/aprobar", json={}).status_code == 401
    assert cliente("comercial").post(f"/api/magnets/versiones/{mat['portada']['version_id']}/aprobar", json={}).status_code == 403


def test_un_marcador_bloquea_con_la_regla_incumplida():
    mat = material_propio(portada={"titulo": "Pantallas desde [N] al mes", "fondo": "oscuro"})
    r = cliente("admin").post(f"/api/magnets/versiones/{mat['portada']['version_id']}/aprobar", json={})
    assert r.status_code == 422
    assert {x["regla"] for x in r.json()["reglas_incumplidas"]} == {"marcadores"}
    assert cliente().get(f"/m/{mat['slug']}").status_code == 404


def test_se_publica_cuando_todos_los_bloques_estan_aprobados_y_queda_registrado():
    admin = cliente("admin")
    mat = material_propio()
    r = admin.post(f"/api/magnets/versiones/{mat['portada']['version_id']}/aprobar", json={})
    assert r.json()["materiales"] == [{"material": mat["clave"], "version": 1, "estado": "borrador"}]
    assert cliente().get(f"/m/{mat['slug']}").status_code == 404
    r = admin.post(f"/api/magnets/versiones/{mat['precios']['version_id']}/aprobar", json={})
    assert r.json()["materiales"] == [{"material": mat["clave"], "version": 1, "estado": "aprobada"}]
    assert "Pantalla X" in cliente().get(f"/m/{mat['slug']}").text
    db = SessionLocal()
    try:
        registros = db.query(Aprobacion).filter(Aprobacion.objeto == "bloque_version",
                                                Aprobacion.objeto_id == mat["precios"]["version_id"]).all()
        assert len(registros) == 1 and registros[0].aprobado_por.startswith("admin.")
    finally:
        db.close()


def test_una_version_nueva_del_bloque_crea_version_nueva_del_material():
    admin = cliente("admin")
    mat = material_propio()
    aprobar_todo(admin, mat)
    r = admin.post(f"/api/magnets/bloques/{mat['precios']['clave']}/versiones",
                   json={"contenido": {**PRECIOS, "items": [{"formato": "Pantalla X", "desde": "2.000"}]}})
    assert r.status_code == 201 and r.json()["version"] == 2
    assert "1.000" in cliente().get(f"/m/{mat['slug']}").text  # el borrador no se ve
    assert admin.post(f"/api/magnets/versiones/{r.json()['id']}/aprobar", json={}).status_code == 200
    assert "2.000" in cliente().get(f"/m/{mat['slug']}").text
    versiones = versiones_material(mat["clave"])
    assert [v[:2] for v in versiones] == [(1, "aprobada"), (2, "aprobada")]
    assert versiones[1][2].startswith(f"{mat['precios']['clave']} v2 aprobado por admin.")


def test_rechazar_y_no_aprobar_dos_veces():
    admin = cliente("admin")
    mat = material_propio()
    assert admin.post(f"/api/magnets/versiones/{mat['portada']['version_id']}/rechazar", json={}).json() == {"estado": "rechazada"}
    assert admin.post(f"/api/magnets/versiones/{mat['portada']['version_id']}/aprobar", json={}).status_code == 409


def test_el_contenido_se_valida_al_crear():
    admin = cliente("admin")
    mat = material_propio()
    url = f"/api/magnets/bloques/{mat['precios']['clave']}/versiones"
    assert admin.post(url, json={"contenido": {"titulo": "Sin precios"}}).status_code == 400
    assert admin.post(url, json={"contenido": {**PRECIOS, "fondo": "verde"}}).status_code == 400
    assert admin.post(url, json={"contenido": {**PRECIOS, "cta_url": "javascript:alert(1)"}}).status_code == 400
    assert admin.post("/api/magnets/bloques/no-existe/versiones", json={"contenido": PRECIOS}).status_code == 404


def test_panel_solo_administradores_y_sin_html_inyectado():
    assert cliente().get("/panel/magnets", follow_redirects=False).status_code == 307
    assert cliente("comercial").get("/panel/magnets").status_code == 403
    r = cliente("admin").get("/panel/magnets")
    assert r.status_code == 200 and "innerHTML" not in r.text and r.headers["cache-control"] == "no-store"
    estado = cliente("admin").get("/api/magnets").json()
    assert {m["clave"] for m in estado["materiales"]} >= {"tarifario-express", "diagnostico-phygital", "kit-agencia"}


def test_los_post_sin_json_se_rechazan_contra_csrf():
    mat = material_propio()
    r = cliente("admin").post(f"/api/magnets/versiones/{mat['portada']['version_id']}/aprobar")
    assert r.status_code == 415


def test_no_se_aprueba_una_version_mas_vieja_que_la_publicada():
    admin = cliente("admin")
    mat = material_propio()
    aprobar_todo(admin, mat)
    url = f"/api/magnets/bloques/{mat['precios']['clave']}/versiones"
    v2 = admin.post(url, json={"contenido": {**PRECIOS, "items": [{"formato": "Pantalla X", "desde": "2.000"}]}}).json()
    v3 = admin.post(url, json={"contenido": {**PRECIOS, "items": [{"formato": "Pantalla X", "desde": "3.000"}]}}).json()
    assert admin.post(f"/api/magnets/versiones/{v3['id']}/aprobar", json={}).status_code == 200
    r = admin.post(f"/api/magnets/versiones/{v2['id']}/aprobar", json={})
    assert r.status_code == 409 and "más nueva" in r.json()["detail"]
    assert "3.000" in cliente().get(f"/m/{mat['slug']}").text
