"""T059 · FR-020: dar de baja es lógico; el QR impreso ve una página neutra y la historia se conserva."""

from tests.util_us4 import ADMIN, clics, cliente, nuevo_enlace


def test_baja_muestra_pagina_neutra_y_conserva_la_historia():
    c = cliente()
    link = nuevo_enlace(c)
    c.get(f"/{link['slug']}", follow_redirects=False)
    assert c.delete(f"/api/links/{link['id']}", headers=ADMIN).status_code == 200
    r = c.get(f"/{link['slug']}", follow_redirects=False)
    assert r.status_code == 200 and "Centauro" in r.text and link["target_url"] not in r.text
    assert len(clics(link["id"])) == 1
    assert len(c.get(f"/api/links/{link['id']}/versiones", headers=ADMIN).json()) == 1
    assert c.delete(f"/api/links/{link['id']}", headers=ADMIN).status_code == 404
    assert all(x["id"] != link["id"] for x in c.get("/api/links", headers=ADMIN).json())


def test_baja_explicita_es_idempotente():
    c = cliente()
    link = nuevo_enlace(c)
    for _ in range(2):
        assert c.post(f"/api/links/{link['id']}/baja", headers=ADMIN).status_code == 200
    assert c.get(f"/{link['slug']}", follow_redirects=False).status_code == 200


def test_enlace_desactivado_tambien_ve_la_pagina_neutra():
    c = cliente()
    link = nuevo_enlace(c)
    c.put(f"/api/links/{link['id']}", json={"is_active": False}, headers=ADMIN)
    assert c.get(f"/{link['slug']}", follow_redirects=False).status_code == 200
