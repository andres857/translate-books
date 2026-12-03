# 05 · El análisis del PDF nunca se guarda y se repite

- **Severidad:** Medio
- **Categoría:** Pipeline · trabajo repetido
- **Estado:** resuelto · commit(s) `5df1839`
- **Ubicación:** `backend/app/pipeline/runner.py:117-181` (`_analyze_and_ocr`), `:237-240` (`run_pipeline`),
  `:408-440` (`prepare_book`), `backend/app/pipeline/types.py` (`Segment`, `PageInfo`, `Style`)
- **Verificación:** [05-analisis-no-se-guarda.aceptacion.md](05-analisis-no-se-guarda.aceptacion.md)

## Problema

El análisis + OCR de un PDF es determinista para un mismo archivo y un mismo código, pero se recalcula entero
(≈ 94 s en 610 páginas, más el OCR donde haga falta) cada vez que: se prepara el libro para el Playground, se
traduce después, se reanuda un trabajo fallido o cancelado, o se vuelve a traducir el mismo PDF.

## Plan de corrección

1. Módulo nuevo `backend/app/pipeline/analysis_cache.py`:
   - `fingerprint() -> str`: hash de los fuentes que determinan el resultado (`analyze.py`, `curved.py`, `ocr.py`,
     `types.py`, `layout.py`) + versión de PyMuPDF + disponibilidad de OCR. Así no hay versión manual que olvidar:
     si cambia el analizador, la caché deja de valer sola.
   - `load(pdf_path) -> tuple[list[PageInfo], list[str]] | None` y `save(pdf_path, pages, advertencias)`:
     archivo `analysis-<fingerprint[:16]>.json.gz` **junto al PDF** (`uploads/<sha256>/`), escritura atómica
     (`.tmp` + `os.replace`). Se borra con el libro (`delete_job` ya elimina esa carpeta).
   - Serialización exacta de `PageInfo`/`Segment`/`Style`: tuplas (`bbox`, `line_rects`, `origin`, `path`,
     `small_chars`) vuelven como tuplas; todos los campos del dataclass.
2. `_analyze_and_ocr`: solo cuando `only_pages` es `None` y `opts.ocr` tiene su valor normal, intenta `load`; si no
   hay, calcula y `save` **antes** de que nadie modifique los bloques (la traducción los muta). Con `only_pages`
   (recomposición, ficha 03) no se usa: ya es barato.
3. Cualquier fallo al leer o escribir la caché (archivo corrupto, disco) se registra y se sigue calculando: nunca
   rompe un trabajo.
4. El progreso (`tick("analyze"…)`, `tick("ocr"…)`) se sigue informando al cargar de caché.

## Contrato

- `run_pipeline` y `prepare_book` devuelven exactamente lo mismo con caché y sin ella.
- Las advertencias de OCR del reporte (`report_extra["advertencias"]`) se conservan al cargar de caché.
- La caché solo vale para el mismo archivo (misma carpeta `uploads/<sha256>/`) y el mismo `fingerprint`.

## Riesgos

- Caché obsoleta que congele un comportamiento viejo: lo evita el `fingerprint` por fuentes; la prueba lo verifica.
- `ensure_unique_keys` y las marcas de revisión del análisis deben quedar dentro de lo guardado.
- El modo digitalizar (`run_digitize`) tiene su propio análisis: fuera de alcance, se anota.
- La CLI (`python -m app.cli analyze/translate`) trabaja con rutas arbitrarias: decidir en el plan si escribe caché
  junto al PDF (recomendado: solo cuando el PDF está bajo `uploads_dir`).
