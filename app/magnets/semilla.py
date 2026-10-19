"""
Carga inicial del motor (spec 002, T079/T111): los bloques y los tres materiales de `contenido/`, todo en BORRADOR.

Solo con las tablas vacías: en cuanto existe algo, la base es la verdad. Nada sale publicado hasta que el dueño
aprueba cada bloque en el panel (/panel/magnets). Los textos no nombran anunciantes (sin autorizaciones de prueba
social) y cada cifra viene del tarifario aprobado o de la ficha técnica del catálogo.
"""

import json
import logging
import os

from . import aprobacion
from .modelos import Bloque, BloqueVersion, Material, MaterialVersion

log = logging.getLogger("centaurads.magnets")
CONTENIDO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contenido")
AUTOR = "borrador inicial (para aprobación del dueño)"


def _leer(nombre: str):
    with open(os.path.join(CONTENIDO, nombre), encoding="utf-8") as f:
        return json.load(f)


def siembra(db) -> bool:
    if db.query(Bloque).count():
        return False
    versiones = {}
    for b in _leer("bloques.json"):
        aprobacion.validar(b["tipo"], b["contenido"])
        bloque = Bloque(clave=b["clave"], tipo=b["tipo"])
        db.add(bloque)
        db.flush()
        v = BloqueVersion(bloque_id=bloque.id, version=1, contenido=b["contenido"], autor=AUTOR)
        db.add(v)
        db.flush()
        versiones[b["clave"]] = v.id
    for m in _leer("materiales.json"):
        material = Material(clave=m["clave"], titulo=m["titulo"], slug_fijo=m["slug_fijo"])
        db.add(material)
        db.flush()
        db.add(MaterialVersion(material_id=material.id, version=1, composicion=[versiones[c] for c in m["bloques"]],
                               estado="borrador", motivo=AUTOR))
    db.commit()
    log.info("motor de lead magnets sembrado en borrador")
    return True
