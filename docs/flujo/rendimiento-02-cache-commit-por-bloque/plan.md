---
flujo: rendimiento-02-cache-commit-por-bloque
tarea: "Ficha 02 de docs/rendimiento-review: la caché de traducciones hace un commit por bloque"
fecha: 2026-12-02
estado: aprobado 2026-12-02T21:00:00-05:00 (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
  - "synchronous=NORMAL → NO se aplica: el spike muestra que con lotes aporta 0,15 s y cambia la durabilidad (opción más simple y segura)"
---

# Plan · rendimiento-02

## 1. Objetivo y alcance

`SqlCache` deja de hacer un commit por bloque: acumula en memoria y escribe por lote. Clasificación: **modificación**
(dominios api/db y pipeline). Fuera de alcance: `PRAGMA synchronous` (se queda en FULL), `DictCache`, el esquema.

## 2. Evidencia (spike, 6629 escrituras, mediana de 3, en contenedor `traductor-backend:dev`)

| Variante | Bind mount | Disco interno | Commits |
|---|---|---|---|
| A: get+add+commit por fila, FULL (actual) | 6,03 s | 17,8 s | 6629 |
| B: como A, NORMAL | 2,13 s | 2,10 s | 6629 |
| C: lotes de 40 con upsert, FULL | 0,59 s | 1,16 s | 166 |
| D: lotes de 40 con upsert, NORMAL | 0,44 s | 0,50 s | 166 |

Script: scratchpad `spike02/bench.py`. Ahorro A→C ≈ 5,4 s por libro (bind mount) y 40× menos commits → procede (C).
Código: `db/cache.py:17-23`; llamadas a `cache.set` en `translate.py` (`translate_segments`, `shorten_segments`) y
`digitize.py` (`correct_segments`); sesiones de caché del worker en `worker.py` (`process`, `process_recompose`,
`process_digitize`).

## 3. Contrato exacto

`backend/app/db/cache.py`:

```python
class SqlCache:
    def __init__(self, session: Session): ...
    def get(self, key: str) -> str | None      # primero lo pendiente en memoria; si no, la BD
    def set(self, key: str, value: str, model: str) -> None   # SOLO memoria: no ejecuta SQL ni abre transacción
    def flush(self) -> None                     # si hay pendientes: una transacción corta con upsert
                                                # (INSERT … ON CONFLICT(key) DO UPDATE translation, model) + commit;
                                                # si falla: rollback y relanza, conservando lo pendiente
```

- `get` no deja una transacción de escritura abierta (solo lectura).
- Filas finales de `translation_cache` idénticas (key, translation, model) a las del código actual; la última
  escritura de una clave gana.
- Protocolo `Cache` de `translate.py`: sin cambios (`flush` es opcional). `DictCache` no cambia.
- `translate_segments`: llama a `flush` (si existe: `getattr(cache, "flush", None)`) al terminar de procesar cada
  lote devuelto por la API (después del bucle de segmentos de ese lote). `shorten_segments`: un `flush` tras guardar
  los resultados. `correct_segments` (`digitize.py`): `flush` tras cada lote.
- Worker: en los tres sitios donde crea `SqlCache(cache_s)`, un `try/finally` que llama a `cache.flush()` también si
  el trabajo se cancela o falla (lo ya pagado no se pierde). Un fallo del propio `flush` en el `finally` se registra
  (`log.exception`) y no tapa la excepción original.
- La caché sigue usándose solo en el hilo llamador.

Tabla de llamadores: worker traducción/recomposición/digitalizar (cambia: try/finally) · Playground (`DictCache`, no
cambia) · CLI (`python -m app.cli translate`: revisar qué caché usa; si es `SqlCache`, mismo `finally`; si no, no cambia).

## 4. Corrientes

| Corriente | Escritura exclusiva | Verificación acotada |
|---|---|---|
| A-cache | `backend/app/db/cache.py`, `backend/app/pipeline/translate.py` (solo las llamadas a flush), `backend/app/pipeline/digitize.py` (solo flush en `correct_segments`), `backend/app/worker.py` (solo los try/finally de la caché), `backend/app/cli.py` (solo si usa SqlCache), `backend/tests/test_cache_batch.py` (nuevo) | ruff + pytest de `test_cache_batch.py test_translate.py test_worker_cancel.py test_digitize.py test_pipeline.py test_api.py` |

## 5. Verificación

Gates backend de la skill, suite completa.

## 6. Criterios de aceptación (= casillas de la ficha)

- CA-1 medición anotada (spike, sección 2).
- CA-2 N bloques en L lotes con `SqlCache` → commits de la sesión de caché ≤ L + 1; filas iguales a las esperadas.
- CA-3 `get` devuelve lo recién guardado con `set` sin `flush`.
- CA-4 `set` no ejecuta SQL (contador de sentencias = 0 entre flushes) y una sesión que confirma progreso intercalada
  no sufre «database is locked».
- CA-5 cancelación o fallo a mitad: los lotes completados quedan en `translation_cache` (finally del worker).
- CA-6 guardar dos veces la misma clave no lanza `IntegrityError` (también entre dos sesiones distintas).
- CA-7 (ficha: synchronous=1) → **sustituido por decisión del spike**: `PRAGMA synchronous` sigue en 2 (FULL) y
  `journal_mode` en `wal` (prueba que lo fija).
- CA-8 pruebas existentes sin modificar.

## 7. Riesgos y rollback

- Transacción abierta entre lotes → evitado: lo pendiente vive en memoria.
- Pérdida máxima ante muerte del proceso: un lote (≤ 40 bloques). Rollback: revert del commit.
