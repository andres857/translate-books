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
| 12 | Alto | [Un solo worker y una sola cola: un libro largo bloquea todo](12-un-solo-worker.md) | [criterios](12-un-solo-worker.aceptacion.md) | resuelto · `8430f63` |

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

## Resultado (cierre: 2 de diciembre de 2026)

Las 12 fichas están **resueltas** (ninguna `no procede` ni `bloqueado`). Los tres spikes (02, 06, 09) concluyeron
«aplicar». Corrida final: backend `306 passed, 1 skipped, 5 deselected` y ruff limpio; frontend tsc, lint, 28 pruebas,
build y `check.mjs` con 0 problemas (`.claude/runs/final/`). Desplegado: `api` y `frontend` healthy, `worker` (carril
largo) y `worker-fast` (carril corto) arriba, `/api/health` → `{"ok":true}`, `/login` → 200. `data/app.db` conserva
sus filas (pages 1674, segments 14428, glossary 350, translation_cache 6972, jobs 5); copia previa a la migración en
`data/backups/app-2026-12-03.db` (`integrity_check` ok).

### Antes / después por etapa

Medido sobre una **copia** recortada a 150 páginas de un libro real escaneado (677 bloques), en contenedor sin red,
con el traductor falso; «antes» = código de `b190fbb`, «después» = `HEAD`. Una sola repetición por versión y con la
máquina cargada por otras pruebas: las cifras de la 1.ª pasada tienen mucho ruido.

| Etapa (s) | Antes, 1.ª pasada | Antes, 2.ª pasada | Después, 1.ª pasada | Después, 2.ª pasada (mismo PDF) |
|---|---|---|---|---|
| analyze | 8,6 | 10,3 | 5,9 | **0,0** |
| ocr | 829,1 | 713,8 | 185,8 | **0,0** |
| protect | 0,0 | 0,0 | 0,0 | 0,0 |
| translate | 0,0 | 0,0 | 0,0 | 0,0 |
| rebuild | 16,5 | 14,7 | 12,0 | 14,6 |
| validate | 0,9 | 0,8 | 1,1 | 1,0 |
| **total** | **855,3** | **739,7** | **205,0** | **15,7** |

| Otra medida | Antes | Después |
|---|---|---|
| Recomponer una página (`recompose_page`, página 61) | 7,54 s | **0,69 s** |
| Guardar 5000 traducciones en la caché SQLite | 12,67 s · 5000 commits | **0,41 s · 125 commits** |
| Memoria extra del servidor al subir un PDF de 100 MB (pico de RSS) | +104 MB | **+6–7 MB** |
| Vista previa mientras la API genera un EPUB (libro de 40 páginas; en reposo ≈ 20 ms) | 103–162 ms | 81–143 ms (dentro del ruido) |
| PDF traducido (150 páginas: texto y render a 72 dpi) | — | **idéntico, 0 páginas distintas** |

Cómo leerlo:

- **Segura y grande:** la segunda vez que se procesa el mismo PDF (preparar → traducir, reanudar, retraducir) ya no se
  repite el análisis ni el OCR (ficha 05): de ≈ 12 min a 0 en esta muestra. Recomponer una página es ≈ 10× más rápido
  (ficha 03) y la caché escribe ≈ 30× más rápido con 40× menos commits (ficha 02).
- **No atribuible al código:** la bajada del OCR en la 1.ª pasada (829 → 186 s). Ninguna ficha cambia el OCR; es carga
  de la máquina durante la medición. No debe contarse como mejora.
- **Sin cambio apreciable en esta muestra:** `rebuild` y `validate`. El spike de la ficha 06 midió ≈ 25–30 % menos en la
  maquetación de un libro con texto nativo (la mitad de cálculos de `try_layout`); en un libro escaneado con pocos
  bloques por página la diferencia queda dentro del ruido.
- **No se ve con el traductor falso** (son ahorros de API o de espera, cubiertos por pruebas): 01 (cancelar deja de
  pagar los lotes encolados), 04 (reanudar no repite nombres ni glosario y la caché acierta), 08 (vistas previas
  repetidas → 304), 11 (el admin sondea el estado ligero), 12 (una corrección o una evaluación ya no espera al libro largo).

### Fichas «no procede» o «bloqueado»

- **No procede:** ninguna. Los tres spikes (02, 06 y 09) concluyeron «aplicar», con su tabla de evidencia en
  `docs/flujo/rendimiento-NN-*/plan.md`.
- **Bloqueado:** ninguna ficha. Único elemento bloqueado dentro de una ficha resuelta: las pruebas con marcador `s3`
  de la 10 (ver «Sin medir o sin ejecutar»); su casilla admite expresamente «`BLOCKED` declarado».

### Decisiones que se apartan de la ficha (detalle en `docs/flujo/rendimiento-NN-*/revision.md`)

- 02: `synchronous` se queda en FULL (pasarlo a NORMAL solo ahorraba 0,15 s).
- 03: no se implementó la recomposición de varias páginas a la vez: la API solo admite una página por petición.
- 09: el cerrojo cubre la generación completa del EPUB cuando la hace la API (lo normal es que la haga el worker).
- 12: umbral de latido caducado 300 s (no 90) para que una suspensión del equipo no le quite el trabajo a un worker
  vivo; una réplica por carril (`--scale` con `WORKER_ID` fijo no está soportado).

### Sin medir o sin ejecutar

- 09: la espera de una vista previa durante un EPUB **largo** (varios segundos) no se midió; con un EPUB de 0,15 s no se aprecia.
- 10: pruebas con marcador `s3`: `BLOCKED` a propósito. El contenedor de pruebas no tiene red, y ejecutarlas contra el
  SeaweedFS local reescribiría la configuración CORS del bucket real (`ensure_bucket`), lo que podría afectar a las
  subidas desde el navegador. `download_to` del adaptador S3 queda cubierto solo por revisión de código y auditoría.
- Prueba inestable preexistente: `test_admin.py::test_delete_job_queries_do_not_grow_with_glossary_or_attempts`
  (falló una vez en la ficha 01 y pasa al repetir; no falló en las corridas finales).

### Pendiente de verificación manual (requiere iniciar sesión en http://localhost:3100)

1. **01:** cancelar un libro mientras traduce → «cancelado» en pocos segundos; «Reanudar» continúa.
2. **03:** corregir un bloque y recomponer esa página → en el comparador cambia solo esa página.
3. **06:** recomponer 3 páginas (un título, una con íconos, una con texto reducido) → se ven igual que antes.
4. **08:** en el comparador, pestaña Red: la segunda visita a una página da 304; tras recomponer, la imagen nueva
   aparece sin recargar.
5. **10:** subir un PDF → se crea el trabajo y empieza a procesarse.
6. **11:** como admin, en la revisión de un libro en proceso el progreso y la etapa avanzan y, al terminar, aparecen
   páginas y totales sin recargar.
7. **12:** con un libro traduciéndose, recomponer una página de otro libro ya traducido → termina sin esperar;
   cancelar y reanudar el libro largo funciona.
