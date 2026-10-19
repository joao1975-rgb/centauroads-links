"""T056 · FR-016/017: cada clic guarda la versión servida; los cambios de destino quedan versionados."""

from tests.util_us4 import ADMIN, clics, cliente, nuevo_enlace


def test_cada_clic_guarda_su_version():
    c = cliente()
    link = nuevo_enlace(c)
    slug = link["slug"]
    assert c.get(f"/{slug}", follow_redirects=False).headers["location"].endswith("/v1")
    c.put(f"/api/links/{link['id']}", json={"target_url": link["target_url"].replace("/v1", "/v2")}, headers=ADMIN)
    assert c.get(f"/{slug}", follow_redirects=False).headers["location"].endswith("/v2")
    r = c.post(f"/api/links/{link['id']}/versiones", json={"target_url": link["target_url"].replace("/v1", "/v3")},
               headers=ADMIN)
    assert r.status_code == 200 and r.json()["version"] == 3
    assert c.get(f"/{slug}", follow_redirects=False).headers["location"].endswith("/v3")
    assert [k.version for k in clics(link["id"])] == [1, 2, 3]


def test_historial_de_versiones_con_fecha_y_autor():
    c = cliente()
    link = nuevo_enlace(c)
    c.post(f"/api/links/{link['id']}/versiones", json={"target_url": link["target_url"] + "-b"}, headers=ADMIN)
    r = c.get(f"/api/links/{link['id']}/versiones", headers=ADMIN)
    assert r.status_code == 200
    versiones = r.json()
    assert [v["version"] for v in versiones] == [1, 2]
    assert all(v["creada_en"] and v["autor"] for v in versiones)
    assert c.get(f"/api/links/{link['id']}/versiones").status_code == 401


def test_mismo_destino_no_crea_version_nueva():
    c = cliente()
    link = nuevo_enlace(c)
    c.put(f"/api/links/{link['id']}", json={"name": "solo el nombre"}, headers=ADMIN)
    c.put(f"/api/links/{link['id']}", json={"target_url": link["target_url"]}, headers=ADMIN)
    assert len(c.get(f"/api/links/{link['id']}/versiones", headers=ADMIN).json()) == 1


def test_codigo_de_contacto_tambien_en_el_enlace_principal():
    c = cliente()
    link = nuevo_enlace(c)
    c.get(f"/{link['slug']}?c=tok_Abc12345", follow_redirects=False)
    c.get(f"/{link['slug']}?c=<script>", follow_redirects=False)
    assert [k.contact_token for k in clics(link["id"])] == ["tok_Abc12345", None]


def test_version_y_baja_de_enlace_inexistente_404():
    c = cliente()
    assert c.post("/api/links/999999/versiones", json={"target_url": "https://x.test"}, headers=ADMIN).status_code == 404
    assert c.post("/api/links/999999/baja", headers=ADMIN).status_code == 404
