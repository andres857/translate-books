---
name: flujo
description: Flujo de entrega Fable+Sonnet para traductor_libros. Fable (la sesión raíz) investiga, diseña el contrato exacto, escribe el plan, lo revisa contra el código vivo y orquesta; todo el código y las pruebas los escriben agentes Sonnet en corrientes paralelas con escritura disjunta; después hay verificación por dominio en contenedor, revisión de seguridad independiente, despliegue local y cierre con evidencia. Úsala cuando el usuario escriba /flujo <tarea> o pida "usar el flujo". Las reglas del CLAUDE.md del proyecto siguen vigentes.
---

# /flujo — Fable diseña y orquesta, Sonnet implementa

Argumento: la tarea en lenguaje natural (`/flujo recomponer solo la página pedida`).
**Slug** = kebab-case corto de la tarea (`recomponer-solo-pagina`).
Todo lo que se comunica al usuario y todos los encargos a agentes van en **español**.

---

## 0. Adaptación a traductor_libros

| Clave | Valor en este proyecto |
|---|---|
| `DOMINIOS` | **api**: `backend/app/api/`, `backend/app/auth/`, `backend/app/db/`, `backend/app/storage/`, servicios `backend/app/*_service.py`, `backend/alembic/` (FastAPI + SQLAlchemy + Alembic sobre SQLite) · **pipeline**: `backend/app/pipeline/`, `backend/app/worker.py`, `backend/app/playground.py`, `backend/app/cli.py` (PyMuPDF, OCR, DeepSeek) · **frontend**: `frontend/` (Next 16, React 19) · **infra**: `docker-compose.yml`, `compose.dev.yml`, `*/Dockerfile`, `infra/` |
| `DOCS_FLUJO` | `docs/flujo/<slug>/` (`plan.md` y `revision.md`) |
| `RUNS` | `.claude/runs/<slug>/` (en `.gitignore`) |
| `ENTORNO` | Todo en Docker. Tests y lint en los servicios `backend-test` y `frontend-test` de `compose.dev.yml` (perfil `tools`: no montan `data/` ni leen `.env`). No se ejecuta `python`, `pytest`, `npm` ni `node` en el host. |
| `DC` | `docker compose -f docker-compose.yml -f compose.dev.yml` |
| `REFRESH` | Skill `deploy` (`.claude/skills/deploy/SKILL.md`): reconstruye el stack de **producción local** que el usuario mira en `http://localhost:3100`. Va **después** de los gates (los gates corren sobre el código montado, no sobre el stack servido). |
| `MIGRAR_DEV` | No hay paso aparte: `api` ejecuta `alembic upgrade head` al arrancar (lo hace el deploy). Antes de un deploy con migración: copia consistente de la BD (ver regla 3). |
| `MODELOS` | Orquestador: Fable (la sesión raíz). Auditor de seguridad: `model: opus`. **Todos los demás agentes** (`Explore` del mapa de impacto, spikes, corrientes, verificadores): `model: sonnet`, siempre explícito en la llamada. |
| `GATES` | tabla de la sección 0.1 |
| `AUDITOR_SEGURIDAD` | `general-purpose` con `model: opus` y el encargo de la sección 6.1 (el proyecto no tiene agente propio) |
| `AUDITOR_AUTH_FRONT` | el mismo |
| `PROHIBIDO_EDITAR` | `data/**`, `.env`, `backend/.env`, `backend/fonts/**`, `frontend/next-env.d.ts`, `docs/backend-review/**`, `docs/frontend-review/**`, `docs/docker-review/**` (historial cerrado). `handoff/**` y `frontend/app/tokens.css` solo si la tarea es de diseño (deben seguir idénticos entre sí). `backend/constraints.txt`, `backend/pyproject.toml` y `frontend/package.json` solo si el plan aprobado lo dice (no se añaden dependencias por iniciativa de una corriente). |
| `GOLDENS` | `backend/tests/snapshots/*.json` (forma de las respuestas de la API); `PROMPT_VERSION`, `CORRECT_PROMPT_VERSION`, los textos de los prompts y el formato de `cache_key`/`correct_key` (`backend/app/pipeline/translate.py`, `digitize.py`): cambiarlos invalida la caché de traducciones ya pagadas; las migraciones existentes en `backend/alembic/versions/` (se añaden nuevas, no se reescriben). |
| `SCRIPTS_GATE` | `node ../handoff/check.mjs app lib` (tokens y fichas de estilo); `backend/tests/test_tooling.py` (incluye `test_alembic_check`: modelos = migraciones); `backend/tests/test_response_snapshots.py` |
| `MEMORIA` | la carpeta de memoria de la sesión (`~/.claude/projects/<proyecto>/memory/`, la que indique el prompt del sistema) |

### 0.1 Gates por dominio (comando exacto, desde la raíz del repo)

`DC="docker compose -f docker-compose.yml -f compose.dev.yml"`

| Dominio | Gate | Comando exacto | Obligatorio cuando |
|---|---|---|---|
| api / pipeline | lint **solo check** | `$DC run --rm backend-test ruff check app tests` | cambia `backend/` |
| api / pipeline | unit + integración (**suite completa**) | `$DC run --rm backend-test python -m pytest -q -m "not slow and not s3"` | cambia `backend/` |
| api / pipeline | typecheck | no aplica (el backend no tiene mypy/pyright) | — |
| pipeline | pruebas `slow` (PDF de referencia) | `$DC run --rm backend-test python -m pytest -q -m slow` | solo si el usuario lo autoriza: pueden usar la API de DeepSeek. Sin autorización: `BLOCKED`, declarado. |
| api (storage) | pruebas `s3` | no corren en `backend-test` (`network_mode: none`) | solo si cambia `backend/app/storage/`; sin entorno: `BLOCKED`, declarado |
| frontend | typecheck | `$DC run --rm frontend-test npx tsc --noEmit` | cambia `frontend/` |
| frontend | lint | `$DC run --rm frontend-test npm run lint` | cambia `frontend/` |
| frontend | unit (**suite completa**) | `$DC run --rm frontend-test npm run test` | cambia `frontend/` |
| frontend | build | `$DC run --rm frontend-test npm run build` | cambia `frontend/` |
| frontend | estilos | `$DC run --rm frontend-test node ../handoff/check.mjs app lib` | cambia `frontend/` |
| frontend | e2e (`npm run test:e2e`) | exige cuenta `E2E_USER_*` | no hay cuentas QA autorizadas: «Pendiente de verificación manual», salvo que el usuario dé una |
| infra | config | `docker compose config -q` y `$DC config -q` | cambia un compose o un Dockerfile |

Si cambian dependencias (`pyproject.toml`, `constraints.txt`, `package.json`): añadir `--build` al `run`.

Reglas de gates que no se negocian:
- Nunca usar como gate un comando de lint que aplica `--fix` (`ruff check --fix`, `ruff format`, `eslint --fix`).
- Los gates nunca tocan `data/app.db`, `data/outputs` ni `data/uploads`, ni gastan DeepSeek (traductor falso).
- Un gate sin pruebas descubiertas es `NO_TESTS`, no `PASS`.

---

## 1. Reglas fijas

1. **Fable (la sesión raíz) solo escribe los planes.** Lee, diseña, escribe en `DOCS_FLUJO`, orquesta y diagnostica.
   No escribe código de producto ni pruebas: todo cambio en `backend/`, `frontend/`, `infra/`, composes o
   Dockerfiles, aunque sea una línea, lo hace un agente: `Agent` con `subagent_type: general-purpose`,
   `model: sonnet`, en segundo plano.
2. **Sin listas de tareas ni teammates.** La coordinación se hace con los documentos del flujo y con `SendMessage`
   a los agentes ya lanzados.
3. **Siguen vigentes las reglas del CLAUDE.md del proyecto**, y como mínimo:
   - ejecutar todo en `ENTORNO` (nada de `python`/`npm` en el host);
   - no leer `.env*`, credenciales ni tokens (`.env.example` sí; de `.env` solo nombres de variables);
   - no tocar `PROHIBIDO_EDITAR`;
   - **datos**: nunca borrar ni sobrescribir `data/app.db`, `data/outputs` ni `data/uploads`. Si el cambio trae
     migración o toca volúmenes, antes del deploy: `docker compose run --rm backup python -m app.cli backup once`
     y anotar la copia en `revision.md`;
   - **no cortar trabajos**: antes de reiniciar `api`/`worker`,
     `docker compose exec -T api python -m app.cli active-jobs`; con trabajos activos se pregunta al usuario;
   - no gastar DeepSeek ni cambiar los ajustes globales de Configuración;
   - Next 16: quien toque `frontend/` lee antes `frontend/AGENTS.md` y la guía correspondiente de
     `frontend/node_modules/next/dist/docs/`;
   - lint solo en modo check;
   - nada de git destructivo (`reset --hard`, `push --force`, `clean -fd`, borrados masivos);
   - commit solo cuando el usuario lo pida, siempre con pathspec (`git add -- <rutas>`), nunca `git add -A`;
   - sin push. El deploy local con la skill `deploy` sí forma parte del flujo (lo exige el CLAUDE.md).
4. **Decisiones del usuario** siempre con `AskUserQuestion`, con la opción recomendada en primer lugar y marcada
   "(Recomendado)". Nunca se asumen: alcance, textos visibles, comportamiento ante fallos (sin saldo, cancelación,
   reinicio del worker), compatibilidad con libros ya procesados y con la caché existente.
5. **Un archivo, un escritor.** Ningún archivo tiene dos corrientes que lo escriban. Solo Fable amplía una escritura.
6. **Evidencia o no pasó.** Ningún resultado se da por bueno sin log con exit code real.
7. **El resultado del libro no cambia salvo que el plan lo diga.** En tareas de rendimiento o arquitectura, el PDF,
   los bloques guardados y el reporte deben salir iguales que antes: el plan incluye un CA-n que lo demuestra
   (prueba que compara antes/después con el traductor falso).

---

## 2. Fase 0 — Clasificar y decidir (antes de cualquier plan)

1. **Clasifica** la tarea:
   - **modificación**: el contrato (API, esquema, firma del pipeline, formato de caché o de reporte) ya existe y
     solo cambia el comportamiento o el rendimiento;
   - **funcionalidad nueva**: contrato, esquema, servicio de compose, permiso o formato nuevos.
   Anota los dominios afectados de `DOMINIOS`.
2. **Mapa de impacto**: hasta **3** agentes `Explore` (`model: sonnet`) en paralelo (un solo mensaje), uno por dominio,
   en solo lectura.
   Cada uno devuelve, siempre con `archivo:línea`:
   - los símbolos (funciones, modelos, esquemas Pydantic, componentes, tablas) que cambian;
   - las validaciones existentes que bloquearían el cambio (esquemas de `backend/app/api/schemas.py`,
     `require_admin`/`require_user`, `verify_write`, CSP de `frontend/proxy.ts`, índices únicos);
   - las pruebas, snapshots y `SCRIPTS_GATE` afectados;
   - **qué endpoint consume cada pantalla afectada** (`frontend/lib/api/*` → `backend/app/api/routes_*`; el listado
     y el detalle son endpoints distintos);
   - **todos los llamadores** del código compartido: `run_pipeline`, `analyze`, `rebuild`, `validate` y
     `translate_segments` los usan el worker, la CLI, la recomposición, el Playground y el modo digitalizar.
3. **Decisiones del usuario, en una sola ronda** (`AskUserQuestion`, hasta 4 preguntas).
4. **Spike (solo si hay una incógnita técnica que cambia el diseño):** 1 agente Sonnet que trabaja **solo en el
   scratchpad**, sin tocar el repo ni instalar dependencias, y devuelve una **tabla de evidencia** (qué se probó,
   resultado, fuente) y **una recomendación**. Para medir rendimiento: sobre **copias** de la BD y de los PDFs, con
   el traductor falso; nunca sobre `data/`.

---

## 3. Fase 1 — Plan medible: `docs/flujo/<slug>/plan.md`

Frontmatter obligatorio:

```yaml
---
flujo: <slug>
tarea: "<texto original del usuario>"
fecha: <YYYY-MM-DD>
estado: borrador        # borrador | aprobado <ISO-8601 con zona> | cerrado <ISO-8601>
decisiones_usuario:
  - "<pregunta> → <respuesta>"
---
```

Secciones, en este orden:

1. **Objetivo y alcance** — qué entra y, explícitamente, **qué queda fuera**.
2. **Evidencia** — resumen del mapa de impacto y del spike, con `archivo:línea`. En tareas de rendimiento: la
   **línea base medida** (p. ej. `tiempos_por_etapa_s` del reporte) y la meta.
3. **Contrato exacto** (nadie lo cambia sin Fable):
   - endpoints: método, ruta, esquema de entrada con validaciones, `response_model`, errores con la forma existente
     (`app/auth/errors.py`), dependencia de rol, y si cambia algún snapshot;
   - esquema: modelos, migración Alembic nueva con `downgrade()` reversible, qué pasa con las filas existentes;
   - firmas Python completas (con tipos y valores por defecto) de las funciones del pipeline que cambian, y
     **tabla de llamadores** — worker, CLI, recomposición, Playground, digitalizar: cambia / no cambia / por qué;
   - formatos persistidos: claves de caché, `reporte-traduccion.json`, `Job.options`, `PlaygroundRun.state`;
     compatibilidad con lo ya guardado;
   - tipos TypeScript de `frontend/lib/api/*` que consume el front;
   - seguridad: roles, propietario del trabajo, CSP, orígenes, rutas de archivos.
   Con el contrato completo escrito, todas las corrientes pueden arrancar en paralelo desde el inicio.
4. **Corrientes** — tabla:

   | Corriente | Escritura exclusiva (rutas/globs) | Consume (símbolo ← corriente) | Verificación acotada |
   |---|---|---|---|
   | A-pipeline | `backend/app/pipeline/runner.py`, `backend/tests/test_pipeline.py` | — | `$DC run --rm backend-test python -m pytest -q tests/test_pipeline.py` |
   | B-worker | `backend/app/worker.py`, `backend/tests/test_worker_cancel.py` | `recompose_pages` ← A | `… pytest -q tests/test_worker_cancel.py` |

   Si dos corrientes necesitan el mismo archivo, se le asigna a **una**; la otra solo consume el símbolo.
   `backend/app/db/models.py` + su migración van siempre en la misma corriente.
5. **Verificación** — los gates de la sección 0.1 que aplican, con comando exacto.
6. **Criterios de aceptación CA-n** — cada uno con su forma de verificarlo (prueba concreta, gate, medición,
   revisión visual).
7. **Riesgos y rollback** — qué puede romperse (datos, libros ya traducidos, caché pagada, sesiones, trabajos en
   cola) y cómo se revierte (incluida la migración).

---

## 4. Fase 2 — Revisión del plan: `docs/flujo/<slug>/revision.md`

Fable revisa el plan **contra el código vivo** (abre los archivos), no contra la memoria ni la documentación.
Contenido:

1. **Hallazgos H-n** — `H-1: <archivo:línea> muestra X → ajuste aplicado al plan: Y`.
2. **Revisión por corriente** — ¿está completa?, riesgo (bajo/medio/alto), veredicto (lista / ajustar).
3. **Escritura disjunta verificada** — comprobación explícita de que ningún archivo tiene dos escritores.
4. **Diagrama de paralelismo** — qué corre a la vez y qué espera a qué (texto o mermaid).
5. **Checklist de diseño** — confirma: el contrato existe o tiene dueño; los límites sensibles (auth, propietario,
   datos en `data/`, caché) están cubiertos; el fallo/rollback está especificado; cada CA-n tiene verificación.
6. **Resultado de la ejecución** — vacía hasta el cierre.

Luego se presentan plan y revisión al usuario y se pide **aprobación con `AskUserQuestion`**
(opciones: "Aprobar y lanzar (Recomendado)", "Ajustar el plan", "Cancelar"). Al aprobar, se escribe en el frontmatter
`estado: aprobado <ISO-8601 con zona>`. **Un cambio material de diseño posterior vuelve a pedir aprobación.**
El silencio o el paso del tiempo nunca son aprobación.

---

## 5. Fase 3 — Implementación (corrientes Sonnet en paralelo)

Todas las corrientes se lanzan en **un solo mensaje** (varios `Agent` en la misma respuesta, `model: sonnet`).

### 5.1 Plantilla del encargo (cada corriente es autocontenida; el agente no ve la conversación)

```text
Eres la corriente <ID> del flujo <slug> en el repo traductor_libros. Trabajas en <dominio>.

LEE PRIMERO:
- docs/flujo/<slug>/plan.md — secciones 3 (contrato) y 4 (corrientes)
- docs/flujo/<slug>/revision.md — hallazgos H-<n>, H-<m>
- CLAUDE.md
- (solo frontend) frontend/AGENTS.md y la guía de frontend/node_modules/next/dist/docs/ que aplique; handoff/README.md si tocas estilos

OBJETIVO: <una frase>
PUNTOS DEL CONTRATO QUE TE TOCAN: <lista exacta: endpoint, esquema, firma, tabla>

ESCRITURA EXCLUSIVA (solo puedes crear/editar esto):
- <rutas/globs>
EN PARALELO: corriente <X> escribe <rutas>; corriente <Y> escribe <rutas>. No las toques.

REGLAS:
- No borres pruebas: pórtalas.
- Lo que esté fuera de tu escritura se reporta, no se resuelve.
- No modifiques los snapshots de backend/tests/snapshots, PROMPT_VERSION, los prompts ni el formato de las claves
  de caché, ni migraciones existentes, salvo que el contrato lo diga.
- El PDF, los bloques y el reporte que produce el pipeline no cambian salvo lo que diga el contrato.
- Si un fallo es de otra corriente, anótalo como dependencia; no lo arregles.
- No leas .env; no toques data/; no llames a DeepSeek (usa el traductor falso); no añadas dependencias.
- No ejecutes python, pytest, npm ni node en el host: solo en contenedor (comandos de abajo).
- No uses git para commitear. No reinicies ni reconstruyas el stack (nada de `docker compose up`/`restart`).

VERIFICACIÓN ACOTADA (solo tus archivos), desde la raíz del repo:
- DC="docker compose -f docker-compose.yml -f compose.dev.yml"
- <p. ej. $DC run --rm backend-test ruff check app tests>
- <p. ej. $DC run --rm backend-test python -m pytest -q tests/<tus pruebas>>
- <SCRIPTS_GATE que apliquen>

INFORME FINAL (en español):
1. Archivos creados/modificados.
2. Cumplimiento del contrato punto por punto (sí/no/desvío y por qué).
3. Pruebas añadidas o portadas.
4. Comandos ejecutados con exit code y totales (pasan/fallan/omitidas).
5. Dependencias o dudas para otras corrientes.
```

### 5.2 Mientras corren

- Fable **no implementa ni "ayuda"**; espera las notificaciones de finalización, sin consultar el estado en bucle.
- Si un informe revela un hueco del contrato o un fallo de otra corriente: se corrige con **`SendMessage` a la
  corriente dueña** (aunque ya haya terminado; retoma con su contexto). Alternativa: un agente Sonnet nuevo con
  escritura acotada. Si cambia el contrato, se actualiza `plan.md` primero.
- Antes de pasar a verificar:
  - `grep` de restos: los símbolos retirados deben dar **0** coincidencias;
  - Fable lee el **diff del cambio central** (`git diff -- <rutas>`);
  - se comprueba que ninguna corriente escribió fuera de su escritura (`git status` contra la tabla de corrientes).

---

## 6. Fase 4 — Verificación (solo cuando todas las corrientes terminaron)

1. **Verificadores Sonnet** (`model: sonnet`), uno por dominio (backend, frontend), que **solo ejecutan y reportan** (no editan nada).
   Nadie edita mientras corren los gates.
   - cada gate se corre como
     `LOG=.claude/runs/<slug>/<gate>-$(date -u +%Y%m%dT%H%M%SZ).log; <comando> > "$LOG" 2>&1; echo "exit=$?"`;
   - escriben `.claude/runs/<slug>/<dominio>-verdict.txt` cuya **última** línea es `VERDICT: PASS|FAIL|BLOCKED`;
   - reportan: exit code, duración, totales, omitidas, warnings y ruta de cada log. Totales desconocidos se dicen
     desconocidos; no se inventa cobertura.
   - **En serie**: primero backend, después frontend. `backend-test` y `frontend-test` comparten el Docker del
     equipo con el stack de producción (y quizá con una traducción en curso); en paralelo dan timeouts falsos.
2. **Estados válidos:** `PASS` (todo verde, pruebas descubiertas, escenarios requeridos ejecutados, sin ediciones
   durante la corrida), `FAIL`, `BLOCKED` (falta infraestructura o autorización — **nunca cuenta como PASS**),
   `NO_TESTS`, `INVALIDATED` (cambió el código después de la corrida).
3. **Fallos** — Fable distingue tres casos:
   - **fallo de implementación** → corrección por Sonnet (la corriente dueña vía `SendMessage`) y **nueva corrida**,
     que invalida la evidencia previa;
   - **prueba obsoleta** → se porta a la nueva forma (no se borra ni se salta). Un snapshot solo se regenera si el
     contrato aprobado cambia esa respuesta;
   - **entorno** → `BLOCKED`, se reporta.
   Un fallo inestable (flaky) solo se acepta si pasa al repetirlo, y queda anotado en la revisión.
4. **Revisión de seguridad DESPUÉS de los gates**, con una **instancia nueva** de `general-purpose` con `model: opus` (sección 6.1),
   cuando el cambio toca `backend/app/api/`, `backend/app/auth/`, `backend/app/storage/`, rutas de archivos en
   `data/`, `frontend/proxy.ts` (CSP), login/sesión del front, o los composes/Dockerfiles. Se lanza **sin nombre**
   y nunca es una corriente que implementó. Un cambio solo interno del pipeline, sin entradas nuevas, no la exige:
   se anota «no aplica» con el motivo.
5. **Deploy local** (solo con gates en PASS y sin VETO), siguiendo la skill `deploy` paso a paso:
   `active-jobs` antes de reiniciar el backend, copia previa si hay migración, reconstrucción de los servicios
   afectados y comprobación de que el cambio se sirve. Lo ejecuta la sesión raíz (es operación, no código). Si el
   deploy falla, **se para** y se reporta con las últimas líneas del log.

### 6.1 Encargo del auditor (`subagent_type: general-purpose`, `model: opus`)

```text
Eres auditor de seguridad independiente del flujo <slug> en traductor_libros. Solo lectura: no edites nada.
Requisitos: docs/flujo/<slug>/plan.md (contrato y riesgos).
Cambio: git diff -- <rutas de todas las corrientes>.
Evidencia de gates: .claude/runs/<slug>/*-verdict.txt y sus logs.
Revisa: OWASP/API Top 10; authn/authz y roles (require_admin / require_user); aislamiento entre usuarios (un user
solo ve sus trabajos: get_visible_job; ¿hay prueba negativa?); CSRF/Origin en escrituras (verify_write);
validación de entrada; rutas de archivos (nada fuera de data/uploads y data/outputs, sin path traversal);
subidas y claves S3; secretos y logs (la llave de DeepSeek nunca se expone); CORS y CSP; texto del libro tratado
como datos y no como instrucciones en los prompts; persistencia de datos sensibles.
No leas .env.
Devuelve hallazgos con archivo:línea y severidad, y termina con una línea exacta: VERDICT: PASS o VERDICT: VETO.
```

Un **VETO nunca se sobrescribe**: se corrige (Sonnet), se vuelven a correr los gates afectados y se pide otra revisión
con **otra instancia nueva**.

---

## 7. Fase 5 — Cierre

1. Completa `revision.md` → **Resultado de la ejecución**: tabla de gates (dominio, gate, veredicto, exit, totales,
   ruta del log), veredicto del auditor citado literal, evidencia del deploy, desvíos respecto al plan y
   **lecciones del flujo**. En tareas de rendimiento: la medición después, junto a la línea base.
2. Frontmatter de `plan.md`: `estado: cerrado <ISO-8601>` solo si todos los CA-n tienen evidencia y los gates
   requeridos están en PASS. Si algo quedó `BLOCKED` o «Pendiente de verificación manual», el estado lo dice.
3. **Informe al usuario**, breve y en español: qué se hizo, tabla de gates, veredicto de seguridad, desvíos,
   pendientes reales, si quedó desplegado y si quedó sin commit. Recordar recargar con Ctrl+Shift+R si cambió la UI.
4. **Revisión visual** cuando cambia lo que se pinta (UI o el PDF generado): la hace el usuario en
   `http://localhost:3100` (lo que exige sesión es «Pendiente de verificación manual»); se le dice qué mirar.
5. **Commit solo si el usuario lo pide**, con pathspec, mensaje en español `flujo <slug>: …`, con los pendientes
   declarados y la atribución que indique la sesión. Sin push.
6. **Memoria**: solo lo que sirva a sesiones futuras (una decisión o preferencia del usuario, una lección del
   flujo). El estado y los pendientes viven en `docs/flujo/<slug>/`, no en la memoria.

---

## 8. Lecciones incorporadas

Del proyecto de origen:
- El **spike de la fase 0** es la decisión de más valor cuando hay una incógnita técnica.
- La verificación acotada debe incluir los `SCRIPTS_GATE` y a quienes consumen el código compartido que cambia.
- Los contratos se rompen en el borde de la UI: hay que rastrear **qué endpoint usa cada pantalla**.
- Los helpers compartidos suelen asumir la forma vieja de los datos: se buscan en el mapa de impacto.
- Suites pesadas en el mismo Docker, en paralelo, generan timeouts falsos: van en serie.

De este proyecto:
- `run_pipeline` es compartido por la traducción, la recomposición de una página y el Playground: un cambio pensado
  para uno afecta a los tres. La tabla de llamadores del contrato no es opcional.
- La clave de caché depende del texto protegido, del glosario que aparece en el bloque, del modelo y de
  `PROMPT_VERSION`: cualquier cambio en protección, nombres o glosario cambia qué se vuelve a pagar.
- El stack que mira el usuario es un build de producción: nada «se ve» hasta el deploy, y reiniciar `worker` corta
  la traducción en curso.
- PyMuPDF no admite uso desde varios hilos: paralelizar el pipeline por hilos necesita un spike antes.

---

## 9. Resumen de una página

```
F0 Clasificar ── Explore Sonnet x≤3 (mapa de impacto + llamadores) ── AskUserQuestion (1 ronda) ── [spike Sonnet en scratchpad]
F1 plan.md ───── contrato exacto + corrientes con escritura exclusiva + CA-n + rollback          (escribe Fable)
F2 revision.md ─ H-n contra código vivo + escritura disjunta + diagrama ── AskUserQuestion (aprobación)
F3 Sonnet ║ Sonnet ║ Sonnet  (un mensaje, segundo plano) ── SendMessage para huecos ── grep restos + leer diff
F4 verificadores Sonnet en serie (backend-test → frontend-test; logs + VERDICT) ── fallos → corrección + nueva corrida
   ├─ auditor de seguridad NUEVO (Opus) después de gates (PASS/VETO; VETO nunca se sobrescribe)
   └─ deploy local con la skill deploy (active-jobs, copia si hay migración, comprobar que se sirve)
F5 revision.md §Resultado ── informe ── revisión visual del usuario ── commit solo si se pide
```
