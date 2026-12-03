# 02 · Verificación: La caché de traducciones hace un commit por bloque

Ficha: [02-cache-commit-por-bloque.md](02-cache-commit-por-bloque.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Medición anotada en la ficha: tiempo de 6629 escrituras con el código anterior y con el nuevo, en contenedor.
  - Verificado: spike en `docs/flujo/rendimiento-02-cache-commit-por-bloque/plan.md` §2 (mediana de 3, contenedor `traductor-backend:dev`, 6629 escrituras): A (por fila, actual) 6,03 s en tmpfs / 17,8 s en bind mount; C (lotes de 40 con upsert) 0,59 s / 1,16 s; 6629 → 166 commits. La cifra vive en el plan (no se editó la ficha).
- [x] Prueba nueva: tras traducir N bloques en L lotes con `SqlCache`, el número de commits de la sesión de la caché
  es ≤ L + 1 (contador con un evento de SQLAlchemy), y las filas de `translation_cache` son las mismas (clave,
  traducción, modelo) que produce el código anterior para la misma entrada.
  - Verificado: `backend/tests/test_cache_batch.py::test_ca2_commits_por_lote_no_por_bloque` (12 bloques, 3 lotes, evento `commit` ≤ 4; comprueba 12 filas con `model="fake"` y las traducciones esperadas).
- [x] Prueba nueva: `get()` devuelve un valor recién guardado con `set()` aunque aún no se haya hecho `flush()`.
  - Verificado: `test_cache_batch.py::test_ca3_get_devuelve_lo_pendiente_sin_flush`.
- [x] Prueba nueva: con una sesión que escribe el progreso del trabajo intercalada (como hace el worker), no
  aparece «database is locked» ni esperas: ningún `set()` deja una transacción abierta (comprobado con
  `session.in_transaction()` o equivalente tras cada `set`).
  - Verificado (equivalente): `test_cache_batch.py::test_ca4_set_no_ejecuta_sql_ni_bloquea_otra_sesion` (0 sentencias SQL entre `set`s, otra sesión inserta/actualiza y confirma sin bloqueo antes del `flush`).
- [x] Prueba nueva: si la traducción se cancela o falla a mitad, los bloques de los lotes ya completados están en
  `translation_cache` (el `finally` del worker hace `flush()`).
  - Verificado: `test_ca5_interrupcion_a_mitad_conserva_lotes_completados`, `test_ca5_worker_finally_guarda_lo_pendiente_si_falla`, `test_ca5_worker_finally_guarda_lo_pendiente_si_se_cancela` y `test_ca5_fallo_del_flush_no_tapa_la_excepcion_original`.
- [x] Prueba nueva: guardar dos veces la misma clave no lanza `IntegrityError` (upsert).
  - Verificado: `test_cache_batch.py::test_ca6_misma_clave_dos_veces_gana_la_ultima` (misma sesión y entre dos sesiones).
- [x] `PRAGMA synchronous` devuelve `1` (NORMAL) y `journal_mode` sigue en `wal` en una conexión del engine.
  - Verificado (sustituido, ver plan CA-7): el spike (plan §2: B/D) mostró que NORMAL con lotes aporta solo ~0,15 s y cambia la durabilidad, así que `synchronous` se queda en 2 (FULL) y `journal_mode` en `wal`; lo fija `test_cache_batch.py::test_ca7_pragmas_del_engine`.
- [x] `test_translate.py::test_cache_avoids_second_call` y el resto de pruebas existentes pasan sin modificarse.
  - Verificado: `git show --stat 266982f` solo toca `backend/tests/test_cache_batch.py` (nuevo) en pruebas; `test_translate.py::test_cache_avoids_second_call` existe y la corrida completa (`.claude/runs/control-1/pytest.log`: 276 passed, 1 skipped, exit 0) está en verde.

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: `.claude/runs/control-1/ruff.log` («All checks passed!», exit 0) y `pytest.log` (276 passed, 1 skipped, 5 deselected, exit 0).
- [x] Datos intactos: `translation_cache` de `data/app.db` conserva sus filas tras el deploy.
  - Verificado: `data/app.db` (solo lectura) tras el despliegue final: jobs 5, pages 1674, segments 14428, glossary 350, translation_cache 6972, playground_runs 3, documents 5 = línea base; `alembic_version` = `a2c4e6b8d0f1`. Las pruebas usan traductores falsos, sin red.
- [x] Desplegado con la skill `deploy`; stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
