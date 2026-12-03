"""SqlCache acumula en memoria y escribe por lotes (un commit por lote, no por bloque). Traductor falso."""
import uuid

import pytest
from sqlalchemy import event, select, text

from app import runtime_settings as rsmod
from app import worker
from app.pipeline.protect import Protector
from app.pipeline.runner import Cancelled
from app.pipeline.translate import FakeTranslator, translate_segments
from app.pipeline.types import Segment, Style


@pytest.fixture(scope="module")
def db():
    from app.cli import migrate

    migrate()
    from app.db import session as dbs

    return dbs


def _seg(key, txt):
    return Segment(key=key, page_no=1, bbox=(0, 0, 100, 20), line_rects=[(0, 0, 100, 20)], style=Style(),
                   text=txt, html=txt)


def _segs(n):
    tag = uuid.uuid4().hex
    return [_seg(f"p001_s{i:03d}", f"Unique sentence {tag} number {i}") for i in range(n)]


def _keys(segs, model="fake"):
    from app.pipeline.translate import cache_key

    return [cache_key(model, s.protected, {}) for s in segs]


def _rows(db, keys):
    with db.SessionLocal() as s:
        return {r.key: r for r in s.scalars(select_cache(keys))}


def select_cache(keys):
    from app.db.models import TranslationCache

    return select(TranslationCache).where(TranslationCache.key.in_(keys))


def test_ca2_commits_por_lote_no_por_bloque(db):
    from app.db.cache import SqlCache

    segs = _segs(12)
    commits = []
    listener = lambda conn: commits.append(1)
    with db.SessionLocal() as s:
        cache = SqlCache(s)
        event.listen(db.engine, "commit", listener)
        try:
            translate_segments(segs, FakeTranslator(), cache, Protector(), concurrency=1, max_items=4)
            cache.flush()
        finally:
            event.remove(db.engine, "commit", listener)
    lotes = 3
    assert len(commits) <= lotes + 1
    rows = _rows(db, _keys(segs))
    assert len(rows) == 12
    assert all(r.model == "fake" and r.translation for r in rows.values())
    assert {r.translation for r in rows.values()} == {s.translation for s in segs}


def test_ca3_get_devuelve_lo_pendiente_sin_flush(db):
    from app.db.cache import SqlCache

    k = uuid.uuid4().hex
    with db.SessionLocal() as s:
        cache = SqlCache(s)
        assert cache.get(k) is None
        cache.set(k, "hola", "fake")
        assert cache.get(k) == "hola"
        assert _rows(db, [k]) == {}  # aún no está en la BD
        cache.flush()
    assert _rows(db, [k])[k].translation == "hola"


def test_ca4_set_no_ejecuta_sql_ni_bloquea_otra_sesion(db):
    from app.db.cache import SqlCache
    from app.db.models import TranslationCache

    sentencias = []
    listener = lambda *a, **kw: sentencias.append(a[2])
    keys = [uuid.uuid4().hex for _ in range(5)]
    other_key = uuid.uuid4().hex
    with db.SessionLocal() as s, db.SessionLocal() as progreso:
        cache = SqlCache(s)
        event.listen(db.engine, "before_cursor_execute", listener)
        try:
            for k in keys:
                cache.set(k, "v", "fake")
        finally:
            event.remove(db.engine, "before_cursor_execute", listener)
        assert sentencias == []
        # otra sesión confirma escrituras entre set y flush (como el progreso del worker)
        progreso.add(TranslationCache(key=other_key, translation="x", model="fake"))
        progreso.commit()
        progreso.execute(text("UPDATE translation_cache SET translation='y' WHERE key=:k"), {"k": other_key})
        progreso.commit()
        cache.flush()
    assert set(_rows(db, keys)) == set(keys)
    assert _rows(db, [other_key])[other_key].translation == "y"


def test_ca5_interrupcion_a_mitad_conserva_lotes_completados(db):
    from app.db.cache import SqlCache

    segs = _segs(6)
    llamadas = []

    def on_progress(done, total):
        llamadas.append(done)
        if done == 3:  # a mitad del segundo lote
            raise Cancelled()

    with db.SessionLocal() as s:
        cache = SqlCache(s)
        with pytest.raises(Cancelled):
            translate_segments(segs, FakeTranslator(), cache, Protector(), concurrency=1, max_items=2,
                               on_progress=on_progress)
        # el primer lote ya está confirmado en la BD, antes del flush del llamador
        assert len(_rows(db, _keys(segs))) == 2
        cache.flush()  # finally del llamador: recoge lo pendiente del lote interrumpido
    assert len(_rows(db, _keys(segs))) == 3


# ---- finally del worker

@pytest.fixture(autouse=False)
def fake_settings(monkeypatch):
    monkeypatch.setattr(rsmod, "load", lambda: rsmod.RuntimeSettings(provider="fake"))


@pytest.fixture
def running_job(db, tmp_path):
    from app.db.models import Document, Job

    pdf = tmp_path / "libro.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with db.SessionLocal() as s:
        job = Job(document=Document(original_name="libro.pdf", path=str(pdf), sha256="cache-batch", page_count=1),
                  status="running", options={})
        s.add(job)
        s.commit()
        return job.id


def test_ca5_worker_finally_guarda_lo_pendiente_si_falla(db, fake_settings, running_job, monkeypatch):
    from app.db.models import Job

    k = uuid.uuid4().hex

    def run(path, out, translator, cache, *a, **kw):
        cache.set(k, "pagado", "fake")
        raise RuntimeError("se rompió")

    monkeypatch.setattr(worker, "run_pipeline", run)
    worker.process(running_job)
    with db.SessionLocal() as s:
        assert s.get(Job, running_job).status == "failed"
    assert _rows(db, [k])[k].translation == "pagado"


def test_ca5_worker_finally_guarda_lo_pendiente_si_se_cancela(db, fake_settings, running_job, monkeypatch):
    k = uuid.uuid4().hex

    def run(path, out, translator, cache, *a, **kw):
        cache.set(k, "pagado", "fake")
        raise Cancelled()

    monkeypatch.setattr(worker, "run_pipeline", run)
    worker.process(running_job)
    assert _rows(db, [k])[k].translation == "pagado"


def test_ca5_fallo_del_flush_no_tapa_la_excepcion_original(db, fake_settings, running_job, monkeypatch):
    from app.db.cache import SqlCache
    from app.db.models import Job

    def run(*a, **kw):
        raise Cancelled()

    def mal_flush(self):
        raise RuntimeError("flush roto")

    monkeypatch.setattr(worker, "run_pipeline", run)
    monkeypatch.setattr(SqlCache, "flush", mal_flush)
    worker.process(running_job)
    with db.SessionLocal() as s:
        assert s.get(Job, running_job).status != "failed"  # se sigue tratando como cancelación


def test_ca6_misma_clave_dos_veces_gana_la_ultima(db):
    from app.db.cache import SqlCache

    k = uuid.uuid4().hex
    with db.SessionLocal() as s:
        c = SqlCache(s)
        c.set(k, "uno", "m1")
        c.set(k, "dos", "m2")
        c.flush()
        c.set(k, "tres", "m3")
        c.flush()
    r = _rows(db, [k])[k]
    assert (r.translation, r.model) == ("tres", "m3")

    k2 = uuid.uuid4().hex
    with db.SessionLocal() as a, db.SessionLocal() as b:
        ca, cb = SqlCache(a), SqlCache(b)
        ca.set(k2, "a", "ma")
        cb.set(k2, "b", "mb")
        ca.flush()
        cb.flush()  # la clave ya existe (otra sesión): upsert, sin IntegrityError
    r = _rows(db, [k2])[k2]
    assert (r.translation, r.model) == ("b", "mb")


def test_ca7_pragmas_del_engine(db):
    with db.engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA synchronous").scalar() == 2  # FULL
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar().lower() == "wal"


def test_sin_pendientes_flush_no_hace_nada(db):
    from app.db.cache import SqlCache

    with db.SessionLocal() as s:
        SqlCache(s).flush()
