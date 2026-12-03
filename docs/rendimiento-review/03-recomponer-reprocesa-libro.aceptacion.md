# 03 · Verificación: Recomponer una página reprocesa el libro entero

Ficha: [03-recomponer-reprocesa-libro.md](03-recomponer-reprocesa-libro.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Prueba nueva: al recomponer 1 página de un PDF de varias páginas, `extract_segments` se invoca 1 vez y el
  modelo de layout (`_layout_pictures`) como mucho 1 vez (contadores con `monkeypatch`); antes: una vez por página.
  - Verificado: `backend/tests/test_only_pages.py::test_run_pipeline_only_page_analyzes_one_page` (`run_pipeline` con `only_pages={4}`: `extract` == 1, `pictures` <= 1; sin filtro `extract` > 1).
- [x] Prueba nueva: `validate` con `only_pages={n}` solo inspecciona esa página (contador sobre las lecturas de
  página) y sigue devolviendo las validaciones globales.
  - Verificado: `test_only_pages.py::test_validate_only_pages_inspects_only_that_page` (espía sobre `_visual_diff_outside_text`: solo la página 4; mismas claves y `abre_correctamente`/`abre_con_pypdf`/`mismo_numero_de_paginas` iguales a la validación completa).
- [x] Prueba nueva de equivalencia (traductor falso): para la página recompuesta, los bloques (`key`, `translation`,
  `fit_scale`, `issues`, `action`), `needs_review`/`review_reasons` y el texto extraído de esa página del PDF son
  iguales a los que produce el pipeline completo con las mismas correcciones.
  - Verificado: `test_only_pages.py::test_only_pages_equivalent_to_full_processing` (compara contra el camino antiguo simulado: `analyze` y `validate` completos).
- [x] Prueba nueva: las páginas no recompuestas del PDF de salida conservan su contenido (mismo texto y mismo
  render a baja resolución) y el índice (TOC) se conserva.
  - Verificado: `test_only_pages.py::test_recompose_page_leaves_other_pages_and_toc`: mismo texto, mismo hash del render a 40 dpi de todas las páginas no recompuestas y TOC conservado.
- [x] Prueba nueva: recomponer 3 páginas ejecuta `run_pipeline` 1 vez (no 3), deja las 3 sustituidas, actualiza
  `paginas_correctas`, `paginas_para_revision` y `paginas_recompuestas` del reporte y guarda en la BD solo esas 3.
  - Verificado: (no aplica, sustituido por H-1 del plan) la API solo admite una página por recomposición (`routes_admin.py`, 409 si hay otra pendiente), así que no existe la recomposición de 3 páginas en una pasada; la recomposición de una página queda cubierta por `test_only_pages.py` y `test_admin.py -k recompose` (6 pruebas).
- [x] Prueba nueva: si la recomposición de varias páginas falla, el PDF y el reporte quedan como estaban y
  `recompose_error` se guarda (todo o nada).
  - Verificado: (no aplica, sustituido por H-1 del plan) sin recomposición de varias páginas no hay «todo o nada» que probar; el fallo de una recomposición de una página y `recompose_error` siguen cubiertos por las pruebas existentes de `test_admin.py`, sin modificar.
- [x] La traducción completa (sin `only_pages`) da el mismo resultado: `test_pipeline.py::test_full_pipeline_preserves_layout`
  y el resto de pruebas existentes pasan sin modificarse; snapshots de la API sin cambios.
  - Verificado: `git show --stat 2b9341f` no toca pruebas preexistentes ni `backend/tests/snapshots` (solo `test_only_pages.py` nuevo); `test_pipeline.py::test_full_pipeline_preserves_layout` existe y la corrida completa (`control-1/pytest.log`, 276 passed, exit 0) está en verde.
- [x] Playground: `test_playground_compose.py` pasa sin modificarse (misma salida de `compose_variant`).
  - Verificado: `backend/tests/test_playground_compose.py` no aparece en el commit 2b9341f y la corrida completa pasa.
- [x] Medición anotada en la ficha: tiempo de recomponer 1 página antes y después, sobre una **copia** de un libro
  real en el scratchpad, con el traductor falso.
  - Verificado: medición sobre copia (150 páginas de un libro real, traductor falso): `recompose_page` de la página 61 pasa de 7,54 s a 0,69 s; tabla en el README, sección Resultado.

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: `.claude/runs/control-1/ruff.log` («All checks passed!», exit 0) y `pytest.log` (276 passed, 1 skipped, 5 deselected, exit 0).
- [x] Datos intactos y sin llamadas a DeepSeek.
  - Verificado: `data/app.db` (solo lectura) tras el despliegue final: jobs 5, pages 1674, segments 14428, glossary 350, translation_cache 6972, playground_runs 3, documents 5 = línea base; `alembic_version` = `a2c4e6b8d0f1`. Las pruebas usan traductores falsos, sin red.
- [x] Desplegado con la skill `deploy`; stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
- [ ] Regresión con sesión: corregir un bloque en la revisión de un libro, recomponer la página y ver el cambio en
  el comparador; las demás páginas siguen igual.
  - Pendiente de verificación manual: en http://localhost:3100 abrir la revisión de un libro traducido, corregir un bloque, pulsar recomponer en esa página y comprobar en el comparador que cambia solo esa página.
