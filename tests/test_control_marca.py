"""T067 · control de marca (FR-024, R11): cada regla falla sola y un material correcto pasa."""

import pytest
from PIL import Image

from app.magnets import control_marca as cm
from app.magnets import motor
from tests.util_magnets import PORTADA, PRECIOS


def _bloques(**cambios):
    portada = {**PORTADA, **cambios.pop("portada", {})}
    precios = {**PRECIOS, **cambios.pop("precios", {})}
    return [{"tipo": "portada", "contenido": portada}, {"tipo": "precios", "contenido": precios}]


def _reglas(html=None, bloques=None, autorizados=frozenset()):
    bloques = bloques or _bloques()
    return {f["regla"] for f in cm.revisar(html or motor.render("Prueba", bloques), bloques, autorizados)}


def test_un_material_correcto_pasa():
    assert _reglas() == set()


def test_contraste():
    assert cm.contraste("#FFFFFF", "#000000") == pytest.approx(21, rel=0.01)
    assert cm.contraste("#B35E0A", "#FFFFFF") >= 4.5 and cm.contraste("#F79131", "#FFFFFF") < 4.5
    html = motor.render("Prueba", _bloques()).replace("color:#16141D;padding:32px", "color:#F79131;padding:32px", 1)
    assert "contraste" in _reglas(html)


def test_paleta():
    html = motor.render("Prueba", _bloques()).replace("#85439A", "#123456", 1)
    assert "paleta" in _reglas(html)


def test_fondo_del_logo():
    html = motor.render("Prueba", _bloques()).replace("logo_h_black.png", "logo_h_light.png")
    assert "logo" in _reglas(html)


def test_los_fondos_de_logo_coinciden_con_los_archivos():
    for nombre, color in cm.LOGOS.items():
        r, g, b = Image.open(f"app/static/email/{nombre}.png").convert("RGB").getpixel((1, 1))
        assert "#%02X%02X%02X" % (r, g, b) == color


def test_tipografia_de_titulares():
    html = motor.render("Prueba", _bloques()).replace("font-family:Montserrat", "font-family:Comic Sans")
    assert "tipografia" in _reglas(html)


def test_firma_obligatoria():
    html = motor.render("Prueba", _bloques()).replace(cm.FIRMA, "Otra firma")
    assert "firma" in _reglas(html)


@pytest.mark.parametrize("marcador", ["[A]", "[N]", "[fecha]", "{{ nombre }}", "XXX", "TODO"])
def test_marcadores_sin_reemplazar(marcador):
    assert "marcadores" in _reglas(bloques=_bloques(portada={"subtitulo": f"Desde {marcador} al mes"}))


def test_todo_en_espanol_no_es_marcador():
    assert "marcadores" not in _reglas(bloques=_bloques(portada={"titulo": "Todo para tu campaña"}))


def test_vigencia_y_fuente_de_precios():
    assert "vigencia_fuente" in _reglas(bloques=_bloques(precios={"vigencia": ""}))
    assert "vigencia_fuente" in _reglas(bloques=_bloques(precios={"fuente": ""}))


def test_cada_cifra_con_fuente():
    cifras = {"cifras": [{"valor": "120.000", "texto": "impactos al día", "fuente": ""}]}
    assert "vigencia_fuente" in _reglas(bloques=_bloques(portada=cifras))


def test_prueba_social_solo_autorizada():
    bloques = _bloques(portada={"anunciantes": ["Marca Ejemplo"]})
    assert "prueba_social" in _reglas(bloques=bloques)
    assert "prueba_social" not in _reglas(bloques=bloques, autorizados={"marca ejemplo"})


@pytest.mark.parametrize("frase", ["Síguenos para recibir el tarifario", "Solo para seguidores",
                                   "Para descargarlo debes seguirnos", "Comenta TARIFA para recibirlo",
                                   "Follow us"])
def test_frases_de_condicionamiento(frase):
    assert "condicionamiento" in _reglas(bloques=_bloques(portada={"subtitulo": frase}))


def test_invitar_a_escribir_no_es_condicionar():
    assert "condicionamiento" not in _reglas(bloques=_bloques(portada={"subtitulo": "Escríbenos y te lo enviamos"}))
