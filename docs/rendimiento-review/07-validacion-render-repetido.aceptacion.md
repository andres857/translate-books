# 07 · Verificación: La validación vuelve a renderizar la página por cada gráfico perdido

Ficha: [07-validacion-render-repetido.md](07-validacion-render-repetido.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Prueba nueva: en una página sintética con varios vectores perdidos (≥ 5 candidatos), `_without_text` se
  invoca como mucho 2 veces (una por página), no 2 por candidato.
- [ ] Prueba nueva: en una página sin vectores perdidos, `_without_text` no se invoca.
- [ ] El resultado no cambia: `test_corrections.py::test_lost_vector_is_flagged_only_when_visible` y
  `test_pipeline.py::test_full_pipeline_preserves_layout` pasan sin modificarse; el reporte del PDF de muestra tiene
  las mismas `validaciones`, `paginas_correctas` y `paginas_para_revision` que antes.
- [ ] Si `_without_text` falla, la página se sigue marcando como hoy (prueba con `monkeypatch` que lanza).

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Datos intactos y sin llamadas a DeepSeek.
- [ ] Desplegado con la skill `deploy`; stack sano.
