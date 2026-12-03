# 09 · Verificación: PyMuPDF se usa desde varios hilos en la API

Ficha: [09-pymupdf-en-hilos-api.md](09-pymupdf-en-hilos-api.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Tabla del spike anotada en la ficha: versión de PyMuPDF instalada, cita de su documentación sobre hilos (con
  la fuente) y resultado de la prueba de estrés (hilos, duración, fallos o diferencias de render).
  - Verificado: `docs/flujo/rendimiento-09-pymupdf-en-hilos-api/plan.md` §2: `pymupdf==2.1` (MuPDF 1.28.6); cita «PyMuPDF does not support running on multiple threads - doing so may cause incorrect behaviour or even crash Python itself.» (https://pymupdf.readthedocs.io/en/latest/recipes-multiprocessing.html); estrés con 8 hilos, 45,1 s, 2213 y 2039 renders, 0 hashes distintos, 0 excepciones, exit 0 (dos ejecuciones). La tabla vive en el plan (no se editó la ficha).
- [x] Decisión anotada: aplicar el cerrojo o `no procede`, con el motivo.
  - Verificado: plan §2 «Decisión: aplicar el cerrojo. La prueba no falló, pero la documentación declara el uso multihilo no admitido»; `revision.md` H-1 (criterio conservador).

Si se implementa:

- [x] `grep` de usos de `pymupdf` en `backend/app/api/`, `epub.py`, `azw3.py` y `glossary_service.py`: todos los que
  se ejecutan en el proceso `api` quedan dentro de `pdf_access()` (lista en `revision.md`).
  - Verificado (grep): `routes_jobs.py:160` (validación al subir), `:423` (render de `preview`) y `:366` (`build_epub_for_job` dentro de `_epub_for`); `routes_admin.py:49` (`_pdf_author`) y `:132` (`book_chapters`); `routes_playground.py:124` (`book_chapters`) y `:334` (render de imagen), todos con `pdf_access()`. `glossary_service.py` y `azw3.py` no usan PyMuPDF. La lista queda aquí y en el mensaje del commit e6552a2; `revision.md` aún no la incluye (resultado pendiente).
- [x] Prueba nueva: dos peticiones de vista previa simultáneas nunca están a la vez dentro de la sección PDF
  (contador de concurrencia máxima = 1 con `monkeypatch`).
  - Verificado: `backend/tests/test_pdf_lock.py::test_ca2_previews_never_overlap_inside_pdf_section` (4 peticiones en hilos; `pymupdf.open` lento con `monkeypatch`; concurrencia máxima == 1); además `test_ca4_lock_serializes_between_threads` y `test_304_does_not_take_the_lock`.
- [x] Prueba nueva: 16 vistas previas concurrentes (cliente de pruebas en hilos) devuelven todas 200 y el mismo PNG
  que en serie.
  - Verificado: `test_pdf_lock.py::test_ca3_sixteen_concurrent_previews_match_serial`.
- [x] Prueba nueva: un punto protegido que llama a otro no se bloquea (reentrante).
  - Verificado: `test_pdf_lock.py::test_ca4_pdf_access_is_reentrant` (tres `pdf_access()` anidados; `PDF_LOCK` es `RLock`).
- [x] Medición anotada: tiempo de una vista previa mientras se genera un EPUB, antes y después (la espera añadida
  es aceptable: < 2 s, o el plan justifica otra cifra).
  - Verificado: en contenedor, libro sintético de 40 páginas, 3 repeticiones: vista previa en reposo ≈ 18–26 ms (antes y después); lanzada mientras la API construye el EPUB (≈ 0,15 s): antes 103–162 ms, después 81–143 ms. Espera añadida muy por debajo de 2 s; con un EPUB tan corto la diferencia entre versiones queda dentro del ruido. Tabla en el README, sección Resultado.
- [x] El worker no importa ni usa el cerrojo (no le afecta).
  - Verificado: `backend/tests/test_pdf_lock.py::test_ca5_worker_cli_and_pipeline_do_not_use_pdf_lock` y `grep pdf_lock` en `worker.py`, `cli.py` y `pipeline/` → 0 coincidencias.
- [x] Pruebas existentes (`test_api.py`, `test_epub.py`, `test_jobs_upload.py`) sin modificar.
  - Verificado: `git show --stat e6552a2` solo añade `backend/tests/test_pdf_lock.py` en pruebas; la corrida completa (`control-1/pytest.log`, 276 passed, exit 0) pasa.

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: `.claude/runs/control-1/ruff.log` («All checks passed!», exit 0) y `pytest.log` (276 passed, 1 skipped, 5 deselected, exit 0).
- [x] Datos intactos y sin llamadas a DeepSeek.
  - Verificado: `data/app.db` (solo lectura) tras el despliegue final: jobs 5, pages 1674, segments 14428, glossary 350, translation_cache 6972, playground_runs 3, documents 5 = línea base; `alembic_version` = `a2c4e6b8d0f1`. Las pruebas usan traductores falsos, sin red.
- [x] Desplegado con la skill `deploy` (si hubo cambio de código); stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
