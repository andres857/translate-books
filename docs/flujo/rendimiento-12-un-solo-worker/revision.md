# Revisión · rendimiento-12

- H-1: el nombre del host de un contenedor cambia al recrearlo → `WORKER_ID` fijo en el compose para que el arranque
  recupere al instante sus propios trabajos; con el nombre del host habría que esperar al umbral.
- H-2: pruebas existentes llaman `claim_job()` y `recover_orphans()` sin argumentos → valores por defecto compatibles.
- H-3: `worker.py` y `runner.py` quedan libres al cerrar las fichas 04, 05 y 09; la 12 se lanza tras el punto de
  control de las fichas 01–11.
- H-4: el carril se decide por `options.recompose` (JSON) dentro del UPDATE para que la selección siga siendo atómica.

## Paralelismo

(A-worker ∥ B-infra) → auditor Opus → migración sobre copia → copia real → suite completa → deploy.

## Copia previa y resultado de la ejecución

(pendiente)

### Ejecución (2026-12-02)

- A-worker: migración `a2c4e6b8d0f1` (down_revision `f3b5d7e9a1c4`), carriles, latido, `step`/`safe_step`; 29 pruebas en
  `backend/tests/test_worker_lanes.py`. B-infra: servicio `worker-fast`, skill `deploy` y README; `docker compose config -q`
  exit 0 en ambas variantes; `worker` y `worker-fast` conservan las variables de `api` más `WORKER_LANE`/`WORKER_ID`.
- Migración sobre **copia** (`sqlite3 .backup` de `data/app.db` al scratchpad): `upgrade head` → `downgrade -1` →
  `upgrade head`, exit 0; filas iguales en los tres puntos (jobs 5, pages 1674, segments 14428, glossary 350,
  translation_cache 6972, playground_runs 3, documents 5); `integrity_check` = ok.
- Auditor de seguridad (Opus): **VERDICT: PASS** (ningún hallazgo medio o superior; sin vía realista de doble
  procesamiento con un worker por carril). Recomendaciones bajas aplicadas:
  - H-5: umbral de latido caducado 90 → **300 s** (una suspensión del equipo no debe quitarle el trabajo a un worker vivo;
    el reinicio recupera lo propio al instante). Sustituye el valor de la ficha.
  - H-6: latido nulo solo cuenta como caducado si `updated_at` también es viejo (despliegues con versiones mezcladas).
  - H-7: `safe_step`: un fallo puntual al reclamar se registra y el bucle sigue.
  - H-8: la fixture de limpieza de las pruebas se niega a actuar fuera de la BD de pruebas.
- Riesgo aceptado (anotado): `--scale` de un servicio con `WORKER_ID` fijo no está soportado (una réplica por carril).
- Copia previa real de la BD (antes del despliegue): `docker compose run --rm backup python -m app.cli backup once` → `data/backups/app-2026-12-03.db` (19,0 MB, `integrity_check` ok; jobs 5, segments 14428, translation_cache 6972).
- Despliegue: `docker compose up -d --build` exit 0; `worker` (carril long) y `worker-fast` (carril short) arriba; `alembic_version` = `a2c4e6b8d0f1`; filas de `data/app.db` iguales a la línea base.
