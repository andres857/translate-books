# Revisión · rendimiento-09

## 1. Hallazgos contra el código vivo

- H-1: la cita de la documentación es de la rama `latest`, no de una página fijada a 2.1; el paquete instalado no
  expone ningún mecanismo de hilos. Criterio conservador: se aplica el cerrojo.
- H-2: `pipeline/epub.py` (`build_epub_for_job`) lo usan también el worker y la CLI → el cerrojo se toma en
  `routes_jobs._epub_for`, no dentro de `epub.py`.
- H-3: `routes_jobs.py` lo editan también las fichas 08 (cerrada) y 10 → esta corriente se lanza con la 10 cerrada.
- H-4: con la 08, el 304 no abre el PDF → debe quedar fuera del cerrojo.

## 2. Paralelismo

10 cerrada → A-api → punto de control. Sin auditor (no cambia permisos ni datos expuestos).

## 3. Resultado de la ejecución

(pendiente)
