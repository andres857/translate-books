# 10 · Verificación: Las subidas cargan el PDF entero en memoria varias veces

Ficha: [10-subidas-en-memoria.md](10-subidas-en-memoria.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Prueba nueva: en la subida por S3 se usa `download_to` (no `download`) y en ningún momento se construye un
  `bytes` con el archivo completo (doble de almacenamiento que falla si se llama a `download`; lectura por trozos).
  - Verificado: `backend/tests/test_upload_streaming.py::test_from_upload_uses_download_to` (`StreamingOnlyStorage`: `download()` lanza `AssertionError`; `download_to` escribe por trozos de 1000 bytes; la subida da 200, borra el objeto y no deja temporales); además `test_port_download_to_default_uses_download`.
- [x] Prueba nueva: subida directa y por S3 de un mismo PDF producen el mismo `sha256`, la misma ruta
  `uploads/<sha>/original.pdf` (contenido idéntico byte a byte al original) y el mismo `page_count` que antes.
  - Verificado: `test_upload_streaming.py::test_direct_and_s3_give_same_document` (mismo `sha256` == `hashlib.sha256(data)`, misma ruta `<sha>/original.pdf`, contenido idéntico byte a byte, mismo `page_count` > 0 en ambas vías).
- [x] Pruebas existentes de `test_jobs_upload.py` y `test_api.py` pasan **sin modificar sus expectativas** (mismos
  códigos y mensajes: no PDF, PDF dañado, con contraseña, sin páginas, demasiado grande, sin derechos, modo
  `prepare` sin admin). Solo se adaptan los dobles de almacenamiento al método nuevo.
  - Verificado: `git show --stat 17f6dbe` no modifica ninguna prueba preexistente (solo añade `test_upload_streaming.py`; `download_to` es concreto en el puerto con respaldo en `download()`, así que no hizo falta adaptar dobles: `revision.md` H-1); la corrida completa (`control-1/pytest.log`, 276 passed, exit 0) pasa.
- [x] Prueba nueva: un archivo que supera `max_upload_mb` se corta al superar el límite (413) y no queda temporal.
  - Verificado: `test_upload_streaming.py::test_direct_over_limit_is_413_without_temp` (413 con «límite» en el detalle; ningún `.incoming-*` en `uploads_dir`).
- [x] Prueba nueva: tras cualquier error de validación no queda ningún archivo temporal en `uploads_dir` y el objeto
  de S3 se borra.
  - Verificado: `test_upload_streaming.py::test_direct_errors_leave_no_temp` (no PDF, PDF dañado y sin derechos → 400 sin temporales) y `test_from_upload_errors_leave_no_temp_and_delete_object` (los mismos casos por S3: 400, objeto borrado, sin temporales).
- [x] Prueba nueva: subir dos veces el mismo PDF reutiliza `uploads/<sha>/original.pdf` sin corromperlo.
  - Verificado: `test_upload_streaming.py::test_same_pdf_twice_keeps_original` (misma ruta, contenido intacto, mismo inodo y `mtime`).
- [x] Medición anotada en la ficha: memoria máxima del proceso al crear un trabajo con un PDF de ~100 MB, antes y
  después (en contenedor de pruebas, con un PDF sintético).
  - Verificado: uvicorn real en contenedor sin red, PDF sintético de 104,9 MB por `POST /api/jobs`, 3 repeticiones, pico de RSS del servidor muestreado cada 10 ms: antes (`b190fbb`) 115,6 → ≈ 220 MB (+104 MB, el tamaño del PDF); después (HEAD) 115,8 → ≈ 122 MB (+6–7 MB). Tabla en el README, sección Resultado.
- [x] Snapshots de la API sin cambios.
  - Verificado: `git show --stat 17f6dbe` no toca `backend/tests/snapshots`; la corrida completa (`control-1/pytest.log`) pasa.
- [x] Auditor de seguridad del flujo: `VERDICT: PASS` (citado en `revision.md`).
  - Verificado: auditoría de seguridad (Opus) sobre el commit 17f6dbe → «VERDICT: PASS»; hallazgo de severidad baja: pueden quedar `.incoming-*` si el proceso muere a mitad de la copia. `revision.md` aún no lo cita (su sección «Resultado de la ejecución» figura pendiente).

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde; pruebas `s3`: ejecutadas o `BLOCKED` declarado.
  - Verificado (corrida final, HEAD `8430f63`): ruff «All checks passed!» y pytest `306 passed, 1 skipped, 5 deselected`, exit 0 (`.claude/runs/final/backend-test.log`).
  - Verificado (s3): el contenedor `backend-test` no tiene red, así que las pruebas `s3` se ejecutaron contra un SeaweedFS 4.53 desechable y aislado (red interna de Docker y credenciales de prueba propias; sin tocar el bucket real ni `.env`): `pytest -m s3` → `4 passed, 1 skipped` (la saltada es la de la caché del CDN de Nginx, ajena a esta ficha). Además `S3StorageAdapter.download_to` descargó en streaming un objeto de 30 MB con SHA-256 idéntico al subido.
- [x] Datos intactos: `data/uploads` conserva los libros existentes.
  - Verificado: tras el despliegue, las 4 rutas distintas de `documents.path` existen en `data/uploads` (4 `original.pdf`, ningún archivo borrado, ningún `.incoming-*`; todavía no hay `analysis-*.json.gz` porque no se ha procesado ningún libro nuevo).
- [x] Desplegado con la skill `deploy`; stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
- [ ] Regresión con sesión: subir un PDF desde la web crea el trabajo y empieza a procesarse.
  - Pendiente de verificación manual: en http://localhost:3100 iniciar sesión, subir un PDF desde la web y comprobar que se crea el trabajo y pasa a procesarse.
