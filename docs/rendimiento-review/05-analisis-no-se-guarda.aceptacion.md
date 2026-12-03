# 05 · Verificación: El análisis del PDF nunca se guarda y se repite

Ficha: [05-analisis-no-se-guarda.md](05-analisis-no-se-guarda.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Prueba nueva de ida y vuelta: `load(save(pages))` devuelve `PageInfo`/`Segment`/`Style` iguales campo a campo
  al resultado de `analyze` (comparación con `dataclasses.asdict` y de tipos: las tuplas siguen siendo tuplas),
  incluyendo una página con texto rotado, una con texto curvo y una con bloques de OCR.
  - Verificado: `backend/tests/test_analysis_cache.py::test_roundtrip_analyze_sample_and_rotated` (PDF de muestra y PDF con bloques rotados; tuplas), `test_roundtrip_handmade_curved_and_ocr_all_fields` (texto curvo y confianza de OCR, todos los campos) y `test_roundtrip_preserves_int_float_none_and_sets`; además `test_unfaithful_value_is_not_cached`.
- [x] Prueba nueva: la segunda ejecución de `prepare_book`/`run_pipeline` sobre el mismo PDF no llama a `analyze`
  (contador con `monkeypatch`) y produce el mismo resultado (bloques, PDF y reporte, salvo `tiempos_por_etapa_s`).
  - Verificado: `test_analysis_cache.py::test_second_run_pipeline_skips_analyze_and_matches` (bloques, texto del PDF y reporte sin `tiempos_por_etapa_s` iguales) y `test_second_prepare_book_skips_analyze_and_matches`; también `test_cached_warnings_are_restored`.
- [x] Prueba nueva: preparar un libro para el Playground y después traducirlo analiza una sola vez.
  - Verificado: `test_analysis_cache.py::test_prepare_then_translate_analyzes_once`.
- [x] Prueba nueva: si cambia el `fingerprint` (se simula alterando una de sus entradas), la caché anterior se
  ignora y se recalcula.
  - Verificado: `test_analysis_cache.py::test_changed_fingerprint_recalculates`, `test_fingerprint_reacts_to_its_inputs` y `test_ocr_options_change_the_cache_file`.
- [x] Prueba nueva: un archivo de caché corrupto o ilegible no rompe el trabajo (se recalcula y se registra un aviso).
  - Verificado: `test_analysis_cache.py::test_corrupt_cache_recalculates_with_warning` (no-gzip y JSON truncado; aviso «Caché de análisis ilegible» y reescritura) y `test_write_failure_does_not_break_the_job`.
- [x] Prueba nueva: con `only_pages` no se lee ni se escribe la caché.
  - Verificado: `test_analysis_cache.py::test_only_pages_neither_reads_nor_writes` (`load`/`save` fallan si se llaman); también `test_pdf_outside_uploads_dir_creates_no_file`.
- [x] La caché se escribe antes de traducir: los bloques guardados no contienen `translation`, `protected` ni
  `fit_scale`.
  - Verificado: `test_analysis_cache.py::test_saved_blocks_have_no_translation_state` (en memoria sí hay traducción; en el archivo `translation`, `protected` y `fit_scale` son `None` y `placeholders == {}`).
- [x] Borrar el libro elimina también el archivo de caché (prueba o comprobación de `delete_job`).
  - Verificado: `test_analysis_cache.py::test_delete_job_removes_cache_file` (`playground.delete_job` devuelve la carpeta `uploads/<sha>`; tras `remove_path` el archivo ya no existe).
- [x] Medición anotada en la ficha: etapa `analyze` en la primera y en la segunda pasada sobre una copia de un
  libro real, con el traductor falso.
  - Verificado: medición sobre copia (150 páginas escaneadas, traductor falso): 1.ª pasada analyze 5,9 s + ocr 185,8 s; 2.ª pasada sobre el mismo PDF analyze 0,0 s + ocr 0,0 s (antes: 10,3 s + 713,8 s); tabla en el README, sección Resultado.
- [x] Pruebas existentes (`test_pipeline.py`, `test_corrections.py`, `test_playground_compose.py`) sin modificar.
  - Verificado: `git show --stat 5df1839` solo añade `backend/tests/test_analysis_cache.py` en pruebas (no toca ninguna preexistente) y la corrida completa (`control-1/pytest.log`, 276 passed, exit 0) está en verde.

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: `.claude/runs/control-1/ruff.log` («All checks passed!», exit 0) y `pytest.log` (276 passed, 1 skipped, 5 deselected, exit 0).
- [x] Datos intactos: en `data/uploads` solo aparecen archivos `analysis-*.json.gz` nuevos; nada se borra.
  - Verificado: tras el despliegue, las 4 rutas distintas de `documents.path` existen en `data/uploads` (4 `original.pdf`, ningún archivo borrado, ningún `.incoming-*`; todavía no hay `analysis-*.json.gz` porque no se ha procesado ningún libro nuevo).
- [x] Desplegado con la skill `deploy`; stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
