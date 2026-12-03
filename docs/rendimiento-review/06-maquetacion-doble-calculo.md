# 06 · La maquetación calcula cada bloque dos veces

- **Severidad:** Medio
- **Categoría:** Pipeline · CPU
- **Estado:** resuelto · commit(s) `aeb28cd`
- **Ubicación:** `backend/app/pipeline/rebuild.py:342-377` (`PageJob.tight` y `render`), `:479-521`
  (`prepare_page`), `:380-446` (`_redaction_rects`, `_raw_chars`, `_kept_chars_at_risk`), `:524-553` (`rebuild`),
  `backend/app/pipeline/layout.py`
- **Verificación:** [06-maquetacion-doble-calculo.aceptacion.md](06-maquetacion-doble-calculo.aceptacion.md)

## Problema (hipótesis: hay que medirla)

`rebuild` tarda 354 s en 610 páginas (0,58 s/página), en serie y con CPU. Por lectura del código:

- cada bloque se maqueta **dos veces**: `job.tight()` ejecuta `_run(dry=True)` para detectar lo que no cabe y
  `job.render()` ejecuta `_run(dry=False)` desde cero, aunque en la mayoría de páginas nada se acorte entre ambas;
- por página se extrae `rawdict` hasta tres veces (`_redaction_rects`, `_kept_chars_at_risk` → `_raw_chars`, y otra
  vez en `_restore_kept_chars`);
- cada `place_segment` prueba una lista de planes (`try_layout`) hasta que uno cabe.

No se sabe qué parte de los 354 s es cada cosa: puede que domine la redacción de MuPDF o el render de `InkMap`.

## Plan de corrección

1. **Spike de medición (obligatorio antes de diseñar).** En el scratchpad, sobre una **copia** de un libro real y
   con el traductor falso, perfilar `rebuild` (cProfile / tiempos por función). Tabla de evidencia: % del tiempo en
   pasada en seco, dibujo, `rawdict`, redacción, `InkMap`.
2. **Si una mejora segura ahorra ≥ 15 % de `rebuild`**, implementarla. Candidatas, por orden de riesgo:
   - reutilizar un único `rawdict` por página dentro de `prepare_page` (antes de la redacción);
   - en `PageJob`, guardar el resultado de la pasada en seco (caja, líneas, escala, fuente elegida) y, si ningún
     bloque de la página cambió su traducción al acortar, **dibujar con ese resultado** en lugar de recalcular.
3. **Si no hay ninguna mejora ≥ 15 % sin riesgo**, la ficha se cierra como `no procede` con la tabla del spike.

Fuera de alcance: paralelizar páginas (PyMuPDF no admite hilos y las fuentes se incrustan una vez por documento).

## Contrato

- El PDF generado es **idéntico**: mismo texto, mismas posiciones y tamaños, mismo render.
- Mismos `fit_scale`, `issues` y avisos de revisión por bloque y por página.

## Riesgos

- La pasada real añade avisos a `seg.issues` y la de en seco no: al reutilizar el resultado hay que emitir los mismos avisos.
- `occupied` depende del orden de colocación: la reutilización solo vale si no cambió ninguna traducción de la página.
- Texto rotado y curvo (`place_rotated`, `place_curved`) siguen caminos propios: cubrirlos o excluirlos explícitamente.
