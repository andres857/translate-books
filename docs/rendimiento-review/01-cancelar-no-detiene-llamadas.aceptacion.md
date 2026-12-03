# 01 · Verificación: Cancelar durante la traducción no detiene las llamadas ya encoladas

Ficha: [01-cancelar-no-detiene-llamadas.md](01-cancelar-no-detiene-llamadas.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Prueba nueva: `translate_segments` con un traductor falso que cuenta llamadas y tarda ~50 ms, 30 lotes,
  `concurrency=2` y `should_stop` que pasa a verdadero tras el primer lote → se lanza/propaga la cancelación y el
  total de llamadas iniciadas es ≤ 1 + 2×`concurrency` (antes del cambio: 30).
- [ ] Prueba nueva: un `FatalAPIError` en el primer lote corta igual (no se inician los lotes restantes) y la
  excepción llega al llamador.
- [ ] El mismo comportamiento está cubierto en `shorten_segments`, `discover_glossary` y `correct_segments` (prueba
  por cada uno o una prueba del helper común más la comprobación de que los cuatro lo usan: `grep` sin
  `with ThreadPoolExecutor` en esos cuatro puntos).
- [ ] Sin cancelación, el resultado no cambia: las pruebas existentes de `test_translate.py`, `test_pipeline.py`,
  `test_glossary.py`, `test_digitize.py` y `test_worker_cancel.py` pasan sin modificarse.
- [ ] La caché sigue usándose solo desde el hilo principal (revisión del diff; anotada en `revision.md`).

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde, según el [README](README.md#comprobaciones-comunes-todas-las-fichas).
- [ ] Datos intactos y sin llamadas a DeepSeek.
- [ ] Desplegado con la skill `deploy`; stack sano.
- [ ] Regresión con sesión: cancelar un libro en traducción lo deja «cancelado» en segundos y se puede reanudar.
