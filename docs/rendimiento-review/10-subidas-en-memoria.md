# 10 · Las subidas cargan el PDF entero en memoria varias veces

- **Severidad:** Bajo
- **Categoría:** API · memoria
- **Estado:** resuelto · commit(s) `17f6dbe`
- **Ubicación:** `backend/app/api/routes_jobs.py:104-146` (`_create_job_from_bytes`), `:166` (`file.file.read`),
  `:224` (`storage.download`), `backend/app/storage/port.py:53-55` (`download`),
  `backend/app/storage/adapters/s3.py` (`download`), `backend/tests/test_files.py:14` (`FakeStorage`)
- **Verificación:** [10-subidas-en-memoria.aceptacion.md](10-subidas-en-memoria.aceptacion.md)

## Problema

Al crear un trabajo, el PDF (hasta 200 MB) pasa entero por memoria en el proceso `api`:

- subida directa: `file.file.read(...)` → `bytes`;
- subida por S3: `download` llena un `BytesIO` y `getvalue()` lo copia (2×);
- después: SHA-256 sobre los bytes, `pymupdf.open(stream=data)` (otra copia interna) y `write_bytes`.

Dos subidas grandes simultáneas pueden ocupar más de 1 GB en el contenedor de la API.

## Plan de corrección

1. `StoragePort.download_to(key: str, fileobj: BinaryIO) -> None` (nuevo método abstracto) implementado en
   `S3StorageAdapter` con `download_fileobj` directo al archivo, y en los dobles de prueba (`FakeStorage`).
   `download()` se mantiene.
2. Ambas rutas escriben el PDF **por trozos** a un temporal dentro de `uploads_dir` (misma partición que el destino),
   calculando el SHA-256 y el tamaño sobre la marcha y cortando al superar `max_upload_mb`.
3. Las validaciones se hacen sobre el archivo: cabecera `%PDF` (primeros bytes), `pymupdf.open(ruta)` para cifrado y
   número de páginas.
4. Si es válido: `os.replace` del temporal a `uploads/<sha>/original.pdf` (si ya existe, se descarta el temporal).
   El temporal se borra siempre en `finally`.
5. `_create_job_from_bytes` pasa a `_create_job_from_path` (o equivalente interno); los endpoints no cambian.

## Contrato

- Mismos endpoints, mismas respuestas, mismos códigos y mensajes de error (400, 403, 413) y en el mismo orden de
  comprobación que hoy.
- El objeto temporal de S3 se sigue borrando siempre (`finally` actual).
- Mismo `sha256`, misma ruta final y mismo `page_count` en `documents`.

## Riesgos

- Seguridad (toca `backend/app/api/` y `storage/`): el temporal usa un nombre generado, nunca el nombre del usuario;
  nada fuera de `uploads_dir`. Requiere revisión de seguridad del flujo.
- No dejar temporales huérfanos si el proceso muere: nombre con prefijo reconocible (`.incoming-*`) para poder
  limpiarlos; el plan decide si se limpian al arrancar.
- `routes_files.py:50` (archivos de usuario, límite pequeño) queda fuera de alcance.
