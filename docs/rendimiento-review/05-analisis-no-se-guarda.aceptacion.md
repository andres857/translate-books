# 05 · Verificación: El análisis del PDF nunca se guarda y se repite

Ficha: [05-analisis-no-se-guarda.md](05-analisis-no-se-guarda.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Prueba nueva de ida y vuelta: `load(save(pages))` devuelve `PageInfo`/`Segment`/`Style` iguales campo a campo
  al resultado de `analyze` (comparación con `dataclasses.asdict` y de tipos: las tuplas siguen siendo tuplas),
  incluyendo una página con texto rotado, una con texto curvo y una con bloques de OCR.
- [ ] Prueba nueva: la segunda ejecución de `prepare_book`/`run_pipeline` sobre el mismo PDF no llama a `analyze`
  (contador con `monkeypatch`) y produce el mismo resultado (bloques, PDF y reporte, salvo `tiempos_por_etapa_s`).
- [ ] Prueba nueva: preparar un libro para el Playground y después traducirlo analiza una sola vez.
- [ ] Prueba nueva: si cambia el `fingerprint` (se simula alterando una de sus entradas), la caché anterior se
  ignora y se recalcula.
- [ ] Prueba nueva: un archivo de caché corrupto o ilegible no rompe el trabajo (se recalcula y se registra un aviso).
- [ ] Prueba nueva: con `only_pages` no se lee ni se escribe la caché.
- [ ] La caché se escribe antes de traducir: los bloques guardados no contienen `translation`, `protected` ni
  `fit_scale`.
- [ ] Borrar el libro elimina también el archivo de caché (prueba o comprobación de `delete_job`).
- [ ] Medición anotada en la ficha: etapa `analyze` en la primera y en la segunda pasada sobre una copia de un
  libro real, con el traductor falso.
- [ ] Pruebas existentes (`test_pipeline.py`, `test_corrections.py`, `test_playground_compose.py`) sin modificar.

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Datos intactos: en `data/uploads` solo aparecen archivos `analysis-*.json.gz` nuevos; nada se borra.
- [ ] Desplegado con la skill `deploy`; stack sano.
