"""Snapshot SQLite and transfer it to a prepared, empty PostgreSQL database."""

import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from app.config import get_settings
from app.db.session import make_engine
from app.db.transfer import copy_database


def snapshot_sqlite(source: Path, backup_dir: Path) -> Path:
    source = source.resolve(strict=True)
    backup_dir.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="sqlite-pre-postgres-", suffix=".db", dir=backup_dir)
    os.close(fd)
    snapshot = Path(name)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(snapshot)) as copy:
                original.backup(copy)
                copy.execute("PRAGMA journal_mode=DELETE")
                if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("SQLite snapshot failed integrity_check")
                if copy.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise RuntimeError("SQLite snapshot contains invalid foreign keys")
    except BaseException:
        snapshot.unlink(missing_ok=True)
        raise
    return snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "transfer"))
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--writers-stopped", action="store_true")
    args = parser.parse_args()
    if not args.writers_stopped:
        parser.error("Stop all application database writers before taking a snapshot or transferring data")
    if args.action == "snapshot":
        print(snapshot_sqlite(args.source, get_settings().backups_dir))
        return
    path = args.source.resolve(strict=True)
    source_url = URL.create("sqlite", database=f"file:{path}", query={"mode": "ro", "uri": "true"})
    source = create_engine(source_url)
    target = make_engine(get_settings().database_url)
    try:
        counts = copy_database(source, target)
    finally:
        source.dispose()
        target.dispose()
    for table, count in counts.items():
        print(f"{table}: {count} verified")


if __name__ == "__main__":
    main()
