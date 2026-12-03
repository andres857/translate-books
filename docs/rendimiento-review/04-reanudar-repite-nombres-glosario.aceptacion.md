# 04 · Verificación: Reanudar repite nombres y glosario y puede no aprovechar la caché

Ficha: [04-reanudar-repite-nombres-glosario.md](04-reanudar-repite-nombres-glosario.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Prueba nueva (traductor de prueba que cuenta llamadas y devuelve nombres **distintos** en cada llamada a
  `extract_names`): un trabajo que falla a mitad de la traducción y se reanuda llama a `extract_names` 1 vez en
  total y a `extract_glossary` solo en la primera pasada.
  - Verificado: `backend/tests/test_resume_names_glossary.py::test_resume_does_not_repeat_names_nor_glossary` (`CountingTranslator` con nombres distintos por llamada; tras fallar y reanudar `names_calls == 1` y `glossary_calls` sin cambio). Además `test_empty_glossary_discovery_is_not_repeated` (glosario sin términos tampoco se repite).
- [x] En esa misma prueba, al reanudar, los bloques traducidos antes del fallo salen de la caché
  (`estadisticas.desde_cache` = bloques ya traducidos; llamadas a `translate_batch` solo para los restantes).
  - Verificado: misma prueba (`stats["desde_cache"] == len(done_before)`, `translate_batch` no recibe ningún id ya traducido, `desde_cache + traducidos == segmentos_a_traducir`).
- [x] Prueba nueva: tras `on_names`, `job.options["detected_names"]` está confirmado en la BD aunque el trabajo
  falle después; `recompose` y `recompose_error` de `options` se conservan.
  - Verificado: `test_resume_names_glossary.py::test_detected_names_committed_and_options_preserved` (falla en la primera llamada de traducción; `detected_names` y `recompose_error` previo se conservan). `recompose` no se prueba por separado; se cubre por el mismo mecanismo de mezcla de `options` con `recompose_error`.
- [x] Prueba nueva: tras `on_glossary`, las entradas automáticas y `Document.domain` están en la BD antes de que
  empiece la traducción, y el trabajo sigue `running`.
  - Verificado: `test_resume_names_glossary.py::test_names_and_glossary_in_db_before_translating` (desde otra sesión, en la primera llamada a `translate_batch`: entradas `origin="auto"`, `domain == "astrología"`, `status == "running"`).
- [x] Ejecución sin interrupciones: `terminos_protegidos`, `terminos_protegidos_categorias`, `glosario_descubierto`
  y `especialidad` del reporte, y las claves de `translation_cache`, son iguales a los del código anterior para la
  misma entrada.
  - Verificado: `test_resume_names_glossary.py::test_hooks_do_not_change_report_and_known_names_restore_protection` (reporte y texto protegido de cada bloque iguales con y sin ganchos; con `known_names` no se vuelve a detectar y el resultado coincide). La clave de caché se deriva del texto protegido (`cache_key(model, s.protected, ...)`), igual en ambos; también `test_known_names_empty_skips_detection_and_on_names_receives_empty`.
- [x] `detected_names` no aparece en ninguna respuesta de la API: `test_response_snapshots.py` pasa sin regenerar
  snapshots; no hay filas nuevas en `protected_terms`.
  - Verificado: `test_resume_names_glossary.py::test_internal_keys_not_exposed_and_no_protected_terms_rows` (`job_status` y `JobRead` sin `detected_names`/`glossary_discovered`; `ProtectedTerm` sin filas nuevas); `git show --stat 29cf201` no toca `backend/tests/snapshots` ni pruebas preexistentes.
- [x] Cancelación: `test_worker_cancel.py` pasa sin modificarse (un trabajo cancelado no vuelve a `done`/`failed`
  por los commits intermedios).
  - Verificado: `test_worker_cancel.py` no aparece en el commit 29cf201 y la corrida completa (`control-1/pytest.log`, 276 passed, exit 0) pasa.

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: `.claude/runs/control-1/ruff.log` («All checks passed!», exit 0) y `pytest.log` (276 passed, 1 skipped, 5 deselected, exit 0).
- [x] Datos intactos y sin llamadas a DeepSeek.
  - Verificado: `data/app.db` (solo lectura) tras el despliegue final: jobs 5, pages 1674, segments 14428, glossary 350, translation_cache 6972, playground_runs 3, documents 5 = línea base; `alembic_version` = `a2c4e6b8d0f1`. Las pruebas usan traductores falsos, sin red.
- [x] Desplegado con la skill `deploy`; stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
