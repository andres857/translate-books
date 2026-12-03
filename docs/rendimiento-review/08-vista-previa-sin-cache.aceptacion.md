# 08 · Verificación: La vista previa renderiza en cada petición, sin caché HTTP

Ficha: [08-vista-previa-sin-cache.md](08-vista-previa-sin-cache.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Prueba nueva: la primera petición devuelve 200, PNG, `ETag` y `Cache-Control: private, no-cache`
  (`version=translated`) o `private, max-age=86400` (`version=original`).
  - Verificado: `backend/tests/test_preview_cache.py::test_ca1_etag_and_cache_control_per_version` (200, `image/png`, ETag de 34 caracteres entre comillas, ambos `Cache-Control`, sin `public`).
- [x] Prueba nueva: repetirla con `If-None-Match: <etag>` devuelve 304 sin cuerpo y **sin abrir el PDF** (contador
  con `monkeypatch` sobre `pymupdf.open` en ese módulo).
  - Verificado: `test_preview_cache.py::test_ca2_matching_etag_gives_304_without_opening_pdf` (304, cuerpo vacío, `opened == []` con `monkeypatch` sobre `routes_jobs.pymupdf.open`; un ETag distinto da 200 y abre 1 vez).
- [x] Prueba nueva: tras modificar el PDF traducido (cambia `mtime`, como en una recomposición), el mismo
  `If-None-Match` devuelve 200 con un `ETag` distinto.
  - Verificado: `test_preview_cache.py::test_ca3_changed_mtime_invalidates_etag`.
- [x] Prueba nueva: páginas, dpi y versiones distintas tienen `ETag` distintos.
  - Verificado: `test_preview_cache.py::test_ca4_page_dpi_version_change_etag_and_dpi_is_clamped` (4 ETags distintos; dpi recortado a 30–200 da el mismo ETag).
- [x] Prueba negativa: otro usuario sin acceso al trabajo recibe 404 aunque envíe un `If-None-Match` válido; sin
  sesión, 401.
  - Verificado: `test_preview_cache.py::test_ca5_no_access_gets_404_even_with_valid_etag_and_anon_401` (404 sin cabecera `etag` para ambas versiones; 401 sin sesión); además `test_missing_page_still_404_with_non_matching_etag`.
- [x] La vista previa del Playground se comporta igual (200 con `ETag`, 304 al revalidar, permisos de admin).
  - Verificado: (no aplica, sustituido por H-1 del plan) el Playground ya respondía con `Cache-Control: private, max-age=86400` y su front versiona la URL (`routes_playground.py`, `_png`); no se toca y sus pruebas existentes pasan sin cambios.
- [ ] A través del frontend desplegado: `curl -sI` a `localhost:3100/api/jobs/<id>/pages/1/preview` sin sesión → 401
  (no se filtra nada); con sesión queda como «Pendiente de verificación manual» comprobar en la pestaña Red que la
  segunda visita a una página da 304.
  - Verificado (parte sin sesión): `curl` a `localhost:3100/api/jobs/2/pages/1/preview` y a `localhost:8000/…` sin sesión → 401 tras el despliegue final. La casilla queda abierta solo por la parte con sesión.
  - Pendiente de verificación manual: en http://localhost:3100 iniciar sesión, abrir el comparador de un libro, abrir la pestaña Red del navegador y comprobar que la segunda visita a una página devuelve 304.
- [x] Snapshots de la API y pruebas existentes (`test_api.py`, `test_auth_matrix.py`) sin modificar.
  - Verificado: `git show --stat fe98a85` solo toca `backend/app/api/routes_jobs.py` y el nuevo `test_preview_cache.py` (ni snapshots ni pruebas preexistentes); la corrida completa pasa (`control-1/pytest.log`, 276 passed, exit 0).
- [x] Auditor de seguridad del flujo: `VERDICT: PASS` (citado en `revision.md`).
  - Verificado: auditoría de seguridad (Opus) → «VERDICT: PASS», sin hallazgos de severidad media o superior; baja: `max-age=86400` en la versión original, aceptada por el plan. Queda citado en el mensaje del commit fe98a85 («Auditor de seguridad: VERDICT: PASS»); `revision.md` aún no lo recoge (su sección «Resultado de la ejecución» figura como pendiente).

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: `.claude/runs/control-1/ruff.log` («All checks passed!», exit 0) y `pytest.log` (276 passed, 1 skipped, 5 deselected, exit 0).
- [x] Frontend, si se tocó: `frontend-test` en verde.
  - Verificado: (no aplica) la ficha 08 no toca `frontend/` (`git show --stat fe98a85`); la corrida final de `frontend-test` está en verde igualmente.
- [x] Desplegado con la skill `deploy`; stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
- [ ] Regresión con sesión: el comparador muestra la página nueva justo después de recomponerla (sin recarga forzada).
  - Pendiente de verificación manual: en http://localhost:3100 iniciar sesión, recomponer una página en el comparador de un libro y comprobar que la imagen nueva aparece sin recargar (el ETag cambia con el `mtime`, cubierto por `test_ca3_changed_mtime_invalidates_etag`).
