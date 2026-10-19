"""T070 · el enlace fijo sirve la última versión aprobada, registra la vista y encola material.visto (FR-025)."""

import io

from PIL import Image

from app import hub_salida
from app.database import SessionLocal
from app.magnets.modelos import VistaMaterial
from app.models import HubSalida
from tests.util_magnets import aprobar_todo, cliente, material_propio


def _vistas(contacto_token):
    db = SessionLocal()
    try:
        return db.query(VistaMaterial).filter(VistaMaterial.contacto_token == contacto_token).all()
    finally:
        db.close()


def test_registra_la_vista_y_la_avisa_al_hub(monkeypatch):
    monkeypatch.setenv("HUB_URL", "http://hub:8000")
    monkeypatch.setenv("HUB_TOKEN_ACORTADOR", "t" * 40)
    mat = material_propio()
    aprobar_todo(cliente("admin"), mat)
    r = cliente().get(f"/m/{mat['slug']}?c=tok_Vista123", headers={"user-agent": "Mozilla/5.0 (iPhone) Mobile"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    (vista,) = _vistas("tok_Vista123")
    assert vista.formato == "web" and vista.es_robot is False
    db = SessionLocal()
    try:
        (fila,) = db.query(HubSalida).filter(HubSalida.id_en_canal == f"vista:{vista.id}").all()
    finally:
        db.close()
    sobre = hub_salida.sobre(fila)
    assert sobre["tipo"] == "material.visto" and sobre["canal"] == "acortador"
    assert sobre["datos"] == {"material": mat["clave"], "version": 1, "formato": "web", "es_robot": False}
    assert sobre["identificadores"] == [{"tipo": "contact_token", "valor": "tok_Vista123"}]


def test_un_codigo_que_no_es_opaco_no_se_guarda():
    mat = material_propio()
    aprobar_todo(cliente("admin"), mat)
    assert cliente().get(f"/m/{mat['slug']}?c=juan@correo.com").status_code == 200
    assert _vistas("juan@correo.com") == []


def test_tarjeta_png_1080x1350():
    mat = material_propio()
    aprobar_todo(cliente("admin"), mat)
    r = cliente().get(f"/m/{mat['slug']}?formato=tarjeta&c=tok_Tarjeta1")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(r.content)).size == (1080, 1350)
    (vista,) = _vistas("tok_Tarjeta1")
    assert vista.formato == "tarjeta"


def test_correo_con_imagenes_absolutas_y_firma():
    mat = material_propio()
    aprobar_todo(cliente("admin"), mat)
    r = cliente("comercial").get(f"/api/magnets/materiales/{mat['clave']}/correo")
    assert r.status_code == 200
    assert 'src="https://links.centauroads.com/static/email/logo_h_black.png"' in r.text and "fonts.googleapis" not in r.text
    assert 'width="600"' in r.text and "Visibilidad que conecta" in r.text


def test_vista_previa_del_borrador_solo_para_administradores():
    mat = material_propio()
    assert cliente("comercial").get(f"/api/magnets/materiales/{mat['clave']}/vista-previa").status_code == 403
    r = cliente("admin").get(f"/api/magnets/materiales/{mat['clave']}/vista-previa")
    assert r.status_code == 200 and "en borrador, no publicada" in r.text
