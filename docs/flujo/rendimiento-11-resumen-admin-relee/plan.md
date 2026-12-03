---
flujo: rendimiento-11-resumen-admin-relee
tarea: "Ficha 11 de docs/rendimiento-review: el resumen del admin se recalcula cada 2,5 s mientras el libro se procesa"
fecha: 2026-12-02
estado: aprobado 2026-12-02T21:40:00-05:00 (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
---

# Plan · rendimiento-11

## 1. Objetivo y alcance

Durante el proceso, la página de revisión del admin sondea el estado ligero (`GET /api/jobs/{id}`) y solo pide el
resumen completo al cargar y cuando cambia el estado. El backend deja de abrir el PDF en cada resumen para leer el
autor. Clasificación: **modificación** (dominios frontend y api). Fuera de alcance: la forma de las respuestas.

## 2. Evidencia

- `frontend/app/admin/jobs/[id]/page.tsx:58-73`: `reload = getSummary(id)` con `setInterval(reload, 2500)` mientras
  el estado no sea `done|failed|cancelled`.
- `frontend/lib/api/jobs.ts:29` `getJob(id): Promise<JobStatus>`; `frontend/lib/api/review.ts:58` `getSummary`.
- `backend/app/api/routes_admin.py:42-62` `book_info`: `pymupdf.open(doc.path)` si el autor no está en el nombre.

## 3. Contrato exacto

Frontend (`frontend/app/admin/jobs/[id]/page.tsx`):
- Carga inicial: `getSummary(id)` (como hoy).
- Mientras `data.job.status` no sea final (`done`, `failed`, `cancelled`): cada 2500 ms `getJob(id)`; el resultado
  sustituye **solo** `data.job` (mismo tipo que `JobSummary["job"]`; si los tipos difieren, se adapta sin cambiar la API).
- Cuando el `status` recibido es distinto del anterior, o `recomposing` pasa de true a false: una llamada a
  `getSummary(id)` (resumen completo) y, si el nuevo estado es final, el sondeo se detiene.
- Errores del sondeo: mismo tratamiento que hoy (`setError`).
- Sin `setState` síncrono dentro de efectos (regla del proyecto, ver docs/frontend-review #10 y #16).
- Lo que se pinta en cada estado no cambia. Sin cambios de estilos.

Backend (`backend/app/api/routes_admin.py`):
- `_pdf_author(path: str, mtime_ns: int) -> str | None` con `functools.lru_cache(maxsize=64)`; `book_info` la usa
  con `Path(doc.path).stat().st_mtime_ns`. Mismo valor devuelto que hoy; ante cualquier error, `None` (como hoy; un
  error no debe quedar cacheado de forma que oculte un archivo que luego sí existe: la clave incluye `mtime_ns`, y si
  `stat` falla no se llama a la función cacheada).
- La respuesta de `summary` no cambia.

## 4. Corrientes

| Corriente | Escritura exclusiva | Consume | Verificación acotada |
|---|---|---|---|
| A-api | `backend/app/api/routes_admin.py` (solo `book_info` y el helper), `backend/tests/test_admin_author_cache.py` (nuevo) | — | ruff + pytest `tests/test_admin_author_cache.py tests/test_admin.py -k "summary or author"` |
| B-front | `frontend/app/admin/jobs/[id]/page.tsx`, `frontend/tests/unit/admin-job-polling.test.tsx` (nuevo; o el nombre que siga la convención de `frontend/tests/unit`) | `getJob`, `getSummary` (ya existen) | `frontend-test`: `npx tsc --noEmit`, `npm run lint`, `npm run test`, `node ../handoff/check.mjs app lib` |

## 5. Verificación

Gates backend y frontend en el punto de control (frontend completo: tsc, lint, vitest, build, check.mjs).

## 6. Criterios de aceptación

- CA-1 trabajo `running`: tras 10 s (temporizadores falsos) el resumen se pidió 1 vez y el estado ligero en cada
  intervalo; progreso y etapa se actualizan.
- CA-2 al pasar a `done`: un resumen completo más y el sondeo se detiene.
- CA-3 trabajo final desde el principio: sin sondeo.
- CA-4 durante una recomposición (`recomposing`): sigue refrescando y recarga el resumen al terminar.
- CA-5 backend: dos `summary` seguidos abren el PDF 1 vez; si cambia el `mtime`, se relee.
- CA-6 respuesta de `summary` sin cambios (`test_admin.py`, snapshots). CA-7 `check.mjs` 0 problemas.

## 7. Riesgos y rollback

- Perder la actualización final → CA-2. Rollback: revert.
