"""CA-5: el autor de los metadatos del PDF se memoriza por (ruta, mtime_ns); el resumen no reabre el PDF."""
import os
from types import SimpleNamespace

import pymupdf
import pytest

from app.api import routes_admin
from app.api.routes_admin import _pdf_author, book_info


@pytest.fixture(autouse=True)
def _limpia_cache():
    _pdf_author.cache_clear()
    yield
    _pdf_author.cache_clear()


@pytest.fixture
def aperturas(monkeypatch):
    cuenta = {"n": 0}
    real = pymupdf.open

    def contando(*a, **k):
        cuenta["n"] += 1
        return real(*a, **k)

    # Solo el módulo de la API ve el contador; los PDF de la prueba se crean con el pymupdf real.
    monkeypatch.setattr(routes_admin, "pymupdf", SimpleNamespace(open=contando))
    return cuenta


def _pdf(path, author):
    doc = pymupdf.open()
    doc.new_page()
    doc.set_metadata({"author": author})
    doc.save(path)
    doc.close()
    return path


def _job(path, name="libro.pdf"):
    doc = SimpleNamespace(title_es="Título - Sub", title=None, original_name=name, path=str(path))
    return SimpleNamespace(document=doc)


def test_dos_llamadas_abren_el_pdf_una_vez(tmp_path, aperturas):
    job = _job(_pdf(tmp_path / "a.pdf", "Ana Autora"))
    a = book_info(job)["author"]
    b = book_info(job)["author"]
    assert a == b == "Ana Autora"
    assert aperturas["n"] == 1


def test_cambiar_mtime_relee(tmp_path, aperturas):
    p = _pdf(tmp_path / "a.pdf", "Ana Autora")
    job = _job(p)
    assert book_info(job)["author"] == "Ana Autora"
    st = p.stat()
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert book_info(job)["author"] == "Ana Autora"
    assert aperturas["n"] == 2


def test_archivo_inexistente_autor_none_sin_llamar_a_la_cache(tmp_path, aperturas):
    job = _job(tmp_path / "no_existe.pdf")
    assert book_info(job)["author"] is None
    info = _pdf_author.cache_info()
    assert info.currsize == 0 and info.misses == 0
    assert aperturas["n"] == 0


def test_autor_del_nombre_no_abre_el_pdf(tmp_path, aperturas):
    job = _job(_pdf(tmp_path / "a.pdf", "Otro"), name="Libro (Carole Taylor).pdf")
    assert book_info(job)["author"] == "Carole Taylor"
    assert aperturas["n"] == 0
