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
    assert r.status_code == 404  # no tiene forma de slug ni existe: no se redirige a ninguna parte
    assert not r.headers.get("location", "").startswith("//")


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


# --- Tarea 3: click_id (/c/) y registro de entrega (/deliver) -------------------------

from app import models  # noqa: E402
from app.database import SessionLocal  # noqa: E402

FBC = "fb.1.1700000000000.IwAR_prueba"


def _clic_guardado(slug):
    s = SessionLocal()
    try:
        link = s.query(models.Link).filter(models.Link.slug == slug).one()
        clic = s.query(models.Click).filter(models.Click.link_id == link.id).order_by(models.Click.id.desc()).first()
        return link.click_count, clic and (clic.click_id, clic.referer)
    finally:
        s.close()


def test_c_varios_tramos_sirve_la_pagina(cliente, admin):
    _crear_ok(cliente, admin, "clientes/pagina/propuesta")
    r = cliente.get("/c/clientes/pagina/propuesta", follow_redirects=False)
    assert r.status_code == 200
    assert 'data-ir="/c/clientes/pagina/propuesta/ir"' in r.text


def test_c_varios_tramos_cuenta_el_clic(cliente, admin):
    link = _crear_ok(cliente, admin, "clientes/cuenta/propuesta")
    r = cliente.get("/c/clientes/cuenta/propuesta/ir",
                    params={"click_id": FBC, "q": "utm_source=ig"}, follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"].startswith(link["target_url"])
    assert "utm_source=ig" in r.headers["location"] and "click_id=" in r.headers["location"]
    cuenta, (click_id, _) = _clic_guardado("clientes/cuenta/propuesta")
    assert cuenta == 1 and click_id == FBC


def test_c_referer_propio_se_reemplaza(cliente, admin):
    _crear_ok(cliente, admin, "clientes/referer/propuesta")
    cliente.get("/c/clientes/referer/propuesta/ir",
                params={"click_id": FBC, "ref": "https://instagram.com/"},
                headers={"referer": "http://testserver/c/clientes/referer/propuesta"},
                follow_redirects=False)
    assert _clic_guardado("clientes/referer/propuesta")[1][1] == "https://instagram.com/"


def test_c_un_tramo_sigue_igual(cliente, admin):
    _crear_ok(cliente, admin, "c-un-tramo")
    assert 'data-ir="/c/c-un-tramo/ir"' in cliente.get("/c/c-un-tramo").text
    assert cliente.get("/c/c-un-tramo/ir", follow_redirects=False).status_code == 307


def test_c_inexistente_404(cliente):
    assert cliente.get("/c/no/existe/nada").status_code == 404
    assert cliente.get("/c/no/existe/nada/ir").status_code == 404


def test_c_barra_final_redirige(cliente, admin):
    _crear_ok(cliente, admin, "c-con-barra")
    r = cliente.get("/c/c-con-barra/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"].endswith("/c/c-con-barra")


def _entregas(slug):
    s = SessionLocal()
    try:
        link = s.query(models.Link).filter(models.Link.slug == slug).one()
        return [d.channel for d in s.query(models.Delivery).filter(models.Delivery.link_id == link.id)]
    finally:
        s.close()


def test_deliver_varios_tramos(cliente, admin):
    _crear_ok(cliente, admin, "clientes/entrega/propuesta")
    for metodo in (cliente.post, cliente.get):
        r = metodo("/api/links/clientes/entrega/propuesta/deliver?channel=wifi", headers=admin)
        assert r.status_code == 200, r.text
    assert _entregas("clientes/entrega/propuesta") == ["wifi", "wifi"]


def test_deliver_un_tramo_y_sin_clave(cliente, admin):
    _crear_ok(cliente, admin, "entrega-simple")
    assert cliente.post("/api/links/entrega-simple/deliver", headers=admin).status_code == 200
    assert cliente.post("/api/links/entrega-simple/deliver").status_code == 401
    assert cliente.post("/api/links/no/existe/deliver", headers=admin).status_code == 404


def test_stats_y_borrado_por_id_siguen_igual(cliente, admin):
    link = _crear_ok(cliente, admin, "clientes/stats/propuesta")
    assert cliente.get(f"/api/links/{link['id']}/stats", headers=admin).status_code == 200
    assert cliente.delete(f"/api/links/{link['id']}", headers=admin).status_code == 200


# --- Tarea 4: el panel /admin ---------------------------------------------------------

def test_admin_muestra_ayuda_de_barra(cliente):
    html = cliente.get("/admin").text
    assert "Puedes usar / para rutas: clientes/colgate/propuesta" in html
    assert 'placeholder="clientes/colgate/propuesta"' in html


def test_admin_escapa_el_slug_en_la_tabla(cliente):
    html = cliente.get("/admin").text
    # el slug ya no se pega crudo en el HTML ni en el onclick de la tabla
    assert "copyLink('${l.slug}')" not in html
    assert 'href="/${l.slug}"' not in html
    assert "data-slug=" in html


@pytest.mark.parametrize("ruta", ["/%5Cejemplo-ajeno.test/", "/%5C%5Cejemplo-ajeno.test/",
                                  "/c/%5Cejemplo-ajeno.test/", "/a%20b/", "/c/a%20b/"])
def test_barra_final_solo_redirige_slugs_validos(cliente, ruta):
    """Una barra invertida al inicio se leería como //sitio-ajeno: con barra final solo se redirige
    lo que tiene forma de slug; lo demás es 404."""
    r = cliente.get(ruta, follow_redirects=False)
    assert r.status_code == 404


def test_barra_final_de_un_slug_antiguo_fuera_de_la_regla(cliente):
    """Un enlace creado antes de la regla (p. ej. con mayúsculas) sigue llegando con barra final."""
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        db.add(models.Link(slug="Antiguo_Slug", target_url="https://ejemplo.test/antiguo-fuera-regla",
                           name="antiguo", category="general"))
        db.commit()
    finally:
        db.close()
    r = cliente.get("/Antiguo_Slug/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/Antiguo_Slug"
    assert cliente.get("/Antiguo_Slug", follow_redirects=False).status_code == 307


@pytest.mark.parametrize("slug", ["abc\n", "a/b\n", "abc\r\n", "\nabc"])
def test_slug_con_salto_de_linea_se_rechaza(cliente, admin, slug):
    """`$` en una expresión regular de Python acepta un salto de línea al final: la regla usa fullmatch."""
    malo = {"slug": slug, "target_url": "https://ejemplo.test/salto-%d" % len(slug) + slug.strip().replace("/", "-"),
            "name": "salto", "category": "general"}
    assert cliente.post("/api/links", json=malo, headers=admin).status_code == 422
