"""
Panel de encuestas: contratos, etapa inicial y ficha de Instagram (spec 007, US1; T027/T028/T029; contrato E1).

El panel es la cara del Hub y no decide nada. Lo propio de aquí: solo entra quien tiene sesión, la identidad que
recibe el Hub sale de la SESIÓN (un comercial no puede hacerse pasar por otro), los POST solo aceptan JSON (regla
anti-CSRF del panel), cada POST trae su Idempotency-Key y se reenvía tal cual, y las páginas escriben los datos
como texto.
"""

import pytest
from fastapi.testclient import TestClient

from app import hub_encuestas
from app import main as app_main
from app import models
from app.auth import sesion
from app.database import SessionLocal

CLAVE = "0b9c3a52-6c0e-4f0a-8d7e-2a1f5e9b7c44"


@pytest.fixture(scope="module")
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture()
def cliente():
    c = TestClient(app_main.app)
    c.cookies.clear()
    return c


@pytest.fixture()
def hub(monkeypatch):
    """Hub simulado: registra (método, ruta, quién, cuerpo, clave) y devuelve lo programado."""
    llamadas, respuestas = [], {}

    def falso(metodo, ruta, quien, cuerpo=None, clave=None):
        llamadas.append((metodo, ruta, quien, cuerpo, clave))
        return respuestas.get((metodo, ruta), (200, {"ok": True}))

    monkeypatch.setattr(hub_encuestas, "llamar", falso)
    return llamadas, respuestas


def _alta(db, email, rol):
    u = db.query(models.PanelUser).filter(models.PanelUser.email == email).first()
    if not u:
        u = models.PanelUser(email=email, nombre=email.split("@")[0], rol=rol, activo=True)
        db.add(u)
    u.rol, u.activo = rol, True
    db.commit()
    db.refresh(u)
    return u


def _entra(cliente, u):
    cliente.cookies.set(sesion.COOKIE, sesion.crear(u.id, u.email))


def _comercial(cliente, db):
    _entra(cliente, _alta(db, "vende.encuestas@example.com", "comercial"))


def _post(cliente, ruta, cuerpo, clave=CLAVE):
    cabeceras = {"Idempotency-Key": clave} if clave else {}
    return cliente.post(ruta, json=cuerpo, headers=cabeceras)


# --- Pantallas --------------------------------------------------------------------------------------

@pytest.mark.parametrize("ruta", ["/panel/contratos", "/panel/contratos/5/inicio"])
def test_pantallas_sin_sesion_llevan_a_la_entrada(cliente, ruta):
    r = cliente.get(ruta, follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"].startswith("/panel/entrar?destino=")


@pytest.mark.parametrize("ruta", ["/panel/contratos", "/panel/contratos/5/inicio", "/panel/contratos/5/ficha_ig"])
def test_pantallas_con_sesion_sin_cache_y_solo_texto(cliente, db, ruta):
    _comercial(cliente, db)
    r = cliente.get(ruta)
    assert r.status_code == 200 and r.headers.get("cache-control") == "no-store"
    assert "innerHTML" not in r.text and "textContent" in r.text
    assert '<script src="/static/encuestas_panel.js">' in r.text and "new Envio(" in r.text


def test_el_envio_reutiliza_la_clave_y_escribe_como_texto(cliente):
    js = cliente.get("/static/encuestas_panel.js").text
    assert "'Idempotency-Key': this.clave" in js and "if (r.status < 500) this.clave = nuevaClave()" in js
    assert "innerHTML" not in js and "textContent" in js


def test_pantalla_de_llenar_solo_etapas_del_panel(cliente, db):
    _comercial(cliente, db)
    assert cliente.get("/panel/contratos/5/cierre").status_code == 404


def test_rol_desconocido_no_entra(cliente, db, hub):
    _entra(cliente, _alta(db, "lector.encuestas@example.com", "lector"))
    assert cliente.get("/panel/contratos").status_code == 403
    assert cliente.get("/api/panel/encuestas/catalogo").status_code == 403
    assert hub[0] == []


def test_el_compositor_enlaza_la_pantalla():
    with open(app_main.os.path.join(app_main.BASE_DIR, "static", "email", "compositor.html"), encoding="utf-8") as f:
        assert 'href="/panel/contratos"' in f.read()


# --- API: sesión e identidad ------------------------------------------------------------------------

@pytest.mark.parametrize("metodo, ruta", [
    ("GET", "/api/panel/encuestas/catalogo"), ("GET", "/api/panel/contratos"),
    ("GET", "/api/panel/contratos/5/encuesta/inicio"), ("POST", "/api/panel/contratos"),
    ("POST", "/api/panel/respuestas"),
])
def test_api_sin_sesion_401(cliente, hub, metodo, ruta):
    r = cliente.request(metodo, ruta, json={}, headers={"Idempotency-Key": CLAVE})
    assert r.status_code == 401 and hub[0] == []


def test_lista_pasa_la_identidad_de_la_sesion(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("GET", "/v1/contratos?estado=activo&incompletos=1")] = (200, {"contratos": [{"id": 3}]})
    _comercial(cliente, db)
    r = cliente.get("/api/panel/contratos", headers={"X-Usuario": "otra@example.com", "X-Rol": "admin"})
    assert r.status_code == 200 and r.json() == {"contratos": [{"id": 3}]}
    assert llamadas[-1][:3] == ("GET", "/v1/contratos?estado=activo&incompletos=1",
                                ("vende.encuestas@example.com", "comercial"))


def test_catalogo_y_encuesta(cliente, db, hub):
    llamadas, _ = hub
    _entra(cliente, _alta(db, "duena.encuestas@example.com", "admin"))
    assert cliente.get("/api/panel/encuestas/catalogo").status_code == 200
    assert llamadas[-1][:3] == ("GET", "/v1/encuestas/catalogo", ("duena.encuestas@example.com", "admin"))
    assert cliente.get("/api/panel/contratos/7/encuesta/ficha_ig").status_code == 200
    assert llamadas[-1][1] == "/v1/contratos/7/encuesta/ficha_ig"


def test_encuesta_de_otra_etapa_404_sin_llamar(cliente, db, hub):
    _comercial(cliente, db)
    assert cliente.get("/api/panel/contratos/7/encuesta/cierre").status_code == 404
    assert hub[0] == []


# --- API: POST ------------------------------------------------------------------------------------

CONTRATO = {
    "empresa": "Pizzería Prueba", "responsable": {"nombre": "Ana Prueba", "correo": "ana@example.com"},
    "tipo": "recurrente", "inicio": "2026-10-01", "fin": "2026-12-31",
    "servicios": [{"servicio": "LED_CHACAO", "desde": "2026-10-01", "hasta": "2026-12-31"}],
    "consentimiento_servicio": {"aceptado": True, "version_texto": 1},
}


def test_registrar_contrato_reenvia_la_clave_y_firma_con_la_sesion(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("POST", "/v1/contratos")] = (201, {"id": 41})
    _comercial(cliente, db)
    r = _post(cliente, "/api/panel/contratos", {**CONTRATO, "vendedor": "otra@example.com", "usuario": "x"})
    assert r.status_code == 201 and r.json() == {"id": 41}
    metodo, ruta, quien, cuerpo, clave = llamadas[-1]
    assert (metodo, ruta, quien, clave) == ("POST", "/v1/contratos", ("vende.encuestas@example.com", "comercial"),
                                            CLAVE)
    assert cuerpo == CONTRATO  # lo que no es del contrato E1 no viaja


def test_post_sin_json_415(cliente, db, hub):
    _comercial(cliente, db)
    r = cliente.post("/api/panel/contratos", data={"empresa": "x"}, headers={"Idempotency-Key": CLAVE})
    assert r.status_code == 415 and hub[0] == []


@pytest.mark.parametrize("clave", [None, "", "no-es-un-uuid", "123"])
def test_post_sin_clave_valida_400(cliente, db, hub, clave):
    _comercial(cliente, db)
    assert _post(cliente, "/api/panel/contratos", CONTRATO, clave=clave).status_code == 400
    assert _post(cliente, "/api/panel/respuestas", {"contrato_id": 1}, clave=clave).status_code == 400
    assert hub[0] == []


def test_post_con_cuerpo_que_no_es_objeto_400(cliente, db, hub):
    _comercial(cliente, db)
    assert _post(cliente, "/api/panel/contratos", [1, 2]).status_code == 400
    assert hub[0] == []


def test_respuesta_del_panel(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("POST", "/v1/respuestas/panel")] = (201, {"respuesta_id": 9})
    _comercial(cliente, db)
    cuerpo = {"contrato_id": 41, "etapa": "inicio", "encuesta_id": 2,
              "items": [{"pregunta_version_id": 11, "opciones": ["AMBAS"]}]}
    r = _post(cliente, "/api/panel/respuestas", {**cuerpo, "respondida_por": "otra@example.com", "asistida": True})
    assert r.status_code == 201 and r.json() == {"respuesta_id": 9}
    assert llamadas[-1] == ("POST", "/v1/respuestas/panel", ("vende.encuestas@example.com", "comercial"), cuerpo,
                            CLAVE)


def test_los_errores_de_validacion_del_hub_llegan_al_panel(cliente, db, hub):
    _, respuestas = hub
    errores = {"errores": [{"pregunta": "A02", "motivo": "condición no cumplida"}]}
    respuestas[("POST", "/v1/respuestas/panel")] = (422, errores)
    _comercial(cliente, db)
    r = _post(cliente, "/api/panel/respuestas", {"contrato_id": 41, "etapa": "inicio", "encuesta_id": 2, "items": []})
    assert r.status_code == 422 and r.json() == errores


# --- Correcciones de la revisión de US1 ---------------------------------------------------------------

@pytest.mark.parametrize("etapa", ["cierre", "entrega_b1", "", None, 3])
def test_respuesta_solo_de_etapas_del_panel(cliente, db, hub, etapa):
    """El panel solo llena la etapa inicial y la ficha IG; `asistida` (entrega y cierre) no se acepta aquí."""
    _comercial(cliente, db)
    r = _post(cliente, "/api/panel/respuestas", {"contrato_id": 41, "etapa": etapa, "encuesta_id": 2, "items": [],
                                                 "asistida": True})
    assert r.status_code == 400 and hub[0] == []


@pytest.mark.parametrize("ruta", ["/api/panel/contratos", "/api/panel/respuestas"])
def test_cuerpo_demasiado_grande_413(cliente, db, hub, ruta):
    _comercial(cliente, db)
    grande = {"contrato_id": 41, "etapa": "inicio", "empresa": "x" * (64 * 1024)}
    assert _post(cliente, ruta, grande).status_code == 413
    assert hub[0] == []


def _js(cliente):
    return cliente.get("/static/encuestas_panel.js").text


def test_motivos_del_hub_en_espanol(cliente):
    js = _js(cliente)
    for motivo in ("obligatoria_faltante", "fuera_de_escala", "demasiadas_opciones", "opcion_invalida",
                   "etapa_no_disponible", "reemplaza_a_no_vigente", "consentimiento_sin_aprobar", "texto_largo"):
        assert motivo + ":" in js
    assert "function motivo(" in js and "campos" in js


def test_un_401_lleva_a_la_entrada_en_cualquier_llamada(cliente):
    js = _js(cliente)
    assert js.count("irAEntrar(") >= 3  # definición + GET + POST


def test_otro_cual_abre_texto(cliente, db):
    _comercial(cliente, db)
    html = cliente.get("/panel/contratos/5/inicio").text
    assert '<script src="/static/encuestas_preguntas.js">' in html
    js = cliente.get("/static/encuestas_preguntas.js").text
    assert "abre_texto" in js and "maxLength = 200" in js and "innerHTML" not in js


def test_consentimiento_sin_aprobar_desactiva_la_casilla(cliente, db):
    _comercial(cliente, db)
    html = cliente.get("/panel/contratos").text
    assert "Texto pendiente de aprobación del dueño: el contrato se registra sin consentimiento de servicio" in html
    assert "aprobado" in html


# --- US2: hitos, invitaciones y recordatorio (T042) -------------------------------------------------

def test_lista_de_activos_para_los_hitos(cliente, db, hub):
    llamadas, _ = hub
    _comercial(cliente, db)
    assert cliente.get("/api/panel/contratos?incompletos=0").status_code == 200
    assert llamadas[-1][1] == "/v1/contratos?estado=activo"


def test_marcar_hito_reenvia_con_clave(cliente, db, hub):
    llamadas, respuestas = hub
    invitacion = {"hito_id": 1, "invitacion": {"invitacion_id": 8, "canal": "manual", "estado": "creada",
                                               "codigo": "K7P2", "enlace": "https://x/e/K7P2", "mensaje": "Hola"}}
    respuestas[("POST", "/v1/contratos/7/hitos")] = (201, invitacion)
    _comercial(cliente, db)
    cuerpo = {"tipo": "salida_al_aire", "ocurrido_en": "2026-10-21T10:00:00-04:00"}
    r = _post(cliente, "/api/panel/contratos/7/hitos", {**cuerpo, "vendedor": "otra@example.com"})
    assert r.status_code == 201 and r.json() == invitacion
    assert llamadas[-1] == ("POST", "/v1/contratos/7/hitos", ("vende.encuestas@example.com", "comercial"), cuerpo,
                            CLAVE)


@pytest.mark.parametrize("tipo", ["cierre", "", None])
def test_hito_desconocido_400(cliente, db, hub, tipo):
    _comercial(cliente, db)
    assert _post(cliente, "/api/panel/contratos/7/hitos", {"tipo": tipo}).status_code == 400
    assert hub[0] == []


def test_recordatorio_manual(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("POST", "/v1/invitaciones/9/codigo-nuevo")] = (409, {"motivo": "ya_recordada"})
    _comercial(cliente, db)
    r = _post(cliente, "/api/panel/invitaciones/9/codigo-nuevo", {"cualquier": "cosa"})
    assert r.status_code == 409
    assert llamadas[-1] == ("POST", "/v1/invitaciones/9/codigo-nuevo", ("vende.encuestas@example.com", "comercial"),
                            {}, CLAVE)


@pytest.mark.parametrize("ruta", ["/api/panel/contratos/7/hitos", "/api/panel/invitaciones/9/codigo-nuevo"])
def test_post_de_us2_con_las_mismas_reglas(cliente, db, hub, ruta):
    _comercial(cliente, db)
    assert _post(cliente, ruta, {"tipo": "salida_al_aire"}, clave=None).status_code == 400
    assert cliente.post(ruta, data={"tipo": "x"}, headers={"Idempotency-Key": CLAVE}).status_code == 415
    assert _post(cliente, ruta, {"tipo": "salida_al_aire", "x": "y" * (64 * 1024)}).status_code == 413
    assert hub[0] == []


def test_pantalla_de_contratos_con_hitos_e_invitaciones(cliente, db):
    _comercial(cliente, db)
    html = cliente.get("/panel/contratos").text
    for texto in ("Marcar arte aprobado", "Marcar salida al aire", "PROD_VIDEO", "Copiar mensaje y enlace",
                  "Sin consentimiento: no se puede enviar", "Recordatorio", "/codigo-nuevo", "/hitos"):
        assert texto in html


# --- Revisión de US2 ----------------------------------------------------------------------------------

def _sin_bucle():
    """True si quien llama corre fuera del bucle de eventos (en el pool de hilos)."""
    import asyncio
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return True
    return False


def test_las_rutas_async_no_bloquean_el_bucle(cliente, db, monkeypatch):
    fuera = []

    def falso(metodo, ruta, quien, cuerpo=None, clave=None):
        fuera.append(_sin_bucle())
        return 201, {}

    monkeypatch.setattr(hub_encuestas, "llamar", falso)
    _comercial(cliente, db)
    _post(cliente, "/api/panel/contratos", CONTRATO)
    _post(cliente, "/api/panel/respuestas", {"contrato_id": 1, "etapa": "inicio", "encuesta_id": 2, "items": []})
    _post(cliente, "/api/panel/contratos/7/hitos", {"tipo": "salida_al_aire"})
    _post(cliente, "/api/panel/invitaciones/9/codigo-nuevo", {})
    assert fuera == [True, True, True, True]


def test_cuerpo_sin_content_length_se_corta(cliente, db, hub):
    _comercial(cliente, db)

    def trozos():
        yield b'{"empresa": "'
        for _ in range(100):
            yield b"x" * 1024

    r = cliente.post("/api/panel/contratos", content=trozos(),
                     headers={"Content-Type": "application/json", "Idempotency-Key": CLAVE})
    assert r.status_code == 413 and hub[0] == []


ASISTIDA = {"contrato_id": 41, "etapa": "entrega_b1", "encuesta_id": 2, "asistida": True, "invitacion_id": 8,
            "items": [{"pregunta_version_id": 31, "valor": 4}]}


def test_respuesta_asistida_de_entrega(cliente, db, hub):
    llamadas, respuestas = hub
    respuestas[("POST", "/v1/respuestas/panel")] = (201, {"respuesta_id": 10})
    _comercial(cliente, db)
    assert _post(cliente, "/api/panel/respuestas", ASISTIDA).status_code == 201
    assert llamadas[-1][3] == ASISTIDA


@pytest.mark.parametrize("quitar, poner", [
    ("asistida", {}), ("invitacion_id", {}), (None, {"asistida": False}), (None, {"invitacion_id": "x"}),
    (None, {"etapa": "entrega_b9"}), (None, {"etapa": "cierre"}),
])
def test_entrega_solo_asistida_y_con_invitacion(cliente, db, hub, quitar, poner):
    cuerpo = {k: v for k, v in ASISTIDA.items() if k != quitar}
    _comercial(cliente, db)
    assert _post(cliente, "/api/panel/respuestas", {**cuerpo, **poner}).status_code == 400
    assert hub[0] == []


def test_inicio_no_lleva_asistida_ni_invitacion(cliente, db, hub):
    llamadas, _ = hub
    _comercial(cliente, db)
    _post(cliente, "/api/panel/respuestas", {**ASISTIDA, "etapa": "inicio"})
    assert "asistida" not in llamadas[-1][3] and "invitacion_id" not in llamadas[-1][3]


def test_encuesta_de_la_invitacion(cliente, db, hub):
    llamadas, _ = hub
    _comercial(cliente, db)
    assert cliente.get("/api/panel/invitaciones/8/encuesta").status_code == 200
    assert llamadas[-1][:2] == ("GET", "/v1/invitaciones/8/encuesta")


def test_pantalla_de_respuesta_asistida(cliente, db):
    _comercial(cliente, db)
    r = cliente.get("/panel/contratos/5/invitaciones/8")
    assert r.status_code == 200 and "Respuesta asistida: se marca y se analiza aparte" in r.text


def test_vocabulario_real_del_hub(cliente, db):
    _comercial(cliente, db)
    html = cliente.get("/panel/contratos").text
    js = cliente.get("/static/encuestas_panel.js").text
    for texto in ("En espera por la regla de 14 días", "Hito registrado: la encuesta sale cuando se cumplan los 14 días",
                  "Responder con el cliente", "'enviada', 'abierta'", "fallida", "abierta", "creada"):
        assert texto in html, texto
    assert "pendiente:" not in html
    for motivo in ("ya_recordada:", "cerrada:", "retenida:", "hito_ya_registrado:", "sin_consentimiento:"):
        assert motivo in js, motivo
    assert "Array.isArray(res.datos.errores)" in js
