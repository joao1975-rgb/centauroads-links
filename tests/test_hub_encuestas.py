"""
Cliente del panel hacia el Hub para encuestas (spec 007, T017; contrato E1).

Mismo patrón que la revisión de uniones: servidor a servidor con HUB_URL + HUB_TOKEN_PANEL, 503 si faltan,
sin seguir redirecciones (copiarían el token a otro destino), tiempo límite corto y nada de los cuerpos en
los logs: llevan nombres, correos y teléfonos. La identidad viaja en X-Usuario y X-Rol, y cada POST lleva su
Idempotency-Key.
"""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import hub_encuestas

QUIEN = ("vendedora@example.com", "comercial")


@pytest.fixture()
def configurado(monkeypatch):
    monkeypatch.setenv("HUB_URL", "http://hub:8000")
    monkeypatch.setenv("HUB_TOKEN_PANEL", "t" * 40)


@pytest.fixture()
def abrir(monkeypatch, configurado):
    """Sustituye la apertura HTTP: guarda la petición y devuelve lo programado."""
    vistas = []

    class Respuesta:
        status = 201

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"id": 12}'

    def falso(peticion, timeout=None):
        vistas.append((peticion, timeout))
        return Respuesta()

    monkeypatch.setattr(hub_encuestas, "_ABRIR", falso)
    return vistas


def test_sin_variables_no_llama(monkeypatch):
    monkeypatch.delenv("HUB_URL", raising=False)
    monkeypatch.delenv("HUB_TOKEN_PANEL", raising=False)
    with pytest.raises(hub_encuestas.HubSinConfigurar):
        hub_encuestas.llamar("GET", "/v1/encuestas/catalogo", QUIEN)
    assert hub_encuestas.reenviar("GET", "/v1/encuestas/catalogo", QUIEN).status_code == 503


def test_post_lleva_identidad_clave_y_token(abrir):
    estado, datos = hub_encuestas.llamar("POST", "/v1/contratos", QUIEN, {"empresa": "Pizzería Prueba"},
                                         clave="6f1c1d7e-3c1b-4c7a-9a55-0c8f4b7a2e10")
    peticion, timeout = abrir[-1]
    assert (estado, datos) == (201, {"id": 12})
    assert peticion.full_url == "http://hub:8000/v1/contratos" and peticion.get_method() == "POST"
    assert peticion.get_header("Authorization") == "Bearer " + "t" * 40
    assert peticion.get_header("X-usuario") == "vendedora@example.com"
    assert peticion.get_header("X-rol") == "comercial"
    assert peticion.get_header("Idempotency-key") == "6f1c1d7e-3c1b-4c7a-9a55-0c8f4b7a2e10"
    assert json.loads(peticion.data) == {"empresa": "Pizzería Prueba"}
    assert timeout and timeout <= 10


def test_get_sin_clave_ni_cuerpo(abrir):
    hub_encuestas.llamar("GET", "/v1/encuestas/catalogo", ("duena@example.com", "admin"))
    peticion, _ = abrir[-1]
    assert peticion.get_header("Idempotency-key") is None and peticion.data is None
    assert peticion.get_header("X-rol") == "admin"


def test_post_sin_clave_no_sale(abrir):
    with pytest.raises(ValueError):
        hub_encuestas.llamar("POST", "/v1/contratos", QUIEN, {"empresa": "x"})
    assert abrir == []


class _Redirige(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - nombre fijado por http.server
        self.send_response(302)
        self.send_header("Location", "http://127.0.0.1:9/robado")
        self.end_headers()

    def log_message(self, *a):
        pass


def test_no_sigue_redirecciones(monkeypatch):
    servidor = HTTPServer(("127.0.0.1", 0), _Redirige)
    hilo = threading.Thread(target=servidor.handle_request, daemon=True)
    hilo.start()
    monkeypatch.setenv("HUB_URL", "http://127.0.0.1:%d" % servidor.server_port)
    monkeypatch.setenv("HUB_TOKEN_PANEL", "t" * 40)
    try:
        r = hub_encuestas.reenviar("GET", "/v1/encuestas/catalogo", QUIEN)
    finally:
        hilo.join(5)
        servidor.server_close()
    assert r.status_code == 502


def _hub_responde(monkeypatch, estado, cuerpo):
    monkeypatch.setattr(hub_encuestas, "llamar", lambda *a, **k: (estado, cuerpo))


@pytest.mark.parametrize("estado, esperado", [(401, 502), (403, 403), (422, 422), (404, 404), (201, 201)])
def test_los_estados_del_hub(monkeypatch, estado, esperado):
    _hub_responde(monkeypatch, estado, {"detail": "x"})
    r = hub_encuestas.reenviar("GET", "/v1/contratos", QUIEN)
    assert r.status_code == esperado and r.headers["cache-control"] == "no-store"


def test_la_llave_rechazada_no_se_confunde_con_la_sesion(monkeypatch):
    _hub_responde(monkeypatch, 401, {"detail": "no autorizado"})
    r = hub_encuestas.reenviar("GET", "/v1/contratos", QUIEN)
    assert json.loads(r.body)["detail"] == "El panel no tiene acceso al Hub"


def test_hub_caido_502(monkeypatch):
    monkeypatch.setenv("HUB_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("HUB_TOKEN_PANEL", "t" * 40)
    assert hub_encuestas.reenviar("GET", "/v1/contratos", QUIEN).status_code == 502


def test_no_escribe_datos_personales_en_los_logs(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    _hub_responde(monkeypatch, 500, {"detail": "fallo con responsable@example.com"})
    hub_encuestas.reenviar("POST", "/v1/contratos", QUIEN, {"responsable": {"correo": "responsable@example.com"}},
                           clave="6f1c1d7e-3c1b-4c7a-9a55-0c8f4b7a2e10")
    assert "responsable@example.com" not in caplog.text and "vendedora@example.com" not in caplog.text


# --- Formulario público: emisor `encuestas` (US2) ---------------------------------------------------

def test_formulario_usa_su_propio_token_y_nunca_el_del_panel(abrir, monkeypatch):
    monkeypatch.setenv("HUB_TOKEN_ENCUESTAS", "e" * 40)
    estado, _ = hub_encuestas.llamar_formulario("/v1/encuestas/abrir", {"codigo": "K7P2"})
    peticion, timeout = abrir[-1]
    assert estado == 201 and peticion.get_method() == "POST"
    assert peticion.get_header("Authorization") == "Bearer " + "e" * 40
    assert peticion.get_header("X-usuario") is None and peticion.get_header("X-rol") is None
    assert timeout and timeout <= 10


def test_formulario_sin_su_token_no_llama_aunque_haya_el_del_panel(abrir, monkeypatch):
    monkeypatch.delenv("HUB_TOKEN_ENCUESTAS", raising=False)
    with pytest.raises(hub_encuestas.HubSinConfigurar):
        hub_encuestas.llamar_formulario("/v1/encuestas/abrir", {"codigo": "K7P2"})
    assert abrir == []
