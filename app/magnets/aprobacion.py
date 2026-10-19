"""
Versiones, aprobación y cotizaciones (spec 002, FR-022/023/024/026/027, T074; contrato A5).

- Una versión de bloque nace en borrador. Nada se publica sin que un administrador la apruebe.
- Aprobar ejecuta el control de marca sobre el bloque y sobre cada material que quedaría publicado con él; si
  algo falla, no se aprueba nada y se devuelven las reglas incumplidas.
- Si pasa: la versión queda aprobada con su registro (quién, cuándo, resultado del control) y cada material que
  usa ese bloque pasa a una versión nueva con él (o, si ya lo tenía en borrador, se publica cuando todos sus
  bloques están aprobados).
- Una cotización congela el contenido de la versión publicada; nunca se recalcula (y la base rechaza UPDATE).
"""

import json
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from . import motor
from .modelos import Aprobacion, Bloque, BloqueVersion, Cotizacion, Material, MaterialVersion

MAX_CONTENIDO = 20_000  # bytes de JSON por versión
MAX_TEXTO, MAX_LISTA = 2000, 20
DIAS_MAX_COTIZACION = 180


class Rechazo(Exception):
    """Error de negocio con su código HTTP."""

    def __init__(self, codigo: int, detalle):
        super().__init__(detalle)
        self.codigo, self.detalle = codigo, detalle


class ControlFallido(Exception):
    def __init__(self, reglas: list[dict]):
        super().__init__("control de marca")
        self.reglas = reglas


def _texto(valor, campo, obligatorio=False):
    if valor is None or valor == "":
        if obligatorio:
            raise Rechazo(400, f"Falta «{campo}»")
        return
    if not isinstance(valor, str) or len(valor) > MAX_TEXTO:
        raise Rechazo(400, f"«{campo}» debe ser texto de hasta {MAX_TEXTO} caracteres")


def _lista(valor, campo):
    if valor is None:
        return []
    if not isinstance(valor, list) or len(valor) > MAX_LISTA:
        raise Rechazo(400, f"«{campo}» debe ser una lista de hasta {MAX_LISTA} elementos")
    return valor


def validar(tipo: str, contenido) -> None:
    """La forma del contenido de cada tipo de bloque. Lo de marca lo juzga el control, no esto."""
    if not isinstance(contenido, dict):
        raise Rechazo(400, "El contenido debe ser un objeto")
    if len(json.dumps(contenido, ensure_ascii=False).encode()) > MAX_CONTENIDO:
        raise Rechazo(400, "El contenido es demasiado grande")
    if contenido.get("fondo") not in (None, *motor.FONDOS):
        raise Rechazo(400, "«fondo» debe ser " + ", ".join(motor.FONDOS))
    _texto(contenido.get("titulo"), "titulo", obligatorio=True)
    for campo in ("antetitulo", "subtitulo", "texto", "vigencia", "fuente", "cta_texto"):
        _texto(contenido.get(campo), campo)
    for p in _lista(contenido.get("puntos"), "puntos"):
        _texto(p, "puntos", obligatorio=True)
    for x in _lista(contenido.get("cifras"), "cifras"):
        if not isinstance(x, dict):
            raise Rechazo(400, "Cada cifra es un objeto {valor, texto, fuente}")
        for campo in ("valor", "texto", "fuente"):
            _texto(x.get(campo), "cifras." + campo, obligatorio=campo != "texto")
    for a in _lista(contenido.get("anunciantes"), "anunciantes"):
        _texto(a, "anunciantes", obligatorio=True)
    if contenido.get("cta_url") and not re.fullmatch(r"https://[^\s\"'<>]{1,500}", str(contenido["cta_url"])):
        raise Rechazo(400, "«cta_url» debe ser una dirección https://")
    if tipo == "precios":
        items = _lista(contenido.get("items"), "items")
        if not items:
            raise Rechazo(400, "Un bloque de precios necesita al menos un formato en «items»")
        for i in items:
            if not isinstance(i, dict):
                raise Rechazo(400, "Cada formato es un objeto {linea, formato, desde, nota}")
            _texto(i.get("formato"), "items.formato", obligatorio=True)
            for campo in ("linea", "detalle", "nota", "unidad"):
                _texto(i.get(campo), "items." + campo)
            if i.get("desde") and not re.fullmatch(r"[0-9][0-9.,]{0,12}", str(i["desde"])):
                raise Rechazo(400, "«desde» es solo el número (por ejemplo 1.500)")


def crear_version(db, clave: str, contenido, autor: str) -> BloqueVersion:
    bloque = db.query(Bloque).filter(Bloque.clave == clave).first()
    if bloque is None:
        raise Rechazo(404, "Bloque no encontrado")
    validar(bloque.tipo, contenido)
    ultima = db.query(func.max(BloqueVersion.version)).filter(BloqueVersion.bloque_id == bloque.id).scalar() or 0
    version = BloqueVersion(bloque_id=bloque.id, version=ultima + 1, contenido=contenido, autor=autor)
    db.add(version)
    db.flush()
    return version


def control_de_bloque(db, version: BloqueVersion, bloque: Bloque) -> list[dict]:
    datos = [{"id": version.id, "clave": bloque.clave, "tipo": bloque.tipo, "version": version.version,
              "estado": version.estado, "contenido": version.contenido}]
    return motor.revisar(db, motor.render(bloque.clave, datos), datos)


def _decidir(db, version: BloqueVersion, estado: str) -> None:
    """Cambia el estado solo si sigue en borrador: dos decisiones a la vez no pueden pasar las dos."""
    hechas = (db.query(BloqueVersion).filter(BloqueVersion.id == version.id, BloqueVersion.estado == "borrador")
              .update({"estado": estado}, synchronize_session=False))
    if hechas != 1:
        raise Rechazo(409, "Otra persona decidió esa versión a la vez; recarga")
    version.estado = estado


def _ultima_por_material(db) -> list[tuple[Material, MaterialVersion]]:
    return [(m, v) for m in db.query(Material).order_by(Material.id).all() if (v := motor.ultima(db, m))]


def aprobar(db, version_id: int, quien: str) -> dict:
    version = db.get(BloqueVersion, version_id)
    if version is None:
        raise Rechazo(404, "Versión no encontrada")
    if version.estado != "borrador":
        raise Rechazo(409, f"Esa versión ya está {version.estado}")
    bloque = db.get(Bloque, version.bloque_id)
    posterior = (db.query(BloqueVersion.version).filter(BloqueVersion.bloque_id == bloque.id,
                 BloqueVersion.estado == "aprobada", BloqueVersion.version > version.version).first())
    if posterior:  # aprobarla pisaría una versión más nueva y dejaría dos precios distintos publicados
        raise Rechazo(409, f"Ya está aprobada la versión {posterior[0]}, más nueva: crea una versión nueva en su lugar")
    reglas = control_de_bloque(db, version, bloque)
    if reglas:
        raise ControlFallido(reglas)

    hermanas = {i for (i,) in db.query(BloqueVersion.id).filter(BloqueVersion.bloque_id == bloque.id)}
    cambios = []  # (material, versión actual, composición nueva, publicable)
    for material, actual in _ultima_por_material(db):
        if not hermanas & set(actual.composicion):
            continue
        composicion = [version.id if i in hermanas else i for i in actual.composicion]
        datos = motor.bloques_de(db, composicion)
        publicable = all(d["estado"] == "aprobada" or d["id"] == version.id for d in datos)
        if publicable:
            fallas = motor.revisar(db, motor.render(material.titulo, datos), datos)
            if fallas:
                raise ControlFallido([{**f, "material": material.clave} for f in fallas])
        cambios.append((material, actual, composicion, publicable))

    _decidir(db, version, "aprobada")
    db.add(Aprobacion(objeto="bloque_version", objeto_id=version.id, aprobado_por=quien,
                      control_marca={"reglas_incumplidas": [], "revisado": "bloque"}))
    resultado = []
    for material, actual, composicion, publicable in cambios:
        estado = "aprobada" if publicable else "borrador"
        if composicion == actual.composicion:  # el borrador ya lo llevaba: solo cambia de estado
            destino = actual
            destino.estado = estado
        else:
            destino = MaterialVersion(material_id=material.id, version=actual.version + 1, composicion=composicion,
                                      estado=estado, motivo=f"{bloque.clave} v{version.version} aprobado por {quien}")
            db.add(destino)
            db.flush()
        if publicable:
            db.add(Aprobacion(objeto="material_version", objeto_id=destino.id, aprobado_por=quien,
                              control_marca={"reglas_incumplidas": [], "revisado": "material"}))
        resultado.append({"material": material.clave, "version": destino.version, "estado": estado})
    return {"bloque": bloque.clave, "version": version.version, "materiales": resultado}


def rechazar(db, version_id: int, quien: str) -> None:
    version = db.get(BloqueVersion, version_id)
    if version is None:
        raise Rechazo(404, "Versión no encontrada")
    if version.estado != "borrador":
        raise Rechazo(409, f"Esa versión ya está {version.estado}")
    _decidir(db, version, "rechazada")
    db.add(Aprobacion(objeto="bloque_version", objeto_id=version.id, aprobado_por=quien,
                      control_marca={"decision": "rechazada"}))


def emitir_cotizacion(db, clave: str, contacto_token, vigente_hasta: datetime, quien: str) -> Cotizacion:
    material = db.query(Material).filter(Material.clave == clave).first()
    if material is None:
        raise Rechazo(404, "Material no encontrado")
    publicada = motor.ultima(db, material, solo_aprobada=True)
    if publicada is None:
        raise Rechazo(409, "Ese material aún no tiene una versión aprobada")
    ahora = datetime.now(timezone.utc)
    if vigente_hasta.tzinfo is None:
        vigente_hasta = vigente_hasta.replace(tzinfo=timezone.utc)
    if not ahora < vigente_hasta <= ahora + timedelta(days=DIAS_MAX_COTIZACION):
        raise Rechazo(400, f"La vigencia debe ser futura y de hasta {DIAS_MAX_COTIZACION} días")
    cotizacion = Cotizacion(material_version_id=publicada.id, token=secrets.token_urlsafe(24),
                            contacto_token=contacto_token, vigente_hasta=vigente_hasta, emitida_por=quien,
                            contenido_congelado={"titulo": material.titulo, "version": publicada.version,
                                                 "bloques": motor.bloques_de(db, publicada.composicion)})
    db.add(cotizacion)
    db.flush()
    return cotizacion
