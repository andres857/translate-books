---
flujo: rendimiento-06-maquetacion-doble-calculo
tarea: "Ficha 06 de docs/rendimiento-review: la maquetación calcula cada bloque dos veces"
fecha: 2026-12-02
estado: aprobado (aprobación dada en el goal)
decisiones_usuario:
  - "Aprobación del plan → dada de antemano en el goal"
  - "Alcance → solo reutilizar el cálculo de la pasada en seco; el caché de anchuras de measure queda fuera (opción más segura)"
---

# Plan · rendimiento-06

## 1. Objetivo

La pasada real de `rebuild` reutiliza el resultado de `layout.try_layout` de la pasada en seco cuando las entradas
son las mismas. El PDF resultante no cambia. Clasificación: **modificación** (pipeline).

## 2. Evidencia (spike, 2026-12-02; 60 páginas, 224 bloques, traductor falso, copia en el scratchpad)

| Medida | Ejecución 1 | Ejecución 2 |
|---|---|---|
| rebuild total | 7,75 s | 7,09 s |
| `place_segment` | 224 en seco + 224 reales | igual |
| `try_layout` | 3620 (16,2 por bloque) | 3620 |
| tiempo en `try_layout` | 4,22 s (54 %) | 3,90 s (55 %) |
| cálculo repetido (pasada real) | ≈ 2,0 s (26–28 %) | |
| prototipo con memo: pasada real | 4,19 → 1,69 s | 3,45 → 1,85 s |
| PDF con memo | idéntico (texto y render 72 dpi de 872 páginas, `fit_scale`, `issues`) | |

**Decisión: aplicar** (ganancia ≈ 25–30 % del rebuild, por encima del umbral del 15 %).

## 3. Contrato exacto

- Solo `backend/app/pipeline/rebuild.py`. Firmas públicas (`rebuild`, `PageJob`, `place_segment`) sin cambios para
  los llamadores; `layout.py` no se edita.
- Caché **por página** (vive en el `PageJob` o equivalente; se libera al terminar el `render()` de esa página): guarda
  el resultado de `try_layout` de la pasada en seco, con clave = todas las entradas que determinan el resultado
  (texto y estilo de cada pieza, fuentes, `bold_scale`, `size`, `hscale`, `leading`, `width`, `first_baseline`,
  `bottom_limit`, sangrías y cualquier otro argumento). Si la clave no coincide (traducción acortada, obstáculos
  distintos) se recalcula.
- `place_segment` se sigue ejecutando en ambas pasadas: `seg.issues`, avisos, `fit_scale` y el dibujo no cambian.
- El resultado cacheado no se muta entre pasadas (si `layout.render` u otro consumidor lo modifica, se guarda/entrega
  de forma que la segunda lectura sea equivalente a recalcular).

## 4. Corriente

| Corriente | Escritura exclusiva | Verificación acotada |
|---|---|---|
| A-pipeline | `backend/app/pipeline/rebuild.py`, `backend/tests/test_rebuild_single_layout.py` (nuevo) | ruff + pytest `tests/test_rebuild_single_layout.py tests/test_pipeline.py tests/test_corrections.py tests/test_only_pages.py tests/test_playground_compose.py` y las pruebas existentes de rebuild/layout |

## 5. Criterios de aceptación

- CA-1 contador: en un PDF de prueba sin acortado, `layout.try_layout` se calcula ≈ la mitad de veces que antes
  (cálculos reales en la pasada real = 0 cuando las entradas coinciden).
- CA-2 mismo PDF: texto por página y hash del render iguales con el caché activado y desactivado (monkeypatch).
- CA-3 `fit_scale`, `issues`, `needs_review`, `review_reasons` iguales.
- CA-4 con acortado (traducción distinta entre pasadas) se recalcula y el resultado es el del texto nuevo.
- CA-5 pruebas existentes sin modificar; snapshots sin regenerar.

## 6. Riesgos y rollback

- Clave incompleta ⇒ maquetación equivocada: la clave incluye **todos** los argumentos; CA-2/CA-4 lo cubren.
- Rollback: revert.
