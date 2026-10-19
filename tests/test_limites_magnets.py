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
