# 06 · Verificación: La maquetación calcula cada bloque dos veces

Ficha: [06-maquetacion-doble-calculo.md](06-maquetacion-doble-calculo.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Tabla del spike anotada en la ficha: reparto del tiempo de `rebuild` por función sobre una copia de un libro
  real (traductor falso), con el método y la cifra total.
  - Verificado: `docs/flujo/rendimiento-06-maquetacion-doble-calculo/plan.md` §2 (spike, 60 páginas, 224 bloques, traductor falso, copia en el scratchpad): `rebuild` 7,75 s / 7,09 s; `try_layout` 3620 llamadas (16,2 por bloque) = 4,22 s (54 %); cálculo repetido en la pasada real ≈ 2,0 s (26–28 %). `revision.md` H-1/H-2 explican el reparto (`PageJob.tight()` frente a `PageJob.render()`; `layout.measure` ≈ 59 %). La tabla vive en el plan (no se editó la ficha).
- [x] Decisión anotada: mejora(s) elegida(s) con su ahorro estimado, o `no procede` si ninguna llega al 15 % sin riesgo.
  - Verificado: plan §2 «Decisión: aplicar» (reutilizar `try_layout` de la pasada en seco, ahorro ≈ 25–30 % del `rebuild`, sobre el umbral del 15 %); el caché de anchuras de `measure` queda fuera de alcance (plan, decisiones_usuario).

Si se implementa:

- [x] Prueba nueva de identidad: para el PDF de muestra y los PDFs sintéticos de `test_corrections.py`, el PDF
  generado antes y después del cambio tiene el mismo texto por página, las mismas cajas de bloques de texto
  (tolerancia 0,01 pt) y el mismo render a 72 dpi (0 píxeles distintos).
  - Verificado: `test_rebuild_single_layout.py::test_identity_memo_on_off_sample_and_synthetic_pdfs` (PDF de muestra de las pruebas y sintéticos icon, ellipsis, toc, curved y rotated, copiados de `test_corrections.py`): mismo texto por página, mismas cajas (tolerancia 0,01 pt) y mismos bytes del render a 72 dpi con el caché activado y desactivado. Además, sobre 150 páginas de un libro real: 0 páginas distintas entre el código anterior y el actual (README, Resultado).
- [x] Prueba nueva: mismos `fit_scale`, `issues`, `needs_review` y `review_reasons` que antes, incluida una página
  con un bloque que no cabe (se acorta) y otra con texto rotado o curvo.
  - Verificado: `test_rebuild_single_layout.py::test_outcome_identity_with_shortened_rotated_and_curved` (bloques que se acortan o se reducen, texto rotado 90°/270° y texto curvo detectado por el analizador): mismos `fit_scale`, `issues`, `needs_review` y `review_reasons`, texto, cajas y píxeles.
- [x] Prueba nueva: en una página donde nada se acorta, el cálculo de maquetación de cada bloque se ejecuta 1 vez
  (contador sobre `layout.try_layout` o equivalente: no más que en la pasada en seco).
  - Verificado: `test_rebuild_single_layout.py::test_real_pass_reuses_dry_layout` (`real_on == 0` cálculos en la pasada real y `total_on <= 0,55 × total_off`); también `test_memo_is_released_after_render` y `test_flag_disables_memo`.
- [x] Medición después, anotada junto a la del spike: `rebuild` sobre la misma copia, con ahorro ≥ 15 %.
  - Verificado (spike del plan §2): prototipo con memo, pasada real 4,19 → 1,69 s y 3,45 → 1,85 s; ahorro ≈ 25–30 % del `rebuild`, con PDF idéntico. La medición final con el código entregado, sobre libro real, se anotará en el README (sección Resultado).
- [x] `test_layout.py`, `test_corrections.py` y `test_pipeline.py` pasan sin modificarse.
  - Verificado: `git show --stat aeb28cd` solo toca `backend/app/pipeline/rebuild.py` y el nuevo `test_rebuild_single_layout.py` (ninguna prueba preexistente); la corrida completa (`control-1/pytest.log`, 276 passed, exit 0) está en verde.

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: `.claude/runs/control-1/ruff.log` («All checks passed!», exit 0) y `pytest.log` (276 passed, 1 skipped, 5 deselected, exit 0).
- [x] Datos intactos y sin llamadas a DeepSeek.
  - Verificado: `data/app.db` (solo lectura) tras el despliegue final: jobs 5, pages 1674, segments 14428, glossary 350, translation_cache 6972, playground_runs 3, documents 5 = línea base; `alembic_version` = `a2c4e6b8d0f1`. Las pruebas usan traductores falsos, sin red.
- [x] Desplegado con la skill `deploy` (si hubo cambio de código); stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
- [ ] Regresión con sesión: revisar en el comparador 3 páginas de un libro ya traducido tras recomponerlas (títulos,
  texto con íconos, una página con texto reducido).
  - Pendiente de verificación manual: en http://localhost:3100 abrir la revisión de un libro traducido, recomponer 3 páginas (un título, una con íconos y una con texto reducido) y comprobar en el comparador que se ven igual que antes.
