"""
Tablas del motor de lead magnets (spec 002, US5, T072; data-model.md «Motor de lead magnets»).

Las crea `migrar()` con create_all (tablas nuevas, nada que alterar). Una cotización es inmutable: además de que
el código nunca la actualiza, un disparador de SQLite rechaza cualquier UPDATE (ver migracion.py).
"""

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from ..database import Base


def ahora():
    return datetime.now(timezone.utc)


class Bloque(Base):
    __tablename__ = "magnet_bloques"
    id = Column(Integer, primary_key=True)
    clave = Column(String(60), unique=True, nullable=False)  # p. ej. precios_referencia
    tipo = Column(String(20), nullable=False)  # portada | seccion | precios | cierre


class BloqueVersion(Base):
    __tablename__ = "magnet_bloque_versiones"
    __table_args__ = (UniqueConstraint("bloque_id", "version"),)
    id = Column(Integer, primary_key=True)
    bloque_id = Column(Integer, ForeignKey("magnet_bloques.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    contenido = Column(JSON, nullable=False)
    estado = Column(String(12), nullable=False, default="borrador")  # borrador → aprobada | rechazada
    autor = Column(String(200), nullable=False)
    creada_en = Column(DateTime(timezone=True), nullable=False, default=ahora)


class Material(Base):
    __tablename__ = "magnet_materiales"
    id = Column(Integer, primary_key=True)
    clave = Column(String(60), unique=True, nullable=False)  # tarifario-express, diagnostico-phygital, kit-agencia
    titulo = Column(String(120), nullable=False)
    slug_fijo = Column(String(80), unique=True, nullable=False)  # /m/<slug_fijo>


class MaterialVersion(Base):
    __tablename__ = "magnet_material_versiones"
    __table_args__ = (UniqueConstraint("material_id", "version"),)
    id = Column(Integer, primary_key=True)
    material_id = Column(Integer, ForeignKey("magnet_materiales.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False)
    composicion = Column(JSON, nullable=False)  # lista ordenada de BloqueVersion.id
    estado = Column(String(12), nullable=False, default="borrador")  # aprobada solo con TODOS sus bloques aprobados
    motivo = Column(String(300), nullable=False, default="")  # qué la creó (registro de FR-027)
    creada_en = Column(DateTime(timezone=True), nullable=False, default=ahora)


class Aprobacion(Base):
    __tablename__ = "magnet_aprobaciones"
    id = Column(Integer, primary_key=True)
    objeto = Column(String(20), nullable=False)  # bloque_version | material_version
    objeto_id = Column(Integer, nullable=False, index=True)
    aprobado_por = Column(String(200), nullable=False)
    aprobado_en = Column(DateTime(timezone=True), nullable=False, default=ahora)
    control_marca = Column(JSON, nullable=False)


class Cotizacion(Base):
    __tablename__ = "magnet_cotizaciones"
    id = Column(Integer, primary_key=True)
    material_version_id = Column(Integer, ForeignKey("magnet_material_versiones.id"), nullable=False)
    token = Column(String(64), unique=True, nullable=False)
    contacto_token = Column(String(64), nullable=True)
    contenido_congelado = Column(JSON, nullable=False)
    vigente_hasta = Column(DateTime(timezone=True), nullable=False)
    emitida_por = Column(String(200), nullable=False)
    emitida_en = Column(DateTime(timezone=True), nullable=False, default=ahora)


class VistaMaterial(Base):
    __tablename__ = "magnet_vistas"
    id = Column(Integer, primary_key=True)
    material_version_id = Column(Integer, ForeignKey("magnet_material_versiones.id"), nullable=False, index=True)
    contacto_token = Column(String(64), nullable=True, index=True)
    formato = Column(String(10), nullable=False, default="web")
    es_robot = Column(Boolean, nullable=False, default=False)
    vista_en = Column(DateTime(timezone=True), nullable=False, default=ahora)


class AutorizacionPruebaSocial(Base):
    __tablename__ = "magnet_autorizaciones_prueba_social"
    id = Column(Integer, primary_key=True)
    anunciante = Column(String(200), unique=True, nullable=False)
    autorizado_por = Column(String(200), nullable=False)
    fecha = Column(DateTime(timezone=True), nullable=False, default=ahora)
    evidencia = Column(Text, nullable=False)
