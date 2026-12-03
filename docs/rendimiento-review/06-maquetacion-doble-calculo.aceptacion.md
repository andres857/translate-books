# 06 · Verificación: La maquetación calcula cada bloque dos veces

Ficha: [06-maquetacion-doble-calculo.md](06-maquetacion-doble-calculo.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Tabla del spike anotada en la ficha: reparto del tiempo de `rebuild` por función sobre una copia de un libro
  real (traductor falso), con el método y la cifra total.
- [ ] Decisión anotada: mejora(s) elegida(s) con su ahorro estimado, o `no procede` si ninguna llega al 15 % sin riesgo.

Si se implementa:

- [ ] Prueba nueva de identidad: para el PDF de muestra y los PDFs sintéticos de `test_corrections.py`, el PDF
  generado antes y después del cambio tiene el mismo texto por página, las mismas cajas de bloques de texto
  (tolerancia 0,01 pt) y el mismo render a 72 dpi (0 píxeles distintos).
- [ ] Prueba nueva: mismos `fit_scale`, `issues`, `needs_review` y `review_reasons` que antes, incluida una página
  con un bloque que no cabe (se acorta) y otra con texto rotado o curvo.
- [ ] Prueba nueva: en una página donde nada se acorta, el cálculo de maquetación de cada bloque se ejecuta 1 vez
  (contador sobre `layout.try_layout` o equivalente: no más que en la pasada en seco).
- [ ] Medición después, anotada junto a la del spike: `rebuild` sobre la misma copia, con ahorro ≥ 15 %.
- [ ] `test_layout.py`, `test_corrections.py` y `test_pipeline.py` pasan sin modificarse.

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Datos intactos y sin llamadas a DeepSeek.
- [ ] Desplegado con la skill `deploy` (si hubo cambio de código); stack sano.
- [ ] Regresión con sesión: revisar en el comparador 3 páginas de un libro ya traducido tras recomponerlas (títulos,
  texto con íconos, una página con texto reducido).
