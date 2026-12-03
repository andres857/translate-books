# 09 · Verificación: PyMuPDF se usa desde varios hilos en la API

Ficha: [09-pymupdf-en-hilos-api.md](09-pymupdf-en-hilos-api.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Tabla del spike anotada en la ficha: versión de PyMuPDF instalada, cita de su documentación sobre hilos (con
  la fuente) y resultado de la prueba de estrés (hilos, duración, fallos o diferencias de render).
- [ ] Decisión anotada: aplicar el cerrojo o `no procede`, con el motivo.

Si se implementa:

- [ ] `grep` de usos de `pymupdf` en `backend/app/api/`, `epub.py`, `azw3.py` y `glossary_service.py`: todos los que
  se ejecutan en el proceso `api` quedan dentro de `pdf_access()` (lista en `revision.md`).
- [ ] Prueba nueva: dos peticiones de vista previa simultáneas nunca están a la vez dentro de la sección PDF
  (contador de concurrencia máxima = 1 con `monkeypatch`).
- [ ] Prueba nueva: 16 vistas previas concurrentes (cliente de pruebas en hilos) devuelven todas 200 y el mismo PNG
  que en serie.
- [ ] Prueba nueva: un punto protegido que llama a otro no se bloquea (reentrante).
- [ ] Medición anotada: tiempo de una vista previa mientras se genera un EPUB, antes y después (la espera añadida
  es aceptable: < 2 s, o el plan justifica otra cifra).
- [ ] El worker no importa ni usa el cerrojo (no le afecta).
- [ ] Pruebas existentes (`test_api.py`, `test_epub.py`, `test_jobs_upload.py`) sin modificar.

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Datos intactos y sin llamadas a DeepSeek.
- [ ] Desplegado con la skill `deploy` (si hubo cambio de código); stack sano.
