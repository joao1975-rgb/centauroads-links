"""
013 · Slugs con varios tramos (clientes/colgate/propuesta).

Las reglas están en specs/013-slug-con-rutas/spec.md. Cada prueba usa un destino propio porque la
API prohíbe dos enlaces al mismo destino (409).
"""

import itertools

import pytest
from fastapi.testclient import TestClient

from app import main as app_main

_n = itertools.count(1)


@pytest.fixture(scope="module")
def entorno():
    return TestClient(app_main.app), {"X-Admin-Key": app_main.get_admin_password()}


@pytest.fixture()
def cliente(entorno):
    return entorno[0]


@pytest.fixture()
def admin(entorno):
    return entorno[1]


def _crear(cliente, admin, slug):
    return cliente.post("/api/links", headers=admin, json={
        "slug": slug,
        "target_url": f"https://destino.test/rutas/{next(_n)}",
        "name": "Prueba de rutas",
    })


def _crear_ok(cliente, admin, slug):
    r = _crear(cliente, admin, slug)
    assert r.status_code == 200, r.text
    return r.json()


# --- Tarea 1: la regla del slug -------------------------------------------------------

def test_slug_de_varios_tramos_se_crea(cliente, admin):
    assert _crear_ok(cliente, admin, "clientes/colgate/propuesta")["slug"] == "clientes/colgate/propuesta"


def test_slug_de_un_tramo_se_crea_como_siempre(cliente, admin):
    assert _crear_ok(cliente, admin, "vallas-caracas")["slug"] == "vallas-caracas"


def test_cinco_tramos_valen(cliente, admin):
    _crear_ok(cliente, admin, "a/b/c/d/e")


MALOS = [
    "/a", "a/", "a//b", "a/-b", "a-/b", "A/b", "a/b/c/d/e/f",
    "a" * 101, "a/ir", "a/deliver", "ir", "deliver",
    "a'b", 'a"b', "a<b", "a/../b", "a b", "a/./b", "a%2Fb", "a\b", "a.b",
]


@pytest.mark.parametrize("slug", MALOS)
def test_slug_invalido_da_422(cliente, admin, slug):
    assert _crear(cliente, admin, slug).status_code == 422


def test_cien_caracteres_valen(cliente, admin):
    # 100 exactos: 49 + "/" + 50
    _crear_ok(cliente, admin, "x" * 49 + "/" + "y" * 50)


@pytest.mark.parametrize("primero", [
    "panel", "c", "p", "api", "static", "media", "docs", "redoc", "admin", "health",
    "openapi.json", "favicon.ico", "m", "e",
])
def test_primer_tramo_reservado(cliente, admin, primero):
    r = _crear(cliente, admin, f"{primero}/x")
    assert r.status_code == 422, r.text


def test_slug_con_comillas_se_rechaza(cliente, admin):
    for malo in ["a'b/c", 'a"b/c', "a<script>/c", "x/'onclick='y"]:
        assert _crear(cliente, admin, malo).status_code == 422


def test_la_forma_se_valida_antes_que_la_unicidad(cliente, admin):
    # Un slug inválido repetido sigue siendo 422, no 409.
    assert _crear(cliente, admin, "Mal/Slug").status_code == 422


def test_slug_repetido_de_varios_tramos_da_409(cliente, admin):
    _crear_ok(cliente, admin, "repetido/de/tramos")
    assert _crear(cliente, admin, "repetido/de/tramos").status_code == 409


def test_mensaje_en_espanol(cliente, admin):
    detalle = _crear(cliente, admin, "a//b").json()["detail"]
    assert "slug" in detalle.lower()


# --- Tarea 2: la redirección de siempre -----------------------------------------------

def _clics_de(cliente, admin, slug):
    fila = next(l for l in cliente.get("/api/links", headers=admin).json() if l["slug"] == slug)
    return fila["click_count"]


def test_varios_tramos_redirige(cliente, admin):
    link = _crear_ok(cliente, admin, "clientes/redirige/propuesta")
    r = cliente.get("/clientes/redirige/propuesta", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == link["target_url"]
    assert _clics_de(cliente, admin, link["slug"]) == 1


def test_un_tramo_igual_que_antes(cliente, admin):
    link = _crear_ok(cliente, admin, "un-solo-tramo")
    r = cliente.get("/un-solo-tramo", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == link["target_url"]
    assert _clics_de(cliente, admin, "un-solo-tramo") == 1


def test_barra_final_sigue_llegando(cliente, admin):
    _crear_ok(cliente, admin, "con-barra-final")
    r = cliente.get("/con-barra-final/?utm_source=ig", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"].endswith("/con-barra-final?utm_source=ig")
    assert _clics_de(cliente, admin, "con-barra-final") == 0  # la redirección no cuenta
    # seguir la redirección a mano: llega al destino y cuenta un solo clic
    r2 = cliente.get(cliente.get("/con-barra-final/", follow_redirects=False).headers["location"],
                     follow_redirects=False)
    assert r2.status_code == 307 and r2.headers["location"].startswith("https://destino.test/")
    assert _clics_de(cliente, admin, "con-barra-final") == 1


def test_barra_final_no_es_redireccion_abierta(cliente):
    r = cliente.get("/%2Fejemplo-ajeno.test/", follow_redirects=False)
    assert r.status_code == 307
    assert not r.headers["location"].startswith("//")


def test_barra_codificada(cliente, admin):
    link = _crear_ok(cliente, admin, "clientes/codificada/propuesta")
    r = cliente.get("/clientes%2Fcodificada%2Fpropuesta", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == link["target_url"]


def test_inexistente_404(cliente):
    assert cliente.get("/no/existe/este/enlace", follow_redirects=False).status_code == 404


def test_inactivo_404(cliente, admin):
    link = _crear_ok(cliente, admin, "clientes/inactivo/propuesta")
    assert cliente.put(f"/api/links/{link['id']}", headers=admin, json={"is_active": False}).status_code == 200
    assert cliente.get("/clientes/inactivo/propuesta", follow_redirects=False).status_code == 404


def test_rutas_del_sistema_intactas(cliente):
    assert cliente.get("/health").status_code == 200
    assert cliente.get("/admin").status_code == 200
    assert cliente.get("/panel/entrar").status_code == 200
    assert cliente.get("/static/click-id.js").status_code == 200
