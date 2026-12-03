# 02 · Verificación: La caché de traducciones hace un commit por bloque

Ficha: [02-cache-commit-por-bloque.md](02-cache-commit-por-bloque.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Medición anotada en la ficha: tiempo de 6629 escrituras con el código anterior y con el nuevo, en contenedor.
- [ ] Prueba nueva: tras traducir N bloques en L lotes con `SqlCache`, el número de commits de la sesión de la caché
  es ≤ L + 1 (contador con un evento de SQLAlchemy), y las filas de `translation_cache` son las mismas (clave,
  traducción, modelo) que produce el código anterior para la misma entrada.
- [ ] Prueba nueva: `get()` devuelve un valor recién guardado con `set()` aunque aún no se haya hecho `flush()`.
- [ ] Prueba nueva: con una sesión que escribe el progreso del trabajo intercalada (como hace el worker), no
  aparece «database is locked» ni esperas: ningún `set()` deja una transacción abierta (comprobado con
  `session.in_transaction()` o equivalente tras cada `set`).
- [ ] Prueba nueva: si la traducción se cancela o falla a mitad, los bloques de los lotes ya completados están en
  `translation_cache` (el `finally` del worker hace `flush()`).
- [ ] Prueba nueva: guardar dos veces la misma clave no lanza `IntegrityError` (upsert).
- [ ] `PRAGMA synchronous` devuelve `1` (NORMAL) y `journal_mode` sigue en `wal` en una conexión del engine.
- [ ] `test_translate.py::test_cache_avoids_second_call` y el resto de pruebas existentes pasan sin modificarse.

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Datos intactos: `translation_cache` de `data/app.db` conserva sus filas tras el deploy.
- [ ] Desplegado con la skill `deploy`; stack sano.
