"""T060 · cola hacia el Hub: cada clic se encola una vez, se reintenta y se informa en el latido (H8)."""

import pytest

from app import hub_salida
from app.database import SessionLocal
from tests.util_us4 import clics, cliente, nuevo_enlace, salida


@pytest.fixture(autouse=True)
def hub_configurado(monkeypatch):
    monkeypatch.setenv("HUB_URL", "http://hub:8000")
    monkeypatch.setenv("HUB_TOKEN_ACORTADOR", "t" * 40)


def test_cada_clic_se_encola_con_el_sobre_comun():
    c = cliente()
    link = nuevo_enlace(c)
    c.get(f"/{link['slug']}?c=tok_Zz123456", headers={"user-agent": "Mozilla/5.0 (iPhone) Mobile",
                                                     "X-Forwarded-For": "190.2.2.2"}, follow_redirects=False)
    (clic,) = clics(link["id"])
    (fila,) = salida(f"clic:{clic.id}")
    sobre = hub_salida.sobre(fila)
    assert sobre["canal"] == "acortador" and sobre["tipo"] == "clic" and sobre["id_en_canal"] == f"clic:{clic.id}"
    assert sobre["datos"] == {"slug": link["slug"], "version": 1, "es_robot": False}
    assert sobre["identificadores"] == [{"tipo": "contact_token", "valor": "tok_Zz123456"}]
    assert sobre["red"] == {"ip": "190.2.2.2", "user_agent": "Mozilla/5.0 (iPhone) Mobile"}
    assert sobre["ocurrido_en"].endswith("+00:00")


def test_envio_con_reintentos_y_sin_duplicar():
    c = cliente()
    link = nuevo_enlace(c)
    c.get(f"/{link['slug']}", follow_redirects=False)
    (clic,) = clics(link["id"])

    def falla(ruta, cuerpo):
        raise OSError("Hub caído")

    assert hub_salida.enviar_pendientes(SessionLocal, falla) == 0
    (fila,) = salida(f"clic:{clic.id}")
    assert fila.enviado_en is None  # una caída corta la vuelta; la fila sigue pendiente

    enviados = []
    assert hub_salida.enviar_pendientes(SessionLocal, lambda ruta, cuerpo: enviados.append(cuerpo["id_en_canal"])) >= 1
    assert f"clic:{clic.id}" in enviados
    (fila,) = salida(f"clic:{clic.id}")
    assert fila.enviado_en is not None
    enviados.clear()
    hub_salida.enviar_pendientes(SessionLocal, lambda ruta, cuerpo: enviados.append(cuerpo["id_en_canal"]))
    assert f"clic:{clic.id}" not in enviados


def test_latido_informa_cola_y_fallas():
    latidos = []
    hub_salida.latido(SessionLocal, lambda ruta, cuerpo: latidos.append((ruta, cuerpo)))
    ((ruta, cuerpo),) = latidos
    assert ruta == "/v1/latidos/acortador"
    assert set(cuerpo) == {"cola_pendiente", "fallas_escritura_24h"} and all(isinstance(v, int) for v in cuerpo.values())
