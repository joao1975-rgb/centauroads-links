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
