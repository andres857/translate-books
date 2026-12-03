# 10 · Verificación: Las subidas cargan el PDF entero en memoria varias veces

Ficha: [10-subidas-en-memoria.md](10-subidas-en-memoria.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Prueba nueva: en la subida por S3 se usa `download_to` (no `download`) y en ningún momento se construye un
  `bytes` con el archivo completo (doble de almacenamiento que falla si se llama a `download`; lectura por trozos).
- [ ] Prueba nueva: subida directa y por S3 de un mismo PDF producen el mismo `sha256`, la misma ruta
  `uploads/<sha>/original.pdf` (contenido idéntico byte a byte al original) y el mismo `page_count` que antes.
- [ ] Pruebas existentes de `test_jobs_upload.py` y `test_api.py` pasan **sin modificar sus expectativas** (mismos
  códigos y mensajes: no PDF, PDF dañado, con contraseña, sin páginas, demasiado grande, sin derechos, modo
  `prepare` sin admin). Solo se adaptan los dobles de almacenamiento al método nuevo.
- [ ] Prueba nueva: un archivo que supera `max_upload_mb` se corta al superar el límite (413) y no queda temporal.
- [ ] Prueba nueva: tras cualquier error de validación no queda ningún archivo temporal en `uploads_dir` y el objeto
  de S3 se borra.
- [ ] Prueba nueva: subir dos veces el mismo PDF reutiliza `uploads/<sha>/original.pdf` sin corromperlo.
- [ ] Medición anotada en la ficha: memoria máxima del proceso al crear un trabajo con un PDF de ~100 MB, antes y
  después (en contenedor de pruebas, con un PDF sintético).
- [ ] Snapshots de la API sin cambios.
- [ ] Auditor de seguridad del flujo: `VERDICT: PASS` (citado en `revision.md`).

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde; pruebas `s3`: ejecutadas o `BLOCKED` declarado.
- [ ] Datos intactos: `data/uploads` conserva los libros existentes.
- [ ] Desplegado con la skill `deploy`; stack sano.
- [ ] Regresión con sesión: subir un PDF desde la web crea el trabajo y empieza a procesarse.
