# Revisión · rendimiento-10

## 1. Hallazgos contra el código vivo

- H-1: `FakeStorage` (`tests/test_files.py:14`) hereda de `StoragePort` (ABC): un método abstracto nuevo rompería
  los dobles existentes → `download_to` es **concreto** en el puerto, con respaldo en `download()`; el adaptador S3 lo
  sobrescribe con streaming. No se modifican pruebas existentes.
- H-2: `routes_jobs.py:112-119` valida derechos/modo/idioma **antes** de mirar los bytes → el orden se conserva
  (CA-3 lo fija con las pruebas actuales).
- H-3: `routes_jobs.py` también cambia en la ficha 08 (`preview`): esta corriente se lanza con la 08 ya cerrada
  (auditada y con commit) y no toca `preview`.
- H-4: `max_upload_mb` se comprueba hoy con `len(data)` tras leer `max+1` bytes → equivalente: cortar la copia al
  superar el límite.

## 2. Revisión por corriente

A-api: completa; riesgo medio (orden de errores, limpieza de temporales); veredicto: lista.

## 3. Escritura disjunta

Una corriente; `routes_jobs.py` libre tras cerrar la 08.

## 4. Paralelismo

08 cerrada → A-api → auditor Opus → punto de control → deploy.

## 5. Checklist de diseño

Sin cambio de contrato HTTP · rutas generadas por el servidor · rollback por revert · CA con prueba.

## 6. Resultado de la ejecución

(pendiente)
