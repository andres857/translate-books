---
flujo: rendimiento-03-recomponer-reprocesa-libro
tarea: "Ficha 03 de docs/rendimiento-review: recomponer una página reprocesa el libro entero"
fecha: 2026-12-02
estado: aprobado 2026-12-02T21:15:00-05:00 (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
  - "Recomposición de varias páginas en una pasada (todo o nada) → NO se hace: la API solo admite una página por recomposición (H-1); se evita un cambio de comportamiento sin ganancia"
---

# Plan · rendimiento-03

## 1. Objetivo y alcance

Con `only_pages`, el análisis y la validación trabajan solo sobre esas páginas. Beneficia a la recomposición de una
página y a `compose_variant` del Playground. Clasificación: **modificación** (dominio pipeline).

Fuera de alcance: `recompose_pages` en una sola pasada y el cambio a «todo o nada» (H-1); evitar el guardado completo
del PDF temporal; la traducción completa (sin `only_pages`), que no cambia.

## 2. Evidencia

- `runner.py:120` `pages = analyze(doc)` analiza todo; `:175-179` vacía los bloques de las páginas no pedidas.
- `analyze.py:714-726` `analyze(doc)`: `classify_page` + `extract_segments` + `_layout_pictures` por página.
- `validate.py:118-180` recorre todas las páginas; `runner.py:314` no le pasa `only_pages`.
- `runner.py:369` `recompose_page` → `run_pipeline(only_pages={n})`; `playground.py:470` `compose_variant` igual.
- Línea base (libro de 610 páginas): analyze 93,5 s + validate 13,0 s por cada recomposición.

## 3. Contrato exacto

```python
# backend/app/pipeline/analyze.py
def analyze(doc: pymupdf.Document, only_pages: set[int] | None = None) -> list[PageInfo]:
    """only_pages (1-based): las demás páginas solo se clasifican (PageInfo con kind, tamaño y contadores), sin
    bloques, sin modelo de layout y sin marcar revisión."""

# backend/app/pipeline/validate.py
def validate(original: Path, translated: Path, pages: list[PageInfo], visual: bool = True,
             only_pages: set[int] | None = None) -> dict:
    """only_pages: las comprobaciones por página se hacen solo en esas; las globales (abre, pypdf, número de
    páginas) siempre."""
```

- `only_pages=None` (o vacío) → comportamiento **idéntico** al actual en ambas.
- `analyze` devuelve siempre un `PageInfo` por página del documento, en orden (también para las no pedidas).
- `_analyze_and_ocr` pasa `opts.only_pages or None` a `analyze`; el vaciado posterior (`runner.py:175-179`) se
  mantiene como red de seguridad. `run_pipeline` pasa `opts.only_pages or None` a `validate`.
- Para una página pedida, el resultado (bloques, `needs_review`, `review_reasons`, PDF de esa página, `fit_scale`,
  `issues`) es igual al de hoy.
- La forma del dict de `validate` no cambia (mismas claves); con `only_pages`, las páginas no inspeccionadas cuentan
  como no marcadas (igual que hoy, donde quedan vacías y sin avisos por bloque).
- `recompose_page`, `process_recompose` y `compose_variant`: **sin cambios de firma ni de código** (heredan la mejora).

Tabla de llamadores:

| Llamador | ¿Cambia? | Por qué |
|---|---|---|
| Traducción completa (`worker.process`) | no | `only_pages=None` |
| Recomposición (`recompose_page`) | resultado no; tiempo sí | pasa `only_pages={n}` |
| Playground `compose_variant` | resultado no; tiempo sí | pasa `only_pages=set(pages)` |
| Playground `prepare_book` | no | sin `only_pages` |
| CLI `analyze`/`translate --pages` | resultado no | `cmd_analyze` llama a `analyze(doc)` sin filtro: no se toca |
| Digitalizar (`run_digitize`) | no | usa `analyze(doc)` sin filtro (comprobar; no se toca) |

## 4. Corrientes

| Corriente | Escritura exclusiva | Verificación acotada |
|---|---|---|
| A-pipeline | `backend/app/pipeline/analyze.py` (solo `analyze`), `backend/app/pipeline/validate.py` (solo `validate`), `backend/app/pipeline/runner.py` (solo las dos llamadas), `backend/tests/test_only_pages.py` (nuevo) | ruff + pytest de `test_only_pages.py test_pipeline.py test_corrections.py test_admin.py test_playground_compose.py test_worker_cancel.py` |

## 5. Verificación

Gates backend de la skill, suite completa. Medición antes/después (verificador, en contenedor, sobre una **copia**
de un PDF real en el scratchpad, traductor falso, sin tocar `data/`).

## 6. Criterios de aceptación

- CA-1 al recomponer 1 página de un PDF de varias, `extract_segments` se invoca 1 vez y `_layout_pictures` ≤ 1.
- CA-2 `validate(only_pages={n})` solo inspecciona esa página (contador) y mantiene las validaciones globales.
- CA-3 equivalencia: para la página pedida, bloques (`key`, `translation`, `fit_scale`, `issues`, `action`),
  `needs_review`/`review_reasons` y texto de esa página del PDF iguales con el filtro que sin él
  (se compara `run_pipeline(only_pages={n})` nuevo contra el camino antiguo simulado: `analyze` completo + vaciado).
- CA-4 las páginas no recompuestas del PDF de salida conservan su contenido y el TOC (prueba sobre `recompose_page`).
- CA-5 (varias páginas en una pasada) y CA-6 (todo o nada): **no aplican** (H-1).
- CA-7 traducción completa sin cambios: pruebas existentes sin modificar; snapshots intactos.
- CA-8 Playground: `test_playground_compose.py` sin modificar.
- CA-9 medición antes/después anotada.

## 7. Riesgos y rollback

- Página `scanned`/`mixed` pedida: debe seguir pasando por OCR (el filtro de candidatos ya usa `only_pages`).
- `_title_segments` recibe páginas vacías fuera del filtro: igual que hoy tras el vaciado.
- Rollback: revert del commit (sin datos ni esquema).
