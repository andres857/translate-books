# Revisión de rendimiento y arquitectura (diciembre 2026)

Revisión de `backend/` y `frontend/` sin cambios de código, buscando trabajo repetido, cuellos de botella y fallos de
arquitectura al procesar libros. Cada problema tiene su ficha (`NN-slug.md`: problema, evidencia, plan de corrección
y contrato) y su archivo de verificación (`NN-slug.aceptacion.md`: casillas con resultados comprobables). Las
casillas empiezan vacías (`- [ ]`) y se marcan (`- [x]`) con una línea indentada «  - Verificado: …».

**Regla de toda la revisión:** el funcionamiento actual es el esperado. El PDF traducido, los bloques guardados, el
reporte y lo que ve el usuario no cambian, salvo lo que una ficha diga expresamente. Solo cambian tiempo, costo y
robustez.

## Línea base (2 de diciembre de 2026)

Reporte real `data/outputs/job_2/reporte-traduccion.json` (libro de 610 páginas, 6629 bloques, 647 llamadas a la
API, concurrencia 10), `tiempos_por_etapa_s`:

| Etapa | Segundos | Naturaleza |
|---|---|---|
| analyze | 93,5 | CPU, página a página (incluye el modelo de layout de PyMuPDF) |
| ocr | 1,9 | Tesseract |
| protect | 3,8 | 1 llamada a la API (nombres propios) |
| glossary | 148,0 | API con razonamiento alto |
| translate | 851,4 | espera de API |
| rebuild | 354,1 | CPU, página a página |
| validate | 13,0 | CPU |

Total ≈ 24 min. Un solo proceso `worker` atiende libros, recomposiciones y Playground, de uno en uno.

## Problemas (numerados en el orden de ejecución recomendado)

| # | Severidad | Problema | Verificación | Estado |
|---|---|---|---|---|
| 01 | Alto | [Cancelar durante la traducción no detiene las llamadas ya encoladas](01-cancelar-no-detiene-llamadas.md) | [criterios](01-cancelar-no-detiene-llamadas.aceptacion.md) | resuelto · `b6f246d` |
| 02 | Medio | [La caché de traducciones hace un commit por bloque](02-cache-commit-por-bloque.md) | [criterios](02-cache-commit-por-bloque.aceptacion.md) | resuelto · `266982f` |
| 03 | Alto | [Recomponer una página reprocesa el libro entero](03-recomponer-reprocesa-libro.md) | [criterios](03-recomponer-reprocesa-libro.aceptacion.md) | resuelto · `2b9341f` |
| 04 | Alto | [Reanudar repite nombres y glosario y puede no aprovechar la caché](04-reanudar-repite-nombres-glosario.md) | [criterios](04-reanudar-repite-nombres-glosario.aceptacion.md) | resuelto · `29cf201` |
| 05 | Medio | [El análisis del PDF nunca se guarda y se repite](05-analisis-no-se-guarda.md) | [criterios](05-analisis-no-se-guarda.aceptacion.md) | resuelto · `5df1839` |
| 06 | Medio | [La maquetación calcula cada bloque dos veces](06-maquetacion-doble-calculo.md) | [criterios](06-maquetacion-doble-calculo.aceptacion.md) | resuelto · `aeb28cd` |
| 07 | Bajo | [La validación vuelve a renderizar la página por cada gráfico perdido](07-validacion-render-repetido.md) | [criterios](07-validacion-render-repetido.aceptacion.md) | resuelto · `0959720` |
| 08 | Medio | [La vista previa renderiza en cada petición, sin caché HTTP](08-vista-previa-sin-cache.md) | [criterios](08-vista-previa-sin-cache.aceptacion.md) | resuelto · `fe98a85` |
| 09 | Medio | [PyMuPDF se usa desde varios hilos en la API](09-pymupdf-en-hilos-api.md) | [criterios](09-pymupdf-en-hilos-api.aceptacion.md) | resuelto · `e6552a2` |
| 10 | Bajo | [Las subidas cargan el PDF entero en memoria varias veces](10-subidas-en-memoria.md) | [criterios](10-subidas-en-memoria.aceptacion.md) | resuelto · `17f6dbe` |
| 11 | Bajo | [El resumen del admin se recalcula cada 2,5 s mientras el libro se procesa](11-resumen-admin-relee.md) | [criterios](11-resumen-admin-relee.aceptacion.md) | resuelto · `84f547f` |
| 12 | Alto | [Un solo worker y una sola cola: un libro largo bloquea todo](12-un-solo-worker.md) | [criterios](12-un-solo-worker.aceptacion.md) | pendiente |

Estados: `pendiente` · `resuelto · commit(s)` · `no procede` (el spike demostró que no hay problema o no hay ganancia;
con la evidencia en la ficha) · `bloqueado` (con el motivo).

## Por qué este orden

- 01 y 02 son pequeños y acotados a `translate.py` / `db/`; dejan la base lista para lo demás.
- 03, 04 y 05 tocan `runner.py` y `worker.py`: van **en serie**, nunca en paralelo entre sí.
- 06 empieza con una medición (spike); puede cerrarse como `no procede`.
- 07–11 son independientes del pipeline principal.
- 12 es la única con migración y cambio en el compose: va la última, con copia previa de la BD.

Las fichas se ejecutan **de una en una** (comparten archivos); el paralelismo es **dentro** de cada ficha, entre
corrientes con escritura disjunta, según la skill [`flujo`](../../.claude/skills/flujo/SKILL.md).

## Cómo se ejecuta cada ficha

Con la skill `flujo` (Fable orquesta y escribe `docs/flujo/rendimiento-NN-<slug>/plan.md` y `revision.md`; agentes
Sonnet escriben código y pruebas). La ficha es el encargo y la decisión de diseño ya tomada: el plan del flujo la
concreta contra el código vivo (firmas exactas, corrientes, escritura exclusiva). Si el código vivo contradice la
ficha, manda el código: se anota como hallazgo `H-n` y se ajusta el plan sin cambiar el objetivo.

## Comprobaciones comunes (todas las fichas)

`DC="docker compose -f docker-compose.yml -f compose.dev.yml"`

- Backend, si se tocó: `$DC run --rm backend-test ruff check app tests` limpio y
  `$DC run --rm backend-test python -m pytest -q -m "not slow and not s3"` en verde, sin menos pruebas que antes.
- Frontend, si se tocó: `$DC run --rm frontend-test` (tsc, lint, vitest, build, `check.mjs`) en verde.
- `docker compose config -q` y `$DC config -q` sin errores, si se tocó un compose o un Dockerfile.
- Datos intactos: `data/app.db` conserva las mismas filas en `pages`, `segments`, `glossary_entries` y
  `translation_cache` (lectura `mode=ro`), y los archivos de `data/outputs` no cambian salvo que la ficha lo diga.
- Ninguna prueba ni comprobación llama a DeepSeek (traductor falso); `PROMPT_VERSION`, los prompts y el formato de
  `cache_key` no cambian.
- Desplegado con la skill `deploy` (con `active-jobs` vacío): `docker compose ps` sano,
  `curl -fsS localhost:8000/api/health` → `{"ok":true}`, `http://localhost:3100/login` → 200.
- Lo que solo se ve con sesión: «Pendiente de verificación manual: …» (no hay cuentas QA autorizadas).

## Resultado

(Se completa al cerrar: tabla antes/después por etapa, fichas `no procede`, pendientes de verificación manual.)
