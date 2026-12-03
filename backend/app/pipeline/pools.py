"""Pool de hilos para lotes de API que se corta al salir por excepción (cancelación o error fatal)."""
from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager


@contextmanager
def cancellable_pool(max_workers: int) -> Iterator[ThreadPoolExecutor]:
    """Pool de hilos para lotes de API. Salida normal: shutdown(wait=True) (como `with ThreadPoolExecutor`).
    Salida por excepción (BaseException): shutdown(wait=False, cancel_futures=True) y se relanza: los lotes
    que no habían empezado no se ejecutan; los que están en vuelo terminan solos y su resultado se ignora."""
    pool = ThreadPoolExecutor(max_workers=max(1, max_workers))
    try:
        yield pool
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    else:
        pool.shutdown(wait=True)
