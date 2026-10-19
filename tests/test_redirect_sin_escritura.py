"""T057 · FR-018: la redirección ocurre aunque registrar el clic falle, y la falla se cuenta."""

from app import redirect_clics
from tests.util_us4 import clics, cliente, nuevo_enlace


def test_si_registrar_falla_la_persona_llega_igual(monkeypatch):
    c = cliente()
    link = nuevo_enlace(c)

    def revienta(*args, **kwargs):
        raise RuntimeError("la base de datos está de solo lectura")

    monkeypatch.setattr(redirect_clics, "_guardar", revienta)
    antes = redirect_clics.fallas_escritura()
    respuestas = [c.get(f"/{link['slug']}", follow_redirects=False) for _ in range(5)]
    redirect_clics.esperar_cola()
    assert all(r.status_code == 307 and r.headers["location"] == link["target_url"] for r in respuestas)
    assert redirect_clics.fallas_escritura() == antes + 5
    assert clics(link["id"]) == []


def test_el_contador_de_clics_sigue_subiendo():
    c = cliente()
    link = nuevo_enlace(c)
    for _ in range(3):
        c.get(f"/{link['slug']}", follow_redirects=False)
    assert len(clics(link["id"])) == 3
