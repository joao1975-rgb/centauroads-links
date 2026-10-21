"""
Formulario público de encuestas (spec 007, US2; T036; contratos U1 y E2).

Lo único público de la feature. El código de la encuesta es la credencial, así que aquí se prueba lo que frena a
quien intenta adivinarlo o abusar: límite por IP (la última de X-Forwarded-For) en TODAS las rutas /e, los 404
cuentan doble, Turnstile validado en el servidor al enviar, baja en un clic sin Turnstile (RFC 8058), cabeceras que
no dejan el código en cachés, buscadores ni Referer, y avisos de «respondida» o «caducada» que no nombran a la
empresa. El Hub está simulado; el cliente hacia él se prueba en test_hub_encuestas.py.
"""

import json

import pytest
from fastapi.testclient import TestClient

from app import encuestas_publicas, hub_encuestas
from app import main as app_main

CODIGO = "K7P29XQM4TREB8NWH3CD6VJAPZ"
CON_GUIONES = "K7P2-9XQM-4TRE-B8NW-H3CD-6VJA-PZ"
ABRIR = "/v1/encuestas/abrir"
ENVIAR = "/v1/encuestas/enviar"
BAJA = "/v1/encuestas/baja"
ENCUESTA = {
    "encuesta_id": 3, "clave_borrador": "b-123", "etapa": "entrega_b1", "modo": "identificada",
    "preguntas": [{"pregunta_version_id": 31, "codigo": "B01", "texto": "</script><script>alert(1)</script>",
                   "tipo": "escala", "obligatoria": True, "condicion": None, "opciones": None,
                   "maximo_elecciones": None,
                   "escala": {"codigo": "CSAT5", "puntos": 5, "valor_minimo": 1, "admite_no_aplica": True,
                              "etiquetas": ["Muy mal", "Mal", "Regular", "Bien", "Muy bien"]}}],
    "prellenado": {}, "contexto": {"empresa": "Pizzería Prueba", "servicios": ["Pantalla LED Chacao"]},
}


@pytest.fixture(autouse=True)
def _limites_a_cero():
    encuestas_publicas.reinicia()
    yield
    encuestas_publicas.reinicia()


@pytest.fixture()
def cliente():
    c = TestClient(app_main.app)
    c.cookies.clear()
    return c


@pytest.fixture()
def hub(monkeypatch):
    """Hub simulado para el emisor `encuestas`: registra (ruta, cuerpo) y devuelve lo programado."""
    llamadas, respuestas = [], {ABRIR: (200, ENCUESTA), ENVIAR: (201, {"respuesta_id": 5}), BAJA: (200, {})}

    def falso(ruta, cuerpo):
        llamadas.append((ruta, cuerpo))
        return respuestas[ruta]

    monkeypatch.setattr(hub_encuestas, "llamar_formulario", falso)
    return llamadas, respuestas


@pytest.fixture()
def turnstile(monkeypatch):
    """Turnstile simulado: acepta solo el token «bueno»."""
    vistos = []
    monkeypatch.setenv("TURNSTILE_SECRET", "secreto-de-prueba")
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "clave-sitio-prueba")

    def falso(token, ip):
        vistos.append((token, ip))
        return token == "bueno"

    monkeypatch.setattr(encuestas_publicas, "verificar_turnstile", falso)
    return vistos


def _enviar(cliente, token="bueno", ip=None, **extra):
    cuerpo = {"items": [{"pregunta_version_id": 31, "valor": 4}], "iniciada_en": "2026-10-21T10:00:00-04:00",
              "turnstile": token, **extra}
    cabeceras = {"X-Forwarded-For": ip} if ip else {}
    return cliente.post("/e/" + CODIGO, json=cuerpo, headers=cabeceras)


def _cabeceras_privadas(r):
    assert r.headers.get("cache-control") == "no-store"
    assert r.headers.get("referrer-policy") == "no-referrer"
    assert r.headers.get("x-robots-tag") == "noindex"
    assert r.headers.get("x-content-type-options") == "nosniff"
    csp = r.headers.get("content-security-policy", "")
    for parte in ("frame-ancestors 'none'", "https://challenges.cloudflare.com", "https://fonts.googleapis.com",
                  "https://fonts.gstatic.com"):
        assert parte in csp


# --- Código ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("tecleado, esperado", [
    (CON_GUIONES, CODIGO), (CON_GUIONES.lower(), CODIGO), (" k7p2 9xqm-4tre b8nw-h3cd-6vja-pz ", CODIGO),
    ("K7P2-9XQM-4TRE-B8NW-H3CD-6VJA-PO", CODIGO[:-1] + "0"), ("K7P2-9XQM-4TRE-B8NW-H3CD-6VJA-Pi", CODIGO[:-1] + "1"),
    ("K7P2-9XQM-4TRE-B8NW-H3CD-6VJA-PL", CODIGO[:-1] + "1"),
    ("K7P2-9XQM", None), ("K7P2-9XQM-4TRE-B8NW-H3CD-6VJA-PU", None), ("", None), ("<script>", None),
])
def test_normaliza_el_codigo(tecleado, esperado):
    assert encuestas_publicas.normalizar(tecleado) == esperado


def test_teclear_normaliza_y_redirige(cliente, hub):
    r = cliente.post("/e", data={"codigo": CON_GUIONES.lower()}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/e/" + CODIGO
    _cabeceras_privadas(r)
    assert hub[0] == []


def test_teclear_un_codigo_imposible_no_llama_al_hub(cliente, hub):
    r = cliente.post("/e", data={"codigo": "hola"}, follow_redirects=False)
    assert r.status_code == 400 and "código" in r.text and hub[0] == []


def test_pagina_para_teclear(cliente):
    r = cliente.get("/e")
    assert r.status_code == 200 and 'action="/e"' in r.text and 'name="codigo"' in r.text
    _cabeceras_privadas(r)


# --- Abrir ------------------------------------------------------------------------------------------

def test_abrir_con_guiones_llama_al_hub_con_el_codigo_normalizado(cliente, hub, turnstile):
    r = cliente.get("/e/" + CON_GUIONES)
    assert r.status_code == 200 and hub[0] == [(ABRIR, {"codigo": CODIGO})]
    _cabeceras_privadas(r)
    assert "innerHTML" not in r.text and "/static/encuestas.js" in r.text
    assert "</script><script>alert(1)" not in r.text  # los datos van como JSON escapado, no como HTML
    assert "clave-sitio-prueba" in r.text and "Visibilidad que conecta" in r.text and "Montserrat" in r.text


@pytest.mark.parametrize("motivo, frase", [("respondida", "ya fue respondida"), ("caducada", "caducó")])
def test_410_avisa_sin_nombrar_a_la_empresa(cliente, hub, motivo, frase):
    hub[1][ABRIR] = (410, {"motivo": motivo, "empresa": "Pizzería Prueba"})
    r = cliente.get("/e/" + CODIGO)
    assert r.status_code == 410 and frase in r.text and "asesor" in r.text
    assert "Pizzería" not in r.text
    _cabeceras_privadas(r)


def test_codigo_inexistente_404_generico(cliente, hub):
    hub[1][ABRIR] = (404, {"detail": "no_encontrado"})
    r = cliente.get("/e/" + CODIGO)
    assert r.status_code == 404 and "no_encontrado" not in r.text
    _cabeceras_privadas(r)


def test_codigo_con_forma_imposible_404_sin_llamar(cliente, hub):
    assert cliente.get("/e/NO-ES-UN-CODIGO").status_code == 404 and hub[0] == []


def test_hub_sin_configurar_503(cliente, monkeypatch):
    monkeypatch.delenv("HUB_TOKEN_ENCUESTAS", raising=False)
    r = cliente.get("/e/" + CODIGO)
    assert r.status_code == 503
    _cabeceras_privadas(r)


def test_hub_caido_502(cliente, hub):
    hub[1][ABRIR] = (500, {})
    assert cliente.get("/e/" + CODIGO).status_code == 502


# --- Límites por IP --------------------------------------------------------------------------------

def test_abrir_30_por_minuto_luego_429(cliente, hub):
    for _ in range(30):
        assert cliente.get("/e/" + CODIGO, headers={"X-Forwarded-For": "9.9.9.9"}).status_code == 200
    r = cliente.get("/e/" + CODIGO, headers={"X-Forwarded-For": "9.9.9.9"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0 and "minuto" in r.text
    _cabeceras_privadas(r)


def test_los_404_cuentan_doble(cliente, hub):
    hub[1][ABRIR] = (404, {"detail": "no_encontrado"})
    for _ in range(15):
        assert cliente.get("/e/" + CODIGO).status_code == 404
    assert cliente.get("/e/" + CODIGO).status_code == 429


def test_cuenta_la_ultima_ip_de_x_forwarded_for(cliente, hub):
    for _ in range(30):
        cliente.get("/e", headers={"X-Forwarded-For": "1.1.1.1, 9.9.9.9"})
    assert cliente.get("/e", headers={"X-Forwarded-For": "5.5.5.5, 9.9.9.9"}).status_code == 429
    assert cliente.get("/e", headers={"X-Forwarded-For": "1.1.1.1, 8.8.8.8"}).status_code == 200


@pytest.mark.parametrize("metodo, ruta", [
    ("GET", "/e"), ("POST", "/e"), ("GET", "/e/" + CODIGO + "/baja"), ("POST", "/e/" + CODIGO + "/baja"),
])
def test_todas_las_rutas_de_abrir_tienen_limite(cliente, hub, metodo, ruta):
    for _ in range(30):
        cliente.request(metodo, ruta, data={"codigo": CODIGO}, follow_redirects=False)
    r = cliente.request(metodo, ruta, data={"codigo": CODIGO}, follow_redirects=False)
    assert r.status_code == 429 and "retry-after" in r.headers


def test_enviar_10_por_minuto_luego_429(cliente, hub, turnstile):
    for _ in range(10):
        assert _enviar(cliente, ip="7.7.7.7").status_code == 201
    r = _enviar(cliente, ip="7.7.7.7")
    assert r.status_code == 429 and "retry-after" in r.headers


# --- Enviar ----------------------------------------------------------------------------------------

def test_enviar_sin_turnstile_valido_se_rechaza(cliente, hub, turnstile):
    assert _enviar(cliente, token="").status_code == 403
    assert _enviar(cliente, token="malo").status_code == 403
    assert hub[0] == []


def test_enviar_sin_claves_de_turnstile_503(cliente, hub, monkeypatch):
    monkeypatch.delenv("TURNSTILE_SECRET", raising=False)
    r = _enviar(cliente)
    assert r.status_code == 503 and hub[0] == []
    _cabeceras_privadas(r)


def test_enviar_valido_reenvia_solo_lo_del_contrato(cliente, hub, turnstile):
    r = _enviar(cliente, ip="1.2.3.4, 4.3.2.1", codigo="OTRO", contrato_id=9)
    assert r.status_code == 201
    _cabeceras_privadas(r)
    assert hub[0] == [(ENVIAR, {"codigo": CODIGO, "items": [{"pregunta_version_id": 31, "valor": 4}],
                                "iniciada_en": "2026-10-21T10:00:00-04:00"})]
    assert turnstile == [("bueno", "4.3.2.1")]


@pytest.mark.parametrize("estado, cuerpo", [
    (409, {"detail": "respondida"}), (410, {"motivo": "caducada"}),
    (422, {"errores": [{"pregunta": "B01", "motivo": "fuera_de_escala"}]}),
])
def test_enviar_respeta_los_errores_del_hub(cliente, hub, turnstile, estado, cuerpo):
    hub[1][ENVIAR] = (estado, cuerpo)
    r = _enviar(cliente)
    assert r.status_code == estado
    if estado == 422:
        assert r.json() == cuerpo


def test_enviar_solo_json_y_con_tope(cliente, hub, turnstile):
    assert cliente.post("/e/" + CODIGO, data={"items": "x"}).status_code == 415
    assert _enviar(cliente, relleno="x" * (64 * 1024)).status_code == 413
    assert hub[0] == []


# --- Baja --------------------------------------------------------------------------------------------

def test_baja_get_pregunta_sin_llamar_al_hub(cliente, hub):
    r = cliente.get("/e/" + CON_GUIONES + "/baja")
    assert r.status_code == 200 and "¿Dejar de recibir encuestas de Centauro?" in r.text and "<form" in r.text
    _cabeceras_privadas(r)
    assert hub[0] == []


def test_baja_en_un_clic_sin_turnstile(cliente, hub):
    """RFC 8058: el cliente de correo manda un POST con List-Unsubscribe=One-Click, sin JavaScript ni Turnstile."""
    r = cliente.post("/e/" + CON_GUIONES + "/baja", data={"List-Unsubscribe": "One-Click"})
    assert r.status_code == 200 and hub[0] == [(BAJA, {"codigo": CODIGO})]
    _cabeceras_privadas(r)


def test_baja_de_codigo_inexistente_404(cliente, hub):
    hub[1][BAJA] = (404, {"detail": "no_encontrado"})
    assert cliente.post("/e/" + CODIGO + "/baja").status_code == 404


# --- Turnstile de verdad (sin red) -------------------------------------------------------------------

def test_verificar_turnstile_manda_secreto_token_e_ip(monkeypatch):
    vistas = []

    class Respuesta:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"success": vistas[-1][0].data.decode().count("response=bueno") == 1}).encode()

    monkeypatch.setenv("TURNSTILE_SECRET", "s3")
    monkeypatch.setattr(encuestas_publicas, "_ABRIR", lambda p, timeout=None: (vistas.append((p, timeout)), Respuesta())[1])
    assert encuestas_publicas.verificar_turnstile("bueno", "4.3.2.1") is True
    peticion, timeout = vistas[-1]
    assert peticion.full_url == "https://challenges.cloudflare.com/turnstile/v0/siteverify" and timeout <= 10
    assert "secret=s3" in peticion.data.decode() and "remoteip=4.3.2.1" in peticion.data.decode()
    assert encuestas_publicas.verificar_turnstile("malo", "4.3.2.1") is False
    assert encuestas_publicas.verificar_turnstile("", "4.3.2.1") is False


def test_verificar_turnstile_sin_red_rechaza(monkeypatch):
    monkeypatch.setenv("TURNSTILE_SECRET", "s3")

    def sin_red(*a, **k):
        raise OSError("caído")

    monkeypatch.setattr(encuestas_publicas, "_ABRIR", sin_red)
    assert encuestas_publicas.verificar_turnstile("bueno", "1.1.1.1") is False


# --- Revisión de US2 ----------------------------------------------------------------------------------

def _sin_bucle():
    import asyncio
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return True
    return False


def test_enviar_no_bloquea_el_bucle(cliente, monkeypatch):
    fuera = []
    monkeypatch.setenv("TURNSTILE_SECRET", "s")

    def turnstile(token, ip):
        fuera.append(("turnstile", _sin_bucle()))
        return True

    def hub(ruta, cuerpo):
        fuera.append(("hub", _sin_bucle()))
        return 201, {}

    monkeypatch.setattr(encuestas_publicas, "verificar_turnstile", turnstile)
    monkeypatch.setattr(hub_encuestas, "llamar_formulario", hub)
    assert _enviar(cliente).status_code == 201
    cliente.post("/e/" + CODIGO + "/baja")
    cliente.get("/e/" + CODIGO)
    assert fuera == [("turnstile", True), ("hub", True), ("hub", True), ("hub", True)]


@pytest.mark.parametrize("ruta", ["/e/" + CODIGO, "/e", "/e/" + CODIGO + "/baja"])
def test_cuerpo_sin_content_length_se_corta(cliente, hub, turnstile, ruta):
    def trozos():
        for _ in range(100):
            yield b"x" * 1024

    r = cliente.post(ruta, content=trozos(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and hub[0] == []


def test_content_length_grande_413_sin_leer(cliente, hub, turnstile):
    r = cliente.post("/e/" + CODIGO, content=b"{}",
                     headers={"Content-Type": "application/json", "Content-Length": str(10 ** 9)})
    assert r.status_code == 413


@pytest.mark.parametrize("ruta, esperada", [
    ("/e/" + CON_GUIONES, "/e/***"), ("/e/" + CODIGO + "/baja", "/e/***/baja"), ("/e/" + CODIGO + "?x=1", "/e/***?x=1"),
    ("/e", "/e"), ("/m/folleto", "/m/folleto"), ("/encuestas/x", "/encuestas/x"),
])
def test_el_log_de_accesos_no_guarda_codigos(ruta, esperada):
    import logging

    from app import registro
    registro_ = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                                  ("1.2.3.4:5", "GET", ruta, "1.1", 200), None)
    assert registro.OcultaCodigos().filter(registro_) is True
    assert registro_.args[2] == esperada
    assert CODIGO not in registro_.getMessage() and CON_GUIONES not in registro_.getMessage()


def test_el_filtro_esta_puesto_en_el_log_de_uvicorn():
    import logging

    from app import registro
    assert any(isinstance(f, registro.OcultaCodigos) for f in logging.getLogger("uvicorn.access").filters)


def test_enter_en_cual_no_envia(cliente):
    js = cliente.get("/static/encuestas_preguntas.js").text
    assert "'Enter'" in js and "preventDefault" in js
