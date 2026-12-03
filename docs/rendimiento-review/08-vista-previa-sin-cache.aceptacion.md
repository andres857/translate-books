# 08 · Verificación: La vista previa renderiza en cada petición, sin caché HTTP

Ficha: [08-vista-previa-sin-cache.md](08-vista-previa-sin-cache.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Prueba nueva: la primera petición devuelve 200, PNG, `ETag` y `Cache-Control: private, no-cache`
  (`version=translated`) o `private, max-age=86400` (`version=original`).
- [ ] Prueba nueva: repetirla con `If-None-Match: <etag>` devuelve 304 sin cuerpo y **sin abrir el PDF** (contador
  con `monkeypatch` sobre `pymupdf.open` en ese módulo).
- [ ] Prueba nueva: tras modificar el PDF traducido (cambia `mtime`, como en una recomposición), el mismo
  `If-None-Match` devuelve 200 con un `ETag` distinto.
- [ ] Prueba nueva: páginas, dpi y versiones distintas tienen `ETag` distintos.
- [ ] Prueba negativa: otro usuario sin acceso al trabajo recibe 404 aunque envíe un `If-None-Match` válido; sin
  sesión, 401.
- [ ] La vista previa del Playground se comporta igual (200 con `ETag`, 304 al revalidar, permisos de admin).
- [ ] A través del frontend desplegado: `curl -sI` a `localhost:3100/api/jobs/<id>/pages/1/preview` sin sesión → 401
  (no se filtra nada); con sesión queda como «Pendiente de verificación manual» comprobar en la pestaña Red que la
  segunda visita a una página da 304.
- [ ] Snapshots de la API y pruebas existentes (`test_api.py`, `test_auth_matrix.py`) sin modificar.
- [ ] Auditor de seguridad del flujo: `VERDICT: PASS` (citado en `revision.md`).

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Frontend, si se tocó: `frontend-test` en verde.
- [ ] Desplegado con la skill `deploy`; stack sano.
- [ ] Regresión con sesión: el comparador muestra la página nueva justo después de recomponerla (sin recarga forzada).
