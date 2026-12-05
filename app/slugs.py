"""
013 · La regla del slug de un enlace corto.

Un slug son de 1 a 5 tramos separados por «/» (clientes/colgate/propuesta). Cada tramo es como el
slug de siempre: minúsculas, números y guiones, empezando y terminando en letra o número.
Las reglas completas están en specs/013-slug-con-rutas/spec.md.
"""

import re
from typing import Optional

from starlette.routing import Mount, Route

TRAMO = r"[a-z0-9]([a-z0-9-]*[a-z0-9])?"
SLUG_RE = re.compile(rf"^{TRAMO}(/{TRAMO}){{0,4}}$")
LARGO_MAXIMO = 100  # lo que admite la columna links.slug
ULTIMO_TRAMO_RESERVADO = frozenset({"ir", "deliver"})  # /c/<slug>/ir y /api/links/<slug>/deliver
# Rutas de las ramas de respaldo 002/007 (por si se unen): no pueden ser el inicio de un slug.
EXTRA_RESERVADOS = frozenset({"favicon.ico", "m", "e"})

MENSAJE_FORMA = (
    "El slug solo puede tener letras minúsculas, números y guiones, y hasta 5 tramos separados por /. "
    "Sin / al principio ni al final, ni dos seguidas."
)


def primeros_tramos_reservados(app) -> frozenset:
    """Primer tramo de cada ruta y montaje de la aplicación, más los de las ramas de respaldo."""
    tramos = set(EXTRA_RESERVADOS)
    for ruta in app.routes:
        if not isinstance(ruta, (Route, Mount)):  # APIRoute hereda de Route
            continue
        primero = ruta.path.strip("/").split("/")[0]
        if primero and not primero.startswith("{"):
            tramos.add(primero)
    return frozenset(tramos)


def valida_slug(slug: str, reservados: frozenset) -> Optional[str]:
    """None si el slug vale; si no, el mensaje (en español) de por qué no."""
    if len(slug) > LARGO_MAXIMO:
        return f"El slug es demasiado largo: el máximo es {LARGO_MAXIMO} caracteres."
    if not SLUG_RE.fullmatch(slug):
        return MENSAJE_FORMA
    tramos = slug.split("/")
    if tramos[0] in reservados:
        return f"El slug no puede empezar por «{tramos[0]}»: esa palabra la usa el sistema."
    if tramos[-1] in ULTIMO_TRAMO_RESERVADO:
        return f"El slug no puede terminar en «{tramos[-1]}»: esa palabra la usa el sistema."
    return None


def sin_barra_final(slug: str, existe) -> Optional[str]:
    """Con barra final (`abc/`), el slug al que se redirige; None si no hay a dónde.

    Solo vale lo que tiene forma de slug o ya existe en la base: así una barra invertida
    (`\sitio-ajeno/`, que el navegador lee como //sitio-ajeno) nunca llega a la cabecera Location.
    `existe(slug) -> bool` consulta la base.
    """
    limpio = slug.strip("/")
    if not limpio or "\\" in limpio:
        return None
    if SLUG_RE.fullmatch(limpio) or existe(limpio):
        return limpio
    return None
