---
flujo: rendimiento-10-subidas-en-memoria
tarea: "Ficha 10 de docs/rendimiento-review: las subidas cargan el PDF entero en memoria varias veces"
fecha: 2026-12-02
estado: aprobado 2026-12-02T22:10:00-05:00 (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
  - "Temporales huérfanos → no se limpian al arrancar; quedan con prefijo reconocible en uploads_dir (opción más simple)"
---

# Plan · rendimiento-10

## 1. Objetivo y alcance

Crear un trabajo ya no mantiene el PDF completo en memoria: se vuelca por trozos a un temporal en disco, calculando
SHA-256 y tamaño sobre la marcha. Clasificación: **modificación** (dominio api + storage).
Fuera de alcance: `routes_files.py` (archivos pequeños), el frontend, el flujo de presign.

## 2. Evidencia

- `routes_jobs.py:104-146` `_create_job_from_bytes(db, data: bytes, …)`: valida tamaño, `%PDF`, `pymupdf.open(stream=data)`,
  `hashlib.sha256(data)`, `path.write_bytes(data)`.
- `routes_jobs.py:166` `data = file.file.read(max+1)`; `:224` `data = storage_call(storage.download, body.key)`.
- `storage/port.py:53-55` `download(key) -> bytes`; `storage/adapters/s3.py` llena un `BytesIO` y devuelve `getvalue()`.
- Dobles de prueba: `tests/test_files.py:14` `FakeStorage(StoragePort)` (lo reutiliza `test_jobs_upload.py`).

## 3. Contrato exacto

Storage:
```python
# backend/app/storage/port.py — método NO abstracto, con implementación por defecto (los dobles existentes siguen valiendo)
def download_to(self, key: str, fileobj: BinaryIO) -> None:
    """Escribe el objeto en fileobj. Por defecto: fileobj.write(self.download(key)); los adaptadores lo hacen en streaming."""

# backend/app/storage/adapters/s3.py — sobrescribe: client.download_fileobj(bucket, key, fileobj, Config=self.transfer)
# dentro de self._op("download", key), con el mismo mapeo de errores que download().
```

API (`routes_jobs.py`), endpoints, parámetros, respuestas y permisos **sin cambios**:
- Helper interno que recibe una **ruta** de archivo temporal ya escrito + su `sha256` + su tamaño (sustituye a
  `_create_job_from_bytes`; nombre a elección, p. ej. `_create_job_from_file`).
- Temporal: en `uploads_dir`, nombre generado `.incoming-<uuid4().hex>.pdf` (nunca el nombre del usuario), creado con
  `uploads_dir.mkdir(parents=True, exist_ok=True)`; se borra **siempre** en `finally` si no se movió.
- Subida directa (`create_job`): copia de `file.file` al temporal en trozos de 1 MiB, actualizando SHA-256 y tamaño;
  al superar `max_upload_mb` se deja de leer → 413 con el mismo mensaje.
- Subida por S3 (`create_job_from_upload`): `_check_book_size(meta.size)` como hoy; `storage_call(storage.download_to, key, f)`
  hacia el temporal; SHA-256 y tamaño calculados leyendo el temporal por trozos (o con un envoltorio de escritura).
  El objeto de S3 se borra siempre en el `finally` existente.
- **Orden de validaciones y mensajes idéntico al actual**: derechos (400) → modo `prepare` sin admin (403) →
  digitalizar sin OCR (400) / idiomas (400) → tamaño (413) → cabecera `%PDF` (400, leyendo los primeros 4 bytes del
  temporal) → abrir con `pymupdf.open(ruta)` (400 dañado) → con contraseña (400) → sin páginas (400).
  Nota: las validaciones que no dependen del archivo deben seguir respondiendo igual aunque el archivo sea inválido.
- Destino: `uploads/<sha>/original.pdf`; si no existe, `os.replace(temporal, destino)`; si existe, se conserva el
  existente y se borra el temporal. `Document(path, sha256, page_count)` igual que hoy.

## 4. Corrientes

| Corriente | Escritura exclusiva | Verificación acotada |
|---|---|---|
| A-api | `backend/app/api/routes_jobs.py` (helper de creación, `create_job`, `create_job_from_upload`; NO `preview`), `backend/app/storage/port.py`, `backend/app/storage/adapters/s3.py`, `backend/tests/test_upload_streaming.py` (nuevo) | ruff + pytest `tests/test_upload_streaming.py tests/test_jobs_upload.py tests/test_api.py tests/test_files.py tests/test_s3_adapter.py tests/test_response_snapshots.py` |

## 5. Verificación

Gates backend en el punto de control; auditor de seguridad (Opus). Pruebas `s3`: `BLOCKED` declarado (sin red en `backend-test`).

## 6. Criterios de aceptación

- CA-1 la subida por S3 usa `download_to` (doble cuyo `download` falla) y nunca construye el archivo completo en memoria
  en el camino de la API.
- CA-2 subida directa y por S3 del mismo PDF: mismo `sha256`, misma ruta, contenido idéntico byte a byte, mismo `page_count`.
- CA-3 pruebas existentes de `test_jobs_upload.py` y `test_api.py` sin modificar (mismos códigos y mensajes).
- CA-4 exceso de tamaño → 413 y sin temporal. CA-5 tras cualquier error no queda `.incoming-*` y el objeto S3 se borra.
- CA-6 subir dos veces el mismo PDF reutiliza `original.pdf` intacto.
- CA-7 medición de memoria máxima antes/después con un PDF sintético de ~100 MB (verificador, en contenedor).
- CA-8 snapshots sin cambios. CA-9 auditor `VERDICT: PASS`.

## 7. Riesgos y rollback

- Ruta del temporal controlada por el servidor (uuid) dentro de `uploads_dir`: sin path traversal.
- Rollback: revert (no cambia datos existentes).
