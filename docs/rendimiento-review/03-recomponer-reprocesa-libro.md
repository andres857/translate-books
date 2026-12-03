# 03 · Recomponer una página reprocesa el libro entero

- **Severidad:** Alto
- **Categoría:** Pipeline · trabajo repetido
- **Estado:** resuelto · commit(s) `2b9341f`
- **Ubicación:** `backend/app/pipeline/runner.py:338-398` (`recompose_page`), `:117-181` (`_analyze_and_ocr`),
  `:314` (`validate`), `backend/app/pipeline/analyze.py:714` (`analyze`), `backend/app/pipeline/validate.py:95`,
  `backend/app/worker.py:194-221` (`process_recompose`), `backend/app/playground.py:453-485` (`compose_variant`)
- **Verificación:** [03-recomponer-reprocesa-libro.aceptacion.md](03-recomponer-reprocesa-libro.aceptacion.md)

## Problema

`recompose_page` llama a `run_pipeline` con `only_pages={n}`, pero `only_pages` solo filtra la traducción:

- `analyze(doc)` extrae los bloques de **todas** las páginas (y ejecuta el modelo de layout) y después
  `_analyze_and_ocr` vacía los de las demás;
- `validate` recorre **todas** las páginas (texto, `rawdict`, imágenes, vectores);
- `process_recompose` repite todo eso **una vez por página** pedida, cada vez guardando un PDF completo.

`compose_variant` del Playground usa el mismo camino por cada variante.

## Impacto

En el libro de 610 páginas, corregir una página cuesta ≈ 94 s de análisis + 13 s de validación + dos guardados
completos del PDF, en lugar de unos segundos. Con 3 páginas, el triple. Mientras tanto la cola está ocupada.

## Plan de corrección

1. `analyze(doc, only_pages: set[int] | None = None)`: para las páginas fuera de `only_pages` solo `classify_page`
   (se conserva el `PageInfo` con su tipo y contadores, sin bloques, sin layout y sin marcar revisión). Equivale a lo
   que hoy queda tras el vaciado de `_analyze_and_ocr`, que se mantiene como red de seguridad.
2. `validate(original, translated, pages, visual=True, only_pages: set[int] | None = None)`: las comprobaciones
   globales (abre, pypdf, número de páginas) siguen; las de página solo para `only_pages`.
3. `run_pipeline` pasa `opts.only_pages` a ambos. Sin `only_pages` (traducción completa) nada cambia.
4. `recompose_pages(…, page_nos: list[int], …) -> list[PageInfo]`: **una sola pasada** para todas las páginas
   pedidas, sustituyéndolas en el PDF de salida con un único guardado (como `_splice` del Playground) y actualizando
   el reporte una vez. `recompose_page` queda como envoltorio de una página (lo usan pruebas y CLI).
5. `process_recompose` reúne las correcciones (`overrides`) de todas las páginas y llama una vez;
   `save_results(s, job, infos, only=set(numbers))`.

## Contrato

- La página recompuesta (PDF, bloques guardados, `fit_scale`, avisos, entradas del reporte) es igual que hoy.
- Las demás páginas del PDF de salida no se tocan.
- Tabla de llamadores que el plan del flujo debe rellenar: traducción completa (no cambia), recomposición (cambia),
  Playground `compose_variant` (se beneficia, misma salida), CLI (no cambia), digitalizar (no usa este camino:
  comprobar).
- Decisión recomendada: con varias páginas la recomposición pasa a ser **todo o nada** (hoy, si falla la tercera, las
  dos primeras ya quedaron sustituidas). Si falla, el libro queda como estaba y `recompose_error` se informa igual.

## Riesgos

- `_title_segments` usa las primeras 6 páginas: con `only_pages` ya llegaban vacías (el título sale de los metadatos
  o queda vacío); no cambia. El título no forma parte de la clave de caché.
- El OCR ya filtra por `only_pages`; comprobar que una página `scanned`/`mixed` recompuesta sigue pasando por OCR.
- Pruebas existentes: `test_worker_cancel.py::test_cancel_during_recompose_keeps_cancelled`,
  `test_playground_compose.py`, `test_api.py` (recomposición).
