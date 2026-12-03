# Revisión · rendimiento-04

## 1. Hallazgos contra el código vivo

- H-1: el orden en que se añaden los nombres al `Protector` puede influir en la numeración de marcadores → el
  contrato fija «mismo orden» al guardar y al restaurar (dict/JSON conservan el orden de inserción).
- H-2: `worker.py` `process` trabaja con una copia `options = dict(job.options or {})` y la API reescribe
  `job.options` al pedir una recomposición partiendo del valor guardado → `detected_names` se conserva si se asigna
  sobre `job.options` actual, no sobre la copia local antigua.
- H-3: `prepare_glossary` (modo preparar) ya guarda el glosario pronto con `save_auto` + commit: mismo patrón.
- H-4: con `provider == "fake"` no hay detección ni descubrimiento: los ganchos no se invocan.
- H-5: depende de las fichas 02 (try/finally de la caché en `process`) y 03 (llamadas en `runner.py`): se lanza
  cuando ambas corrientes han terminado.

## 2. Revisión por corriente

A-pipeline: completa; riesgo medio (commits intermedios con el trabajo en curso; cubierto por CA-4 y CA-7); lista.

## 3. Escritura disjunta

Una corriente; `runner.py` y `worker.py` libres cuando terminen 02 y 03.

## 4. Paralelismo

(02 ∥ 03) → 04 → punto de control 1 (suite completa, deploy). Sin auditor (cambio interno; no expone datos nuevos).

## 5. Checklist de diseño

Contrato con dueño · datos: solo añade una clave JSON interna · rollback por revert · CA con prueba.

## 6. Resultado de la ejecución

(pendiente)

## Anexo (H-6, incorporado al contrato)

- H-6: `glossary_service.effective_glossary` deduce `has_auto` de que exista alguna entrada automática del libro. Si
  el descubrimiento devuelve **cero** términos, al reanudar se repetiría. → `on_glossary` del worker guarda además
  `job.options["glossary_discovered"] = True` (misma asignación de dict nuevo que `detected_names`), y `process`
  calcula `discover_glossary = rs.provider != "fake" and not has_auto and not options.get("glossary_discovered")`.
  Clave interna, no expuesta en la API. Prueba: descubrimiento vacío + reanudación ⇒ `extract_glossary` no se repite.
