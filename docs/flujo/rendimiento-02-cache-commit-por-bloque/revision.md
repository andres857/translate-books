# Revisión · rendimiento-02

## 1. Hallazgos contra el código vivo

- H-1: el spike mide 6,03 s → 0,59 s (bind mount) solo con lotes; `synchronous=NORMAL` añade 0,15 s de ahorro →
  **no se aplica** (la ficha lo proponía); la casilla correspondiente se cierra como «no aplicado por evidencia».
- H-2: `worker.py` confirma el progreso con otra sesión (`progress` → `s.commit()`), en el mismo hilo → `set` no
  puede abrir transacción: pendiente en memoria.
- H-3: `translate.py:742-744` guarda en caché dentro del bucle por segmento, y `on_progress` puede lanzar `Cancelled`
  a mitad de un lote → el `flush` del `finally` del worker recoge lo pendiente.
- H-4: `digitize.py` (`correct_segments`) también hace `cache.set` por segmento → mismo `flush` por lote.
- H-5: tras la ficha 01, `translate.py` usa `cancellable_pool`: la corriente parte de ese código (01 se implementa antes).

## 2. Revisión por corriente

A-cache: completa; riesgo bajo-medio (bloqueos de SQLite, cubierto por CA-4); veredicto: lista.

## 3. Escritura disjunta

Una sola corriente. Se lanza cuando la corriente de la ficha 01 ha terminado (comparten `translate.py`, `digitize.py`).

## 4. Paralelismo

01 terminado → A-cache → verificador backend → deploy. Sin auditor (cambio interno, sin entradas nuevas).

## 5. Checklist de diseño

Contrato con dueño · datos: no cambia el esquema ni se tocan filas existentes · rollback por revert · cada CA con prueba.

## 6. Resultado de la ejecución

(pendiente)
