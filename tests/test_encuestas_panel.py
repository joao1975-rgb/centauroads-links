"""
Panel de encuestas: contratos, etapa inicial y ficha de Instagram (spec 007, US1; T027/T028/T029; contrato E1).

El panel es la cara del Hub y no decide nada. Lo propio de aquí: solo entra quien tiene sesión, la identidad que
recibe el Hub sale de la SESIÓN (un comercial no puede hacerse pasar por otro), los POST solo aceptan JSON (regla
anti-CSRF del panel), cada POST trae su Idempotency-Key y se reenvía tal cual, y las páginas escriben los datos
como texto.
"""

import pytest
from fastapi.testclient import TestClient

from app import hub_encuestas
from app import main as app_main
from app import models
from app.auth import sesion
from app.database import SessionLocal

CLAVE = "0b9c3a52-6c0e-4f0a-8d7e-2a1f5e9b7c44"


@pytest.fixture(scope="module")
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture()
def cliente():
    c = TestClient(app_main.app)
    c.cookies.clear()
    return c


@pytest.fixture()
def hub(monkeypatch):
    """Hub simulado: registra (método, ruta, quién, cuerpo, clave) y devuelve lo programado."""
    llamadas, respuestas = [], {}

    def falso(metodo, ruta, quien, cuerpo=None, clave=None):
        llamadas.append((metodo, ruta, quien, cuerpo, clave))
        return respuestas.get((metodo, ruta), (200, {"ok": True}))

    monkeypatch.setattr(hub_encuestas, "llamar", falso)
    return llamadas, respuestas


def _alta(db, email, rol):
    u = db.query(models.PanelUser).filter(models.PanelUser.email == email).first()
    if not u:
        u = models.PanelUser(email=email, nombre=email.split("@")[0], rol=rol, activo=True)
        db.add(u)
    u.rol, u.activo = rol, True
    db.commit()
    db.refresh(u)
    return u


def _entra(cliente, u):
    cliente.cookies.set(sesion.COOKIE, sesion.crear(u.id, u.email))


def _comercial(cliente, db):
    _entra(cliente, _alta(db, "vende.encuestas@example.com", "comercial"))


def _post(cliente, ruta, cuerpo, clave=CLAVE):
    cabeceras = {"Idempotency-Key": clave} if clave else {}
    return cliente.post(ruta, json=cuerpo, headers=cabeceras)


# --- Pantallas --------------------------------------------------------------------------------------

@pytest.mark.parametrize("ruta", ["/panel/contratos", "/panel/contratos/5/inicio"])
def test_pantallas_sin_sesion_llevan_a_la_entrada(cliente, ruta):
    r = cliente.get(ruta, follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"].startswith("/panel/entrar?destino=")


@pytest.mark.parametrize("ruta", ["/panel/contratos", "/panel/contratos/5/inicio", "/panel/contratos/5/ficha_ig"])
def test_pantallas_con_sesion_sin_cache_y_solo_texto(cliente, db, ruta):
    _comercial(cliente, db)
    r = cliente.get(ruta)
    assert r.status_code == 200 and r.headers.get("cache-control") == "no-store"
    assert "innerHTML" not in r.text and "textContent" in r.text
    assert '<script src="/static/encuestas_panel.js">' in r.text and "new Envio(" in r.text


def test_el_envio_reutiliza_la_clave_y_escribe_como_texto(cliente):
    js = cliente.get("/static/encuestas_panel.js").text
    assert "'Idempotency-Key': this.clave" in js and "if (r.status < 500) this.clave = nuevaClave()" in js
    assert "innerHTML" not in js and "textContent" in js


def test_pantalla_de_llenar_solo_etapas_del_panel(cliente, db):
    _comercial(cliente, db)
    assert cliente.get("/panel/contratos/5/cierre").status_code == 404


def test_rol_desconocido_no_entra(cliente, db, hub):
    _entra(cliente, _alta(db, "lector.encuestas@example.com", "lector"))
    assert cliente.get("/panel/contratos").status_code == 403
    assert cliente.get("/api/panel/encuestas/catalogo").status_code == 403
    assert hub[0] == []


def test_el_compositor_enlaza_la_pantalla():
    with open(app_main.os.path.join(app_main.BASE_DIR, "static", "email", "compositor.html"), encoding="utf-8") as f:
        assert 'href="/panel/contratos"' in f.read()


# --- API: sesión e identidad ------------------------------------------------------------------------

@pytest.mark.parametrize("metodo, ruta", [
    ("GET", "/api/panel/encuestas/catalogo"), ("GET", "/api/panel/contratos"),
    ("GET", "/api/panel/contratos/5/encuesta/inicio"), ("POST", "/api/panel/contratos"),
    ("POST", "/api/panel/respuestas"),
])
def test_api_sin_sesion_401(cliente, hub, metodo, ruta):
    r = cliente.request(metodo, ruta, json={}, headers={"Idempotency-Key": CLAVE})
    assert r.status_code == 401 and hub[0] == []


def test_lista_pasa_la_identidad_de_la_sesion(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("GET", "/v1/contratos?estado=activo&incompletos=1")] = (200, {"contratos": [{"id": 3}]})
    _comercial(cliente, db)
    r = cliente.get("/api/panel/contratos", headers={"X-Usuario": "otra@example.com", "X-Rol": "admin"})
    assert r.status_code == 200 and r.json() == {"contratos": [{"id": 3}]}
    assert llamadas[-1][:3] == ("GET", "/v1/contratos?estado=activo&incompletos=1",
                                ("vende.encuestas@example.com", "comercial"))


def test_catalogo_y_encuesta(cliente, db, hub):
    llamadas, _ = hub
    _entra(cliente, _alta(db, "duena.encuestas@example.com", "admin"))
    assert cliente.get("/api/panel/encuestas/catalogo").status_code == 200
    assert llamadas[-1][:3] == ("GET", "/v1/encuestas/catalogo", ("duena.encuestas@example.com", "admin"))
    assert cliente.get("/api/panel/contratos/7/encuesta/ficha_ig").status_code == 200
    assert llamadas[-1][1] == "/v1/contratos/7/encuesta/ficha_ig"


def test_encuesta_de_otra_etapa_404_sin_llamar(cliente, db, hub):
    _comercial(cliente, db)
    assert cliente.get("/api/panel/contratos/7/encuesta/cierre").status_code == 404
    assert hub[0] == []


# --- API: POST ------------------------------------------------------------------------------------

CONTRATO = {
    "empresa": "Pizzería Prueba", "responsable": {"nombre": "Ana Prueba", "correo": "ana@example.com"},
    "tipo": "recurrente", "inicio": "2026-10-01", "fin": "2026-12-31",
    "servicios": [{"servicio": "LED_CHACAO", "desde": "2026-10-01", "hasta": "2026-12-31"}],
    "consentimiento_servicio": {"aceptado": True, "version_texto": 1},
}


def test_registrar_contrato_reenvia_la_clave_y_firma_con_la_sesion(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("POST", "/v1/contratos")] = (201, {"id": 41})
    _comercial(cliente, db)
    r = _post(cliente, "/api/panel/contratos", {**CONTRATO, "vendedor": "otra@example.com", "usuario": "x"})
    assert r.status_code == 201 and r.json() == {"id": 41}
    metodo, ruta, quien, cuerpo, clave = llamadas[-1]
    assert (metodo, ruta, quien, clave) == ("POST", "/v1/contratos", ("vende.encuestas@example.com", "comercial"),
                                            CLAVE)
    assert cuerpo == CONTRATO  # lo que no es del contrato E1 no viaja


def test_post_sin_json_415(cliente, db, hub):
    _comercial(cliente, db)
    r = cliente.post("/api/panel/contratos", data={"empresa": "x"}, headers={"Idempotency-Key": CLAVE})
    assert r.status_code == 415 and hub[0] == []


@pytest.mark.parametrize("clave", [None, "", "no-es-un-uuid", "123"])
def test_post_sin_clave_valida_400(cliente, db, hub, clave):
    _comercial(cliente, db)
    assert _post(cliente, "/api/panel/contratos", CONTRATO, clave=clave).status_code == 400
    assert _post(cliente, "/api/panel/respuestas", {"contrato_id": 1}, clave=clave).status_code == 400
    assert hub[0] == []


def test_post_con_cuerpo_que_no_es_objeto_400(cliente, db, hub):
    _comercial(cliente, db)
    assert _post(cliente, "/api/panel/contratos", [1, 2]).status_code == 400
    assert hub[0] == []


def test_respuesta_del_panel(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("POST", "/v1/respuestas/panel")] = (201, {"respuesta_id": 9})
    _comercial(cliente, db)
    cuerpo = {"contrato_id": 41, "etapa": "inicio", "encuesta_id": 2,
              "items": [{"pregunta_version_id": 11, "opciones": ["AMBAS"]}]}
    r = _post(cliente, "/api/panel/respuestas", {**cuerpo, "respondida_por": "otra@example.com", "asistida": True})
    assert r.status_code == 201 and r.json() == {"respuesta_id": 9}
    assert llamadas[-1] == ("POST", "/v1/respuestas/panel", ("vende.encuestas@example.com", "comercial"), cuerpo,
                            CLAVE)


def test_los_errores_de_validacion_del_hub_llegan_al_panel(cliente, db, hub):
    _, respuestas = hub
    errores = {"errores": [{"pregunta": "A02", "motivo": "condición no cumplida"}]}
    respuestas[("POST", "/v1/respuestas/panel")] = (422, errores)
    _comercial(cliente, db)
    r = _post(cliente, "/api/panel/respuestas", {"contrato_id": 41, "etapa": "inicio", "encuesta_id": 2, "items": []})
    assert r.status_code == 422 and r.json() == errores


# --- Correcciones de la revisión de US1 ---------------------------------------------------------------

@pytest.mark.parametrize("etapa", ["cierre", "entrega_b1", "", None, 3])
def test_respuesta_solo_de_etapas_del_panel(cliente, db, hub, etapa):
    """El panel solo llena la etapa inicial y la ficha IG; `asistida` (entrega y cierre) no se acepta aquí."""
    _comercial(cliente, db)
    r = _post(cliente, "/api/panel/respuestas", {"contrato_id": 41, "etapa": etapa, "encuesta_id": 2, "items": [],
                                                 "asistida": True})
    assert r.status_code == 400 and hub[0] == []


@pytest.mark.parametrize("ruta", ["/api/panel/contratos", "/api/panel/respuestas"])
def test_cuerpo_demasiado_grande_413(cliente, db, hub, ruta):
    _comercial(cliente, db)
    grande = {"contrato_id": 41, "etapa": "inicio", "empresa": "x" * (64 * 1024)}
    assert _post(cliente, ruta, grande).status_code == 413
    assert hub[0] == []


def _js(cliente):
    return cliente.get("/static/encuestas_panel.js").text


def test_motivos_del_hub_en_espanol(cliente):
    js = _js(cliente)
    for motivo in ("obligatoria_faltante", "fuera_de_escala", "demasiadas_opciones", "opcion_invalida",
                   "etapa_no_disponible", "reemplaza_a_no_vigente", "consentimiento_sin_aprobar", "texto_largo"):
        assert motivo + ":" in js
    assert "function motivo(" in js and "campos" in js


def test_un_401_lleva_a_la_entrada_en_cualquier_llamada(cliente):
    js = _js(cliente)
    assert js.count("irAEntrar(") >= 3  # definición + GET + POST


def test_otro_cual_abre_texto(cliente, db):
    _comercial(cliente, db)
    html = cliente.get("/panel/contratos/5/inicio").text
    assert "abre_texto" in html and "maxLength = 200" in html


def test_consentimiento_sin_aprobar_desactiva_la_casilla(cliente, db):
    _comercial(cliente, db)
    html = cliente.get("/panel/contratos").text
    assert "Texto pendiente de aprobación del dueño: el contrato se registra sin consentimiento de servicio" in html
    assert "aprobado" in html
