"""Cerrojo de proceso para PyMuPDF en el proceso `api`.

PyMuPDF no admite uso desde varios hilos a la vez; FastAPI ejecuta las rutas síncronas en un pool de hilos. Las rutas
que abren o renderizan un PDF toman `pdf_access()` y así lo hacen de una en una. Es reentrante: un punto protegido
puede llamar a otro sin bloquearse.

Solo lo usa la API: el worker y la CLI trabajan con PyMuPDF en un solo hilo y no lo importan. Orden de adquisición
cuando se combina con otros cerrojos: `_build_lock(...)` primero, `pdf_access()` después; nunca al revés.
"""
from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

PDF_LOCK = threading.RLock()


@contextmanager
def pdf_access() -> Iterator[None]:
    with PDF_LOCK:
        yield
