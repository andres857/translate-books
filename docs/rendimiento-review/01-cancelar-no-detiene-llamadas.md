# 01 · Cancelar durante la traducción no detiene las llamadas ya encoladas

- **Severidad:** Alto (costo de API)
- **Categoría:** Pipeline · concurrencia
- **Estado:** resuelto · commit(s) `b6f246d`
- **Ubicación:** `backend/app/pipeline/translate.py:724` (`translate_segments`), `:819` (`shorten_segments`),
  `backend/app/pipeline/glossary.py:272` (`discover_glossary`), `backend/app/pipeline/digitize.py:295` (`correct_segments`)
- **Verificación:** [01-cancelar-no-detiene-llamadas.aceptacion.md](01-cancelar-no-detiene-llamadas.aceptacion.md)

## Problema

`translate_segments` encola **todos** los lotes en un `ThreadPoolExecutor` dentro de un `with`. Al cancelar, el
`Cancelled` sale de `on_progress` (→ `tick` en `runner.py`) dentro del bucle `as_completed`; al abandonar el `with`,
`ThreadPoolExecutor.__exit__` hace `shutdown(wait=True)` **sin cancelar los pendientes**: los lotes que aún no habían
empezado se ejecutan igual. Lo mismo ocurre con un `FatalAPIError` (sin saldo, llave inválida).

## Impacto

Cancelar un libro al 10 % de la traducción sigue pagando el 90 % restante, cuyo resultado se descarta (no llega a la
caché). Además el trabajo tarda minutos en soltarse de verdad.

## Plan de corrección

1. En los cuatro puntos, sustituir el `with ThreadPoolExecutor(...)` por un pool con `try/finally` que, si se sale
   por excepción (o `should_stop()` es verdadero), llame a `pool.shutdown(wait=False, cancel_futures=True)`; en la
   salida normal, `shutdown(wait=True)` como hoy. Un helper común en `translate.py` (p. ej. un context manager
   `cancellable_pool(max_workers)`) evita repetirlo.
2. Las llamadas **en vuelo** (como mucho `concurrency`) terminan solas en segundo plano; su resultado se ignora. No
   tocan la BD (la caché solo se usa en el hilo principal: mantenerlo así).
3. En `shorten_segments`, `discover_glossary` y `correct_segments` no cambia nada más: mismo orden de resultados
   (`pool.map` conserva el orden) y mismos reintentos.

## Contrato

- Firmas públicas sin cambios. Resultado idéntico cuando no hay cancelación ni error fatal.
- Tras cancelar o un error fatal: no se **inicia** ningún lote nuevo; se permite que terminen los que ya estaban en vuelo.

## Riesgos

- Hilos en vuelo que terminan después de propagarse la excepción: no deben escribir en estructuras compartidas ni en
  la BD (hoy no lo hacen; el plan del flujo lo comprueba en el código vivo).
- Prueba existente relacionada: `backend/tests/test_worker_cancel.py`, `backend/tests/test_translate.py`.
