"""
El log de accesos no guarda códigos de encuesta (spec 007, revisión de US2).

El código de `/e/{codigo}` es la credencial de la encuesta: escrito en el log de accesos de uvicorn, cualquiera que
lea el log podría responder (o dar de baja) por el anunciante. No se apaga el log: se enmascara la ruta, que queda
como `/e/***` (o `/e/***/baja`). El de Traefik va aparte (ver README).
"""

import logging
import re

_CODIGO = re.compile(r"^/e/[^/?#]+")


class OcultaCodigos(logging.Filter):
    """uvicorn.access registra args = (cliente, método, ruta, versión, estado): se cambia solo la ruta."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = args[:2] + (_CODIGO.sub("/e/***", args[2]),) + args[3:]
        return True


def instalar() -> None:
    acceso = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, OcultaCodigos) for f in acceso.filters):
        acceso.addFilter(OcultaCodigos())
