"""T110 · /m/* y /c/* con límite de 60 peticiones por minuto por IP y respuesta neutra ante tokens inexistentes."""

from tests.util_magnets import cliente


def test_respuesta_identica_ante_cualquier_cosa_que_no_existe():
    c = cliente()
    respuestas = [c.get(u) for u in ("/m/no-existe", "/c/no-existe", "/c/" + "A" * 32, "/c/<script>")]
    assert {r.status_code for r in respuestas} == {404}
    assert len({r.text for r in respuestas}) == 1


def test_mas_de_60_por_minuto_desde_la_misma_ip_da_429():
    c = cliente()
    estados = [c.get("/c/" + "B" * 32).status_code for _ in range(61)]
    assert estados[:60] == [404] * 60 and estados[60] == 429
    assert cliente().get("/c/" + "B" * 32).status_code == 404  # otra IP no se ve afectada


def test_falsificar_x_forwarded_for_no_salta_el_limite():
    """Traefik añade la IP real al final: lo de delante lo escribe quien llama y no cuenta."""
    from fastapi.testclient import TestClient

    from app import main as app_main

    c = TestClient(app_main.app)
    real = "10.88.1.1"
    estados = [c.get("/c/" + "C" * 32, headers={"X-Forwarded-For": f"1.2.3.{i % 250}, {real}"}).status_code
               for i in range(61)]
    assert estados[60] == 429


def test_cabeceras_de_las_paginas_publicas():
    r = cliente().get("/c/" + "D" * 32)
    assert r.headers["x-robots-tag"] == "noindex" and r.headers["referrer-policy"] == "no-referrer"
