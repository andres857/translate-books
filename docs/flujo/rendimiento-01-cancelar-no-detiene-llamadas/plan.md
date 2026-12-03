---
flujo: rendimiento-01-cancelar-no-detiene-llamadas
tarea: "Ficha 01 de docs/rendimiento-review: cancelar durante la traducción no detiene las llamadas ya encoladas"
fecha: 2026-12-02
estado: aprobado 2026-12-02T20:30:00-05:00 (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal; se elige la opción recomendada de la ficha"
---

# Plan · rendimiento-01

## 1. Objetivo y alcance

Al cancelar un trabajo (o ante un `FatalAPIError`) no se **inicia** ningún lote nuevo contra la API en las cuatro
funciones que reparten lotes en hilos. Clasificación: **modificación** (dominio pipeline).

Fuera de alcance: interrumpir las llamadas HTTP que ya están en vuelo; los pools de OCR (`runner.py:133`,
`digitize.py:200`), que no llaman a la API.

## 2. Evidencia

- `translate.py:724` `with ThreadPoolExecutor` + `as_completed`; `on_progress` (→ `tick`, `runner.py`) lanza `Cancelled`
  dentro del `with`; `__exit__` = `shutdown(wait=True)` sin cancelar pendientes. `raise result` (FatalAPIError, `:732`) igual.
- `translate.py:819` `shorten_segments`: `pool.map(call, chunks)`; `call` se traga toda excepción; no recibe `should_stop`.
- `glossary.py:272` `discover_glossary`: `list(pool.map(run, batches))`; `on_progress` se llama **dentro del hilo**.
- `digitize.py:295` `correct_segments`: ya hace `f.cancel()` al cancelar, pero no ante `FatalAPIError`.

## 3. Contrato exacto

Módulo nuevo `backend/app/pipeline/pools.py` (sin dependencias del resto del paquete, para evitar ciclos):

```python
@contextmanager
def cancellable_pool(max_workers: int) -> Iterator[ThreadPoolExecutor]:
    """Pool de hilos para lotes de API. Salida normal: shutdown(wait=True) (como `with ThreadPoolExecutor`).
    Salida por excepción (BaseException): shutdown(wait=False, cancel_futures=True) y se relanza: los lotes
    que no habían empezado no se ejecutan; los que están en vuelo terminan solos y su resultado se ignora."""
```

- `max_workers` se normaliza a `max(1, max_workers)` dentro del helper.
- Los cuatro puntos usan `cancellable_pool(...)` en lugar de `with ThreadPoolExecutor(...)`. En esos cuatro archivos
  no queda ningún `with ThreadPoolExecutor(` para lotes de API (los de OCR no se tocan).
- `shorten_segments(..., should_stop: Callable[[], bool] | None = None)`: parámetro nuevo opcional al final. Si
  `should_stop()` es verdadero al recibir un resultado, se cancelan los pendientes
  (`pool.shutdown(wait=False, cancel_futures=True)`) y se deja de iterar; se aplica lo ya recibido (comportamiento
  actual para lo que sí llegó). El `shorten` de `run_pipeline` (`runner.py`) le pasa `should_stop`.
- Firmas de `translate_segments`, `discover_glossary`, `correct_segments`: sin cambios. Resultado idéntico cuando no
  hay cancelación ni error fatal (mismo orden: `pool.map` conserva el orden).
- La caché (`cache.get`/`cache.set`) sigue usándose solo en el hilo que llama (nunca dentro de los hilos del pool).

Tabla de llamadores: worker (traducción, digitalizar, preparar-glosario), Playground (`run_variant`),
`glossary_service` (hilo de glosario), CLI → ninguno cambia su llamada; todos heredan el corte.

## 4. Corrientes

| Corriente | Escritura exclusiva | Consume | Verificación acotada |
|---|---|---|---|
| A-pipeline | `backend/app/pipeline/pools.py` (nuevo), `backend/app/pipeline/translate.py`, `backend/app/pipeline/glossary.py`, `backend/app/pipeline/digitize.py`, `backend/app/pipeline/runner.py` (solo el cierre `shorten`), `backend/tests/test_cancel_pools.py` (nuevo) | — | ruff + `pytest -q tests/test_cancel_pools.py tests/test_translate.py tests/test_glossary.py tests/test_digitize.py tests/test_worker_cancel.py` |

## 5. Verificación

Gates backend de la skill (ruff check; pytest `not slow and not s3`, suite completa). Línea base: 194 passed, 1 skipped.

## 6. Criterios de aceptación

- CA-1 `translate_segments`: traductor que cuenta llamadas (~50 ms), 30 lotes, `concurrency=2`, `should_stop`
  verdadero tras el primer lote → se propaga la cancelación y llamadas iniciadas ≤ 1 + 2×concurrency.
- CA-2 `FatalAPIError` en el primer lote: no se inician los restantes y la excepción llega al llamador.
- CA-3 mismo corte en `shorten_segments`, `discover_glossary`, `correct_segments` (prueba por cada uno) y `grep` sin
  `with ThreadPoolExecutor` en esos puntos.
- CA-4 sin cancelación nada cambia: pruebas existentes sin modificar.
- CA-5 la caché solo se usa desde el hilo llamador (revisión del diff).

## 7. Riesgos y rollback

- Hilos en vuelo que terminan tras propagarse la excepción: solo llaman al traductor y devuelven; no tocan BD.
- Rollback: `git revert` del commit (sin datos ni esquema).
