# 08 · La vista previa renderiza en cada petición, sin caché HTTP

- **Severidad:** Medio
- **Categoría:** API · rendimiento percibido
- **Estado:** resuelto · commit(s) `fe98a85`
- **Ubicación:** `backend/app/api/routes_jobs.py:346-357` (`preview`), `backend/app/api/routes_playground.py:331`
  (vista previa de variantes), `frontend/app/admin/jobs/[id]/compare.tsx:301`, `frontend/app/jobs/[id]/page.tsx:191`,
  `frontend/lib/api/playground.ts:250`
- **Verificación:** [08-vista-previa-sin-cache.aceptacion.md](08-vista-previa-sin-cache.aceptacion.md)

## Problema

`GET /api/jobs/{id}/pages/{n}/preview` abre el PDF (13–60 MB), renderiza la página a PNG y responde sin
`Cache-Control`, `ETag` ni `Last-Modified`. El navegador no puede reutilizar nada: cada vez que se vuelve a una
página en el comparador se renderizan de nuevo original y traducida. Lo mismo en la vista previa del Playground.

## Plan de corrección

1. Calcular un `ETag` **sin abrir el PDF**: hash de (ruta, `st_mtime_ns`, tamaño del archivo, número de página, dpi
   efectivo, versión). Un PDF recompuesto cambia de `mtime` → cambia el `ETag`.
2. Si `If-None-Match` coincide: **304** sin renderizar. La autorización (`get_visible_job`) se comprueba siempre
   antes, también para el 304.
3. Cabeceras de la respuesta 200 y 304: `ETag` y `Cache-Control: private, no-cache` (el navegador guarda pero
   revalida siempre: nunca muestra una página recompuesta vieja). Para `version=original` (el archivo no cambia):
   `Cache-Control: private, max-age=86400`.
4. Aplicar lo mismo al endpoint de vista previa del Playground (`routes_playground.py`), con un helper común.
5. Frontend: sin cambios (el parámetro `&v=` del comparador sigue funcionando). Comprobar que el proxy de Next
   (`rewrites`) deja pasar `ETag` e `If-None-Match`.

## Contrato

- Mismo cuerpo PNG y mismo código 200 en la primera petición; 404/409 como hoy.
- Nunca `public` ni caché compartida: las páginas son privadas del usuario (`private`).
- No se guarda nada en disco (sin caché de PNG en el servidor): solo revalidación HTTP.

## Riesgos

- Seguridad: un 304 no debe saltarse el control de propietario (prueba negativa con otro usuario).
- El middleware `security_headers` usa `setdefault`: no pisa las cabeceras nuevas (comprobar).
- Requiere revisión de seguridad del flujo (toca `backend/app/api/`).
