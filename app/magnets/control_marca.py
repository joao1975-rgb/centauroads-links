"""
Control de marca automático (spec 002, FR-024, T073; research R11; constitución, principio VII).

Puro: recibe el HTML ya renderizado y el contenido estructurado de los bloques, y devuelve las reglas incumplidas
(lista vacía = pasa). Sin control aprobado no hay aprobación. Reglas:

- paleta: solo colores del manual de diseño (más el blanco).
- contraste: todo texto contra su fondo ≥ 4,5:1 (fondo y color heredados como en el navegador).
- logo: el fondo propio del archivo de logo es idéntico al de su sección.
- tipografia: titulares (h1–h3) en Montserrat 700/800.
- firma: «Visibilidad que conecta · PHYGITAL DOOH + Digital» visible.
- marcadores: ningún [A], [N], [fecha], {{…}}, XXX, TODO sin reemplazar.
- vigencia_fuente: los precios muestran vigencia y fuente; cada cifra, su fuente.
- prueba_social: solo anunciantes con autorización registrada.
- condicionamiento: ninguna frase que condicione el material a seguir la cuenta (ADR-008).
"""

import json
import re
import unicodedata
from html.parser import HTMLParser

PALETA = {"#85439A", "#F79131", "#B35E0A", "#B98BCB", "#0F0E13", "#16141D", "#FFFFFF"}
FIRMA = "Visibilidad que conecta · PHYGITAL DOOH + Digital"
# Fondo propio de cada archivo de logo (medido en el píxel de la esquina; lo comprueba una prueba).
LOGOS = {"logo_h_black": "#0F0E13", "logo_h_dark": "#16141D", "logo_h_light": "#FFFFFF"}
FONDO_RAIZ, TINTA_RAIZ = "#FFFFFF", "#16141D"
CONTRASTE_MINIMO = 4.5

_VACIAS = {"img", "br", "meta", "link", "hr", "input", "source", "wbr"}
_OCULTAS = {"style", "script", "head"}
_HEX = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![0-9a-zA-Z])")
_MARCADOR = re.compile(r"\[[^\[\]\n]{1,30}\]|\{\{|\}\}|\bX{3,}\b|\bTODO\b|(?i:\blorem ipsum\b)")  # TODO solo en mayúsculas: «Todo» es español
_CONDICIONA = [re.compile(p) for p in (
    r"\bsigue(nos|me)?\b.{0,40}\b(para|y (te|recibe|obten|descarga))",
    r"\b(para|y) (recibir|obtener|descargar|acceder|desbloquear)\b.{0,40}\b(siguenos|seguirnos|sigue|seguir|follow)",
    r"\bsolo (para )?seguidores\b",
    r"\bfollow\b",
    r"\b(debes|tienes que|hay que|necesitas) seguir",
    r"\bcomenta\b.{0,40}\bpara (recibir|obtener)",
)]


def _hex(valor: str) -> str:
    valor = valor.upper()
    return "#" + "".join(c * 2 for c in valor[1:]) if len(valor) == 4 else valor


def _luminancia(color: str) -> float:
    def canal(c):
        c = int(c, 16) / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    c = _hex(color)
    return 0.2126 * canal(c[1:3]) + 0.7152 * canal(c[3:5]) + 0.0722 * canal(c[5:7])


def contraste(a: str, b: str) -> float:
    la, lb = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _plano(texto: str) -> str:
    sin = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", sin.lower())


def _estilo(atributos: dict) -> dict:
    estilo = {}
    for parte in (atributos.get("style") or "").split(";"):
        if ":" in parte:
            k, v = parte.split(":", 1)
            estilo[k.strip().lower()] = v.strip()
    return estilo


def _color_de(valor: str | None) -> str | None:
    m = _HEX.search(valor or "")
    return _hex(m.group(0)) if m else None


class _Lector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pila = [("raiz", FONDO_RAIZ, TINTA_RAIZ)]
        self.texto, self.fallas, self._oculto, self._en_style = [], [], 0, False
        self.colores = set()  # solo los que se usan para pintar: estilos y atributos de color

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        est = _estilo(a)
        self.colores |= {_hex(c) for c in _HEX.findall(" ".join(a.get(k) or "" for k in ("style", "bgcolor", "color")))}
        self._en_style = tag == "style" or self._en_style
        _, fondo_p, tinta_p = self.pila[-1]
        fondo = _color_de(est.get("background-color") or est.get("background") or a.get("bgcolor")) or fondo_p
        tinta = _color_de(est.get("color")) or tinta_p
        if tag == "img":
            src = a.get("src") or ""
            for nombre, propio in LOGOS.items():
                if nombre in src and propio != fondo:
                    self.fallas.append(("logo", f"el logo {nombre} tiene fondo {propio} y su sección {fondo}"))
        elif ("color" in est or "background" in est or "background-color" in est) and \
                contraste(tinta, fondo) < CONTRASTE_MINIMO:
            self.fallas.append(("contraste", f"{tinta} sobre {fondo}: {contraste(tinta, fondo):.2f}:1 en <{tag}>"))
        if tag in ("h1", "h2", "h3"):
            familia, peso = est.get("font-family", "").lower(), est.get("font-weight", "")
            if "montserrat" not in familia or peso not in ("700", "800"):
                self.fallas.append(("tipografia", f"<{tag}> sin Montserrat 700/800"))
        if tag in _OCULTAS:
            self._oculto += 1
        if tag not in _VACIAS:
            self.pila.append((tag, fondo, tinta))

    def handle_endtag(self, tag):
        if tag in _OCULTAS:
            self._oculto = max(0, self._oculto - 1)
        if tag == "style":
            self._en_style = False
        for i in range(len(self.pila) - 1, 0, -1):
            if self.pila[i][0] == tag:
                del self.pila[i:]
                break

    def handle_data(self, data):
        if self._en_style:
            self.colores |= {_hex(c) for c in _HEX.findall(data)}
        if not self._oculto:
            self.texto.append(data)


def revisar(html: str, bloques: list[dict], autorizados=frozenset()) -> list[dict]:
    """`bloques`: [{"tipo", "contenido"}]. Devuelve [{"regla", "detalle"}], vacía si todo cumple."""
    lector = _Lector()
    lector.feed(html)
    fallas = list(lector.fallas)
    visible = re.sub(r"\s+", " ", " ".join(lector.texto))

    fuera = sorted(lector.colores - PALETA)
    if fuera:
        fallas.append(("paleta", "colores fuera del manual: " + ", ".join(fuera)))
    if FIRMA not in visible:
        fallas.append(("firma", "falta la firma «%s»" % FIRMA))

    contenido = json.dumps([b.get("contenido") for b in bloques], ensure_ascii=False)
    for m in _MARCADOR.finditer(visible + " " + contenido):
        fallas.append(("marcadores", f"marcador sin reemplazar: {m.group(0)}"))

    permitidos = {_plano(x).strip() for x in autorizados}
    for b in bloques:
        c = b.get("contenido") or {}
        if b.get("tipo") == "precios":
            for campo in ("vigencia", "fuente"):
                if not str(c.get(campo) or "").strip() or str(c.get(campo)).strip() not in visible:
                    fallas.append(("vigencia_fuente", f"los precios no muestran su {campo}"))
        for cifra in c.get("cifras") or []:
            fuente = str(cifra.get("fuente") or "").strip()
            if not fuente or fuente not in visible:
                fallas.append(("vigencia_fuente", f"la cifra «{cifra.get('valor')}» no muestra su fuente"))
        for anunciante in c.get("anunciantes") or []:
            if _plano(anunciante).strip() not in permitidos:
                fallas.append(("prueba_social", f"«{anunciante}» sin autorización registrada"))

    plano = _plano(visible + " " + contenido)
    for patron in _CONDICIONA:
        m = patron.search(plano)
        if m:
            fallas.append(("condicionamiento", f"frase que condiciona a seguir la cuenta: «{m.group(0)}»"))

    vistas, salida = set(), []
    for regla, detalle in fallas:
        if (regla, detalle) not in vistas:
            vistas.add((regla, detalle))
            salida.append({"regla": regla, "detalle": detalle})
    return salida
