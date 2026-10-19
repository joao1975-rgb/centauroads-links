"""Correcciones de la revisión de seguridad de US4 (spec 002)."""

import queue
import urllib.error

import pytest

from app import hub_salida, redirect_clics, robots
from app.database import SessionLocal
from tests.util_us4 import ADMIN, clics, cliente, nuevo_enlace


def test_rafagas_no_crecen_sin_limite():
    d = robots.Rafagas(limite=30)
    for i in range(robots.Rafagas.MAX_CLAVES + 50):
        d.es_rafaga(("ip", i), ahora=1000.0)
    assert len(d._marcas) <= robots.Rafagas.MAX_CLAVES + 1


def test_datos_del_clic_nunca_lanzan(monkeypatch):
    def roto(*_):
        raise OSError("roto")

    monkeypatch.setattr(redirect_clics, "_datos", roto)
    c = cliente()
    link = nuevo_enlace(c)
    assert c.get(f"/{link['slug']}", follow_redirects=False).status_code == 307


def test_cola_llena_descarta_y_cuenta(monkeypatch):
    llena = queue.Queue(maxsize=1)
    llena.put(None)
    monkeypatch.setattr(redirect_clics, "_cola", llena)
    antes = redirect_clics.fallas_escritura()
    redirect_clics.encolar(1, "x", 1, {"x": 1})
    assert redirect_clics.fallas_escritura() == antes + 1


def test_destino_de_una_baja_se_puede_reacortar_pero_el_slug_queda_reservado():
    c = cliente()
    link = nuevo_enlace(c)
    c.delete(f"/api/links/{link['id']}", headers=ADMIN)
    r = c.post("/api/links", json={"slug": link["slug"] + "-n", "target_url": link["target_url"], "name": "otra"},
               headers=ADMIN)
    assert r.status_code == 200, r.text
    r = c.post("/api/links", json={"slug": link["slug"], "target_url": link["target_url"] + "-z", "name": "x"},
               headers=ADMIN)
    assert r.status_code == 409 and "dado de baja" in r.json()["detail"]


def test_versiones_validan_y_una_baja_no_se_edita():
    c = cliente()
    link = nuevo_enlace(c)
    url = f"/api/links/{link['id']}/versiones"
    assert c.post(url, json={"target_url": link["target_url"]}, headers=ADMIN).status_code == 409
    assert c.post(url, json={"target_url": "no-es-url"}, headers=ADMIN).status_code == 422
    assert c.post(url, json={"target_url": "https://x.test/" + "a" * 2100}, headers=ADMIN).status_code == 422
    c.delete(f"/api/links/{link['id']}", headers=ADMIN)
    assert c.put(f"/api/links/{link['id']}", json={"is_active": True}, headers=ADMIN).status_code == 404
    assert c.post(url, json={"target_url": "https://x.test/a"}, headers=ADMIN).status_code == 404


def test_robots_no_cuentan_en_las_metricas():
    c = cliente()
    link = nuevo_enlace(c)
    c.get(f"/{link['slug']}", headers={"user-agent": "facebookexternalhit/1.1"}, follow_redirects=False)
    c.get(f"/{link['slug']}", headers={"user-agent": "Mozilla/5.0 (iPhone) Mobile"}, follow_redirects=False)
    assert len(clics(link["id"])) == 2
    assert c.get(f"/api/links/{link['id']}/stats", headers=ADMIN).json()["total_clicks"] == 1
    lista = {x["id"]: x for x in c.get("/api/links", headers=ADMIN).json()}
    assert lista[link["id"]]["click_count"] == 1


@pytest.mark.parametrize("ua", ["Mozilla/5.0 (Linux; Android 13; Cubot P80)", "Mozilla/5.0 LinkedInApp",
                                "Twitter for iPhone"])
def test_navegadores_reales_no_son_robots(ua):
    assert robots.es_robot(ua) is False


def test_sin_hub_no_se_encola_nada(monkeypatch):
    from tests.util_us4 import salida

    monkeypatch.delenv("HUB_URL", raising=False)
    c = cliente()
    link = nuevo_enlace(c)
    c.get(f"/{link['slug']}", follow_redirects=False)
    (clic,) = clics(link["id"])
    assert salida(f"clic:{clic.id}") == []


def test_un_4xx_del_hub_se_descarta(monkeypatch):
    monkeypatch.setenv("HUB_URL", "http://hub:8000")
    monkeypatch.setenv("HUB_TOKEN_ACORTADOR", "t" * 40)
    c = cliente()
    link = nuevo_enlace(c)
    c.get(f"/{link['slug']}", follow_redirects=False)
    clics(link["id"])

    def rechaza(ruta, cuerpo):
        raise urllib.error.HTTPError("http://hub", 400, "malo", {}, None)

    hub_salida.enviar_pendientes(SessionLocal, rechaza)
    assert hub_salida.enviar_pendientes(SessionLocal, lambda r, b: None) == 0  # descartado: no se reenvía


def test_ip_de_toma_la_ultima_direccion_y_solo_si_es_ip():
    from types import SimpleNamespace

    def peticion(xff):
        return SimpleNamespace(headers={"x-forwarded-for": xff}, client=SimpleNamespace(host="172.18.0.2"))

    assert redirect_clics.ip_de(peticion("1.1.1.1, 190.2.2.2")) == "190.2.2.2"
    assert redirect_clics.ip_de(peticion("<script>" + "x" * 5000)) == "172.18.0.2"


def test_token_con_salto_de_linea_no_es_valido():
    assert redirect_clics.token_valido("abcdefgh") and not redirect_clics.token_valido("abcdefgh\n")
