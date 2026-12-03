---
flujo: rendimiento-05-analisis-no-se-guarda
tarea: "Ficha 05 de docs/rendimiento-review: el análisis del PDF nunca se guarda y se repite"
fecha: 2026-12-02
estado: aprobado (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
  - "CLI con rutas arbitrarias → la caché solo se usa cuando el PDF está bajo uploads_dir (opción recomendada de la ficha)"
---

# Plan · rendimiento-05

## 1. Objetivo

El resultado de análisis + OCR se guarda junto al PDF subido y se reutiliza al preparar, traducir, reanudar o
retraducir el mismo archivo. Clasificación: **modificación** (pipeline). El contrato es el de la ficha
(`docs/rendimiento-review/05-analisis-no-se-guarda.md`, «Plan de corrección» y «Contrato»), con estas precisiones:

## 2. Contrato exacto (precisiones sobre la ficha)

```python
# backend/app/pipeline/analysis_cache.py (nuevo)
def fingerprint() -> str
def enabled_for(pdf_path: Path) -> bool      # True solo si pdf_path está dentro de get_settings().uploads_dir
def load(pdf_path: Path, ocr_key: str) -> tuple[list[PageInfo], list[str]] | None
def save(pdf_path: Path, ocr_key: str, pages: list[PageInfo], advertencias: list[str]) -> None
```

- Archivo: `analysis-<hash16>.json.gz` junto al PDF, donde el hash combina `fingerprint()` y `ocr_key` (las opciones
  que cambian el resultado del análisis/OCR: `opts.ocr`, idioma de OCR y cualquier otra opción que `_analyze_and_ocr`
  lea; la corriente las enumera leyendo el código). Opciones distintas ⇒ archivo distinto; nunca se mezclan.
- `_analyze_and_ocr(doc, opts, tick, report_extra, pdf_path: Path | None = None)`: usa la caché solo si
  `pdf_path` no es `None`, `enabled_for(pdf_path)` y `not opts.only_pages`. `run_pipeline` y `prepare_book` pasan la
  ruta del PDF de entrada. `recompose_page`/`compose_variant` van con `only_pages` ⇒ no la usan.
- Se guarda **inmediatamente** después de calcular (análisis + OCR + `ensure_unique_keys` y marcas de revisión que
  ocurran dentro de `_analyze_and_ocr`), antes de devolver las páginas.
- Al cargar: mismas llamadas a `tick("analyze", …)` y `tick("ocr", …)` finales (el progreso llega al mismo punto) y
  `report_extra["advertencias"]` con las advertencias guardadas.
- Fallos de lectura/escritura: `log.warning` y se calcula; nunca se propaga.
- Escritura atómica (`.tmp` + `os.replace`). Sin dependencias nuevas (json + gzip de la biblioteca estándar).
- `run_digitize` fuera de alcance.

## 3. Corriente

| Corriente | Escritura exclusiva | Verificación acotada |
|---|---|---|
| A-pipeline | `backend/app/pipeline/analysis_cache.py` (nuevo), `backend/app/pipeline/runner.py` (`_analyze_and_ocr` y sus dos llamadas), `backend/tests/test_analysis_cache.py` (nuevo) | ruff + pytest `tests/test_analysis_cache.py tests/test_pipeline.py tests/test_corrections.py tests/test_playground_compose.py tests/test_only_pages.py tests/test_resume_names_glossary.py tests/test_admin.py` |

## 4. Criterios de aceptación

Los de `05-analisis-no-se-guarda.aceptacion.md` (ida y vuelta campo a campo con tuplas; segunda ejecución sin
`analyze`; preparar + traducir analiza una vez; fingerprint distinto ⇒ recalcula; archivo corrupto no rompe;
`only_pages` no lee ni escribe; lo guardado no lleva `translation`/`protected`/`fit_scale`; `delete_job` borra el
archivo), más: PDF fuera de `uploads_dir` ⇒ no se crea ningún archivo.

## 5. Riesgos y rollback

- Serialización incompleta ⇒ resultado distinto en la segunda pasada: prueba de ida y vuelta + comparación de PDF.
- Pruebas existentes que comparan dos ejecuciones sobre el mismo PDF bajo `uploads_dir` pasarían a usar la caché: es
  el comportamiento buscado; no se modifican.
- Rollback: revert; los `analysis-*.json.gz` que queden son inocuos (se borran con el libro).
