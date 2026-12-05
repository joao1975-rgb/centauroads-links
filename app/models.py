"""
Modelos de base de datos
"""

from sqlalchemy import (
    Column, Integer, String, Text, Boolean, DateTime, ForeignKey, UniqueConstraint,
)
from sqlalchemy.orm import relationship
from datetime import datetime, timezone

from .database import Base


def ahora():
    return datetime.now(timezone.utc)


class Link(Base):
    __tablename__ = "links"

    id = Column(Integer, primary_key=True, index=True)
    slug = Column(String(100), unique=True, index=True, nullable=False)
    target_url = Column(Text, nullable=False)
    name = Column(String(200), nullable=False)
    description = Column(Text, default="")
    category = Column(String(100), default="general")
    is_active = Column(Boolean, default=True)
    click_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_clicked_at = Column(DateTime, nullable=True)
    # Enlace principal con huella (014). NULL = apagado: /{slug} sigue siendo el 307 directo.
    calcula_click_id = Column(Boolean, nullable=True)
    calcula_fingerprint = Column(Boolean, nullable=True)

    clicks = relationship("Click", back_populates="link", cascade="all, delete-orphan")
    deliveries = relationship("Delivery", back_populates="link", cascade="all, delete-orphan")

class Delivery(Base):
    __tablename__ = "deliveries"

    id = Column(Integer, primary_key=True, index=True)
    link_id = Column(Integer, ForeignKey("links.id"), nullable=False)
    channel = Column(String(50), default="whatsapp") # 'whatsapp', 'instagram', 'email', 'tiktok', etc.
    delivered_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    # Módulo de mails. Todas opcionales: las entregas anteriores a este módulo no tienen estos
    # datos, y esa ausencia es la verdad, no un hueco que rellenar.
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=True, index=True)
    perfil = Column(String(30), nullable=True)            # general | agencia | nuevo | phygital
    formato = Column(String(2), nullable=True)            # A | B | C | D
    sender_account_id = Column(Integer, ForeignKey("sender_accounts.id"), nullable=True)
    panel_user_id = Column(Integer, ForeignKey("panel_users.id"), nullable=True)

    link = relationship("Link", back_populates="deliveries")
    contact = relationship("Contact", back_populates="deliveries")


class Click(Base):
    __tablename__ = "clicks"

    id = Column(Integer, primary_key=True, index=True)
    link_id = Column(Integer, ForeignKey("links.id"), nullable=False)
    ip = Column(String(50), default="")
    user_agent = Column(Text, default="")
    referer = Column(Text, default="")
    clicked_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    # El distintivo que viajaba en el enlace (/slug?c=<token>). Nulo = apertura anónima, que es un
    # caso legítimo: alguien entró por el enlace genérico o reenviado.
    contact_token = Column(String(64), nullable=True, index=True)

    # Solo los clics por /c/<slug>: el click_id que se mandó al destino (fbc de Meta o huella) y la
    # huella del dispositivo. Nulos en el resto de clics, que es la verdad: no se calcularon.
    click_id = Column(String(600), nullable=True)
    fingerprint = Column(String(40), nullable=True, index=True)

    link = relationship("Link", back_populates="clicks")


# ---------------------------------------------------------------------------
# Módulo de mails — tablas nuevas. No tocan ninguna de las anteriores.
# ---------------------------------------------------------------------------

class Contact(Base):
    """A quién escribimos. Su `token` es lo que convierte una apertura en atribuible."""
    __tablename__ = "contacts"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(200), nullable=False)
    email = Column(String(200), index=True, default="")
    empresa = Column(String(200), default="")
    origen = Column(String(50), default="")  # whatsapp | instagram | correo | evento | llamada
    token = Column(String(64), unique=True, index=True, nullable=False)
    notas = Column(Text, default="")
    created_at = Column(DateTime, default=ahora)
    # «Borrar» en el compositor lo retira de la lista, no borra la fila: sus entregas y el historial
    # de aperturas dependen de él (decisión de la propietaria, 2026-10-07). Se puede devolver.
    retirado = Column(Boolean, nullable=False, default=False)

    deliveries = relationship("Delivery", back_populates="contact")


class PanelUser(Base):
    """
    Quién entra al panel. Retirar el acceso es poner `activo` en falso, nunca borrar la fila:
    la bitácora tiene que seguir señalando a alguien.
    """
    __tablename__ = "panel_users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(200), unique=True, index=True, nullable=False)
    nombre = Column(String(200), default="")
    rol = Column(String(30), default="comercial")  # admin | comercial
    # Solo para los usuarios de excepción (FR-001b). Vacío = entra por Google.
    password_hash = Column(String(255), nullable=True)
    activo = Column(Boolean, default=True)
    created_at = Column(DateTime, default=ahora)
    last_login_at = Column(DateTime, nullable=True)

    permisos = relationship("SenderPermission", back_populates="usuario",
                            cascade="all, delete-orphan")


class SenderAccount(Base):
    """Un buzón desde el que puede salir correo."""
    __tablename__ = "sender_accounts"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(200), unique=True, nullable=False)
    etiqueta = Column(String(100), default="")
    # 'personal' solo la usa su titular; 'compartida' admite varias personas (FR-004a).
    tipo = Column(String(20), default="personal")
    firma_nombre = Column(String(200), default="")
    firma_cargo = Column(String(200), default="")
    activa = Column(Boolean, default=True)
    # Etapa 2: REFERENCIA al token cifrado en disco. Nunca el token.
    token_ref = Column(String(200), nullable=True)

    permisos = relationship("SenderPermission", back_populates="cuenta",
                            cascade="all, delete-orphan")


class SenderPermission(Base):
    """Quién puede usar qué cuenta."""
    __tablename__ = "sender_permissions"
    __table_args__ = (
        UniqueConstraint("panel_user_id", "sender_account_id", name="uq_permiso_usuario_cuenta"),
    )

    id = Column(Integer, primary_key=True, index=True)
    panel_user_id = Column(Integer, ForeignKey("panel_users.id"), nullable=False, index=True)
    sender_account_id = Column(Integer, ForeignKey("sender_accounts.id"), nullable=False, index=True)

    usuario = relationship("PanelUser", back_populates="permisos")
    cuenta = relationship("SenderAccount", back_populates="permisos")


class Alert(Base):
    """
    El aviso de interés. La clave única sobre (contacto, enlace, ventana) es lo que impide los
    duplicados: lo rechaza la base de datos, no la memoria del programador.
    """
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint("contact_id", "link_id", "ventana_inicio", name="uq_alerta_ventana"),
    )

    id = Column(Integer, primary_key=True, index=True)
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=False, index=True)
    link_id = Column(Integer, ForeignKey("links.id"), nullable=False, index=True)
    motivo = Column(String(50), default="interes_repetido")
    conteo = Column(Integer, default=0)
    ventana_inicio = Column(DateTime, nullable=False)
    ventana_fin = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=ahora)
    visto_por = Column(Integer, ForeignKey("panel_users.id"), nullable=True)


# ---------------------------------------------------------------------------
# Entregas a medida (002). Tampoco tocan ninguna tabla anterior.
# ---------------------------------------------------------------------------


class Entrega(Base):
    """
    Una presentación propia, ya armada para un cliente concreto, y lo que hace falta para
    entregársela: su enlace, su texto, sus imágenes y a quién va.

    Cada entrega crea además una fila normal en `links`. No es un rodeo: es lo que hace que el
    acortador, sus clics, sus estadísticas y la regla de aviso de interés sirvan a las entregas
    sin una línea de código nueva ni un cambio en el acortador (constitución, principio I).
    """
    __tablename__ = "entregas"

    id = Column(Integer, primary_key=True, index=True)
    link_id = Column(Integer, ForeignKey("links.id"), nullable=False, index=True)

    # Obligatorio por decisión del propietario: sin contacto no hay seguimiento ni aviso, que es
    # la razón de ser de la capacidad (FR-102).
    contact_id = Column(Integer, ForeignKey("contacts.id"), nullable=False, index=True)

    titulo = Column(String(200), nullable=False)
    # Duplicado con links.target_url a propósito: el destino de un enlace corto puede cambiarse
    # desde el panel del acortador, y la entrega debe conservar a qué presentación se refería.
    canva_url = Column(String(500), nullable=False)
    texto = Column(Text, nullable=False, default="")
    # El rotulo de la esquina y el texto corto de WhatsApp (004): antes solo vivian en el navegador
    # donde se armo la entrega, y al abrirla en otra sesion no estaban. Nulo = el de por defecto.
    rotulo = Column(String(120), nullable=True)
    texto_corto = Column(Text, nullable=True)
    # El estilo del título (007): la pareja de tipografías y el tamaño. Nulo = lo de hoy.
    tipografia = Column(String(20), nullable=True)
    tam_titulo = Column(String(10), nullable=True)
    # El orden de sus espacios (009): ids separados por comas. Nulo = el de siempre.
    orden_espacios = Column(String(2000), nullable=True)
    # La guía personalizada (012): formato `I` y su guía (JSON, ver `mails/entregas/guia.py`).
    # Nulos = una H, como todas las anteriores.
    formato = Column(String(2), nullable=True)
    guia = Column(Text, nullable=True)
    # Lo que va en la dirección pública de sus imágenes, `/media/e/<clave>/…` (revisión de
    # seguridad, 2026-10-06). Con el número, `/media/entregas/1/`, `/2/`… se recorrían todas en un
    # bucle. Nula = entrega anterior: sus correos ya enviados apuntan a la ruta por número, y esa
    # ruta solo las sirve a ellas. No se rellena nunca a posteriori, o esos correos se rompen.
    clave = Column(String(40), nullable=True, index=True)
    # Identificadores del catálogo separados por comas ("led,mercedes"). Vacío es legítimo:
    # una entrega puede no llevar ningún servicio acompañante.
    servicios = Column(Text, nullable=False, default="")

    sender_account_id = Column(Integer, ForeignKey("sender_accounts.id"), nullable=True)
    firma_cargo = Column(String(200), nullable=True)
    panel_user_id = Column(Integer, ForeignKey("panel_users.id"), nullable=False, index=True)

    # 'borrador' o 'entregada'. Una entrega a medio armar es trabajo de alguien: se guarda y se
    # recupera, no se pierde porque se cerró la pestaña.
    estado = Column(String(20), nullable=False, default="borrador")
    entregada_en = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=ahora)
    updated_at = Column(DateTime, default=ahora, onupdate=ahora)

    link = relationship("Link")
    contacto = relationship("Contact")
    paginas = relationship(
        "EntregaPagina", back_populates="entrega",
        cascade="all, delete-orphan", order_by="EntregaPagina.orden",
    )


class EntregaPagina(Base):
    """
    Cada imagen sacada de la presentación del cliente, con su sitio en el carrusel.

    `orden` 0 es el fotograma que ve Outlook con las animaciones desactivadas, así que tiene que
    bastarse solo (constitución, restricciones de correo HTML).
    """
    __tablename__ = "entrega_paginas"
    __table_args__ = (
        UniqueConstraint("entrega_id", "orden", name="uq_pagina_entrega_orden"),
    )

    id = Column(Integer, primary_key=True, index=True)
    entrega_id = Column(Integer, ForeignKey("entregas.id"), nullable=False, index=True)
    orden = Column(Integer, nullable=False)

    # Relativa al volumen ("entregas/7/p0.jpg"), nunca absoluta: mover el volumen no puede
    # invalidar las filas.
    ruta = Column(String(300), nullable=False)
    ancho = Column(Integer, nullable=False, default=0)
    alto = Column(Integer, nullable=False, default=0)

    origen = Column(String(20), nullable=False, default="pdf")   # pdf | imagen | claude
    pagina_pdf = Column(Integer, nullable=True)
    rotulo = Column(String(200), nullable=True)
    # El texto de esta página parece contener un precio. Ojo: se lee TEXTO. Un precio incrustado
    # en una imagen no se detecta, y la interfaz tiene que decirlo (principio IV).
    aviso_precio = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=ahora)

    entrega = relationship("Entrega", back_populates="paginas")


class AperturaEspacio(Base):
    """
    Una persona abrió el enlace propio de un espacio de una entrega, `/p/<slug>/<espacio>` (010).
    Aparte de `clicks`, que es del acortador: aquí va QUÉ servicio abrió. El clic de la entrega se
    cuenta igual que en `/p/<slug>`.
    """
    __tablename__ = "aperturas_espacios"

    id = Column(Integer, primary_key=True, index=True)
    entrega_id = Column(Integer, ForeignKey("entregas.id"), nullable=False, index=True)
    linea = Column(String(60), nullable=False)
    contact_token = Column(String(64), nullable=True)
    ip = Column(String(50), default="")
    user_agent = Column(Text, default="")
    creado = Column(DateTime, default=ahora)


class EntregaEspacio(Base):
    """
    Un espacio acompañante **personalizado** en una entrega (especificación 004). Un espacio
    estándar no tiene fila: lo que falta se lee del catálogo (`lineas_negocio`).

    Cada campo nulo = el del catálogo. Se guarda nulo también cuando coincide con el catálogo, para
    que «personalizado» tenga un solo criterio (research R8).

    `paginas` es JSON y no filas de `entrega_paginas`: esa tabla tiene `UNIQUE(entrega_id, orden)`
    y SQLite no cambia una restricción sin rehacer la tabla (research R2).
    """
    __tablename__ = "entrega_espacios"
    __table_args__ = (
        UniqueConstraint("entrega_id", "linea_id", name="uq_espacio_entrega_linea"),
    )

    id = Column(Integer, primary_key=True, index=True)
    entrega_id = Column(Integer, ForeignKey("entregas.id"), nullable=False, index=True)
    linea_id = Column(String(60), nullable=False)
    canva_url = Column(String(500), nullable=True)
    nombre = Column(String(120), nullable=True)
    cobertura = Column(String(200), nullable=True)
    # El efecto con el que se armó su carrusel. Nulo = el espacio no tiene carrusel propio.
    efecto = Column(String(20), nullable=True)
    paginas = Column(Text, nullable=True)   # [{"orden", "ruta", "ancho", "alto", "aviso_precio"}]
    created_at = Column(DateTime, default=ahora)
    updated_at = Column(DateTime, default=ahora, onupdate=ahora)


# ---------------------------------------------------------------------------
# Catalogo de lineas de negocio (especificacion 003). Lo que el compositor ofrece como servicios.
# Se siembra con las cinco lineas de serie (catalogo-serie.json, que sale de render.js) y desde ahi
# lo administra el panel. Nunca se borra una fila: retirar es `activa = False`, porque un correo ya
# enviado puede seguir apuntando a su foto.
# ---------------------------------------------------------------------------

class FamiliaD(Base):
    """Los grupos en que la plantilla D presenta las lineas."""
    __tablename__ = "familias_d"

    id = Column(String(60), primary_key=True)
    titulo = Column(String(120), nullable=False)
    eyebrow = Column(String(60), nullable=False, default="")
    orden = Column(Integer, nullable=False, default=0)


class LineaNegocio(Base):
    """
    Una linea de negocio. `id` es estable: lo usa el estado guardado de cada compositor para
    reconocerla, asi que no cambia aunque cambie el nombre.

    `img` es el nombre de un archivo de serie (`svc_led.jpg`, que el correo cuelga de su base de
    imagenes) o la ruta de una foto subida (`/media/lineas/...`). `plantillas` son las letras A-H
    en las que sale; vacio = en ninguna, que es una decision explicita.
    """
    __tablename__ = "lineas_negocio"

    id = Column(String(60), primary_key=True)
    nombre = Column(String(120), nullable=False)
    eyebrow = Column(String(60), nullable=False, default="")
    cta = Column(String(60), nullable=False, default="")
    cobertura = Column(String(200), nullable=False, default="")
    nota = Column(String(300), nullable=False, default="")
    canva = Column(String(500), nullable=False, default="")
    slug = Column(String(80), nullable=False, default="")
    img = Column(String(500), nullable=False, default="")
    alt = Column(String(200), nullable=False, default="")
    cover = Column(String(500), nullable=False, default="")
    alt_cover = Column(String(200), nullable=False, default="")
    ficha_ubic = Column(String(120), nullable=False, default="")
    ficha_medida = Column(String(120), nullable=False, default="")
    ficha_trafico = Column(String(120), nullable=False, default="")
    ficha_desde = Column(String(120), nullable=False, default="")
    familia_id = Column(String(60), ForeignKey("familias_d.id"), nullable=True)
    plantillas = Column(String(8), nullable=False, default="ABCDEFGH")
    orden = Column(Integer, nullable=False, default=0)
    activa = Column(Boolean, nullable=False, default=True)
    actualizado_por = Column(String(200), nullable=False, default="")
    actualizado_en = Column(DateTime, default=ahora, onupdate=ahora)


class TextoPerfil(Base):
    """
    Un texto de perfil que el equipo cambió (especificación 005). Solo hay fila para los cambiados:
    el de serie vive en el motor y llega por `textos-perfil-serie.json`. Volver al de serie es borrar
    la fila, y así un texto de serie mejorado llega a quien no lo había tocado.
    """
    __tablename__ = "textos_perfil"

    clave = Column(String(80), primary_key=True)
    valor = Column(Text, nullable=False)
    actualizado_por = Column(String(200), nullable=False, default="")
    actualizado_en = Column(DateTime, default=ahora, onupdate=ahora)
