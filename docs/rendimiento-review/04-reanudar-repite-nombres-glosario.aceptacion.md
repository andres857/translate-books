# 04 · Verificación: Reanudar repite nombres y glosario y puede no aprovechar la caché

Ficha: [04-reanudar-repite-nombres-glosario.md](04-reanudar-repite-nombres-glosario.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Prueba nueva (traductor de prueba que cuenta llamadas y devuelve nombres **distintos** en cada llamada a
  `extract_names`): un trabajo que falla a mitad de la traducción y se reanuda llama a `extract_names` 1 vez en
  total y a `extract_glossary` solo en la primera pasada.
- [ ] En esa misma prueba, al reanudar, los bloques traducidos antes del fallo salen de la caché
  (`estadisticas.desde_cache` = bloques ya traducidos; llamadas a `translate_batch` solo para los restantes).
- [ ] Prueba nueva: tras `on_names`, `job.options["detected_names"]` está confirmado en la BD aunque el trabajo
  falle después; `recompose` y `recompose_error` de `options` se conservan.
- [ ] Prueba nueva: tras `on_glossary`, las entradas automáticas y `Document.domain` están en la BD antes de que
  empiece la traducción, y el trabajo sigue `running`.
- [ ] Ejecución sin interrupciones: `terminos_protegidos`, `terminos_protegidos_categorias`, `glosario_descubierto`
  y `especialidad` del reporte, y las claves de `translation_cache`, son iguales a los del código anterior para la
  misma entrada.
- [ ] `detected_names` no aparece en ninguna respuesta de la API: `test_response_snapshots.py` pasa sin regenerar
  snapshots; no hay filas nuevas en `protected_terms`.
- [ ] Cancelación: `test_worker_cancel.py` pasa sin modificarse (un trabajo cancelado no vuelve a `done`/`failed`
  por los commits intermedios).

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Datos intactos y sin llamadas a DeepSeek.
- [ ] Desplegado con la skill `deploy`; stack sano.
