---
flujo: rendimiento-08-vista-previa-sin-cache
tarea: "Ficha 08 de docs/rendimiento-review: la vista previa renderiza en cada petición, sin caché HTTP"
fecha: 2026-12-02
estado: aprobado 2026-12-02T21:40:00-05:00 (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
---

# Plan · rendimiento-08

## 1. Objetivo y alcance

`GET /api/jobs/{id}/pages/{n}/preview` responde con `ETag` y admite revalidación (`If-None-Match` → 304 sin abrir el
PDF). Clasificación: **modificación** (dominio api). Fuera de alcance: la imagen del Playground (H-1), caché de PNG en
disco, cambios en el frontend.

## 2. Evidencia

- `routes_jobs.py:346-357`: abre el PDF y renderiza en cada petición; respuesta sin cabeceras de caché.
- `main.py:44-57` (`security_headers`): usa `setdefault` y solo fuerza `no-store` en `/api/auth` y `/api/users`.
- Consumidores: `frontend/app/admin/jobs/[id]/compare.tsx:301` (añade `&v=`), `frontend/app/jobs/[id]/page.tsx:191`,
  `frontend/lib/api/playground.ts:250`. Todos son `<img src>`: el navegador revalida solo.

## 3. Contrato exacto

`GET /api/jobs/{job_id}/pages/{number}/preview?version=original|translated&dpi=N` (mismos parámetros y permisos):

1. `get_visible_job` (404 si no es visible; 401 sin sesión) — **siempre antes** de mirar `If-None-Match`.
2. 409 si el archivo no existe (como hoy).
3. `ETag` fuerte = `"` + sha256 hex truncado a 32 de `f"{ruta}|{st_mtime_ns}|{st_size}|{number}|{dpi_efectivo}|{version}"` + `"`,
   con `dpi_efectivo = max(30, min(dpi, 200))`. Se calcula con `os.stat`, **sin abrir el PDF**.
4. Si la cabecera `If-None-Match` contiene ese ETag (comparación exacta, admite lista separada por comas y `*` no):
   respuesta **304** sin cuerpo, con `ETag` y `Cache-Control`.
5. Si no: se renderiza como hoy (404 «Esa página no existe.» si el número no vale) y se responde 200 `image/png` con
   `ETag` y `Cache-Control`.
6. `Cache-Control`: `private, no-cache` para `version=translated`; `private, max-age=86400` para `version=original`.

- Un número de página inexistente con un `If-None-Match` que no coincide sigue dando 404 (no puede coincidir: nunca
  se emitió ETag para esa página… salvo colisión imposible; aceptable).
- Nunca `public`. Sin escritura en disco.

## 4. Corrientes

| Corriente | Escritura exclusiva | Verificación acotada |
|---|---|---|
| A-api | `backend/app/api/routes_jobs.py` (solo `preview` y un helper privado), `backend/tests/test_preview_cache.py` (nuevo) | ruff + pytest `tests/test_preview_cache.py tests/test_api.py tests/test_auth_matrix.py tests/test_response_snapshots.py` |

## 5. Verificación

Gates backend en el punto de control; auditor de seguridad (Opus) sobre el diff.

## 6. Criterios de aceptación

- CA-1 200 con `ETag` y `Cache-Control` correcto por versión.
- CA-2 `If-None-Match` coincidente → 304 sin cuerpo y sin abrir el PDF (contador sobre `pymupdf.open` del módulo).
- CA-3 al cambiar el `mtime` del PDF traducido, el mismo `If-None-Match` da 200 con ETag distinto.
- CA-4 página, dpi y versión distintos → ETag distintos.
- CA-5 negativa: otro usuario sin acceso → 404 aunque envíe un `If-None-Match` válido; sin sesión → 401.
- CA-6 (Playground) **no aplica** (H-1).
- CA-7 pruebas existentes y snapshots sin modificar. CA-8 auditor `VERDICT: PASS`.

## 7. Riesgos y rollback

- 304 que salte la autorización → orden fijo (paso 1) + CA-5. Rollback: revert.
