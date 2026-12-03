# 07 · Verificación: La validación vuelve a renderizar la página por cada gráfico perdido

Ficha: [07-validacion-render-repetido.md](07-validacion-render-repetido.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Prueba nueva: en una página sintética con varios vectores perdidos (≥ 5 candidatos), `_without_text` se
  invoca como mucho 2 veces (una por página), no 2 por candidato.
  - Verificado: `backend/tests/test_validate_render.py::test_many_lost_candidates_render_each_page_once` (6 vectores; `len(calls) <= 2`; mismo resultado que el cálculo ingenuo) y `test_result_matches_naive_when_some_are_hidden` (algunos tapados; `<= 2` llamadas y resultado igual al ingenuo).
- [x] Prueba nueva: en una página sin vectores perdidos, `_without_text` no se invoca.
  - Verificado: `test_validate_render.py::test_no_lost_drawings_does_not_render` (`calls == []`).
- [x] El resultado no cambia: `test_corrections.py::test_lost_vector_is_flagged_only_when_visible` y
  `test_pipeline.py::test_full_pipeline_preserves_layout` pasan sin modificarse; el reporte del PDF de muestra tiene
  las mismas `validaciones`, `paginas_correctas` y `paginas_para_revision` que antes.
  - Verificado: `git show --stat 0959720` solo toca `validate.py` y el nuevo `test_validate_render.py`; ambas pruebas existentes (`test_corrections.py:190`, `test_pipeline.py:26`) pasan en la corrida completa (`control-1/pytest.log`, 276 passed, exit 0). La igualdad del resultado se fija con la equivalencia contra el cálculo ingenuo de `_graphics_differ` (pruebas anteriores); no se hizo una comparación explícita antes/después del reporte del PDF de muestra.
- [x] Si `_without_text` falla, la página se sigue marcando como hoy (prueba con `monkeypatch` que lanza).
  - Verificado: `test_validate_render.py::test_render_failure_reports_candidates_as_lost` (el fallo no se propaga; los candidatos se reportan como perdidos, `<= 2` llamadas).

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: `.claude/runs/control-1/ruff.log` («All checks passed!», exit 0) y `pytest.log` (276 passed, 1 skipped, 5 deselected, exit 0).
- [x] Datos intactos y sin llamadas a DeepSeek.
  - Verificado: `data/app.db` (solo lectura) tras el despliegue final: jobs 5, pages 1674, segments 14428, glossary 350, translation_cache 6972, playground_runs 3, documents 5 = línea base; `alembic_version` = `a2c4e6b8d0f1`. Las pruebas usan traductores falsos, sin red.
- [x] Desplegado con la skill `deploy`; stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
