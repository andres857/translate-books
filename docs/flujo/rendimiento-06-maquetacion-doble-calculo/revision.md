# Revisión · rendimiento-06

- H-1: el motor no usa `insert_htmlbox` (como suponía la ficha) sino `layout.try_layout` + `layout.render`; el doble
  cálculo viene de `PageJob.tight()` (en seco) y `PageJob.render()` (real).
- H-2: el 59 % del tiempo está en `layout.measure` → `text_length` carácter a carácter; cachear anchuras daría más,
  pero queda fuera de esta ficha (se anota como mejora futura).
- H-3: los 354 s de la línea base no se reproducen con el traductor falso (≈ 0,14 s por página con texto): la medición
  final se da en proporción.
- Paralelismo: una corriente; `rebuild.py` no lo toca ninguna otra ficha en curso. Sin auditor.

## Resultado de la ejecución

(pendiente)
