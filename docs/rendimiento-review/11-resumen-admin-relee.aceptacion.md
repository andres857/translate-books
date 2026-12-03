# 11 · Verificación: El resumen del admin se recalcula cada 2,5 s mientras el libro se procesa

Ficha: [11-resumen-admin-relee.md](11-resumen-admin-relee.md). Marca cada casilla solo después de comprobar el resultado.

## Criterios

- [ ] Prueba nueva (vitest, con temporizadores falsos): con un trabajo `running`, tras 10 s la página ha llamado al
  resumen 1 vez (la carga inicial) y al estado ligero en cada intervalo; el progreso y la etapa mostrados se actualizan.
- [ ] Prueba nueva: cuando el estado pasa a `done`, se pide el resumen completo una vez más y el sondeo se detiene.
- [ ] Prueba nueva: con un trabajo en estado final desde el principio no hay sondeo (como hoy).
- [ ] Prueba nueva: durante una recomposición (`recomposing`) la página sigue refrescando y recarga el resumen al terminar.
- [ ] Backend, prueba nueva: dos llamadas seguidas a `summary` de un libro cuyo autor sale de los metadatos abren
  el PDF 1 vez (contador con `monkeypatch`); si el archivo cambia de `mtime`, se vuelve a leer.
- [ ] La respuesta de `summary` no cambia (snapshots y `test_admin.py` sin modificar).
- [ ] `handoff/check.mjs`: 0 problemas (no se tocan estilos).

## Comprobaciones comunes

- [ ] Backend: ruff limpio y pytest (`not slow and not s3`) en verde.
- [ ] Frontend: `frontend-test` en verde (tsc, lint, vitest, build, `check.mjs`).
- [ ] Desplegado con la skill `deploy`; stack sano.
- [ ] Regresión con sesión: abrir la revisión de un libro en proceso muestra el avance en vivo y, al terminar,
  aparecen las páginas y los totales sin recargar.
