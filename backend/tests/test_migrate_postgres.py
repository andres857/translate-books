import sqlite3
from contextlib import closing


def test_snapshot_preserves_committed_sqlite_data(tmp_path):
    from app.db.migrate_postgres import snapshot_sqlite

    source = tmp_path / "source.db"
    with closing(sqlite3.connect(source)) as db:
        db.execute("CREATE TABLE example (id INTEGER PRIMARY KEY, value TEXT)")
        db.execute("INSERT INTO example VALUES (1, 'before')")
        db.commit()
        snapshot = snapshot_sqlite(source, tmp_path / "backups")
        db.execute("UPDATE example SET value='after'")
        db.commit()
    with closing(sqlite3.connect(snapshot)) as db:
        assert db.execute("SELECT value FROM example").fetchone() == ("before",)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
