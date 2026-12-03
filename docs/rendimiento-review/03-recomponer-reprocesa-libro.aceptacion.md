# 03 · Verificación: Recomponer una página reprocesa el libro entero

Ficha: [03-recomponer-reprocesa-libro.md](03-recomponer-reprocesa-libro.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Prueba nueva: al recomponer 1 página de un PDF de varias páginas, `extract_segments` se invoca 1 vez y el
  modelo de layout (`_layout_pictures`) como mucho 1 vez (contadores con `monkeypatch`); antes: una vez por página.
- [ ] Prueba nueva: `validate` con `only_pages={n}` solo inspecciona esa página (contador sobre las lecturas de
  página) y sigue devolviendo las validaciones globales.
- [ ] Prueba nueva de equivalencia (traductor falso): para la página recompuesta, los bloques (`key`, `translation`,
  `fit_scale`, `issues`, `action`), `needs_review`/`review_reasons` y el texto extraído de esa página del PDF son
  iguales a los que produce el pipeline completo con las mismas correcciones.
- [ ] Prueba nueva: las páginas no recompuestas del PDF de salida conservan su contenido (mismo texto y mismo
  render a baja resolución) y el índice (TOC) se conserva.
- [ ] Prueba nueva: recomponer 3 páginas ejecuta `run_pipeline` 1 vez (no 3), deja las 3 sustituidas, actualiza
  `paginas_correctas`, `paginas_para_revision` y `paginas_recompuestas` del reporte y guarda en la BD solo esas 3.
- [ ] Prueba nueva: si la recomposición de varias páginas falla, el PDF y el reporte quedan como estaban y
  `recompose_error` se guarda (todo o nada).
- [ ] La traducción completa (sin `only_pages`) da el mismo resultado: `test_pipeline.py::test_full_pipeline_preserves_layout`
  y el resto de pruebas existentes pasan sin modificarse; snapshots de la API sin cambios.
- [ ] Playground: `test_playground_compose.py` pasa sin modificarse (misma salida de `compose_variant`).
- [ ] Medición anotada en la ficha: tiempo de recomponer 1 página antes y después, sobre una **copia** de un libro
  real en el scratchpad, con el traductor falso.

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Datos intactos y sin llamadas a DeepSeek.
- [ ] Desplegado con la skill `deploy`; stack sano.
- [ ] Regresión con sesión: corregir un bloque en la revisión de un libro, recomponer la página y ver el cambio en
  el comparador; las demás páginas siguen igual.
