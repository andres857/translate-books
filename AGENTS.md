# translate-books

- `frontend/` contiene la interfaz Next.js. Sigue también `frontend/AGENTS.md` y usa los tokens de diseño de `handoff/`.
- `backend/` contiene la API FastAPI, las migraciones Alembic y los workers del pipeline de traducción. Comprueba qué carril procesa cada tarea antes de tocar el enrutamiento de trabajos.
- Consulta `README.md` para el entorno Docker, los puertos y los comandos de pruebas. Usa `.env.example` como referencia de configuración. Mantén las credenciales, los libros y los datos locales fuera de Git, los informes y la memoria de Engram.

## Verificación

Ejecuta las comprobaciones aplicables desde la raíz con los servicios de prueba de Compose:

- Backend: `docker compose -f docker-compose.yml -f compose.dev.yml run --rm backend-test` ejecuta Ruff y el conjunto rápido de pytest. Para un archivo concreto, añade `python -m pytest -q tests/<archivo>.py` después de `backend-test`.
- Frontend: `docker compose -f docker-compose.yml -f compose.dev.yml run --rm frontend-test` comprueba tipos, lint, pruebas, compilación y tokens de diseño.
- Si cambian las dependencias, añade `--build` al comando `run`.

La app que se revisa usa los builds Docker. Cuando toque comprobar un cambio en la app en ejecución, sigue `.claude/skills/deploy/SKILL.md`. Antes de reiniciar la API o los workers, comprueba los trabajos activos con `docker compose exec -T api python -m app.cli active-jobs`.
