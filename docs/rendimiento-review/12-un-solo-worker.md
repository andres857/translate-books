# 12 · Un solo worker y una sola cola: un libro largo bloquea todo

- **Severidad:** Alto
- **Categoría:** Arquitectura · cola de trabajos
- **Estado:** resuelto · commit(s) `8430f63`
- **Ubicación:** `backend/app/worker.py:64-71` (`claim_job`), `:283-288` (`recover_orphans`), `:291-306` (`main`),
  `backend/app/playground.py:817-824` (`claim_run`), `backend/app/db/models.py` (`Job`, `PlaygroundRun`),
  `backend/app/db/cache.py`, `docker-compose.yml` (servicio `worker`), `backend/app/cli.py` (`active-jobs`)
- **Verificación:** [12-un-solo-worker.aceptacion.md](12-un-solo-worker.aceptacion.md)

## Problema

Un único proceso `worker` atiende, de uno en uno: traducciones completas (≈ 24 min), digitalizaciones,
preparaciones, recomposiciones de una página (segundos) y evaluaciones del Playground. Mientras se traduce un libro,
una corrección de una página o una evaluación esperan a que termine; dos libros nunca avanzan a la vez.

No se puede resolver hoy con `docker compose up --scale worker=2`:

- `recover_orphans` devuelve a la cola **todo** lo que esté `running`: un worker que arranca le quita el trabajo al
  otro y el libro se procesa dos veces a la vez sobre los mismos archivos;
- `SqlCache.set` hace `get` y luego `add`: dos workers con el mismo texto chocan en la clave primaria (lo resuelve
  el upsert de la ficha 02).

## Plan de corrección

1. **Propiedad y latido.** Columnas nuevas en `jobs` y `playground_runs`: `worker_id` (texto) y `heartbeat_at`
   (fecha UTC). Migración Alembic con `downgrade()`. `claim_job`/`claim_run` las rellenan en el mismo `UPDATE`
   atómico. Un hilo de latido del worker actualiza `heartbeat_at` cada 15 s con su propia sesión (transacción corta).
2. **Recuperación segura.** `recover_orphans` solo devuelve a la cola filas `running` cuyo `heartbeat_at` sea nulo
   o más viejo que un umbral (p. ej. 90 s), o cuyo `worker_id` sea el propio. Se ejecuta al arrancar y
   periódicamente en el bucle (un worker caído ya no deja trabajos colgados hasta el próximo reinicio).
3. **Carriles.** Variable `WORKER_LANE` = `all` (por defecto, comportamiento actual) | `long` | `short`:
   - `short`: recomposiciones (`options.recompose`) y evaluaciones del Playground;
   - `long`: traducción completa, digitalizar y preparar.
   `claim_job` filtra por carril en el propio `UPDATE`.
4. **Compose.** Servicio `worker` con `WORKER_LANE=long` y servicio nuevo `worker-fast` (misma imagen) con
   `WORKER_LANE=short`. Actualizar la skill `deploy`, `compose.dev.yml` y el README (lista de servicios).
5. `python -m app.cli active-jobs` sigue listando todo lo activo (muestra además `worker_id`).

## Contrato

- Un trabajo lo procesa **un solo** worker a la vez, también tras reinicios.
- Con `WORKER_LANE=all` y un solo worker, el comportamiento es el actual (compatibilidad).
- Sigue habiendo **una** traducción larga a la vez (un worker `long`): no cambia la concurrencia contra DeepSeek ni
  el uso de CPU/memoria de la maquetación. Escalar el carril `long` es una decisión posterior del usuario.
- Reglas existentes intactas: no se edita ni se recompone un libro en proceso; el Playground no se lanza sobre un
  libro ocupado (`ensure_not_busy`); la cancelación (`close_job`) funciona igual.
- La API no expone `worker_id`/`heartbeat_at` (snapshots sin cambios).

## Riesgos

- **Datos:** hay migración → copia previa (`docker compose run --rm backup python -m app.cli backup once`) y
  `active-jobs` vacío antes del deploy.
- SQLite con dos escritores: transacciones cortas (ya es así: `timeout=30`); el latido no debe competir con una
  transacción larga del propio worker.
- Un worker bloqueado en CPU sin latido durante más del umbral perdería el trabajo: por eso el latido va en un hilo
  aparte y el umbral es amplio.
- Recomposición + Playground del mismo libro en dos carriles: hoy lo impiden las reglas de la API; la prueba lo confirma.
- Requiere revisión de seguridad del flujo (compose y worker) y es la única ficha con cambio de infraestructura.
