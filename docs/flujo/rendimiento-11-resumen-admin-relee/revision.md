# Revisión · rendimiento-11

## 1. Hallazgos contra el código vivo

- H-1: `page.tsx:68-73` decide el sondeo por `data?.job.status`; una recomposición pone el trabajo en `queued`/`running`
  → el mismo criterio cubre `recomposing` (CA-4).
- H-2: `getJob` devuelve `JobStatus` y `JobSummary.job` es el mismo `job_status` del backend (`routes_admin.py:88`):
  misma forma.
- H-3: `book_info` solo abre el PDF si el autor no sale del nombre del archivo → la caché cubre ese caso; `stat` del
  archivo en cada llamada es barato.

## 2. Revisión por corriente

A-api: lista (riesgo bajo). B-front: lista (riesgo bajo-medio: efectos de React; Next 16 → leer `frontend/AGENTS.md`).

## 3. Escritura disjunta

A: `routes_admin.py` + prueba nueva. B: `page.tsx` + prueba nueva. Sin solapes entre sí ni con 02/03/08.

## 4. Paralelismo

A ∥ B ∥ (02, 03, 08) → punto de control → deploy.

## 5. Checklist de diseño

Sin cambio de contrato de API · sin auth nueva · rollback por revert · CA con prueba.

## 6. Resultado de la ejecución

(pendiente)
