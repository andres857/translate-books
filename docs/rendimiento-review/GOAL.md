Cierra las 12 fichas de docs/rendimiento-review/ (README.md = índice, orden y comprobaciones comunes) usando la skill flujo (.claude/skills/flujo/SKILL.md): tú solo escribes planes, orquestas y verificas; el código y las pruebas los escriben agentes Sonnet.

ORDEN: antes de nada, un commit «rendimiento: fichas y skill flujo» con docs/rendimiento-review/, .claude/skills/flujo/ y .gitignore. Luego de la 01 a la 12, de una en una (comparten archivos).

POR CADA FICHA NN:
1. Lee NN-*.md y NN-*.aceptacion.md. Ejecuta el flujo con slug rendimiento-NN-<slug>: mapa de impacto, docs/flujo/<slug>/plan.md (contrato exacto, corrientes, CA-n = las casillas de la ficha) y revision.md contra el código vivo. Si el código contradice la ficha, manda el código: hallazgo H-n y ajuste del plan sin cambiar el objetivo.
2. Aprobación: ya la doy aquí. No uses AskUserQuestion; en cada decisión elige la opción recomendada de la ficha (o la más simple y segura) y anótala en revision.md.
3. Fichas con spike (02, 06, 09): mide primero en el scratchpad, sobre copias y con el traductor falso. Si no hay problema o no hay ganancia, cierra como «no procede» con la tabla de evidencia, sin tocar código.
4. Implementación por corrientes Sonnet; verificación con los gates en contenedor (backend antes que frontend, nunca a la vez); auditor de seguridad nuevo cuando lo exija la skill o la ficha (08, 10, 12). Un VETO o un FAIL se corrige y se repite: nunca se da por bueno.
5. Marca cada casilla [x] solo con evidencia y una línea indentada «  - Verificado: …». Lo que exige sesión en la web: [ ] con «  - Pendiente de verificación manual: …».
6. Deploy con la skill deploy. Con trabajos activos (active-jobs) no reinicies api/worker: anota el deploy pendiente, sigue y despliega cuando quede libre.
7. Commit por ficha (autorizado, sin push): git add -- <rutas> con pathspec, mensaje «rendimiento #NN: …» con la atribución de la sesión. Después «Estado: resuelto · commit(s) hash» en la ficha y su fila del README.

LÍMITES (no negociables):
- El PDF traducido, los bloques guardados, el reporte y lo que ve el usuario no cambian salvo lo que la ficha diga.
- Nunca borres ni sobrescribas data/app.db, data/outputs ni data/uploads. Mediciones y migraciones de prueba, solo sobre copias. Antes de la migración de la 12: docker compose run --rm backup python -m app.cli backup once.
- No gastes DeepSeek (traductor falso); no cambies PROMPT_VERSION, los prompts, el formato de las claves de caché ni los ajustes de Configuración.
- Nada de python/npm en el host; no leas .env; no añadas dependencias; no uses cuentas de la web; no modifiques snapshots ni borres pruebas (se portan).

SI ALGO SE ATASCA: tras 3 intentos fallidos de corregir una ficha, márcala «bloqueado» con el motivo y la evidencia, deja el árbol sin código a medias (lo revierte el agente que lo escribió, sin git destructivo) y pasa a la siguiente que no dependa de ella. Dependencias: 03→05; 02→12; el resto son independientes. Detente solo si seguir implicaría perder datos.

TERMINADO CUANDO:
- las 12 filas del README están en «resuelto», «no procede» o «bloqueado», cada una con evidencia en su ficha;
- la corrida final completa está en verde: $DC run --rm backend-test y $DC run --rm frontend-test (DC="docker compose -f docker-compose.yml -f compose.dev.yml");
- el stack de producción está desplegado y sano: docker compose ps, /api/health → {"ok":true}, localhost:3100/login → 200, y data/app.db conserva sus filas en pages, segments, glossary_entries y translation_cache;
- git status limpio y sin push;
- la sección «Resultado» del README tiene: tabla antes/después por etapa (medida sobre una copia con el traductor falso), fichas «no procede» o «bloqueado» y la lista de verificaciones manuales pendientes.

Informe final (máx. 20 líneas): cambios por ficha, hashes, mediciones, bloqueos y qué debo comprobar yo.
