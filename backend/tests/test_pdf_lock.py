"""Cerrojo de PyMuPDF en el proceso api (rendimiento-09)."""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import pytest

from .conftest import auth_client


@pytest.fixture(scope="module")
def ctx(tmp_path_factory, sample_pdf):
    os.environ["FAKE_TRANSLATOR"] = "true"
    os.environ["DATA_DIR"] = str(tmp_path_factory.mktemp("data_pdf_lock"))
    from app.config import get_settings

    get_settings.cache_clear()
    from app.cli import migrate

    migrate()
    from app import worker
    from app.main import app

    owner = auth_client(app, "user")
    r = owner.post("/api/jobs", files={"file": ("mio.pdf", sample_pdf.read_bytes(), "application/pdf")},
                   data={"rights_confirmed": "true"})
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    while (claimed := worker.claim_job()) is not None:
        worker.process(claimed)
    assert owner.get(f"/api/jobs/{jid}").json()["status"] == "done"
    return {"owner": owner, "job": jid}


def _url(ctx, number=1, version="original"):
    return f"/api/jobs/{ctx['job']}/pages/{number}/preview?version={version}"


def test_ca2_previews_never_overlap_inside_pdf_section(ctx, monkeypatch):
    from app.api import routes_jobs

    state = {"now": 0, "max": 0}
    guard = threading.Lock()
    real = pymupdf.open

    def slow_open(*a, **k):
        with guard:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        try:
            time.sleep(0.05)
            return real(*a, **k)
        finally:
            with guard:
                state["now"] -= 1

    monkeypatch.setattr(routes_jobs.pymupdf, "open", slow_open)
    with ThreadPoolExecutor(4) as ex:
        codes = list(ex.map(lambda _: ctx["owner"].get(_url(ctx)).status_code, range(4)))
    assert codes == [200] * 4
    assert state["max"] == 1


def test_ca3_sixteen_concurrent_previews_match_serial(ctx):
    serial = ctx["owner"].get(_url(ctx))
    assert serial.status_code == 200
    with ThreadPoolExecutor(16) as ex:
        results = list(ex.map(lambda _: ctx["owner"].get(_url(ctx)), range(16)))
    assert [r.status_code for r in results] == [200] * 16
    assert all(r.content == serial.content for r in results)


def test_ca4_pdf_access_is_reentrant():
    from app.pdf_lock import pdf_access

    done = threading.Event()

    def nested():
        with pdf_access():
            with pdf_access():
                with pdf_access():
                    done.set()

    t = threading.Thread(target=nested, daemon=True)
    t.start()
    t.join(timeout=5)
    assert done.is_set() and not t.is_alive()


def test_ca4_lock_serializes_between_threads():
    from app.pdf_lock import pdf_access

    held, release, got = threading.Event(), threading.Event(), threading.Event()

    def holder():
        with pdf_access():
            held.set()
            release.wait(5)

    def waiter():
        with pdf_access():
            got.set()

    h = threading.Thread(target=holder, daemon=True)
    h.start()
    assert held.wait(5)
    w = threading.Thread(target=waiter, daemon=True)
    w.start()
    assert not got.wait(0.2)  # mientras otro hilo lo tiene, no entra
    release.set()
    assert got.wait(5)
    h.join(5)
    w.join(5)


def test_ca5_worker_cli_and_pipeline_do_not_use_pdf_lock():
    app_dir = Path(__file__).resolve().parent.parent / "app"
    files = [app_dir / "worker.py", app_dir / "cli.py", *sorted((app_dir / "pipeline").glob("*.py"))]
    assert len(files) > 3
    for f in files:
        assert "pdf_lock" not in f.read_text(encoding="utf-8"), f.name


def test_304_does_not_take_the_lock(ctx):
    from app.pdf_lock import pdf_access

    etag = ctx["owner"].get(_url(ctx)).headers["etag"]
    held, release = threading.Event(), threading.Event()

    def holder():
        with pdf_access():
            held.set()
            release.wait(10)

    h = threading.Thread(target=holder, daemon=True)
    h.start()
    assert held.wait(5)
    try:
        with ThreadPoolExecutor(1) as ex:
            fut = ex.submit(lambda: ctx["owner"].get(_url(ctx), headers={"If-None-Match": etag}))
            r = fut.result(timeout=5)  # si tomara el cerrojo, se quedaría esperando
        assert r.status_code == 304
    finally:
        release.set()
        h.join(5)
