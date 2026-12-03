# Revisión · rendimiento-03

## 1. Hallazgos contra el código vivo

- H-1: `routes_admin.py:152-170` rechaza una segunda recomposición mientras hay una pendiente (409, «Ya se está
  recomponiendo…») y `test_admin.py::test_second_recompose_rejected_while_recomposing` lo fija: `options["recompose"]`
  lleva una sola página. → Se retira del plan la pasada única para varias páginas y el «todo o nada»: no aporta y
  cambiaría comportamiento. Además `test_admin.py:287` y `test_worker_cancel.py` sustituyen `worker.recompose_page`
  con monkeypatch: mantener ese nombre evita portar pruebas.
- H-2: `runner.py:175-179` ya vacía bloques y marcas de las páginas no pedidas → saltarse su extracción en `analyze`
  es equivalente por construcción; la marca «necesita OCR» de páginas `scanned` no pedidas también se borraba.
- H-3: `validate.py:192-193` calcula `paginas_correctas`/`paginas_para_revision` a partir de `needs_review`; en la
  recomposición ese reporte temporal se descarta (`recompose_page` actualiza el reporte original solo para la página).
- H-4: `analyze.py:721` solo ejecuta el modelo de layout si la página tiene imágenes o vectores → CA-1 pide ≤ 1.

## 2. Revisión por corriente

A-pipeline: completa; riesgo bajo; veredicto: lista.

## 3. Escritura disjunta

Una sola corriente; se lanza con las fichas 01 y 02 ya cerradas (comparte `runner.py`).

## 4. Paralelismo

A-pipeline → verificador backend (gates + medición) → deploy. Sin auditor (cambio interno del pipeline).

## 5. Checklist de diseño

Contrato con dueño · sin datos ni esquema · rollback por revert · cada CA con prueba o medición.

## 6. Resultado de la ejecución

(pendiente)
