# 01 · Verificación: Cancelar durante la traducción no detiene las llamadas ya encoladas

Ficha: [01-cancelar-no-detiene-llamadas.md](01-cancelar-no-detiene-llamadas.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Prueba nueva: `translate_segments` con un traductor falso que cuenta llamadas y tarda ~50 ms, 30 lotes,
  `concurrency=2` y `should_stop` que pasa a verdadero tras el primer lote → se lanza/propaga la cancelación y el
  total de llamadas iniciadas es ≤ 1 + 2×`concurrency` (antes del cambio: 30).
  - Verificado: `tests/test_cancel_pools.py::test_translate_cancel_starts_no_new_batches` (pasa en la suite, log `.claude/runs/rendimiento-01/pytest-20261203T013431Z.log`).
- [x] Prueba nueva: un `FatalAPIError` en el primer lote corta igual (no se inician los lotes restantes) y la
  excepción llega al llamador.
  - Verificado: `test_translate_fatal_error_starts_no_new_batches`, `test_glossary_fatal_error_starts_no_new_batches`, `test_correct_fatal_error_starts_no_new_batches`.
- [x] El mismo comportamiento está cubierto en `shorten_segments`, `discover_glossary` y `correct_segments` (prueba
  por cada uno o una prueba del helper común más la comprobación de que los cuatro lo usan: `grep` sin
  `with ThreadPoolExecutor` en esos cuatro puntos).
  - Verificado: `test_shorten_stops_when_should_stop`, `test_glossary_cancel_starts_no_new_batches`, `test_correct_cancel_starts_no_new_batches`, `test_pool_normal_exit_waits_and_error_exit_cancels_pending`; `grep "with ThreadPoolExecutor"` → 0 en `translate.py` y `glossary.py`, 1 en `digitize.py` (OCR, `ocr_pages`). En `shorten_segments` el corte es por `should_stop`: un error fatal ahí se sigue tragando como antes (sin cambio de comportamiento).
- [x] Sin cancelación, el resultado no cambia: las pruebas existentes de `test_translate.py`, `test_pipeline.py`,
  `test_glossary.py`, `test_digitize.py` y `test_worker_cancel.py` pasan sin modificarse.
  - Verificado: suite completa 202 passed + 1 intermitente (ver abajo), 1 skipped, 5 deselected; ninguna prueba existente se modificó (`git status`: solo `test_cancel_pools.py` nuevo).
- [x] La caché sigue usándose solo desde el hilo principal (revisión del diff; anotada en `revision.md`).
  - Verificado: el diff solo cambia el gestor del pool y añade `should_stop` a `shorten_segments`; ningún `cache.get/set` se movió a los hilos.

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde, según el [README](README.md#comprobaciones-comunes-todas-las-fichas).
  - Verificado: ruff `All checks passed!` (exit 0). pytest: 202 passed, 1 failed, 1 skipped; el fallo (`test_admin.py::test_delete_job_queries_do_not_grow_with_glossary_or_attempts`, 16 ≠ 17 consultas por la sesión de auth) es intermitente y ajeno al cambio: repetido 2 veces aislado → `3 passed`. Queda anotado como prueba inestable preexistente.
- [x] Datos intactos y sin llamadas a DeepSeek.
  - Verificado: las pruebas usan traductores falsos y la BD temporal de `backend-test` (no monta `data/`).
- [x] Desplegado con la skill `deploy`; stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
- [ ] Regresión con sesión: cancelar un libro en traducción lo deja «cancelado» en segundos y se puede reanudar.
  - Pendiente de verificación manual: cancelar un libro mientras traduce en http://localhost:3100 y comprobar que pasa a «cancelado» en pocos segundos y que «Reanudar» continúa.
