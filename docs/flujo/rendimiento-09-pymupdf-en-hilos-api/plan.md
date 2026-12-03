---
flujo: rendimiento-09-pymupdf-en-hilos-api
tarea: "Ficha 09 de docs/rendimiento-review: PyMuPDF se usa desde varios hilos en la API"
fecha: 2026-12-02
estado: aprobado (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
  - "Granularidad del cerrojo en el EPUB → la generación completa (opción más simple y segura)"
---

# Plan · rendimiento-09

## 1. Objetivo y alcance

En el proceso `api`, las operaciones con PyMuPDF se ejecutan de una en una. Clasificación: **modificación** (api).
Fuera de alcance: el worker y la CLI (usan PyMuPDF en un solo hilo), `pipeline/*` (no se edita).

## 2. Evidencia (spike, 2026-12-02)

- Versión: `pymupdf==2.1` (MuPDF 1.28.6), confirmada en el contenedor.
- Documentación (https://pymupdf.readthedocs.io/en/latest/recipes-multiprocessing.html, rama `latest`): «PyMuPDF does
  not support running on multiple threads - doing so may cause incorrect behaviour or even crash Python itself.»
- Estrés (8 hilos, documento propio por tarea, 80 dpi):

| Ejecución | Hilos | Duración | Renders | Hashes distintos | Excepciones | Exit |
|---|---|---|---|---|---|---|
| 1 | 8 | 45,1 s | 2213 | 0 | 0 | 0 |
| 2 | 8 | 45,1 s | 2039 | 0 | 0 | 0 |

- **Decisión: aplicar el cerrojo.** La prueba no falló, pero la documentación declara el uso multihilo no admitido.

## 3. Contrato exacto

```python
# backend/app/pdf_lock.py (nuevo)
PDF_LOCK = threading.RLock()

@contextmanager
def pdf_access() -> Iterator[None]:
    with PDF_LOCK:
        yield
```

Puntos del proceso `api` que quedan dentro de `with pdf_access():` (la corriente completa la lista con `grep`):
- `routes_jobs.py`: apertura/validación del PDF al crear el trabajo; render de `preview` (solo la rama 200: el 304 y
  la autorización quedan **fuera** del cerrojo); la llamada a `build_epub_for_job` dentro de `_epub_for`.
- `routes_admin.py`: `_pdf_author`.
- `routes_playground.py`: render de imagen (`_png` o equivalente) y cualquier otra llamada que abra un PDF.
- `playground.py`: las funciones que abren PDFs **solo si** se llaman desde rutas de la API (p. ej. `book_chapters`);
  en ese caso el `with pdf_access()` se pone en la **ruta que llama**, no dentro de `playground.py` (lo comparte el worker).
- `glossary_service.py` (hilo de descubrimiento): solo si su camino toca PyMuPDF; si no, se anota que no aplica.

Reglas:
- Orden de adquisición fijo: `_build_lock(...)` → `pdf_access()`. Nunca al revés.
- `build_azw3` (proceso externo `ebook-convert`) queda fuera del cerrojo.
- `worker.py`, `cli.py` y `pipeline/*` no importan `pdf_lock`.
- Respuestas HTTP idénticas.

## 4. Corrientes

| Corriente | Escritura exclusiva | Verificación acotada |
|---|---|---|
| A-api | `backend/app/pdf_lock.py` (nuevo), `backend/app/api/routes_jobs.py`, `routes_admin.py`, `routes_playground.py`, `backend/tests/test_pdf_lock.py` (nuevo) | ruff + pytest `tests/test_pdf_lock.py tests/test_preview_cache.py tests/test_admin_author_cache.py tests/test_api.py tests/test_epub.py tests/test_jobs_upload.py tests/test_upload_streaming.py tests/test_playground*.py` |

## 5. Criterios de aceptación

- CA-1 lista de usos y su estado (dentro del cerrojo / no aplica y por qué) en el informe → `revision.md`.
- CA-2 dos vistas previas simultáneas: concurrencia máxima dentro de la sección PDF = 1.
- CA-3 16 vistas previas concurrentes → todas 200 y el mismo PNG que en serie.
- CA-4 reentrante: un punto protegido que llama a otro no se bloquea.
- CA-5 `grep pdf_lock backend/app/worker.py backend/app/cli.py backend/app/pipeline` → 0.
- CA-6 pruebas existentes sin modificar.
- CA-7 espera de una vista previa durante la generación de un EPUB: ver riesgos.

## 6. Riesgos y rollback

- El EPUB lo genera normalmente el **worker** al terminar el trabajo; la API solo lo construye si falta o está
  obsoleto. En ese caso las vistas previas nuevas esperan a que termine (las repetidas responden 304 sin cerrojo,
  ficha 08). Se acepta: partir el cerrojo por página exigiría editar `pipeline/epub.py`, que comparte el worker.
- Rollback: revert.
