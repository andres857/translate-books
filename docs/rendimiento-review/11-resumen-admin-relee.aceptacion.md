# 11 · Verificación: El resumen del admin se recalcula cada 2,5 s mientras el libro se procesa

Ficha: [11-resumen-admin-relee.md](11-resumen-admin-relee.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [x] Prueba nueva (vitest, con temporizadores falsos): con un trabajo `running`, tras 10 s la página ha llamado al
  resumen 1 vez (la carga inicial) y al estado ligero en cada intervalo; el progreso y la etapa mostrados se actualizan.
  - Verificado: `frontend/tests/unit/admin-job-poll.test.ts` («CA-1: running sondea el estado ligero cada 2,5 s y no pide el resumen»: tras 10 s, 4 llamadas a `getJob`, 0 a `getSummary` desde el sondeo, y `onJob` recibe el último progreso/etapa). La única carga del resumen es la inicial de `frontend/app/admin/jobs/[id]/page.tsx`, fuera del helper `startJobPolling`. Vitest: 28 pruebas pasaron en la verificación de la corriente; la corrida completa del frontend (con build) está pendiente.
- [x] Prueba nueva: cuando el estado pasa a `done`, se pide el resumen completo una vez más y el sondeo se detiene.
  - Verificado: `admin-job-poll.test.ts` («CA-2: al pasar a done recarga el resumen una vez y se detiene») y el caso `shouldReloadSummary`.
- [x] Prueba nueva: con un trabajo en estado final desde el principio no hay sondeo (como hoy).
  - Verificado: `admin-job-poll.test.ts` («CA-3: un trabajo final desde el principio no sondea»: `done`, `failed` y `cancelled`; 0 llamadas y 0 temporizadores).
- [x] Prueba nueva: durante una recomposición (`recomposing`) la página sigue refrescando y recarga el resumen al terminar.
  - Verificado: `admin-job-poll.test.ts` (dos casos «CA-4»: `recomposing` true → false recarga el resumen y sigue sondeando; `queued → running → done` con recomposición recarga en cada cambio y termina).
- [x] Backend, prueba nueva: dos llamadas seguidas a `summary` de un libro cuyo autor sale de los metadatos abren
  el PDF 1 vez (contador con `monkeypatch`); si el archivo cambia de `mtime`, se vuelve a leer.
  - Verificado: `backend/tests/test_admin_author_cache.py::test_dos_llamadas_abren_el_pdf_una_vez` y `test_cambiar_mtime_relee` (además `test_archivo_inexistente_autor_none_sin_llamar_a_la_cache` y `test_autor_del_nombre_no_abre_el_pdf`). La prueba llama a `book_info`, que usa `_pdf_author` con caché por (ruta, `mtime_ns`), la misma que usa `summary`.
- [x] La respuesta de `summary` no cambia (snapshots y `test_admin.py` sin modificar).
  - Verificado: `git show --stat 84f547f` no toca `backend/tests/snapshots` ni `test_admin.py`; en el backend solo cambia `routes_admin.py` (memoriza el autor) y la corrida completa (`control-1/pytest.log`, 276 passed, exit 0) pasa.
- [x] `handoff/check.mjs`: 0 problemas (no se tocan estilos).
  - Verificado: `node handoff/check.mjs frontend/app frontend/lib` dentro de la corrida final de `frontend-test`: «Problemas: 0» (`.claude/runs/final/frontend-test.log`).

## Comprobaciones comunes

- [x] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
  - Verificado: `.claude/runs/control-1/ruff.log` («All checks passed!», exit 0) y `pytest.log` (276 passed, 1 skipped, 5 deselected, exit 0).
- [x] Frontend: `frontend-test` en verde (tsc, lint, vitest, build, `check.mjs`).
  - Verificado: corrida final `frontend-test` (HEAD `8430f63`): tsc, lint, vitest 28 passed (4 archivos), build «Compiled successfully», `check.mjs` 0 problemas, exit 0 (`.claude/runs/final/frontend-test.log`).
- [x] Desplegado con la skill `deploy`; stack sano.
  - Verificado: `docker compose up -d --build` exit 0 (`.claude/runs/final/deploy.log`); `docker compose ps`: api y frontend healthy, worker, worker-fast, backup, cdn y seaweedfs arriba; `localhost:8000/api/health` → `{"ok":true}`; `localhost:3100/login` → 200.
- [ ] Regresión con sesión: abrir la revisión de un libro en proceso muestra el avance en vivo y, al terminar,
  aparecen las páginas y los totales sin recargar.
  - Pendiente de verificación manual: en http://localhost:3100 iniciar sesión como admin, abrir la revisión de un libro en proceso, comprobar que el progreso y la etapa avanzan y que, al terminar, aparecen páginas y totales sin recargar.
