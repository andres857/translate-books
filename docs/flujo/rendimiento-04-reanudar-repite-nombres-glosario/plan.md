---
flujo: rendimiento-04-reanudar-repite-nombres-glosario
tarea: "Ficha 04 de docs/rendimiento-review: reanudar repite nombres y glosario y puede no aprovechar la caché"
fecha: 2026-12-02
estado: aprobado 2026-12-02T21:55:00-05:00 (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
  - "Dónde guardar los nombres detectados → en job.options (interno), no en protected_terms (opción recomendada de la ficha)"
---

# Plan · rendimiento-04

## 1. Objetivo y alcance

Los nombres propios detectados y el glosario descubierto se guardan en cuanto se obtienen; al reanudar un trabajo se
reutilizan en lugar de volver a pedirlos al modelo. Clasificación: **modificación** (dominio pipeline + worker).
Fuera de alcance: recomposición, Playground, modo preparar, `glossary_service` (botón «generar glosario»).

## 2. Evidencia

- `runner.py` (`run_pipeline`): nombres → `collect_proper_names(...)` y `protector.add(texto, "BRAND"|"NAME")`;
  glosario → `discover_book_glossary(...)` si `opts.discover_glossary`. Ambos solo quedan en el reporte / en
  `PipelineResult` al final.
- `worker.py` (`process`): `effective_glossary(s, doc.id)` → `has_auto`; `discover_glossary = not has_auto`;
  `save_auto(s, doc, result.domain, result.glossary_auto)` **después** de `run_pipeline`.
- `translate.py:554-558` `cache_key` incluye el texto protegido y las entradas de glosario presentes: nombres o
  glosario distintos al reanudar ⇒ fallos de caché.

## 3. Contrato exacto

```python
# backend/app/pipeline/runner.py
def run_pipeline(
    input_pdf, out_dir, translator, cache, protected_terms=None, glossary=None, options=None, progress=None,
    should_stop=None, overrides=None,
    known_names: dict[str, str] | None = None,                       # término -> "NAME" | "BRAND"
    on_names: Callable[[dict[str, str]], None] | None = None,
    on_glossary: Callable[[str, list[GlossaryProposal]], None] | None = None,
) -> PipelineResult
```

- Parámetros nuevos **al final**, opcionales; sin ellos el comportamiento es idéntico al actual.
- Si `opts.detect_names`:
  - con `known_names is not None`: no se llama a `collect_proper_names`; se hace `protector.add(término, categoría)`
    en el orden del dict;
  - si no: se detecta como hoy, y si hay `on_names` se invoca **una vez** con `{texto: categoría}` en el mismo orden
    en que se añadieron al protector (también si el resultado es vacío: `{}`).
- Si `opts.discover_glossary`: tras `discover_book_glossary`, si hay `on_glossary` se invoca una vez con
  `(domain, glossary_auto)` (el `domain` ya resuelto con `opts.domain` como respaldo) **antes** de empezar a traducir.
- El reporte (`terminos_protegidos`, `terminos_protegidos_categorias`, `glosario_descubierto`, `especialidad`) y
  `PipelineResult` no cambian.
- Las excepciones de los ganchos se propagan (el trabajo falla como cualquier otro error).

Worker (`process`, solo traducción completa):
- `known_names = options.get("detected_names")` (dict o `None`).
- `on_names(d)`: `job.options = {**(job.options or {}), "detected_names": d}` (dict nuevo) y `s.commit()`.
- `on_glossary(domain, proposals)`: `save_auto(s, doc, domain, proposals)` y `s.commit()`.
- Se elimina el `save_auto` posterior a `run_pipeline` (ya está guardado); `doc.title`/`title_es` y el cierre siguen igual.
- `detected_names` no se expone en la API (`job_status` no lo lee) y sobrevive a `recompose`/`recompose_error`.
- Los commits intermedios no cambian `job.status`; `close_job` sigue decidiendo el cierre.

Tabla de llamadores de `run_pipeline`: worker traducción (pasa los tres) · `recompose_page` (no los pasa;
`detect_names=False`) · `compose_variant` (no) · CLI (no).

## 4. Corrientes

| Corriente | Escritura exclusiva | Verificación acotada |
|---|---|---|
| A-pipeline | `backend/app/pipeline/runner.py` (firma de `run_pipeline` y los bloques de nombres y glosario), `backend/app/worker.py` (`process`), `backend/tests/test_resume_names_glossary.py` (nuevo) | ruff + pytest `tests/test_resume_names_glossary.py tests/test_worker_cancel.py tests/test_pipeline.py tests/test_glossary.py tests/test_response_snapshots.py tests/test_admin.py` |

## 5. Verificación

Gates backend en el punto de control (tras esta ficha): suite completa + deploy.

## 6. Criterios de aceptación

- CA-1 trabajo que falla a mitad de la traducción y se reanuda (traductor de prueba con nombres **distintos** en cada
  llamada): `extract_names` 1 vez en total; `extract_glossary` solo en la primera pasada.
- CA-2 al reanudar, los bloques ya traducidos salen de la caché (`desde_cache` = traducidos antes del fallo).
- CA-3 tras `on_names`, `options["detected_names"]` está confirmado aunque el trabajo falle después; `recompose` y
  `recompose_error` se conservan.
- CA-4 tras `on_glossary`, entradas automáticas y `Document.domain` en la BD antes de traducir; trabajo `running`.
- CA-5 ejecución sin interrupciones: reporte y claves de `translation_cache` iguales a las del código anterior.
- CA-6 `detected_names` no aparece en la API (snapshots sin regenerar); sin filas nuevas en `protected_terms`.
- CA-7 `test_worker_cancel.py` sin modificar.

## 7. Riesgos y rollback

- JSON de `options`: dict nuevo en cada asignación. Orden de claves conservado (JSON) ⇒ mismos marcadores.
- Rollback: revert; la clave `detected_names` que quede en algún trabajo es inocua.
