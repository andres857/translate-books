# 04 · Reanudar repite nombres y glosario y puede no aprovechar la caché

- **Severidad:** Alto (costo de API)
- **Categoría:** Pipeline · reanudación
- **Estado:** resuelto · commit(s) `29cf201`
- **Ubicación:** `backend/app/pipeline/runner.py:243-253` (nombres propios), `:259-269` (glosario),
  `backend/app/worker.py:149-172` (`process`: `effective_glossary`, `run_pipeline`, `save_auto` al final),
  `backend/app/pipeline/translate.py:554-558` (`cache_key`)
- **Verificación:** [04-reanudar-repite-nombres-glosario.aceptacion.md](04-reanudar-repite-nombres-glosario.aceptacion.md)

## Problema

Al empezar un libro el modelo detecta los **nombres propios** (se protegen con marcadores) y descubre el
**glosario**. Ambos resultados solo se guardan al terminar: los nombres en el reporte y el glosario con `save_auto`
después de `run_pipeline`. Si el trabajo falla, se cancela o el worker se reinicia a mitad de la traducción:

- se repite el descubrimiento del glosario (148 s y llamadas con razonamiento alto);
- se repite la detección de nombres, que no es determinista (temperatura 0,3);
- si la lista de nombres o el glosario salen distintos, cambia el texto protegido o las entradas que entran en
  `cache_key`, y los bloques ya traducidos **no aciertan la caché**: se vuelven a pagar.

El comentario de `recover_orphans` («la caché evita repetir costos») solo se cumple si ambos salen idénticos.

## Plan de corrección

1. `run_pipeline` acepta dos ganchos opcionales y un dato de entrada:
   - `known_names: dict[str, str] | None` — si llega, **no** se llama a `collect_proper_names`; se protegen esos;
   - `on_names(names: dict[str, str])` — se invoca con los nombres recién detectados (término → categoría);
   - `on_glossary(domain: str, proposals: list[GlossaryProposal])` — se invoca al terminar el descubrimiento.
2. El worker (`process`):
   - guarda los nombres en `job.options["detected_names"]` y hace commit en `on_names`; al reanudar los pasa como
     `known_names`;
   - en `on_glossary` llama a `save_auto` y hace commit; al reanudar `effective_glossary` ya devuelve
     `has_auto=True` y no se redescubre. El `save_auto` del final se elimina o queda como no-op.
3. La recomposición no cambia (sigue leyendo los términos del reporte).

## Contrato

- En una ejecución sin interrupciones: mismos términos protegidos, mismo glosario, mismo reporte y mismas claves de
  caché que hoy.
- `job.options["detected_names"]` es interno: no se expone en `job_status` ni en los snapshots de la API.
- Los nombres detectados **no** se guardan en la tabla `protected_terms` (aparecerían en la pantalla Términos, lo
  que cambiaría lo que ve el usuario).

## Riesgos

- `job.options` es JSON: asignar un dict **nuevo** para que SQLAlchemy detecte el cambio; no pisar `recompose` ni
  `recompose_error`.
- `on_glossary` hace commit con la sesión del trabajo mientras este sigue `running`: usar el mismo patrón que
  `progress` (no cerrar el trabajo) y respetar `close_job`.
- Libro «preparado» para el Playground: ya guarda el glosario pronto (`prepare_glossary`); no cambia.
- Un glosario guardado pronto y luego cancelado queda guardado: es lo deseado (se revisa en Términos).
