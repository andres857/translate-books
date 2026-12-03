# 07 · La validación vuelve a renderizar la página por cada gráfico perdido

- **Severidad:** Bajo
- **Categoría:** Pipeline · CPU
- **Estado:** resuelto · commit(s) `0959720`
- **Ubicación:** `backend/app/pipeline/validate.py:45-68` (`_lost_drawings`), `:71-79` (`_without_text`),
  `:82-92` (`_graphics_differ`), `:146-147` (`rawdict` por página)
- **Verificación:** [07-validacion-render-repetido.aceptacion.md](07-validacion-render-repetido.aceptacion.md)

## Problema

Cuando una página pierde elementos vectoriales, `_lost_drawings` llama a `_graphics_differ` **por cada** rectángulo
candidato, y cada llamada copia las dos páginas a documentos nuevos, les quita el texto y las renderiza a 100 dpi
(`_without_text` ×2). Una página con 30 vectores candidatos se renderiza 60 veces. Además `pa.get_drawings()` se
calcula dos veces en `_lost_drawings`.

Hoy la validación son 13 s de 24 min: el impacto es pequeño salvo en libros con muchas infografías.

## Plan de corrección

1. En `_lost_drawings`, renderizar las dos páginas sin texto **una sola vez** (de forma perezosa: solo si hay
   candidatos) y pasar las imágenes a `_graphics_differ`, que solo recorta y compara.
2. Reutilizar la lista de `pa.get_drawings()` y `pb.get_drawings()` dentro de `_lost_drawings`.
3. Mantener el comportamiento ante error de `_without_text` (devolver «difiere» = `True`).

## Contrato

- `validate` devuelve exactamente lo mismo (mismas validaciones, mismos avisos por página).
- Firma de `validate` sin cambios (el parámetro `only_pages` lo añade la ficha 03, si ya está aplicada se respeta).

## Riesgos

- Mínimos. Prueba existente: `test_corrections.py::test_lost_vector_is_flagged_only_when_visible`.
