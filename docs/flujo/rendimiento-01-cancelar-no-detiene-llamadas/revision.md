# Revisión · rendimiento-01

## 1. Hallazgos contra el código vivo

- H-1: `digitize.py:296-300` ya cancela los futuros al cancelar, pero no ante `FatalAPIError` (`:306`) → usa el helper igual.
- H-2: `translate.py:805-816` (`call` de `shorten_segments`) se traga toda excepción y la función no recibe
  `should_stop` → se añade el parámetro opcional y `runner.py` lo pasa; al cortar se aplica lo ya recibido.
- H-3: `glossary.py:259-270`: `on_progress` se ejecuta dentro del hilo del pool; si lanza (`Cancelled` desde `tick`),
  la excepción sale al iterar `pool.map` y el helper cancela los pendientes. `FatalAPIError` se relanza por nombre de clase.
- H-4: `translate.py` importa de `glossary.py` → el helper no puede vivir en `translate.py` (ciclo): módulo nuevo `pools.py`.
- H-5: `rebuild.py:545-548` captura `Exception` alrededor de `shorten` → una cancelación durante el acortado no se
  propaga ahí; lo hace el siguiente `tick` de `rebuild`. No cambia.

## 2. Revisión por corriente

- A-pipeline: completa; riesgo bajo; veredicto: lista.

## 3. Escritura disjunta

Una sola corriente: sin solapes.

## 4. Paralelismo

A (implementa) → verificador backend → (sin auditor: cambio interno del pipeline, sin entradas nuevas) → deploy.

## 5. Checklist de diseño

Contrato con dueño (A) · sin límites sensibles afectados (no toca API, auth ni datos) · rollback por revert · cada CA con prueba.

Decisiones: opción recomendada de la ficha (helper común).

## 6. Resultado de la ejecución

(pendiente)
