"""Subidas de libros en streaming: temporal en uploads_dir, SHA-256 incremental y sin PDF entero en memoria."""
import hashlib
import io
import os
from pathlib import Path

import pytest

from .test_files import FakeStorage


class StreamingOnlyStorage(FakeStorage):
    """`download()` falla: solo se puede leer con `download_to`, escribiendo por trozos."""

    def download(self, key):
        raise AssertionError("la API no debe construir el archivo completo en memoria")

    def download_to(self, key, fileobj):
        data = self.objects[key][0]
        for i in range(0, len(data), 1000):
            fileobj.write(data[i:i + 1000])


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    os.environ["FAKE_TRANSLATOR"] = "true"
    os.environ["DATA_DIR"] = str(tmp_path_factory.mktemp("data"))
    from app.config import get_settings

    get_settings.cache_clear()
    from app.cli import migrate

    migrate()
    from app.main import app
    from app.storage import get_storage

    from .conftest import admin_client

    holder = {"storage": FakeStorage()}
    app.dependency_overrides[get_storage] = lambda: holder["storage"]
    yield admin_client(app), holder
    app.dependency_overrides.pop(get_storage, None)
    # la BD de pruebas se comparte entre módulos: no dejar trabajos en cola que otro módulo pueda reclamar
    from app.db.models import Job
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        for job in db.query(Job).filter(Job.status == "queued"):
            job.status = "cancelled"
        db.commit()


def _incoming_left():
    from app.config import get_settings

    return sorted(p.name for p in get_settings().uploads_dir.glob(".incoming-*"))


def _direct(client, data, **form):
    form = {"rights_confirmed": "true", **form}
    return client.post("/api/jobs", data=form, files={"file": ("libro.pdf", data, "application/pdf")})


def _from_upload(client, storage, data, key_name="a", **kw):
    key = f"books/incoming/u{client.user.id}/2026/01/{key_name}.pdf"
    storage.objects[key] = (data, "application/pdf")
    body = {"key": key, "filename": "libro.pdf", "rights_confirmed": True, "mode": "prepare", **kw}
    return key, client.post("/api/jobs/from-upload", json=body)


def _document(job):
    from app.db.models import Document
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        d = db.get(Document, job["document_id"])
        return d.sha256, Path(d.path), d.page_count


def test_from_upload_uses_download_to(ctx, sample_pdf):
    client, holder = ctx
    holder["storage"] = StreamingOnlyStorage()
    try:
        data = sample_pdf.read_bytes()
        key, r = _from_upload(client, holder["storage"], data, "ca1")
        assert r.status_code == 200, r.text
        assert key not in holder["storage"].objects
        assert _incoming_left() == []
    finally:
        holder["storage"] = FakeStorage()


def test_direct_and_s3_give_same_document(ctx, sample_pdf):
    client, holder = ctx
    data = sample_pdf.read_bytes()
    r1 = _direct(client, data)
    assert r1.status_code == 200, r1.text
    _, r2 = _from_upload(client, holder["storage"], data, "ca2")
    assert r2.status_code == 200, r2.text
    sha1, path1, pages1 = _document(r1.json())
    sha2, path2, pages2 = _document(r2.json())
    assert sha1 == sha2 == hashlib.sha256(data).hexdigest()
    assert pages1 == pages2 and pages1 > 0
    assert path1 == path2 and path1.parent.name == sha1 and path1.name == "original.pdf"
    assert path1.read_bytes() == data
    assert _incoming_left() == []


def test_direct_over_limit_is_413_without_temp(ctx, sample_pdf, monkeypatch):
    from app.config import get_settings

    client, _ = ctx
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    r = _direct(client, sample_pdf.read_bytes())
    assert r.status_code == 413 and "límite" in r.json()["detail"]
    assert _incoming_left() == []


def test_direct_errors_leave_no_temp(ctx, sample_pdf):
    client, _ = ctx
    assert _direct(client, b"no es un pdf").status_code == 400
    assert _direct(client, b"%PDF-1.7\nbasura que no se puede abrir").status_code == 400
    assert _direct(client, sample_pdf.read_bytes(), rights_confirmed="false").status_code == 400
    assert _incoming_left() == []


def test_from_upload_errors_leave_no_temp_and_delete_object(ctx, sample_pdf):
    client, holder = ctx
    storage = holder["storage"]
    key, r = _from_upload(client, storage, b"no es pdf", "e1")
    assert r.status_code == 400 and key not in storage.objects
    key, r = _from_upload(client, storage, b"%PDF-1.7\ndanado", "e2")
    assert r.status_code == 400 and key not in storage.objects
    key, r = _from_upload(client, storage, sample_pdf.read_bytes(), "e3", rights_confirmed=False)
    assert r.status_code == 400 and key not in storage.objects
    assert _incoming_left() == []


def test_same_pdf_twice_keeps_original(ctx, sample_pdf):
    client, _ = ctx
    data = sample_pdf.read_bytes()
    r1 = _direct(client, data)
    assert r1.status_code == 200
    _, path, _ = _document(r1.json())
    st1 = path.stat()
    r2 = _direct(client, data)
    assert r2.status_code == 200
    _, path2, _ = _document(r2.json())
    assert path2 == path and path.read_bytes() == data
    assert path.stat().st_ino == st1.st_ino and path.stat().st_mtime_ns == st1.st_mtime_ns
    assert _incoming_left() == []


def test_port_download_to_default_uses_download():
    storage = FakeStorage()
    storage.objects["k"] = (b"contenido", "application/pdf")
    buf = io.BytesIO()
    storage.download_to("k", buf)
    assert buf.getvalue() == b"contenido"
