"""
Pantalla «Revisión de uniones» (spec 002, T043; contrato H4; R12).

El panel es la cara de la API del Hub: decide el Hub. Aquí se comprueba que solo un administrador
puede resolver, que el usuario que firma la decisión sale de la sesión (no del navegador), que los
errores del Hub se respetan y que la página escribe los datos como texto.
"""

import pytest
from fastapi.testclient import TestClient

from app import hub_revision
from app import main as app_main
from app import models
from app.auth import sesion
from app.database import SessionLocal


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
    """Sustituye la llamada al Hub: registra lo que se le pide y devuelve lo programado."""
    llamadas, respuestas = [], {}

    def falso(metodo, ruta, cuerpo=None):
        llamadas.append((metodo, ruta, cuerpo))
        return respuestas.get((metodo, ruta), (200, {"ok": True}))

    monkeypatch.setenv("HUB_URL", "http://hub:8000")
    monkeypatch.setenv("HUB_TOKEN_PANEL", "x" * 40)
    monkeypatch.setattr(hub_revision, "llamar_hub", falso)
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


def test_pantalla_sin_sesion_lleva_a_la_entrada(cliente):
    r = cliente.get("/panel/revision", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"].startswith("/panel/entrar?destino=")


def test_pantalla_con_sesion_sin_cache_y_solo_texto(cliente, db):
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    r = cliente.get("/panel/revision")
    assert r.status_code == 200 and r.headers.get("cache-control") == "no-store"
    assert "innerHTML" not in r.text and "textContent" in r.text


def test_api_sin_sesion_401_y_comercial_403(cliente, db, hub):
    assert cliente.get("/api/panel/revision/candidatos").status_code == 401
    _entra(cliente, _alta(db, "comercial.revision@gmail.com", "comercial"))
    assert cliente.get("/api/panel/revision/candidatos").status_code == 403
    assert cliente.post("/api/panel/revision/candidatos/1", json={"resolucion": "unir"}).status_code == 403
    assert hub[0] == []


def test_lista_los_candidatos_del_hub(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("GET", "/v1/candidatos?estado=pendiente")] = (200, {"candidatos": [{"id": 7}]})
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    r = cliente.get("/api/panel/revision/candidatos")
    assert r.status_code == 200 and r.json() == {"candidatos": [{"id": 7}]}


def test_resolver_firma_con_el_usuario_de_la_sesion(cliente, db, hub):
    llamadas, _ = hub
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    r = cliente.post("/api/panel/revision/candidatos/7", json={"resolucion": "unir", "usuario": "impostor"})
    assert r.status_code == 200
    assert llamadas[-1] == ("POST", "/v1/candidatos/7/resolver",
                            {"resolucion": "unir", "usuario": "duena.revision@gmail.com"})


def test_resolucion_invalida_400_sin_llamar_al_hub(cliente, db, hub):
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    assert cliente.post("/api/panel/revision/candidatos/7", json={"resolucion": "quizas"}).status_code == 400
    assert hub[0] == []


def test_deshacer_y_historia(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("GET", "/v1/contactos/5/historia")] = (200, {"contacto_id": 5, "eventos": []})
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    assert cliente.post("/api/panel/revision/uniones/3/deshacer").status_code == 200
    assert llamadas[-1] == ("POST", "/v1/uniones/3/deshacer", {"usuario": "duena.revision@gmail.com"})
    assert cliente.get("/api/panel/revision/contactos/5/historia").json()["contacto_id"] == 5


def test_los_errores_del_hub_se_respetan(cliente, db, hub):
    _, respuestas = hub
    respuestas[("POST", "/v1/candidatos/9/resolver")] = (409, {"detail": "el candidato ya fue resuelto"})
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    r = cliente.post("/api/panel/revision/candidatos/9", json={"resolucion": "separar"})
    assert r.status_code == 409 and r.json()["detail"] == "el candidato ya fue resuelto"


def test_pantalla_para_comercial_403(cliente, db):
    _entra(cliente, _alta(db, "comercial.revision@gmail.com", "comercial"))
    assert cliente.get("/panel/revision").status_code == 403


def test_respuestas_de_la_api_sin_cache(cliente, db, hub):
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    assert cliente.get("/api/panel/revision/candidatos").headers.get("cache-control") == "no-store"


def test_llave_del_panel_rechazada_por_el_hub_es_502(cliente, db, hub):
    _, respuestas = hub
    respuestas[("GET", "/v1/candidatos?estado=pendiente")] = (401, {"detail": "no autorizado"})
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    assert cliente.get("/api/panel/revision/candidatos").status_code == 502


@pytest.mark.parametrize("url, valida", [
    ("https://hub.centauroads.com", True), ("http://hub:8000", True), ("http://127.0.0.1:8000", True),
    ("http://hub.centauroads.com", False), ("ftp://hub", False), ("https://", False),
])
def test_solo_https_salvo_red_interna(url, valida):
    assert hub_revision._url_aceptable(url) is valida


def test_sin_configurar_503(cliente, db, monkeypatch):
    monkeypatch.delenv("HUB_URL", raising=False)
    monkeypatch.delenv("HUB_TOKEN_PANEL", raising=False)
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    r = cliente.get("/api/panel/revision/candidatos")
    assert r.status_code == 503


def test_hub_caido_502(cliente, db, monkeypatch):
    monkeypatch.setenv("HUB_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("HUB_TOKEN_PANEL", "x" * 40)
    _entra(cliente, _alta(db, "duena.revision@gmail.com", "admin"))
    assert cliente.get("/api/panel/revision/candidatos").status_code == 502
