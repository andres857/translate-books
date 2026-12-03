# 09 · PyMuPDF se usa desde varios hilos en la API

- **Severidad:** Medio (riesgo latente: no reproducido)
- **Categoría:** API · concurrencia
- **Estado:** resuelto · commit(s) `e6552a2`
- **Ubicación:** `backend/app/api/routes_jobs.py:122` (abrir el PDF al subir), `:353` (vista previa),
  `backend/app/api/routes_admin.py:57` (`book_info`), `backend/app/api/routes_playground.py:331`,
  `backend/app/pipeline/epub.py:515`, `:556` (EPUB al descargar), `backend/app/glossary_service.py` (hilo de glosario)
- **Verificación:** [09-pymupdf-en-hilos-api.aceptacion.md](09-pymupdf-en-hilos-api.aceptacion.md)

## Problema (hipótesis: hay que confirmarla)

Los endpoints síncronos de FastAPI corren en un threadpool (40 hilos). Varios usan PyMuPDF a la vez: el comparador
pide en paralelo la vista previa original y la traducida, y puede coincidir con la generación de un EPUB o con una
subida. La documentación de PyMuPDF indica que la librería **no admite uso desde varios hilos** (puede dar
resultados incorrectos o tumbar el proceso). No se ha reproducido ningún fallo en este proyecto.

El worker no está afectado: usa PyMuPDF solo en su hilo principal (el OCR en hilos recibe imágenes ya renderizadas).

## Plan de corrección

1. **Spike de confirmación.** En el scratchpad, dentro del contenedor del backend: (a) citar la documentación de la
   versión instalada (`constraints.txt`) sobre hilos; (b) prueba de estrés: N hilos renderizando páginas de PDFs
   distintos y del mismo PDF durante 60 s. Tabla de evidencia y recomendación.
2. **Si se confirma el riesgo** (por documentación o por fallo reproducido): un cerrojo de proceso
   `backend/app/pdf_lock.py` (`PDF_LOCK = threading.RLock()` y un context manager `pdf_access()`), usado en **todos**
   los puntos de la API que tocan PyMuPDF (lista de Ubicación; el plan la completa con `grep pymupdf` en
   `backend/app/api`, `epub.py`, `azw3.py`, `glossary_service.py`). El worker no lo necesita.
3. **Si la versión instalada garantiza seguridad entre hilos**, la ficha se cierra como `no procede` con la cita.

## Contrato

- Mismas respuestas. Las operaciones PDF de la API pasan a ejecutarse de una en una dentro del proceso `api`.
- Con la ficha 08 aplicada, la mayoría de vistas previas repetidas responden 304 sin tocar PyMuPDF, lo que compensa
  la serialización.

## Riesgos

- Una generación de EPUB larga retendría el cerrojo y las vistas previas esperarían: el plan decide la
  granularidad (p. ej. cerrojo por página dentro del EPUB) y mide la espera.
- Cerrojo reentrante para no bloquearse si un punto protegido llama a otro.
- Los cerrojos por formato de `routes_jobs.py` (`_build_lock`) se mantienen: evitar orden de adquisición cruzado.
