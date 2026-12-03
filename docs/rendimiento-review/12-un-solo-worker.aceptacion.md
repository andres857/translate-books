# 12 · Verificación: Un solo worker y una sola cola: un libro largo bloquea todo

Ficha: [12-un-solo-worker.md](12-un-solo-worker.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Migración: `alembic upgrade head` y `downgrade -1` funcionan sobre una **copia** de `data/app.db`
  (mismas filas por tabla antes y después); `test_tooling.py::test_alembic_check` en verde.
  - Verificado: sobre una copia en el scratchpad, `upgrade head` → `downgrade -1` → `upgrade head`, exit 0, mismas filas en los tres puntos (jobs 5, pages 1674, segments 14428, glossary 350, translation_cache 6972, playground_runs 3, documents 5) e `integrity_check` ok (`docs/flujo/rendimiento-12-un-solo-worker/revision.md`); `test_alembic_check` pasa en la corrida final (306 passed, `.claude/runs/final/backend-test.log`). `alembic_version` en `data/app.db` tras el despliegue = `a2c4e6b8d0f1`.
- [x] Prueba nueva: dos llamadas concurrentes a `claim_job` con un solo trabajo en cola → solo una lo obtiene, y la
  fila queda con su `worker_id` y `heartbeat_at`.
  - Verificado: `backend/tests/test_worker_lanes.py::test_dos_claim_job_concurrentes_solo_uno_obtiene_el_trabajo` y `test_claim_run_deja_dueno_y_latido` (corrida final en verde).
- [x] Prueba nueva: `recover_orphans` de un worker B **no** devuelve a la cola un trabajo `running` del worker A con
  latido reciente; sí lo hace si el latido es más viejo que el umbral o nulo, y con los suyos propios al arrancar.
  - Verificado: `test_recover_no_devuelve_lo_vivo_de_otro_worker`, `test_latido_nulo_con_updated_at_reciente_no_se_recupera_por_caducidad`, `test_latido_de_hace_200s_sigue_vivo_con_el_umbral_por_defecto`, `test_recover_al_arrancar_devuelve_lo_propio_y_limpia_dueno`, `test_recover_cubre_el_playground`. Umbral por defecto 300 s (endurecimiento H-5, `test_umbral_de_caducidad_por_defecto_es_300`).
- [x] Prueba nueva: carriles — con `WORKER_LANE=short`, `claim_job` solo toma trabajos con `options.recompose` y el
  bucle toma evaluaciones del Playground; con `long`, solo traducción/digitalizar/preparar y nunca el Playground;
  con `all`, el orden y el comportamiento actuales.
  - Verificado: `test_carril_short_solo_toma_recomposiciones`, `test_carril_long_toma_los_demas_y_nunca_recomposiciones`, `test_carril_all_conserva_el_orden_por_id`, `test_paso_atiende_playground_en_short_y_all`, `test_paso_nunca_atiende_playground_en_long`, `test_paso_all_atiende_libros_antes_que_playground`, `test_paso_respeta_el_carril_de_los_libros`, `test_carril_invalido_falla_con_mensaje_claro`.
- [x] Prueba nueva: el latido se actualiza mientras el trabajo corre (hilo propio) y se detiene al terminar.
  - Verificado: `test_latido_se_actualiza_mientras_corre_y_se_detiene_al_terminar`, `test_paso_mantiene_el_latido_mientras_dura_process`, `test_latido_no_toca_filas_de_otro_dueno_ni_cerradas`, `test_fallo_del_latido_se_registra_y_no_tumba_el_trabajo`.
- [x] Prueba nueva: dos sesiones que guardan la misma clave en `translation_cache` no fallan (upsert de la ficha 02).
  - Verificado: `test_dos_sesiones_guardan_la_misma_clave_sin_fallar`.
- [x] Reglas intactas: `test_worker_cancel.py`, `test_playground.py`, `test_playground_compose.py` y `test_api.py`
  pasan sin modificar sus expectativas; snapshots de la API sin cambios.
  - Verificado: `git show --stat 8430f63` no toca ninguno de esos archivos de prueba ni snapshots (solo añade `test_worker_lanes.py`); la suite completa pasa (306 passed, 1 skipped, 5 deselected).
- [x] `docker compose config -q` y la variante con `compose.dev.yml` sin errores; `docker compose ps` muestra
  `worker` y `worker-fast` arriba tras el deploy.
  - Verificado: `docker compose config -q` y la variante dev, exit 0; tras `docker compose up -d --build` (exit 0, `.claude/runs/final/deploy.log`) `docker compose ps` muestra `worker` y `worker-fast` arriba; logs de arranque «Worker worker iniciado (carril long)» y «Worker worker-fast iniciado (carril short)».
- [x] Prueba integrada en contenedor (BD temporal, traductor falso): con un trabajo largo en curso en el carril
  `long`, una recomposición encolada se completa en el carril `short` sin esperar al largo.
  - Verificado: `test_recomposicion_no_espera_al_libro_largo` (corre en `backend-test` con BD temporal; en verde en la corrida final).
- [x] `python -m app.cli active-jobs` lista los trabajos activos con su worker.
  - Verificado: `test_active_jobs_muestra_el_worker_id`; tras el despliegue el comando imprime `4 running ocr -` (el guion es el `worker_id` nulo de un trabajo anterior a la migración).
- [x] Skill `deploy`, `compose.dev.yml` y README actualizados con el servicio nuevo.
  - Verificado: el commit `8430f63` modifica `.claude/skills/deploy/SKILL.md`, `compose.dev.yml`, `docker-compose.yml` y `README.md` (mencionan `worker-fast`).
- [x] Copia previa de la BD anotada en `revision.md` (ruta y `integrity_check`).
  - Verificado: copia real hecha con `docker compose run --rm backup python -m app.cli backup once` → `data/backups/app-2026-12-03.db` (19,0 MB, `integrity_check` ok; jobs 5, segments 14428, translation_cache 6972); además `revision.md` anota la copia de migración del scratchpad con `integrity_check` = ok. Anotada en `docs/flujo/rendimiento-12-un-solo-worker/revision.md` («Ejecución»).
- [x] Auditor de seguridad del flujo: `VERDICT: PASS` (citado en `revision.md`).
  - Verificado: `docs/flujo/rendimiento-12-un-solo-worker/revision.md` cita el auditor (Opus) con `VERDICT: PASS` y los endurecimientos H-5..H-8 aplicados.

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: corrida final en HEAD `8430f63` (`docker compose -f docker-compose.yml -f compose.dev.yml run --rm backend-test`): ruff «All checks passed!», pytest `306 passed, 1 skipped, 5 deselected`, exit 0 (`.claude/runs/final/backend-test.log`).
- [x] Datos intactos: mismas filas en `jobs`, `pages`, `segments`, `playground_runs` tras la migración.
  - Verificado: `data/app.db` (solo lectura) tras el despliegue: jobs 5, pages 1674, segments 14428, glossary 350, translation_cache 6972, playground_runs 3, documents 5 = línea base; `alembic_version` = `a2c4e6b8d0f1`.
- [x] Desplegado con la skill `deploy`; stack sano (`/api/health`, `/login` 200).
  - Verificado: `docker compose up -d --build` exit 0; `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn, seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200. Había un trabajo activo (job 4, digitalización) y el usuario autorizó reiniciarlo.
- [ ] Regresión con sesión: con un libro traduciéndose, recomponer una página de **otro** libro ya traducido termina
  sin esperar; cancelar y reanudar el libro largo funciona.
  - Pendiente de verificación manual: en http://localhost:3100 iniciar sesión, dejar un libro traduciéndose, abrir otro libro ya traducido, recomponer una página y comprobar que termina sin esperar al largo; luego cancelar el libro largo (pasa a «cancelado» en segundos) y pulsar «Reanudar» para ver que continúa.
