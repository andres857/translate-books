"""Vista previa con ETag / Cache-Control y 304 sin abrir el PDF (rendimiento-08)."""
import os

import pymupdf
import pytest

from .conftest import auth_client


@pytest.fixture(scope="module")
def ctx(tmp_path_factory, sample_pdf):
    os.environ["FAKE_TRANSLATOR"] = "true"
    os.environ["DATA_DIR"] = str(tmp_path_factory.mktemp("data_preview_cache"))
    from app.config import get_settings

    get_settings.cache_clear()
    from app.cli import migrate

    migrate()
    from fastapi.testclient import TestClient

    from app import worker
    from app.main import app

    owner, other = auth_client(app, "user"), auth_client(app, "user")
    r = owner.post("/api/jobs", files={"file": ("mio.pdf", sample_pdf.read_bytes(), "application/pdf")},
                   data={"rights_confirmed": "true"})
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    while (claimed := worker.claim_job()) is not None:
        worker.process(claimed)
    assert owner.get(f"/api/jobs/{jid}").json()["status"] == "done"
    return {"anon": TestClient(app), "owner": owner, "other": other, "job": jid}


def _url(ctx, number=1, version="translated", dpi=None):
    q = f"?version={version}" + (f"&dpi={dpi}" if dpi is not None else "")
    return f"/api/jobs/{ctx['job']}/pages/{number}/preview{q}"


def _translated_path(ctx):
    from app.db.models import Job
    from app.db.session import session_scope

    with session_scope() as db:
        return db.get(Job, ctx["job"]).output_path


def test_ca1_etag_and_cache_control_per_version(ctx):
    t = ctx["owner"].get(_url(ctx, version="translated"))
    assert t.status_code == 200 and t.headers["content-type"] == "image/png"
    assert t.headers["etag"].startswith('"') and t.headers["etag"].endswith('"') and len(t.headers["etag"]) == 34
    assert t.headers["cache-control"] == "private, no-cache"
    o = ctx["owner"].get(_url(ctx, version="original"))
    assert o.status_code == 200
    assert o.headers["etag"] and o.headers["cache-control"] == "private, max-age=86400"
    assert "public" not in t.headers["cache-control"] + o.headers["cache-control"]


def test_ca2_matching_etag_gives_304_without_opening_pdf(ctx, monkeypatch):
    from app.api import routes_jobs

    etag = ctx["owner"].get(_url(ctx)).headers["etag"]
    opened = []
    real = pymupdf.open

    def counting_open(*a, **k):
        opened.append(a)
        return real(*a, **k)

    monkeypatch.setattr(routes_jobs.pymupdf, "open", counting_open)
    r = ctx["owner"].get(_url(ctx), headers={"If-None-Match": etag})
    assert r.status_code == 304 and r.content == b""
    assert r.headers["etag"] == etag and r.headers["cache-control"] == "private, no-cache"
    assert opened == []
    r = ctx["owner"].get(_url(ctx), headers={"If-None-Match": f'"otro", {etag}'})
    assert r.status_code == 304 and opened == []
    r = ctx["owner"].get(_url(ctx), headers={"If-None-Match": '"distinto"'})
    assert r.status_code == 200 and len(opened) == 1
    assert ctx["owner"].get(_url(ctx), headers={"If-None-Match": "*"}).status_code == 200


def test_ca3_changed_mtime_invalidates_etag(ctx):
    path = _translated_path(ctx)
    before = ctx["owner"].get(_url(ctx))
    st = os.stat(path)
    try:
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        r = ctx["owner"].get(_url(ctx), headers={"If-None-Match": before.headers["etag"]})
        assert r.status_code == 200 and r.content
        assert r.headers["etag"] != before.headers["etag"]
    finally:
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


def test_ca4_page_dpi_version_change_etag_and_dpi_is_clamped(ctx):
    def etag(**kw):
        r = ctx["owner"].get(_url(ctx, **kw))
        assert r.status_code == 200
        return r.headers["etag"]

    base = etag(number=1, dpi=80)
    assert len({base, etag(number=2, dpi=80), etag(number=1, dpi=90), etag(number=1, version="original", dpi=80)}) == 4
    assert etag(dpi=500) == etag(dpi=200)
    assert etag(dpi=1) == etag(dpi=30)


def test_ca5_no_access_gets_404_even_with_valid_etag_and_anon_401(ctx):
    etag = ctx["owner"].get(_url(ctx)).headers["etag"]
    r = ctx["other"].get(_url(ctx), headers={"If-None-Match": etag})
    assert r.status_code == 404 and "etag" not in r.headers
    etag_o = ctx["owner"].get(_url(ctx, version="original")).headers["etag"]
    assert ctx["other"].get(_url(ctx, version="original"), headers={"If-None-Match": etag_o}).status_code == 404
    assert ctx["anon"].get(_url(ctx), headers={"If-None-Match": etag}).status_code == 401


def test_missing_page_still_404_with_non_matching_etag(ctx):
    assert ctx["owner"].get(_url(ctx, number=999, version="original"),
                            headers={"If-None-Match": '"x"'}).status_code == 404
