"""Caché de traducciones persistente en SQL.

`set` solo acumula en memoria (no abre transacción, así no bloquea otras sesiones de escritura como la del
progreso del worker); `flush` escribe el lote pendiente con un upsert en una transacción corta. Se usa solo
desde el hilo llamador."""
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import TranslationCache


class SqlCache:
    def __init__(self, session: Session):
        self.s = session
        self._pending: dict[str, tuple[str, str]] = {}  # key -> (translation, model)

    def get(self, key: str) -> str | None:
        if key in self._pending:
            return self._pending[key][0]
        row = self.s.get(TranslationCache, key)
        translation = row.translation if row else None
        self.s.rollback()  # solo lectura: no deja la sesión con una transacción abierta
        return translation

    def set(self, key: str, value: str, model: str) -> None:
        self._pending[key] = (value, model)

    def flush(self) -> None:
        if not self._pending:
            return
        rows = [{"key": k, "translation": v, "model": m} for k, (v, m) in self._pending.items()]
        try:
            insert = postgres_insert if self.s.get_bind().dialect.name == "postgresql" else sqlite_insert
            stmt = insert(TranslationCache)
            stmt = stmt.on_conflict_do_update(
                index_elements=[TranslationCache.key],
                set_={"translation": stmt.excluded.translation, "model": stmt.excluded.model})
            self.s.execute(stmt, rows)
            self.s.commit()
        except Exception:
            self.s.rollback()
            raise
        self._pending.clear()
