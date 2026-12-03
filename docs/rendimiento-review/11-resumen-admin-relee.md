# 11 · El resumen del admin se recalcula cada 2,5 s mientras el libro se procesa

- **Severidad:** Bajo
- **Categoría:** API + frontend · sondeo
- **Estado:** resuelto · commit(s) `84f547f`
- **Ubicación:** `frontend/app/admin/jobs/[id]/page.tsx:58-73` (`reload` + `setInterval`),
  `backend/app/api/routes_admin.py:26-32` (`_report`), `:42-62` (`book_info`), `:65-100` (`summary`)
- **Verificación:** [11-resumen-admin-relee.aceptacion.md](11-resumen-admin-relee.aceptacion.md)

## Problema

Mientras un libro está en cola o en proceso, la página de revisión del admin pide
`GET /api/admin/jobs/{id}/summary` cada 2,5 s. Cada respuesta:

- lee y parsea `reporte-traduccion.json` (≈ 60 KB);
- ejecuta la consulta agregada de páginas y bloques;
- en `book_info`, si el autor no está en el nombre del archivo, **abre el PDF original** (13–60 MB) para leer sus
  metadatos.

Durante el proceso nada de eso cambia (las páginas se guardan al terminar): solo cambian estado, etapa y progreso.
Coincide además con el momento en que el worker más necesita la CPU y el disco.

## Plan de corrección

1. **Frontend:** mientras el trabajo no esté en estado final, sondear el endpoint ligero `GET /api/jobs/{id}`
   (el que ya usa la página del usuario) y actualizar solo `data.job`. Pedir el resumen completo al cargar y cuando
   el estado cambie (p. ej. `running` → `done`, o al terminar una recomposición).
2. **Backend:** memorizar el autor leído del PDF por (ruta, `mtime`) con una caché pequeña en proceso
   (`functools.lru_cache`), para no abrir el PDF en cada resumen.
3. Sin cambios en la forma de las respuestas.

## Contrato

- La página muestra lo mismo que hoy en cada estado: progreso y etapa en vivo durante el proceso, resumen completo
  al terminar, aviso de recomposición y de error de recomposición.
- `JobSummary` y `JobRead` (tipos de `frontend/lib/api`) no cambian.
- Intervalo de sondeo: el mismo (2,5 s) o el de la página de usuario; no más frecuente.

## Riesgos

- No perder la actualización final: al pasar a estado final hay que recargar el resumen una vez (páginas, totales,
  avisos).
- `recomposing` también debe refrescarse durante una recomposición (estado `queued`/`running` del mismo trabajo).
- Next 16: leer `frontend/AGENTS.md` y la guía de `node_modules/next/dist/docs/` antes de tocar el componente;
  respetar las reglas de efectos del proyecto (sin `setState` síncrono dentro de un efecto).
