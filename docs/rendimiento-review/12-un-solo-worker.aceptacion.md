# 12 · Verificación: Un solo worker y una sola cola: un libro largo bloquea todo

Ficha: [12-un-solo-worker.md](12-un-solo-worker.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Migración: `alembic upgrade head` y `downgrade -1` funcionan sobre una **copia** de `data/app.db`
  (mismas filas por tabla antes y después); `test_tooling.py::test_alembic_check` en verde.
- [ ] Prueba nueva: dos llamadas concurrentes a `claim_job` con un solo trabajo en cola → solo una lo obtiene, y la
  fila queda con su `worker_id` y `heartbeat_at`.
- [ ] Prueba nueva: `recover_orphans` de un worker B **no** devuelve a la cola un trabajo `running` del worker A con
  latido reciente; sí lo hace si el latido es más viejo que el umbral o nulo, y con los suyos propios al arrancar.
- [ ] Prueba nueva: carriles — con `WORKER_LANE=short`, `claim_job` solo toma trabajos con `options.recompose` y el
  bucle toma evaluaciones del Playground; con `long`, solo traducción/digitalizar/preparar y nunca el Playground;
  con `all`, el orden y el comportamiento actuales.
- [ ] Prueba nueva: el latido se actualiza mientras el trabajo corre (hilo propio) y se detiene al terminar.
- [ ] Prueba nueva: dos sesiones que guardan la misma clave en `translation_cache` no fallan (upsert de la ficha 02).
- [ ] Reglas intactas: `test_worker_cancel.py`, `test_playground.py`, `test_playground_compose.py` y `test_api.py`
  pasan sin modificar sus expectativas; snapshots de la API sin cambios.
- [ ] `docker compose config -q` y la variante con `compose.dev.yml` sin errores; `docker compose ps` muestra
  `worker` y `worker-fast` arriba tras el deploy.
- [ ] Prueba integrada en contenedor (BD temporal, traductor falso): con un trabajo largo en curso en el carril
  `long`, una recomposición encolada se completa en el carril `short` sin esperar al largo.
- [ ] `python -m app.cli active-jobs` lista los trabajos activos con su worker.
- [ ] Skill `deploy`, `compose.dev.yml` y README actualizados con el servicio nuevo.
- [ ] Copia previa de la BD anotada en `revision.md` (ruta y `integrity_check`).
- [ ] Auditor de seguridad del flujo: `VERDICT: PASS` (citado en `revision.md`).

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Datos intactos: mismas filas en `jobs`, `pages`, `segments`, `playground_runs` tras la migración.
- [ ] Desplegado con la skill `deploy`; stack sano (`/api/health`, `/login` 200).
- [ ] Regresión con sesión: con un libro traduciéndose, recomponer una página de **otro** libro ya traducido termina
  sin esperar; cancelar y reanudar el libro largo funciona.
