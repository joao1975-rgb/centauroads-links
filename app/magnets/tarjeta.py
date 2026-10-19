"""
Tarjeta para mensajes directos: PNG 1080×1350 con Pillow (spec 002, FR-028, T076; research R10).

Misma versión aprobada que la web. Fondo negro de marca con el logo de fondo negro (regla del logo), titulares en
Montserrat ExtraBold, precios o puntos clave, vigencia si hay precios, enlace y firma.
"""

import io
import os
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from .control_marca import FIRMA

ANCHO, ALTO, MARGEN = 1080, 1350, 80
NEGRO, BLANCO, NARANJA, MORADO_CLARO = "#0F0E13", "#FFFFFF", "#F79131", "#B98BCB"
_AQUI = os.path.dirname(os.path.abspath(__file__))
_LOGO = os.path.join(os.path.dirname(_AQUI), "static", "email", "logo_h_black.png")


@lru_cache(maxsize=None)
def _fuente(peso: str, tamano: int):
    return ImageFont.truetype(os.path.join(_AQUI, "fuentes", f"Montserrat-{peso}.ttf"), tamano)


def _lineas(dibujo, texto: str, fuente, ancho: int) -> list[str]:
    salida, actual = [], ""
    for palabra in str(texto).split():
        prueba = f"{actual} {palabra}".strip()
        if dibujo.textlength(prueba, font=fuente) <= ancho or not actual:
            actual = prueba
        else:
            salida.append(actual)
            actual = palabra
    return salida + ([actual] if actual else [])


def _escribe(dibujo, y: int, texto: str, fuente, color: str, max_lineas: int = 3, interlinea: float = 1.2) -> int:
    for linea in _lineas(dibujo, texto, fuente, ANCHO - 2 * MARGEN)[:max_lineas]:
        dibujo.text((MARGEN, y), linea, font=fuente, fill=color)
        y += int(fuente.size * interlinea)
    return y


def generar(titulo: str, bloques: list[dict], enlace: str) -> bytes:
    lienzo = Image.new("RGB", (ANCHO, ALTO), NEGRO)
    dibujo = ImageDraw.Draw(lienzo)
    logo = Image.open(_LOGO).convert("RGB")
    logo = logo.resize((420, int(logo.height * 420 / logo.width)))
    lienzo.paste(logo, (MARGEN - 20, 60))

    portada = next((b["contenido"] for b in bloques if b["tipo"] == "portada"), {"titulo": titulo})
    y = _escribe(dibujo, 300, portada.get("titulo") or titulo, _fuente("ExtraBold", 72), BLANCO, 3)
    if portada.get("subtitulo"):
        y = _escribe(dibujo, y + 16, portada["subtitulo"], _fuente("Bold", 36), MORADO_CLARO, 3)
    y += 40

    precios = next((b["contenido"] for b in bloques if b["tipo"] == "precios"), None)
    if precios:
        for item in precios.get("items", [])[:6]:  # una fila por formato: nombre a la izquierda, precio a la derecha
            valor = f"desde {item['desde']} {item.get('unidad') or '$/mes'}" if item.get("desde") else \
                (item.get("nota") or "se cotiza")
            dibujo.text((MARGEN, y + 4), item["formato"], font=_fuente("Bold", 32), fill=BLANCO)
            dibujo.text((ANCHO - MARGEN, y), valor, font=_fuente("ExtraBold", 36), fill=NARANJA, anchor="ra")
            y += 68
        y = _escribe(dibujo, y + 10, f"Vigencia: {precios.get('vigencia', '')}", _fuente("Bold", 24), BLANCO, 2)
    else:
        puntos = next((b["contenido"].get("puntos") for b in bloques if b["contenido"].get("puntos")), []) or []
        for punto in puntos[:4]:
            y = _escribe(dibujo, y, "• " + punto, _fuente("Bold", 34), BLANCO, 2) + 18

    dibujo.text((MARGEN, ALTO - 170), enlace, font=_fuente("Bold", 32), fill=NARANJA)
    dibujo.text((MARGEN, ALTO - 110), FIRMA, font=_fuente("Bold", 26), fill=MORADO_CLARO)
    salida = io.BytesIO()
    lienzo.save(salida, "PNG", optimize=True)
    return salida.getvalue()
