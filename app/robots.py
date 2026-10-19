"""
Robots y previsualizadores (spec 002, FR-019).

Un clic de robot queda guardado y marcado, y no cuenta en las métricas. Dos señales: el User-Agent (lista
ampliable en robots_ua.txt; un User-Agent vacío también cuenta) y una ráfaga de más de 30 clics por minuto
desde la misma IP al mismo enlace.
"""

import threading
import time
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _fragmentos() -> tuple:
    lineas = (Path(__file__).with_name("robots_ua.txt")).read_text(encoding="utf-8").splitlines()
    return tuple(x.strip().lower() for x in lineas if x.strip() and not x.startswith("#"))


def es_robot(user_agent) -> bool:
    ua = str(user_agent or "").strip().lower()
    return not ua or any(f in ua for f in _fragmentos())


class Rafagas:
    """Cuenta clics por clave en una ventana de 60 s. ponytail: en memoria por proceso; con varios procesos,
    cada uno cuenta lo suyo (suficiente para detectar abusos groseros)."""

    def __init__(self, limite: int = 30, ventana: float = 60.0):
        self.limite, self.ventana = limite, ventana
        self.rafagas_detectadas = 0
        self._marcas = defaultdict(deque)
        self._candado = threading.Lock()

    def es_rafaga(self, clave, ahora: float | None = None) -> bool:
        ahora = time.monotonic() if ahora is None else ahora
        with self._candado:
            marcas = self._marcas[clave]
            while marcas and ahora - marcas[0] > self.ventana:
                marcas.popleft()
            marcas.append(ahora)
            if len(marcas) > self.limite:
                self.rafagas_detectadas += 1
                return True
            if len(self._marcas) > 10_000:  # no crecer sin límite con IPs de un solo clic
                self._marcas = defaultdict(deque, {k: v for k, v in self._marcas.items() if v})
            return False


RAFAGAS = Rafagas()
