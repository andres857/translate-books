# PostgreSQL migration

Branch: `feature/postgres-migration` · Delivery: `ask-on-risk` (forecast: >400 authored lines).
Runner: Docker Compose backend-test and isolated PostgreSQL integration tests.

## Specs

- S1: «quiero analises que datos tenemos, como se maneja la base de datos» — inspect schema, aggregates and persistence boundaries without exposing private data.
- S2: «pasar la base de datos que tenemos aca a postgress» — use PostgreSQL on this computer with Docker, as selected by the user.
- S3: «se haga un cambio correcto sin perder estructuars ni anda» — preserve and verify existing records, schema, relationships, application behavior, backups and externally stored files; retain a recoverable original.

## Tasks

- [ ] T1 (S1, S3) Map SQLite dependencies, inventory aggregate data, design and document safe migration; route: inline with read-only explorer; commit: pending.
- [ ] T2 (S2, S3) Support PostgreSQL connections, migrations, worker lanes and safe concurrent security behavior; route: inline (interdependent shared behavior); commit: pending; Risk: items 2, 4, 5. In progress.
- [ ] T3 (S2, S3) Implement and test recoverable data transfer, verification and backups on isolated data; route: inline (depends on T2); commit: pending; Risk: items 1, 5.
- [ ] T4 (S2, S3) Verify independently, migrate local installation safely, and check application and recovery; route: inline with independent verifier for risk; commit: pending; Risk: items 1, 2, 4, 5.

## Log

- L1: «Esta parte quedo bien, ahora quieor pasar la base de datos que tenemos aca a postgress, quiero analises que datos tenemos, como se maneja la base de datos y se haga un cambio correcto sin perder estructuars ni anda»
- L2: Destination selected: «En este mismo equipo, con Docker (recomendado)».
- L3: Existing unrelated frontend changes remain in the worktree. Initial SQLite inventory: one user; authentication sessions, rate limits and security events present; books and translation job tables empty. No active jobs at the initial check. Repeat checks immediately before any cutover.
- L4: Engram resolved the workspace but did not recognize the project; task mirror pending. No private data or credentials belong in this file or memory.
- L5: A disposable PostgreSQL 17 container was started without real data. The connection test initially failed due to the missing driver and passed after the driver and dialect-specific connection options were added. A clean Alembic upgrade initially failed on a historical foreign-key name; it passed after applying PostgreSQL-specific constraint handling. Full application compatibility, concurrency, migration, restore and independent verification remain pending. No cutover has occurred.
- L6: PostgreSQL integration probes passed for connection, worker lanes, cache upsert, concurrent admin changes and login attempts, SQLite transfer with SQL NULL versus JSON null, and a PostgreSQL backup restored into a fresh test database. Backend suite: Ruff passed; 316 passed, 8 skipped, 5 deselected. These results precede the latest security, rollback and Compose changes and must not be represented as final verification.
- L7: Independent verification identified a potential password exposure in backup command arguments and missing rollback instructions. Corrections are in the worktree but remain untested; a regression test was added. Final verification and cutover are pending. The default Compose remains on SQLite; PostgreSQL requires an explicit overlay. No real data was copied.
- L8: Automatic approval review returned a Bad Request before executing subsequent commands, including the targeted test and scratch cleanup; do not bypass the review. Scratch potentially containing copied test artifacts: C:/Users/Lore3/AppData/Local/Temp/postgres-verify-fe0be347fd674c86b3715b70305beb0f. Original files remain in place. PostgreSQL test container and an empty local PostgreSQL volume were created. Local credentials were created without disclosure in ignored data/postgres.env.
- L9: Independent verifier structurally rechecked fixes for the password argument and rollback; both appear coherent, but tests and Compose integration remain unverified. URL validation was moved before temporary-file creation following the recheck. `compose.postgres.yml` is opt-in; the default Compose remains SQLite. Next: recover approval review, safely remove the exact scratch directory, run the new backup regression and all current SQLite/PostgreSQL checks, verify merged Compose and rollback, then independently recheck before considering cutover. Do not cut over with incomplete proof.
