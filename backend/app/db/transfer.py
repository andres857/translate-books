"""Copy a quiescent SQLite database into an empty PostgreSQL schema."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import JSON, MetaData, func, inspect, select, text
from sqlalchemy.engine import Engine

from app.db.models import Base


def _canonical(value):
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC).isoformat() if value.tzinfo is None else value.astimezone(UTC).isoformat()
    raise TypeError(f"Unsupported transfer value type: {type(value).__name__}")


def _select_rows(table):
    flags = [column.is_(None).label(f"_transfer_null_{index}")
             for index, column in enumerate(table.columns) if isinstance(column.type, JSON)]
    return select(table, *flags)


def _digest(connection, table):
    digest = hashlib.sha256()
    count = 0
    query = _select_rows(table).order_by(*table.primary_key.columns)
    for row in connection.execute(query):
        encoded = json.dumps(dict(row._mapping), default=_canonical, sort_keys=True, ensure_ascii=False,
                             allow_nan=False, separators=(",", ":")).encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
        count += 1
    return count, digest.digest()


def copy_database(source: Engine, target: Engine) -> dict[str, int]:
    """Copy and verify every application table; callers must stop all writers first.

    The destination must be migrated and empty. No source or destination is cleared by this function.
    """
    if source.dialect.name != "sqlite" or target.dialect.name != "postgresql":
        raise ValueError("Expected a SQLite source and PostgreSQL destination")
    tables = Base.metadata.sorted_tables
    expected = {table.name for table in tables}
    for engine in (source, target):
        inspector = inspect(engine)
        all_names = set(inspector.get_table_names())
        if "alembic_version" not in all_names:
            raise ValueError("Database is missing its migration version")
        names = all_names - {"alembic_version"}
        if names != expected:
            raise ValueError("Database tables do not match the current application schema")
        for table in tables:
            if {c["name"] for c in inspector.get_columns(table.name)} != set(table.columns.keys()):
                raise ValueError(f"Columns do not match for table {table.name}")

    counts = {}
    with source.connect() as src, target.begin() as dst:
        src.exec_driver_sql("BEGIN")
        if src.exec_driver_sql("PRAGMA integrity_check").scalar_one() != "ok":
            raise ValueError("Source database failed integrity_check")
        if src.exec_driver_sql("PRAGMA foreign_key_check").first() is not None:
            raise ValueError("Source database contains invalid foreign keys")
        source_versions = src.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        target_versions = dst.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        if len(source_versions) != 1 or source_versions != target_versions:
            raise ValueError("Source and destination migration versions do not match")
        for table in tables:
            if dst.scalar(select(func.count()).select_from(table)):
                raise ValueError("Destination database must be empty")
        for table in tables:
            insert_table = table.to_metadata(MetaData())
            json_columns = [(index, column.name) for index, column in enumerate(table.columns)
                            if isinstance(column.type, JSON)]
            for _, name in json_columns:
                insert_table.c[name].type = JSON(none_as_null=True)
            rows = src.execute(_select_rows(table)).mappings()
            while batch := rows.fetchmany(500):
                converted = []
                for row in batch:
                    values = {column.name: row[column.name] for column in table.columns}
                    for index, name in json_columns:
                        if values[name] is None and not row[f"_transfer_null_{index}"]:
                            values[name] = JSON.NULL
                    converted.append(values)
                dst.execute(insert_table.insert(), converted)
            src_count, src_digest = _digest(src, table)
            dst_count, dst_digest = _digest(dst, table)
            if (src_count, src_digest) != (dst_count, dst_digest):
                raise ValueError(f"Verification failed for table {table.name}")
            counts[table.name] = src_count
        for table in tables:
            if "id" not in table.c:
                continue
            sequence = dst.scalar(text("SELECT pg_get_serial_sequence(:table, 'id')"), {"table": table.name})
            if sequence:
                maximum = dst.scalar(select(func.max(table.c.id)))
                dst.execute(text("SELECT setval(CAST(:seq AS regclass), :value, :called)"),
                            {"seq": sequence, "value": maximum or 1, "called": maximum is not None})
    return counts
