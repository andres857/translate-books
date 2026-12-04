"""Integration checks against an explicitly supplied disposable PostgreSQL database."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, func, inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

from app import worker
from app.auth.errors import ApiError
from app.auth.rate_limit import hit
from app.auth.users import guarded_update
from app.db.cache import SqlCache
from app.db.models import AuthRateLimit, AuthSession, Base, Document, Job, PlaygroundRun, TranslationCache, User
from app.db.session import make_engine


def test_postgresql_backup_can_restore(tmp_path):
    url = os.environ.get("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("POSTGRES_TEST_URL must point to a disposable PostgreSQL test database")
    from app.backup import backup_postgres

    engine = make_engine(url)
    assert engine.url.database == "translation_test"
    restore_name = "restore_test_" + uuid4().hex
    created = False
    user_id = None
    try:
        with Session(engine) as db:
            user = User(email=f"{uuid4().hex}@example.test", name="Backup test", role="user", password_hash="hash",
                        active=True, must_change_password=False)
            db.add(user)
            db.commit()
            user_id = user.id
        backup = backup_postgres(url, tmp_path, datetime.now(UTC))
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            db.execute(text(f'CREATE DATABASE "{restore_name}"'))
            created = True
        restored_url = engine.url.set(database=restore_name)
        env = {**os.environ, "PGPASSWORD": restored_url.password or ""}
        subprocess.run(["pg_restore", "--exit-on-error", "--no-owner", "--host", restored_url.host,
                        "--port", str(restored_url.port or 5432), "--username", restored_url.username,
                        "--dbname", restore_name, str(backup)], env=env, check=True, capture_output=True)
        restored = create_engine(restored_url)
        try:
            assert set(inspect(restored).get_table_names()) == set(inspect(engine).get_table_names())
            with Session(restored) as db:
                assert db.get(User, user_id).name == "Backup test"
        finally:
            restored.dispose()
    finally:
        if created:
            with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
                db.execute(text(f'DROP DATABASE "{restore_name}"'))
        if user_id is not None:
            with Session(engine) as db:
                db.execute(delete(User).where(User.id == user_id))
                db.commit()
        engine.dispose()


def test_postgresql_transfer_preserves_records_and_sequences(tmp_path):
    url = os.environ.get("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("POSTGRES_TEST_URL must point to a disposable PostgreSQL test database")
    from app.db.transfer import copy_database

    source = create_engine(f"sqlite:///{tmp_path / 'source.db'}")
    target = make_engine(url)
    assert target.url.database == "translation_test"
    transferred = False
    try:
        Base.metadata.create_all(source)
        with source.begin() as connection, target.connect() as dst:
            version = dst.scalar(text("SELECT version_num FROM alembic_version"))
            connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
            connection.execute(text("INSERT INTO alembic_version (version_num) VALUES (:version)"),
                               {"version": version})
        with Session(source) as db:
            db.add(User(id=41, email="transfer@example.test", name="Test", role="admin", password_hash="hash",
                        active=True, must_change_password=False))
            db.add(Document(id=31, original_name="test.pdf", path="test.pdf", sha256="b" * 64))
            db.flush()
            db.add(Job(id=51, document_id=31, owner_id=41, status="queued", options={"recompose": [1, 2]}))
            db.add(AuthSession(id=61, user_id=41, token_hash="t" * 64, csrf_hash="c" * 64,
                               expires_at=datetime.now(UTC) + timedelta(hours=1)))
            db.flush()
            db.add(PlaygroundRun(id=71, job_id=51, task="translate", pages="1"))
            db.commit()
            db.execute(text("UPDATE playground_runs SET state=NULL, votes='null' WHERE id=71"))
            db.commit()
        env = {**os.environ, "DATABASE_URL": url, "DATA_DIR": str(tmp_path)}
        snapshot = subprocess.run([sys.executable, "-m", "app.db.migrate_postgres", "snapshot", "--source",
                                   str(tmp_path / "source.db"), "--writers-stopped"], env=env, check=True,
                                  capture_output=True, text=True).stdout.strip()
        subprocess.run([sys.executable, "-m", "app.db.migrate_postgres", "transfer", "--source", snapshot,
                        "--writers-stopped"], env=env, check=True, capture_output=True, text=True)
        transferred = True
        with pytest.raises(ValueError, match="Destination database must be empty"):
            copy_database(source, target)
        with Session(target) as db:
            assert db.get(User, 41).email == "transfer@example.test"
            assert db.get(Job, 51).options == {"recompose": [1, 2]}
            assert db.get(AuthSession, 61).user_id == 41
            assert db.execute(text("SELECT state IS NULL, votes IS NULL, json_typeof(votes) "
                                   "FROM playground_runs WHERE id=71")).one() == (True, False, "null")
            next_user = User(email="new@example.test", name="New", role="user", password_hash="hash",
                             active=True, must_change_password=False)
            db.add(next_user)
            db.flush()
            assert next_user.id > 41
            db.rollback()
    finally:
        if transferred:
            with Session(target) as db:
                db.execute(delete(PlaygroundRun).where(PlaygroundRun.id == 71))
                db.execute(delete(Job).where(Job.id == 51))
                db.execute(delete(Document).where(Document.id == 31))
                db.execute(delete(AuthSession).where(AuthSession.id == 61))
                db.execute(delete(User).where(User.id == 41))
                db.commit()
        source.dispose()
        target.dispose()


def test_postgresql_connection():
    url = os.environ.get("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("POSTGRES_TEST_URL must point to a disposable PostgreSQL test database")
    engine = make_engine(url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()


def test_postgresql_worker_lanes(monkeypatch):
    url = os.environ.get("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("POSTGRES_TEST_URL must point to a disposable PostgreSQL test database")
    engine = make_engine(url)
    assert engine.url.database == "translation_test"
    document_id = None
    try:
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Job)) == 0
            document = Document(original_name="test.pdf", path="test.pdf", sha256="a" * 64)
            db.add(document)
            db.flush()
            document_id = document.id
            long = Job(document_id=document_id, status="queued", options={})
            short = Job(document_id=document_id, status="queued", options={"recompose": [1]})
            db.add_all([long, short])
            db.commit()
            long_id, short_id = long.id, short.id
        monkeypatch.setattr(worker, "SessionLocal", sessionmaker(bind=engine))
        assert worker.claim_job("test-long", "long") == long_id
        assert worker.claim_job("test-short", "short") == short_id
        assert worker.claim_job("test-long", "long") is None
        assert worker.claim_job("test-short", "short") is None
    finally:
        if document_id is not None:
            with Session(engine) as db:
                db.execute(delete(Job).where(Job.document_id == document_id))
                db.execute(delete(Document).where(Document.id == document_id))
                db.commit()
        engine.dispose()


def test_postgresql_translation_cache_upsert():
    url = os.environ.get("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("POSTGRES_TEST_URL must point to a disposable PostgreSQL test database")
    engine = make_engine(url)
    assert engine.url.database == "translation_test"
    key = "test-postgresql-cache"
    may_cleanup = False
    try:
        with Session(engine) as db:
            assert db.get(TranslationCache, key) is None
            may_cleanup = True
            cache = SqlCache(db)
            cache.set(key, "first", "test")
            cache.flush()
            cache.set(key, "second", "test")
            cache.flush()
            assert cache.get(key) == "second"
    finally:
        if may_cleanup:
            with Session(engine) as db:
                db.execute(delete(TranslationCache).where(TranslationCache.key == key))
                db.commit()
        engine.dispose()


def test_postgresql_concurrent_login_attempts():
    url = os.environ.get("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("POSTGRES_TEST_URL must point to a disposable PostgreSQL test database")
    engine = make_engine(url)
    assert engine.url.database == "translation_test"
    key = "test-concurrent-login-attempts"
    barrier = Barrier(10)
    may_cleanup = False
    try:
        with Session(engine) as db:
            assert db.get(AuthRateLimit, key) is None
            may_cleanup = True

        def attempt():
            with Session(engine) as db:
                barrier.wait(timeout=15)
                return hit(db, [(key, 100)])

        with ThreadPoolExecutor(max_workers=10) as pool:
            assert list(pool.map(lambda _: attempt(), range(10))) == [None] * 10
        with Session(engine) as db:
            assert db.get(AuthRateLimit, key).count == 10
    finally:
        if may_cleanup:
            with Session(engine) as db:
                db.execute(delete(AuthRateLimit).where(AuthRateLimit.bucket == key))
                db.commit()
        engine.dispose()


def test_postgresql_concurrent_admin_removal():
    url = os.environ.get("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("POSTGRES_TEST_URL must point to a disposable PostgreSQL test database")
    engine = make_engine(url)
    assert engine.url.database == "translation_test"
    first_updated, second_attempted, release_first = Event(), Event(), Event()
    ids = []
    try:
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(User)) == 0
            db.add_all([User(email=f"admin{i}@example.test", name="Test", role="admin", password_hash="test",
                             active=True, must_change_password=False) for i in (1, 2)])
            db.commit()
            ids = db.scalars(select(User.id).order_by(User.id)).all()

        def first():
            with Session(engine) as db:
                guarded_update(db, db.get(User, ids[0]), {"active": False})
                first_updated.set()
                assert release_first.wait(10)
                db.commit()

        def second():
            assert first_updated.wait(10)
            with Session(engine) as db:
                user = db.get(User, ids[1])
                second_attempted.set()
                try:
                    guarded_update(db, user, {"active": False})
                    db.commit()
                    return "updated"
                except ApiError as exc:
                    return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            one, two = pool.submit(first), pool.submit(second)
            try:
                assert second_attempted.wait(10)
                # Give a concurrent, unguarded UPDATE a chance to complete before the first commits.
                try:
                    two.result(timeout=2)
                except TimeoutError:
                    pass
            finally:
                release_first.set()
            one.result(timeout=10)
            assert two.result(timeout=10) == "LAST_ADMIN"
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(User).where(User.role == "admin", User.active.is_(True))) == 1
    finally:
        if ids:
            with Session(engine) as db:
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()
        engine.dispose()
