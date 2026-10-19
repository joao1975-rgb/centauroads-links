"""Versiones de destino de cada enlace (spec 002, FR-016/020). Las rutas viven en main.py (require_admin)."""

from datetime import datetime, timezone

from sqlalchemy import func

from . import models


def nueva(db, link, target_url: str, autor: str) -> models.LinkVersion:
    """Crea la siguiente versión y la deja vigente. El destino anterior queda en el historial."""
    ultima = db.query(func.max(models.LinkVersion.version)).filter(models.LinkVersion.link_id == link.id).scalar() or 0
    if ultima == 0 and link.target_url and link.target_url != target_url:
        # Enlace sin historial (creado antes de las versiones): su destino original queda como versión 1.
        db.add(models.LinkVersion(link_id=link.id, version=1, target_url=link.target_url, autor="previo",
                                  creada_en=datetime.now(timezone.utc)))
        ultima = 1
    version = models.LinkVersion(link_id=link.id, version=ultima + 1, target_url=target_url, autor=autor,
                                 creada_en=datetime.now(timezone.utc))
    db.add(version)
    link.target_url = target_url  # el código anterior sigue leyendo target_url
    link.version_vigente = version.version
    return version


def historial(db, link_id: int) -> list[dict]:
    filas = (db.query(models.LinkVersion).filter(models.LinkVersion.link_id == link_id)
             .order_by(models.LinkVersion.version).all())
    return [{"version": v.version, "target_url": v.target_url, "autor": v.autor,
             "creada_en": v.creada_en.isoformat() if v.creada_en else None} for v in filas]


def dar_de_baja(link) -> None:
    if link.dado_de_baja_en is None:
        link.dado_de_baja_en = datetime.now(timezone.utc)
    link.is_active = False
