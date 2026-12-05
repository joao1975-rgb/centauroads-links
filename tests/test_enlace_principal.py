"""
014 · Enlace principal con huella: `/{slug}` se comporta como `/c/{slug}` si el dueño lo activa.

Por defecto apagado (NULL = apagado): el 307 directo de siempre. Con una o las dos casillas
encendidas, `/{slug}` sirve la página que calcula click_id/fingerprint, salvo a los robots de vista
previa, que siguen yendo directo.
"""

import sqlite3
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from app import main as app_main
from app import models
from app.click_id import es_robot
from app.database import SessionLocal

FBC = "fb.1.123.abc"
HUELLA = "fp." + "0123456789abcdef0123456789ab"
NAVEGADOR = {"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Safari/604.1"}
DESTINO = "https://destino.ejemplo.test/landing?utm_source=meta"


def _destino(slug):
    return f"https://destino.ejemplo.test/{slug}?utm_source=meta"


@pytest.fixture(scope="module")
def cliente():
    return TestClient(app_main.app)


@pytest.fixture(scope="module")
def admin():
    return {"X-Admin-Key": app_main.get_admin_password()}


_n = [0]


def _crear(cliente, admin, slug=None, **cambios):
    _n[0] += 1
    slug = slug or f"enlace-principal-{_n[0]}"
    r = cliente.post("/api/links", json={"slug": slug, "target_url": _destino(slug), "name": slug}, headers=admin)
    assert r.status_code == 200, r.text
    link = r.json()
    if cambios:
        r = cliente.put(f"/api/links/{link['id']}", json=cambios, headers=admin)
        assert r.status_code == 200, r.text
        link = r.json()
    return link


def _clics(slug):
    with SessionLocal() as db:
        link = db.query(models.Link).filter(models.Link.slug == slug).one()
        ultimo = db.query(models.Click).filter(models.Click.link_id == link.id).order_by(
            models.Click.id.desc()).first()
        return link.click_count, ultimo


def _ir(cliente, slug, **extra):
    params = {"desde": "enlace", "click_id": FBC, "fingerprint": HUELLA}
    params.update(extra)
    return cliente.get(f"/c/{slug}/ir", params=params, follow_redirects=False)


def _query(r):
    return parse_qs(urlparse(r.headers["location"]).query)


# --- Por defecto no cambia nada --------------------------------------------------------------

def test_por_defecto_es_el_307_de_siempre(cliente, admin):
    link = _crear(cliente, admin)
    assert link["calcula_click_id"] is False and link["calcula_fingerprint"] is False
    r = cliente.get(f"/{link['slug']}", headers=NAVEGADOR, follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == _destino(link["slug"])
    assert _clics(link["slug"])[0] == 1


# --- Activado: la página ---------------------------------------------------------------------

def test_activado_sirve_la_pagina_y_no_cuenta(cliente, admin):
    link = _crear(cliente, admin, calcula_click_id=True, calcula_fingerprint=True)
    assert link["calcula_click_id"] is True and link["calcula_fingerprint"] is True
    r = cliente.get(f"/{link['slug']}", headers=NAVEGADOR, follow_redirects=False)
    assert r.status_code == 200
    assert f'data-ir="/c/{link["slug"]}/ir?desde=enlace"' in r.text
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-robots-tag"] == "noindex"
    assert _clics(link["slug"])[0] == 0


def test_sin_javascript_la_url_usa_ampersand(cliente, admin):
    link = _crear(cliente, admin, calcula_click_id=True)
    r = cliente.get(f"/{link['slug']}", headers=NAVEGADOR)
    assert "?desde=enlace" in r.text and "??" not in r.text
    r = cliente.get(f"/{link['slug']}?fbclid=IwAR_prueba-1&utm_source=x", headers=NAVEGADOR)
    assert "?desde=enlace&amp;" in r.text or "?desde=enlace&" in r.text
    assert "??" not in r.text


def test_slug_de_varios_tramos(cliente, admin):
    link = _crear(cliente, admin, slug="a/b/c", calcula_fingerprint=True)
    r = cliente.get("/a/b/c", headers=NAVEGADOR, follow_redirects=False)
    assert r.status_code == 200
    assert 'data-ir="/c/a/b/c/ir?desde=enlace"' in r.text


def test_inactivo_da_404_y_barra_final_redirige(cliente, admin):
    link = _crear(cliente, admin, calcula_click_id=True)
    r = cliente.get(f"/{link['slug']}/", headers=NAVEGADOR, follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == f"/{link['slug']}"
    assert _clics(link["slug"])[0] == 0
    cliente.put(f"/api/links/{link['id']}", json={"is_active": False}, headers=admin)
    assert cliente.get(f"/{link['slug']}", headers=NAVEGADOR).status_code == 404


# --- Robots ----------------------------------------------------------------------------------

@pytest.mark.parametrize("ua", [
    "WhatsApp/2.23.20.0 A",
    "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
    "Mozilla/5.0 (compatible; AdsBot-Google; +http://www.google.com/adsbot.html)",
])
def test_robots_van_directo(cliente, admin, ua):
    link = _crear(cliente, admin, calcula_click_id=True, calcula_fingerprint=True)
    r = cliente.get(f"/{link['slug']}", headers={"user-agent": ua}, follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == _destino(link["slug"])
    assert _clics(link["slug"])[0] == 1


def test_es_robot():
    assert es_robot("TelegramBot (like TwitterBot)")
    assert not es_robot(NAVEGADOR["user-agent"])
    assert not es_robot("") and not es_robot(None)


# --- /ir con desde=enlace --------------------------------------------------------------------

@pytest.mark.parametrize("flags,con_click,con_huella", [
    ({"calcula_click_id": True, "calcula_fingerprint": True}, True, True),
    ({"calcula_click_id": True}, True, False),
    ({"calcula_fingerprint": True}, False, True),
    ({"calcula_click_id": False, "calcula_fingerprint": False}, False, False),
])
def test_ir_agrega_solo_lo_activado(cliente, admin, flags, con_click, con_huella):
    link = _crear(cliente, admin, **flags)
    r = _ir(cliente, link["slug"])
    assert r.status_code == 307
    q = _query(r)
    assert q.get("utm_source") == ["meta"]
    assert (q.get("click_id") == [FBC]) if con_click else ("click_id" not in q)
    assert (q.get("fingerprint") == [HUELLA]) if con_huella else ("fingerprint" not in q)
    cuenta, clic = _clics(link["slug"])
    assert cuenta == 1
    assert (clic.click_id, clic.fingerprint) == (FBC, HUELLA)


def test_ir_sin_desde_es_el_flujo_de_c(cliente, admin):
    link = _crear(cliente, admin, calcula_click_id=True)
    r = cliente.get(f"/c/{link['slug']}/ir", params={"click_id": FBC, "fingerprint": HUELLA},
                    follow_redirects=False)
    q = _query(r)
    assert q["click_id"] == [FBC] and q["fingerprint"] == [HUELLA]


def test_el_referer_de_la_pagina_principal_se_reemplaza(cliente, admin):
    link = _crear(cliente, admin, calcula_click_id=True)
    r = cliente.get(f"/c/{link['slug']}/ir",
                    params={"desde": "enlace", "click_id": FBC, "ref": "https://instagram.com"},
                    headers={"referer": f"https://links.centauroads.com/{link['slug']}"},
                    follow_redirects=False)
    assert r.status_code == 307
    assert _clics(link["slug"])[1].referer == "https://instagram.com"


# --- Editar ----------------------------------------------------------------------------------

def test_put_solo_con_is_active_conserva_las_casillas(cliente, admin):
    link = _crear(cliente, admin, calcula_click_id=True, calcula_fingerprint=True)
    r = cliente.put(f"/api/links/{link['id']}", json={"is_active": True}, headers=admin)
    assert r.json()["calcula_click_id"] is True and r.json()["calcula_fingerprint"] is True
    r = cliente.put(f"/api/links/{link['id']}", json={"calcula_click_id": False}, headers=admin)
    assert r.json()["calcula_click_id"] is False and r.json()["calcula_fingerprint"] is True


# --- Migración -------------------------------------------------------------------------------

def test_migracion_anade_las_dos_columnas(tmp_path):
    ruta = tmp_path / "vieja.db"
    con = sqlite3.connect(ruta)
    con.executescript("""
        CREATE TABLE links (id INTEGER NOT NULL PRIMARY KEY, slug VARCHAR(100) NOT NULL,
            target_url TEXT NOT NULL, name VARCHAR(200) NOT NULL, description TEXT, category VARCHAR(100),
            is_active BOOLEAN, click_count INTEGER, created_at DATETIME, last_clicked_at DATETIME);
        CREATE UNIQUE INDEX ix_links_slug ON links (slug);
        CREATE TABLE clicks (id INTEGER NOT NULL PRIMARY KEY, link_id INTEGER NOT NULL, ip VARCHAR(50),
            user_agent TEXT, referer TEXT, clicked_at DATETIME);
        CREATE TABLE deliveries (id INTEGER NOT NULL PRIMARY KEY, link_id INTEGER NOT NULL,
            channel VARCHAR(50), delivered_at DATETIME);
        INSERT INTO links (id, slug, target_url, name, description, category, is_active, click_count)
            VALUES (1, 'vieja', 'https://destino.ejemplo.test/x', 'Vieja', '', 'general', 1, 3);
    """)
    con.commit()
    con.close()

    from app.migracion import migrar
    motor = create_engine(f"sqlite:///{ruta}", connect_args={"check_same_thread": False})
    migrar(motor)
    migrar(motor)  # idempotente
    columnas = {c["name"]: c for c in inspect(motor).get_columns("links")}
    for nombre in ("calcula_click_id", "calcula_fingerprint"):
        assert nombre in columnas and columnas[nombre]["nullable"]

    # Una fila anterior (NULL) sigue siendo un 307 directo, leída con el modelo nuevo.
    from sqlalchemy.orm import sessionmaker
    with sessionmaker(bind=motor)() as db:
        link = db.query(models.Link).filter(models.Link.slug == "vieja").one()
        assert link.calcula_click_id is None and link.calcula_fingerprint is None
        assert link.target_url == "https://destino.ejemplo.test/x"
