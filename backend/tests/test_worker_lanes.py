"""Dos workers conviven sin pisarse: propiedad y latido, recuperación segura de huérfanos y carriles
(all | long | short). Traductor falso: sin llamadas reales."""
import threading
import time
from datetime import datetime, timedelta, timezone
from itertools import count
from types import SimpleNamespace

import pytest

from app import playground as pg
from app import worker

_seq = count(1)


@pytest.fixture(scope="module")
def db():
    from app.cli import migrate

    migrate()
    from app.db.session import SessionLocal

    return SessionLocal


@pytest.fixture(autouse=True)
def clean(db):
    """La BD de pruebas se comparte: sin trabajos en cola al empezar ni vivos al terminar."""
    with db() as s:
        url = str(s.get_bind().engine.url)
    if "tests/output" not in url.replace("\\", "/"):
        pytest.skip(f"La BD no es la de pruebas ({url}); no se cancela nada.")

    def purge():
        with db() as s:
            for table in ("jobs", "playground_runs"):
                s.execute(worker.text(f"UPDATE {table} SET status='cancelled' WHERE status IN ('queued','running')"))
            s.commit()
    purge()
    yield
    purge()


def _job(db, options=None, status="queued", worker_id=None, heartbeat=None, updated=None) -> int:
    from app.db.models import Document, Job

    with db() as s:
        job = Job(document=Document(original_name="l.pdf", path="/nonexistent.pdf", sha256=f"lanes{next(_seq)}",
                                    page_count=1),
                  status=status, options=options if options is not None else {}, worker_id=worker_id,
                  heartbeat_at=heartbeat, **({"updated_at": updated} if updated else {}))
        s.add(job)
        s.commit()
        return job.id


def _run(db, status="queued", worker_id=None, heartbeat=None, updated=None) -> int:
    from app.db.models import PlaygroundRun

    job_id = _job(db, status="done")
    with db() as s:
        run = PlaygroundRun(job_id=job_id, task="translate", pages="1", status=status, variants=[], results=[],
                            worker_id=worker_id, heartbeat_at=heartbeat,
                            **({"updated_at": updated} if updated else {}))
        s.add(run)
        s.commit()
        return run.id


def _get(db, model, row_id):
    with db() as s:
        row = s.get(model, row_id)
        return SimpleNamespace(status=row.status, worker_id=row.worker_id, heartbeat_at=row.heartbeat_at)


def _ago(seconds: float) -> datetime:
    return datetime.now(timezone.utc) - timedelta(seconds=seconds)


# ---------- reclamo atómico y propiedad ----------

def test_dos_claim_job_concurrentes_solo_uno_obtiene_el_trabajo(db):
    from app.db.models import Job

    job_id = _job(db)
    results, barrier = [], threading.Barrier(6)

    def go(i):
        barrier.wait()
        results.append(worker.claim_job(f"w{i}"))

    threads = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(r for r in results if r is not None) == [job_id]
    row = _get(db, Job, job_id)
    assert row.status == "running" and row.worker_id in {f"w{i}" for i in range(6)}
    assert row.heartbeat_at is not None


def test_claim_run_deja_dueno_y_latido(db):
    from app.db.models import PlaygroundRun

    run_id = _run(db)
    assert pg.claim_run("w1") == run_id
    row = _get(db, PlaygroundRun, run_id)
    assert (row.status, row.worker_id) == ("running", "w1") and row.heartbeat_at is not None
    assert pg.claim_run("w2") is None


def test_claim_sin_argumentos_conserva_el_comportamiento(db):
    from app.db.models import Job

    job_id = _job(db)
    assert worker.claim_job() == job_id
    assert _get(db, Job, job_id).worker_id is None


# ---------- recuperación de huérfanos ----------

def test_recover_no_devuelve_lo_vivo_de_otro_worker(db):
    from app.db.models import Job

    vivo = _job(db, status="running", worker_id="A", heartbeat=_ago(5))
    viejo = _job(db, status="running", worker_id="A", heartbeat=_ago(600))
    nulo = _job(db, status="running", worker_id="A", heartbeat=None, updated=_ago(600))
    propio = _job(db, status="running", worker_id="B", heartbeat=_ago(5))
    worker.recover_orphans("B")  # periódica: solo caducados
    assert _get(db, Job, vivo).status == "running"
    assert _get(db, Job, propio).status == "running"
    for caducado in (viejo, nulo):
        row = _get(db, Job, caducado)
        assert (row.status, row.worker_id, row.heartbeat_at) == ("queued", None, None)


def test_latido_nulo_con_updated_at_reciente_no_se_recupera_por_caducidad(db):
    from app.db.models import Job, PlaygroundRun

    reciente = _job(db, status="running", worker_id="A", heartbeat=None, updated=_ago(5))
    viejo = _job(db, status="running", worker_id="A", heartbeat=None, updated=_ago(600))
    run_reciente = _run(db, "running", "A", None, updated=_ago(5))
    run_viejo = _run(db, "running", "A", None, updated=_ago(600))
    worker.recover_orphans("B")
    assert _get(db, Job, reciente).status == "running"
    assert _get(db, PlaygroundRun, run_reciente).status == "running"
    assert _get(db, Job, viejo).status == "queued"
    assert _get(db, PlaygroundRun, run_viejo).status == "queued"
    propio = _job(db, status="running", worker_id="B", heartbeat=None, updated=_ago(5))
    worker.recover_orphans("B", include_own=True)  # lo propio se recupera al instante
    assert _get(db, Job, propio).status == "queued"
    assert _get(db, Job, reciente).status == "running"  # lo ajeno y reciente sigue


def test_umbral_de_caducidad_por_defecto_es_300():
    import inspect

    assert worker.STALE_AFTER_S == 300
    assert inspect.signature(worker.recover_orphans).parameters["stale_after_s"].default == 300


def test_latido_de_hace_200s_sigue_vivo_con_el_umbral_por_defecto(db):
    from app.db.models import Job

    vivo = _job(db, status="running", worker_id="A", heartbeat=_ago(200))
    worker.recover_orphans("B")
    assert _get(db, Job, vivo).status == "running"


def test_recover_al_arrancar_devuelve_lo_propio_y_limpia_dueno(db):
    from app.db.models import Job

    ajeno = _job(db, status="running", worker_id="A", heartbeat=_ago(5))
    propio = _job(db, status="running", worker_id="B", heartbeat=_ago(5))
    worker.recover_orphans("B", include_own=True)
    assert _get(db, Job, ajeno).status == "running"
    row = _get(db, Job, propio)
    assert (row.status, row.worker_id, row.heartbeat_at) == ("queued", None, None)


def test_recover_cubre_el_playground(db):
    from app.db.models import PlaygroundRun

    vivo = _run(db, "running", "A", _ago(5))
    viejo = _run(db, "running", "A", _ago(600))
    propio = _run(db, "running", "B", _ago(5))
    worker.recover_orphans("B", include_own=True)
    assert _get(db, PlaygroundRun, vivo).status == "running"
    for rid in (viejo, propio):
        row = _get(db, PlaygroundRun, rid)
        assert (row.status, row.worker_id, row.heartbeat_at) == ("queued", None, None)


def test_recover_sin_argumentos_devuelve_todo_lo_running(db):
    from app.db.models import Job

    vivo = _job(db, status="running", worker_id="A", heartbeat=_ago(1))
    worker.recover_orphans()
    assert _get(db, Job, vivo).status == "queued"


# ---------- carriles ----------

def test_carril_short_solo_toma_recomposiciones(db):
    from app.db.models import Job

    largo = _job(db, {"mode": "translate"})
    recomponer = _job(db, {"recompose": [3, 4]})
    assert worker.claim_job("s", "short") == recomponer
    assert worker.claim_job("s", "short") is None
    assert _get(db, Job, largo).status == "queued"


def test_carril_long_toma_los_demas_y_nunca_recomposiciones(db):
    traducir = _job(db, {})
    recomponer = _job(db, {"recompose": [1]})
    digitalizar = _job(db, {"mode": "digitize"})
    preparar = _job(db, {"mode": "prepare"})
    vacia = _job(db, {"recompose": []})  # `process` la trata como traducción normal
    tomados = []
    while (jid := worker.claim_job("l", "long")) is not None:
        tomados.append(jid)
    assert tomados == [traducir, digitalizar, preparar, vacia]
    assert worker.claim_job("s", "short") == recomponer


def test_carril_all_conserva_el_orden_por_id(db):
    ids = [_job(db, {}), _job(db, {"recompose": [2]}), _job(db, {"mode": "digitize"})]
    tomados = []
    while (jid := worker.claim_job("a", "all")) is not None:
        tomados.append(jid)
    assert tomados == ids


def test_carril_invalido_falla_con_mensaje_claro(db, monkeypatch):
    with pytest.raises(ValueError, match="WORKER_LANE inválido"):
        worker.claim_job("x", "rapido")
    with pytest.raises(ValueError, match="WORKER_LANE inválido"):
        worker.validate_lane("rapido")
    # el error aparece al arrancar el worker, no al importar la configuración
    from app.config import Settings

    assert Settings(worker_lane="rapido").worker_lane == "rapido"
    monkeypatch.setattr(worker, "get_settings", lambda: SimpleNamespace(worker_lane="rapido", worker_id=""))
    with pytest.raises(ValueError, match="all, long, short"):
        worker.main()


def test_configuracion_por_defecto():
    from app.config import Settings

    st = Settings()
    assert st.worker_lane == "all"
    assert worker.validate_lane(st.worker_lane) == "all"
    assert worker.validate_lane(" SHORT ") == "short"


def test_identidad_usa_worker_id_o_el_host(monkeypatch):
    monkeypatch.setattr(worker, "get_settings", lambda: SimpleNamespace(worker_id="worker-fast"))
    assert worker.worker_identity() == "worker-fast"
    monkeypatch.setattr(worker, "get_settings", lambda: SimpleNamespace(worker_id=""))
    monkeypatch.setattr(worker.socket, "gethostname", lambda: "mi-host")
    assert worker.worker_identity() == "mi-host"


# ---------- el paso del bucle ----------

@pytest.fixture
def fakes(db, monkeypatch):
    """process y execute falsos: cierran la fila y anotan quién la ejecutó."""
    done = []

    def process(job_id):
        with db() as s:
            worker.close_job(s, job_id, status="done")
        done.append(("job", job_id))

    def execute(run_id):
        with db() as s:
            s.execute(worker.text("UPDATE playground_runs SET status='done' WHERE id=:i"), {"i": run_id})
            s.commit()
        done.append(("run", run_id))

    monkeypatch.setattr(worker, "process", process)
    monkeypatch.setattr(pg, "execute", execute)
    return done


@pytest.mark.parametrize("lane", ["short", "all"])
def test_paso_atiende_playground_en_short_y_all(db, fakes, lane):
    run_id = _run(db)
    assert worker.step(lane, "w") is True
    assert fakes == [("run", run_id)]
    assert worker.step(lane, "w") is False


def test_paso_nunca_atiende_playground_en_long(db, fakes):
    from app.db.models import PlaygroundRun

    run_id = _run(db)
    assert worker.step("long", "w") is False
    assert fakes == [] and _get(db, PlaygroundRun, run_id).status == "queued"


def test_paso_all_atiende_libros_antes_que_playground(db, fakes):
    run_id = _run(db)
    job_id = _job(db, {})
    assert worker.step("all", "w") and worker.step("all", "w")
    assert fakes == [("job", job_id), ("run", run_id)]


def test_paso_respeta_el_carril_de_los_libros(db, fakes):
    largo, corto = _job(db, {}), _job(db, {"recompose": [1]})
    assert worker.step("short", "w") and not worker.step("short", "w")
    assert fakes == [("job", corto)]
    assert worker.step("long", "w") and fakes[-1] == ("job", largo)


def test_safe_step_registra_el_fallo_y_continua(monkeypatch, caplog):
    monkeypatch.setattr(worker, "RETRY_WAIT_S", 0)
    calls = []

    def step(lane, wid):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database is locked")
        return True

    monkeypatch.setattr(worker, "step", step)
    with caplog.at_level("ERROR", logger="worker"):
        assert worker.safe_step("all", "w") is False
    assert "Falló un paso del worker" in caplog.text and "database is locked" in caplog.text
    assert worker.safe_step("all", "w") is True  # la siguiente iteración sigue funcionando


def test_safe_step_no_captura_interrupciones(monkeypatch):
    def step(lane, wid):
        raise KeyboardInterrupt

    monkeypatch.setattr(worker, "step", step)
    with pytest.raises(KeyboardInterrupt):
        worker.safe_step("all", "w")


# ---------- latido ----------

def test_latido_se_actualiza_mientras_corre_y_se_detiene_al_terminar(db):
    from app.db.models import Job

    old = _ago(3600)
    job_id = _job(db, status="running", worker_id="w", heartbeat=old)
    with worker.Heartbeat("jobs", job_id, "w", interval=0.05):
        time.sleep(0.4)
        mid = _get(db, Job, job_id).heartbeat_at
        assert mid > old.replace(tzinfo=None)
    time.sleep(0.2)
    final = _get(db, Job, job_id).heartbeat_at
    time.sleep(0.3)
    assert _get(db, Job, job_id).heartbeat_at == final  # ya no late


def test_latido_no_toca_filas_de_otro_dueno_ni_cerradas(db):
    from app.db.models import Job

    old = _ago(3600)
    ajeno = _job(db, status="running", worker_id="otro", heartbeat=old)
    cerrado = _job(db, status="done", worker_id="w", heartbeat=old)
    with worker.Heartbeat("jobs", ajeno, "w", interval=0.05), worker.Heartbeat("jobs", cerrado, "w", interval=0.05):
        time.sleep(0.3)
    expected = old.replace(tzinfo=None)
    assert _get(db, Job, ajeno).heartbeat_at == expected
    assert _get(db, Job, cerrado).heartbeat_at == expected


def test_fallo_del_latido_se_registra_y_no_tumba_el_trabajo(db, monkeypatch, caplog):
    job_id = _job(db, status="running", worker_id="w", heartbeat=_ago(1))
    hb = worker.Heartbeat("jobs", job_id, "w", interval=0.02)

    def boom():
        raise RuntimeError("BD bloqueada")

    monkeypatch.setattr(hb, "beat", boom)
    with caplog.at_level("ERROR", logger="worker"):
        with hb:
            time.sleep(0.2)
            result = "el trabajo sigue"
    assert result == "el trabajo sigue"
    assert "No se pudo registrar el latido" in caplog.text


def test_paso_mantiene_el_latido_mientras_dura_process(db, monkeypatch):
    from app.db.models import Job

    monkeypatch.setattr(worker, "HEARTBEAT_INTERVAL_S", 0.05)
    job_id = _job(db, {})
    seen = {}

    def slow_process(jid):
        with db() as s:  # envejecemos el latido; el hilo debe renovarlo
            s.execute(worker.text("UPDATE jobs SET heartbeat_at='2000-01-01 00:00:00.000000' WHERE id=:i"),
                      {"i": jid})
            s.commit()
        time.sleep(0.4)
        seen["hb"] = _get(db, Job, jid).heartbeat_at
        with db() as s:
            worker.close_job(s, jid, status="done")

    monkeypatch.setattr(worker, "process", slow_process)
    assert worker.step("long", "w")
    assert seen["hb"].year > 2000
    assert _get(db, Job, job_id).worker_id == "w"


# ---------- caché con dos escritores ----------

def test_dos_sesiones_guardan_la_misma_clave_sin_fallar(db):
    from app.db.cache import SqlCache
    from app.db.models import TranslationCache

    key = f"lanes-{next(_seq)}"
    with db() as s1, db() as s2:
        c1, c2 = SqlCache(s1), SqlCache(s2)
        c1.set(key, "uno", "m")
        c2.set(key, "dos", "m")
        c1.flush()
        c2.flush()
    with db() as s:
        assert s.get(TranslationCache, key).translation == "dos"


# ---------- integración: un libro largo no frena una recomposición ----------

def test_recomposicion_no_espera_al_libro_largo(db, monkeypatch):
    from app.db.models import Job

    largo = _job(db, {})
    soltar, empezo = threading.Event(), threading.Event()
    ejecutados = []

    def process(job_id):
        ejecutados.append(job_id)
        if job_id == largo:
            empezo.set()
            soltar.wait(timeout=20)  # el libro sigue «en curso»
        with db() as s:
            worker.close_job(s, job_id, status="done")

    monkeypatch.setattr(worker, "process", process)
    t = threading.Thread(target=worker.step, args=("long", "worker"), daemon=True)
    t.start()
    try:
        assert empezo.wait(timeout=10)
        assert _get(db, Job, largo).status == "running"
        corto = _job(db, {"recompose": [5]})
        # el carril corto la toma y la completa mientras el libro largo sigue ocupado
        assert worker.step("short", "worker-fast") is True
        assert _get(db, Job, largo).status == "running"
        row = _get(db, Job, corto)
        assert (row.status, row.worker_id) == ("done", "worker-fast")
        assert ejecutados == [largo, corto]
        # y el carril corto no se lleva libros largos
        otro = _job(db, {})
        assert worker.step("short", "worker-fast") is False
        assert _get(db, Job, otro).status == "queued"
    finally:
        soltar.set()
        t.join(timeout=10)
    assert _get(db, Job, largo).status == "done"


# ---------- CLI ----------

def test_active_jobs_muestra_el_worker_id(db, capsys):
    from app import cli

    con = _job(db, status="running", worker_id="worker-fast")
    sin = _job(db)
    cli.cmd_active_jobs(None)
    lines = capsys.readouterr().out.splitlines()
    assert f"{con} running upload worker-fast" in lines
    assert f"{sin} queued upload -" in lines
