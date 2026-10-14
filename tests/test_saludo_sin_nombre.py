"""
El saludo de A-D ya no trae un nombre de ejemplo (revisión de diseño 2026-10-14).

Por defecto decía «Hola, buenas noches, Sr. Cesar Garcia:»: si nadie lo cambiaba, el correo llegaba
con el nombre de otra persona y con la hora equivocada. Ahora el destinatario viene vacío y el saludo
queda «Hola:», sin la coma colgando. Una sesión guardada con el valor viejo intacto pasa al nuevo;
lo escrito a mano se respeta (mismo criterio que ASESOR_ANTES).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

MOTOR = Path(__file__).resolve().parents[1] / "prototipos" / "mail" / "render.js"

GUION = r"""
const M = require(process.argv[2]);
const saludo = st => (M.render(st, 'A').match(/Hola[^<]*/) || [''])[0].trim();
const nuevo = () => { const st = M.defaultState(); st.plantilla = 'A'; return st; };
const out = {};
out.porDefecto = saludo(nuevo());
const conNombre = nuevo(); conNombre.destinatario = 'Ana'; out.conNombre = saludo(conNombre);
const viejo = nuevo(); viejo.destinatario = 'Sr. Cesar Garcia';
viejo.bloques.saludo.texto = 'Hola, buenas noches, {destinatario}:';
M.normaliza(viejo); out.viejo = { destinatario: viejo.destinatario, saludo: viejo.bloques.saludo.texto };
const propio = nuevo(); propio.destinatario = 'Sr. Pedro';
propio.bloques.saludo.texto = 'Buenos días, {destinatario}.';
M.normaliza(propio); out.propio = { destinatario: propio.destinatario, saludo: propio.bloques.saludo.texto };
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def r(tmp_path_factory):
    if shutil.which("node") is None:
        pytest.skip("node no está disponible: estas pruebas necesitan Node 18+")
    guion = tmp_path_factory.mktemp("saludo") / "_saludo.js"
    guion.write_text(GUION, encoding="utf-8")
    salida = subprocess.run(["node", str(guion), str(MOTOR)],
                            capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert salida.returncode == 0, "el motor falló:\n" + salida.stderr
    return json.loads(salida.stdout)


def test_sin_destinatario_el_saludo_no_inventa_nombre_ni_deja_la_coma(r):
    assert r["porDefecto"] == "Hola:"


def test_con_destinatario_el_saludo_lo_nombra(r):
    assert r["conNombre"] == "Hola, Ana:"


def test_la_sesion_con_el_ejemplo_viejo_pasa_al_valor_nuevo(r):
    assert r["viejo"] == {"destinatario": "", "saludo": "Hola, {destinatario}:"}


def test_lo_escrito_a_mano_se_respeta(r):
    assert r["propio"] == {"destinatario": "Sr. Pedro", "saludo": "Buenos días, {destinatario}."}
