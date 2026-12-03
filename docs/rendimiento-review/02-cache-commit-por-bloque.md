# 02 · La caché de traducciones hace un commit por bloque

- **Severidad:** Medio
- **Categoría:** Base de datos
- **Estado:** resuelto · commit(s) `266982f`
- **Ubicación:** `backend/app/db/cache.py:17-23` (`SqlCache.set`), `backend/app/db/session.py:15-20` (pragmas),
  `backend/app/pipeline/translate.py:743` y `:827` (llamadas a `cache.set`), `backend/app/worker.py:167`, `:206`, `:265`
- **Verificación:** [02-cache-commit-por-bloque.aceptacion.md](02-cache-commit-por-bloque.aceptacion.md)

## Problema

`SqlCache.set` hace `get` + `add` + `commit()` por cada bloque: 6629 commits en el libro de la línea base, cada uno
con su `fsync` (SQLite en WAL con `synchronous=FULL`, sobre un bind mount de Docker). No está medido cuánto pesa.

## Plan de corrección

1. **Medir primero** (spike en el scratchpad, sobre una BD temporal dentro de un contenedor con el mismo tipo de
   montaje): tiempo de 6629 `set` actuales frente a la variante por lotes. Anotar la cifra en la ficha.
2. `SqlCache` acumula los `set` **en memoria** (dict `clave → (valor, modelo)`), sin abrir transacción, y los escribe
   con `flush()`: una transacción corta con upsert (`INSERT … ON CONFLICT(key) DO UPDATE`) y `commit()`.
   `get()` consulta primero lo pendiente en memoria.
3. `translate_segments` y `shorten_segments` llaman a `flush()` (si la caché lo tiene: `getattr(cache, "flush", None)`)
   al terminar de procesar cada lote devuelto por la API. `DictCache` no cambia.
4. El worker garantiza un `flush()` final en un `finally` (también si el trabajo se cancela o falla): las
   traducciones ya pagadas no se pierden.
5. `PRAGMA synchronous=NORMAL` en `session.py` (seguro con WAL: no corrompe; ante un corte de luz puede perderse
   el último commit). Decisión recomendada: aplicarlo; se anota en `revision.md`.

## Contrato

- Protocolo `Cache` de `translate.py`: `get` y `set` sin cambios; `flush()` es opcional.
- Mismas filas finales en `translation_cache` (clave, traducción, modelo) que con el código actual.

## Riesgos (críticos para el diseño)

- **No dejar una transacción de escritura abierta entre lotes.** El worker confirma el progreso con **otra** sesión
  (`s.commit()` en `progress`, `worker.py`): si la sesión de la caché tuviera una transacción de escritura abierta, ese
  commit esperaría el bloqueo de SQLite hasta el timeout (30 s) y fallaría con «database is locked». Por eso lo
  pendiente vive en memoria y `flush()` abre y cierra su transacción en el acto.
- Como mucho se pierde un lote (≤ 40 bloques) si el proceso muere entre la respuesta y el `flush()`.
- El upsert también elimina la carrera `get`→`add` cuando haya más de un worker (ficha 12).
