---
flujo: rendimiento-12-un-solo-worker
tarea: "Ficha 12 de docs/rendimiento-review: un solo worker y una sola cola"
fecha: 2026-12-02
estado: aprobado (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
  - "Identidad del worker → variable WORKER_ID fijada en el compose (estable entre reinicios); sin ella, nombre del host"
  - "Umbral de latido → 90 s, latido cada 15 s (valores de la ficha)"
---

# Plan · rendimiento-12

## 1. Objetivo

Dos procesos worker (`worker` carril largo, `worker-fast` carril corto) sin pisarse: una corrección de página o una
evaluación del Playground ya no espera a que termine un libro. Clasificación: **modificación con migración** (db +
worker + compose). El contrato es el de la ficha (`12-un-solo-worker.md`), con estas precisiones.

## 2. Evidencia

- `worker.py:73` `claim_job` (UPDATE atómico sin dueño), `:318` `recover_orphans` (devuelve a la cola **todo** lo
  `running`), `:326` `main` (bucle único: libros y, si no hay, Playground).
- `playground.py:817` `claim_run`.
- `docker-compose.yml:41` servicio `worker`; `compose.dev.yml:28`; skill `deploy` y README nombran `worker`.
- La caché ya hace upsert (ficha 02), requisito previo cumplido.

## 3. Contrato exacto

Datos (migración Alembic nueva, con `downgrade()`; solo añade columnas, no toca filas):
- `jobs.worker_id TEXT NULL`, `jobs.heartbeat_at DATETIME NULL`; lo mismo en `playground_runs`. Modelos al día
  (`alembic check` limpio).

Configuración (`config.py`, variables de entorno): `WORKER_LANE` = `all` (por defecto) | `long` | `short`;
`WORKER_ID` (por defecto, nombre del host); valor inválido de carril ⇒ error claro al arrancar.

Worker:
- `claim_job(worker_id=None, lane=None)`: mismo `UPDATE … RETURNING id` atómico, que además pone `worker_id` y
  `heartbeat_at=ahora` y filtra por carril **dentro** del UPDATE: `short` ⇒ solo trabajos con `options.recompose`
  (expresión JSON de SQLite sobre `options`); `long` ⇒ los demás; `all` ⇒ todos, orden actual por `id`.
- `playground.claim_run(worker_id=None)`: igual (dueño + latido). El bucle solo lo llama en carriles `all` y `short`.
- Latido: hilo demonio con **sesión propia** que cada 15 s hace `UPDATE … SET heartbeat_at=ahora WHERE id=… AND
  worker_id=… AND status='running'` (transacción corta) mientras dura el trabajo/evaluación; se detiene siempre al
  terminar (`finally`). Un fallo del latido se registra y no tumba el trabajo.
- `recover_orphans(worker_id, stale_after_s=90)`: devuelve a la cola filas `running` cuyo `worker_id` sea el propio
  (solo en la llamada de arranque), o cuyo `heartbeat_at` sea nulo o más viejo que el umbral. Al devolver, limpia
  `worker_id`/`heartbeat_at`. Se llama al arrancar y, sin la cláusula «propio», cada ~60 s en el bucle.
- Al cerrar un trabajo (`close_job`, cancelación, error) `worker_id`/`heartbeat_at` pueden quedar como registro;
  no se usan fuera de `running`.
- Con `all` y un solo worker: mismo orden y mismo comportamiento que hoy (las firmas nuevas tienen valores por
  defecto para que las pruebas existentes que llaman `claim_job()` / `recover_orphans()` sigan pasando sin tocarlas;
  `recover_orphans()` sin argumentos conserva el comportamiento actual de devolverlo todo).
- `process`, `process_recompose`, `process_digitize`, `close_job`, `ensure_not_busy` y las reglas de la API: sin cambios.
- La API no expone las columnas nuevas (snapshots intactos).

CLI: `active-jobs` añade el `worker_id` a cada línea (formato existente + un campo al final).

Compose: `worker` con `WORKER_LANE=long`, `WORKER_ID=worker`; servicio nuevo `worker-fast` (misma definición) con
`WORKER_LANE=short`, `WORKER_ID=worker-fast`. `compose.dev.yml` con el equivalente. Skill `deploy` y README
actualizados (lista de servicios y comandos que nombran `worker`).

## 4. Corrientes (escritura disjunta, en paralelo)

| Corriente | Escritura exclusiva | Verificación acotada |
|---|---|---|
| A-worker | `backend/app/worker.py` (`claim_job`, `recover_orphans`, `main`, latido), `backend/app/playground.py` (`claim_run`), `backend/app/db/models.py`, `backend/alembic/versions/<nueva>.py`, `backend/app/config.py`, `backend/app/cli.py` (`cmd_active_jobs`), `backend/tests/test_worker_lanes.py` (nuevo) | ruff + pytest `tests/test_worker_lanes.py tests/test_worker_cancel.py tests/test_playground.py tests/test_playground_compose.py tests/test_api.py tests/test_tooling.py tests/test_response_snapshots.py tests/test_cache_batch.py` |
| B-infra | `docker-compose.yml`, `compose.dev.yml`, `.claude/skills/deploy/SKILL.md`, `README.md` | `docker compose config -q` y variante dev |

## 5. Verificación

Suite completa; migración `upgrade`/`downgrade -1` sobre **copia** de `data/app.db` en el scratchpad con recuento de
filas; auditor de seguridad (Opus); copia previa real (`docker compose run --rm backup python -m app.cli backup once`)
antes del deploy; deploy; `docker compose ps` con `worker` y `worker-fast`.

## 6. Criterios de aceptación

Los de `12-un-solo-worker.aceptacion.md`.

## 7. Riesgos y rollback

- Migración aditiva (4 columnas nulas): rollback = `downgrade -1` + revert; copia previa en `data/backups`.
- SQLite con tres escritores (api, worker, worker-fast): transacciones cortas y `timeout=30` ya existentes.
- Worker sin latido > 90 s (proceso congelado): otro worker lo retomaría; el hilo de latido es independiente del
  trabajo de CPU, así que solo ocurre si el proceso entero está parado.
