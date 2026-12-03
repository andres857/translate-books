# Revisión · rendimiento-08

## 1. Hallazgos contra el código vivo

- H-1: `routes_playground.py:327-333` (`_png`) ya responde con `Cache-Control: private, max-age=86400` y el front del
  Playground versiona la URL → no se toca (cambiarlo alteraría un comportamiento que ya funciona).
- H-2: `main.py` `security_headers` hace `setdefault`: no pisa `ETag`/`Cache-Control`; CORS no expone `ETag`, pero las
  imágenes se piden en el mismo origen a través del proxy de Next (no hace falta).
- H-3: `preview` valida `version` con `Literal` (422 si no vale): se mantiene.

## 2. Revisión por corriente

A-api: completa; riesgo bajo; veredicto: lista.

## 3. Escritura disjunta

Única corriente del flujo; en paralelo con otras fichas que no tocan `routes_jobs.py` (02: db/cache, translate,
digitize, worker, cli · 03: analyze, validate, runner · 11: routes_admin, frontend).

## 4. Paralelismo

A-api ∥ (corrientes de 02, 03, 11) → punto de control (suite completa) → auditor Opus → deploy.

## 5. Checklist de diseño

Autorización antes del 304 · `private` · sin datos en disco · rollback por revert · CA con prueba.

## 6. Resultado de la ejecución

(pendiente)
