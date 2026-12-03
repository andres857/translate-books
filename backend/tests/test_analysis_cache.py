"""Caché del análisis + OCR junto al PDF subido (ficha rendimiento 05)."""
import dataclasses
import gzip
import json
import logging
import shutil
from pathlib import Path

import pymupdf
import pytest

from app.pipeline import analysis_cache as ac
from app.pipeline import runner
from app.pipeline.analyze import analyze
from app.pipeline.runner import PipelineOptions, prepare_book, run_pipeline
from app.pipeline.translate import DictCache, FakeTranslator
from app.pipeline.types import PageInfo, Segment, Style

from .conftest import OUT

TERMS = {"Kim Farley": "NAME", "Carole Taylor": "NAME", "Jane Ewart": "NAME"}


class _Settings:
    def __init__(self, uploads: Path, outputs: Path):
        self.uploads_dir, self.outputs_dir = uploads, outputs


@pytest.fixture
def uploads(tmp_path, monkeypatch):
    up = tmp_path / "uploads"
    up.mkdir()
    monkeypatch.setattr(ac, "get_settings", lambda: _Settings(up, tmp_path / "outputs"))
    return up


@pytest.fixture
def book_pdf(uploads, sample_pdf):
    folder = uploads / "abc123"
    folder.mkdir()
    return Path(shutil.copy(sample_pdf, folder / "original.pdf"))


def _cache_files(pdf: Path) -> list[Path]:
    return sorted(pdf.parent.glob(ac.CACHE_GLOB))


def _shape(v):
    """Tipos anidados: las tuplas deben seguir siendo tuplas tras la ida y vuelta."""
    if isinstance(v, (tuple, list)):
        return (type(v).__name__, [_shape(x) for x in v])
    if isinstance(v, dict):
        return {k: _shape(x) for k, x in v.items()}
    return type(v).__name__


def _assert_same(a: list[PageInfo], b: list[PageInfo]):
    assert [dataclasses.asdict(p) for p in a] == [dataclasses.asdict(p) for p in b]
    for pa, pb in zip(a, b, strict=True):
        assert type(pa) is type(pb) is PageInfo
        for sa, sb in zip(pa.segments, pb.segments, strict=True):
            assert type(sa) is type(sb) is Segment and type(sa.style) is type(sb.style) is Style
            for f in dataclasses.fields(Segment):
                assert _shape(getattr(sa, f.name)) == _shape(getattr(sb, f.name)), f.name
            for f in dataclasses.fields(Style):
                assert _shape(getattr(sa.style, f.name)) == _shape(getattr(sb.style, f.name)), f.name


def _rotated_pdf(path: Path) -> Path:
    doc = pymupdf.open()
    p = doc.new_page(width=420, height=595)
    p.insert_text((60, 500), "Vertical text running upwards along the margin", fontsize=11, fontname="helv", rotate=90)
    p.insert_text((350, 100), "Vertical text running downwards here", fontsize=11, fontname="helv", rotate=270)
    p.insert_textbox(pymupdf.Rect(100, 80, 330, 200), "Horizontal body paragraph of the page. " * 4,
                     fontsize=10, fontname="helv")
    doc.save(path)
    return path


def _full_page() -> PageInfo:
    """Página a mano con TODOS los campos poblados (texto curvo y bloque de OCR incluidos)."""
    style = Style(font="Serif-Bold", size=11.5, color="#112233", bold=True, italic=True, serif=True, mono=True,
                  align="justify", line_height=1.35, variants={"bold": "B", "italic": "I"}, bold_scale=1.25)
    curved = Segment(
        key="p007_s001", page_no=7, bbox=(1.5, 2.5, 3.5, 4.5), line_rects=[(1.0, 2.0, 3.0, 4.0), (5.0, 6.0, 7.0, 8.0)],
        style=style, text="Curved", html="<b>Curved</b>", baseline=12.25, rotation=90, origin=(9.5, 10.5),
        block_type="heading", action="keep", protected="__X__", placeholders={"__X__": "Curved"},
        translation="Curvo", issues=["a", "b"], fit_scale=0.8, ocr_confidence=None,
        path=[(0.0, 0.0), (1.0, 2.0), (3.0, 4.5)], small_chars={" ": (4.5, 1.25), "-": (3.0, 0.5)},
        edited=True, natural_width=True, role="field")
    ocr = Segment(
        key="p007_s002", page_no=7, bbox=(10.0, 20.0, 30.0, 40.0), line_rects=[(10.0, 20.0, 30.0, 40.0)],
        style=Style(), text="Scanned text", html="Scanned text", block_type="ocr", action="review",
        ocr_confidence=71.5, role="figure")
    return PageInfo(number=7, width=420.0, height=595.0, rotation=90, kind="mixed", image_count=3, drawing_count=4,
                    text_chars=99, segments=[curved, ocr], needs_review=True, review_reasons=["x", "y"])


def _clean_for_cache(pages: list[PageInfo]) -> None:
    """Lo guardado nunca lleva traducción: la deja en su estado de análisis."""
    for p in pages:
        for s in p.segments:
            s.translation, s.protected, s.fit_scale, s.placeholders = None, None, None, {}


# ---------------------------------------------------------------- ida y vuelta
def test_roundtrip_analyze_sample_and_rotated(book_pdf, tmp_path, uploads):
    rot_dir = uploads / "rot"
    rot_dir.mkdir()
    rot_pdf = _rotated_pdf(rot_dir / "original.pdf")
    for pdf in (book_pdf, rot_pdf):
        with pymupdf.open(pdf) as doc:
            pages = analyze(doc)
        ac.save(pdf, "k", pages, ["aviso ñ"])
        loaded = ac.load(pdf, "k")
        assert loaded is not None
        pages2, warns = loaded
        assert warns == ["aviso ñ"]
        _assert_same(pages, pages2)
    # la página rotada contiene realmente bloques rotados y tuplas
    assert any(s.rotation in (90, 270) for p in pages for s in p.segments)
    assert isinstance(pages[0].segments[0].bbox, tuple) and isinstance(pages[0].segments[0].line_rects[0], tuple)


def test_roundtrip_handmade_curved_and_ocr_all_fields(book_pdf):
    page = _full_page()
    ac.save(book_pdf, "k", [page], [])
    pages2, _ = ac.load(book_pdf, "k")
    _assert_same([page], pages2)
    c = pages2[0].segments[0]
    assert isinstance(c.path[1], tuple) and isinstance(c.small_chars[" "], tuple) and isinstance(c.origin, tuple)
    assert c.small_chars == {" ": (4.5, 1.25), "-": (3.0, 0.5)} and c.edited and c.natural_width
    assert pages2[0].segments[1].ocr_confidence == 71.5 and pages2[0].segments[1].path is None


def test_roundtrip_preserves_int_float_none_and_sets():
    data = ac._enc({"a": 1, "b": 1.0, "c": None, "d": {1, 2}, "e": ((1, 2), [(3, 4)])})
    assert ac._dec(json.loads(json.dumps(data))) == {"a": 1, "b": 1.0, "c": None, "d": {1, 2}, "e": ((1, 2), [(3, 4)])}
    out = ac._dec(json.loads(json.dumps(data)))
    assert type(out["a"]) is int and type(out["b"]) is float and type(out["e"]) is tuple and type(out["e"][1][0]) is tuple


def test_unfaithful_value_is_not_cached(book_pdf):
    page = _full_page()
    page.segments[0].bbox = pymupdf.Rect(1, 2, 3, 4)  # tipo no serializable de forma fiel
    ac.save(book_pdf, "k", [page], [])
    assert _cache_files(book_pdf) == [] and ac.load(book_pdf, "k") is None


# ---------------------------------------------------------------- segunda ejecución
def _count_analyze(monkeypatch):
    calls = {"n": 0}
    real = runner.analyze

    def counting(*a, **k):
        calls["n"] += 1
        return real(*a, **k)

    monkeypatch.setattr(runner, "analyze", counting)
    return calls


def _blocks(res):
    return [dataclasses.asdict(p) for p in res.pages]


def _pdf_texts(path):
    with pymupdf.open(path) as d:
        return [p.get_text() for p in d]


def test_second_run_pipeline_skips_analyze_and_matches(book_pdf, monkeypatch):
    calls = _count_analyze(monkeypatch)
    opts = PipelineOptions(detect_names=False)
    r1 = run_pipeline(book_pdf, OUT / "ac_run1", FakeTranslator(0.3), DictCache(), dict(TERMS), {}, opts)
    assert calls["n"] == 1 and len(_cache_files(book_pdf)) == 1
    r2 = run_pipeline(book_pdf, OUT / "ac_run2", FakeTranslator(0.3), DictCache(), dict(TERMS), {}, opts)
    assert calls["n"] == 1  # la segunda pasada no analiza
    assert _blocks(r1) == _blocks(r2)
    assert _pdf_texts(r1.output_pdf) == _pdf_texts(r2.output_pdf)
    rep1, rep2 = dict(r1.report), dict(r2.report)
    assert "tiempos_por_etapa_s" in rep1
    rep1.pop("tiempos_por_etapa_s")
    rep2.pop("tiempos_por_etapa_s")
    assert rep1 == rep2


def test_second_prepare_book_skips_analyze_and_matches(book_pdf, monkeypatch):
    calls = _count_analyze(monkeypatch)
    ticks1, ticks2 = [], []
    b1 = prepare_book(book_pdf, dict(TERMS), PipelineOptions(), lambda *a: ticks1.append(a))
    b2 = prepare_book(book_pdf, dict(TERMS), PipelineOptions(), lambda *a: ticks2.append(a))
    assert calls["n"] == 1
    assert [dataclasses.asdict(p) for p in b1.pages] == [dataclasses.asdict(p) for p in b2.pages]
    assert (b1.title, b1.warnings) == (b2.title, b2.warnings)
    # mismo progreso: el análisis y las etapas siguientes se informan igual; el OCR llega al mismo punto final
    def pick(ticks, stage):
        return [x for x in ticks if x[0] == stage]

    assert pick(ticks1, "analyze") == pick(ticks2, "analyze")
    assert pick(ticks1, "protect") == pick(ticks2, "protect")
    assert pick(ticks1, "ocr")[-1:] == pick(ticks2, "ocr")[-1:]


def test_prepare_then_translate_analyzes_once(book_pdf, monkeypatch):
    calls = _count_analyze(monkeypatch)
    prepare_book(book_pdf, dict(TERMS), PipelineOptions())
    res = run_pipeline(book_pdf, OUT / "ac_prep_then_run", FakeTranslator(0.3), DictCache(), dict(TERMS), {},
                       PipelineOptions(detect_names=False))
    assert calls["n"] == 1
    assert res.report["validaciones"]["traduccion_completa"]


def test_cached_warnings_are_restored(book_pdf, monkeypatch):
    monkeypatch.setattr(runner, "ocr_available", lambda: False)  # advertencia "OCR no disponible" (fingerprint distinto)
    monkeypatch.setattr("app.pipeline.ocr.ocr_available", lambda: False)
    b1 = prepare_book(book_pdf, dict(TERMS), PipelineOptions())
    calls = _count_analyze(monkeypatch)
    b2 = prepare_book(book_pdf, dict(TERMS), PipelineOptions())
    assert calls["n"] == 0 and b1.warnings == b2.warnings
    assert any("OCR no disponible" in w for w in b2.warnings)


# ---------------------------------------------------------------- invalidación y errores
def test_changed_fingerprint_recalculates(book_pdf, monkeypatch):
    calls = _count_analyze(monkeypatch)
    prepare_book(book_pdf, {}, PipelineOptions())
    prepare_book(book_pdf, {}, PipelineOptions())
    assert calls["n"] == 1
    monkeypatch.setattr(ac, "fingerprint", lambda: "otra-huella")  # cambia una de sus entradas
    prepare_book(book_pdf, {}, PipelineOptions())
    assert calls["n"] == 2 and len(_cache_files(book_pdf)) == 2


def test_fingerprint_reacts_to_its_inputs(monkeypatch):
    base = ac.fingerprint()
    assert base == ac.fingerprint()
    monkeypatch.setattr(ac.pymupdf, "VersionBind", "0.0.0-otra")
    assert ac.fingerprint() != base


def test_ocr_options_change_the_cache_file(book_pdf, monkeypatch):
    calls = _count_analyze(monkeypatch)
    prepare_book(book_pdf, {}, PipelineOptions(ocr=True))
    prepare_book(book_pdf, {}, PipelineOptions(ocr=False))
    assert calls["n"] == 2 and len(_cache_files(book_pdf)) == 2
    prepare_book(book_pdf, {}, PipelineOptions(ocr=False))
    assert calls["n"] == 2


@pytest.mark.parametrize("content", [b"esto no es gzip", None])
def test_corrupt_cache_recalculates_with_warning(book_pdf, monkeypatch, caplog, content):
    prepare_book(book_pdf, {}, PipelineOptions())
    (f,) = _cache_files(book_pdf)
    if content is None:  # gzip válido pero JSON truncado
        content = gzip.compress(b'{"v": 1, "pages": [')
    f.write_bytes(content)
    calls = _count_analyze(monkeypatch)
    with caplog.at_level(logging.WARNING, logger="app.pipeline.analysis_cache"):
        b = prepare_book(book_pdf, dict(TERMS), PipelineOptions())
    assert calls["n"] == 1 and b.pages
    assert any("Caché de análisis ilegible" in r.message for r in caplog.records)
    assert ac.load(book_pdf, "ocr=1|dpi=200|lang=eng") is not None  # se reescribió bien


def test_write_failure_does_not_break_the_job(book_pdf, monkeypatch, caplog):
    def boom(*a, **k):
        raise OSError("disco lleno")

    monkeypatch.setattr(ac.os, "replace", boom)
    with caplog.at_level(logging.WARNING, logger="app.pipeline.analysis_cache"):
        b = prepare_book(book_pdf, {}, PipelineOptions())
    assert b.pages and _cache_files(book_pdf) == [] and not list(book_pdf.parent.glob("*.tmp"))
    assert any("No se pudo guardar" in r.message for r in caplog.records)


# ---------------------------------------------------------------- only_pages y fuera de uploads
def test_only_pages_neither_reads_nor_writes(book_pdf, monkeypatch):
    opts = PipelineOptions(detect_names=False, only_pages={4})
    run_pipeline(book_pdf, OUT / "ac_only", FakeTranslator(0.3), DictCache(), dict(TERMS), {}, opts)
    assert _cache_files(book_pdf) == []
    prepare_book(book_pdf, {}, PipelineOptions())  # hay caché completa
    assert len(_cache_files(book_pdf)) == 1

    def no_load(*a, **k):
        raise AssertionError("only_pages no debe leer la caché")

    def no_save(*a, **k):
        raise AssertionError("only_pages no debe escribir la caché")

    monkeypatch.setattr(ac, "load", no_load)
    monkeypatch.setattr(ac, "save", no_save)
    calls = _count_analyze(monkeypatch)
    res = run_pipeline(book_pdf, OUT / "ac_only2", FakeTranslator(0.3), DictCache(), dict(TERMS), {}, opts)
    assert calls["n"] == 1 and all(not p.segments for p in res.pages if p.number != 4)


def test_pdf_outside_uploads_dir_creates_no_file(uploads, sample_pdf, tmp_path):
    outside = tmp_path / "otro" / "libro.pdf"
    outside.parent.mkdir()
    shutil.copy(sample_pdf, outside)
    assert not ac.enabled_for(outside) and ac.enabled_for(uploads / "x" / "original.pdf")
    prepare_book(outside, {}, PipelineOptions())
    run_pipeline(outside, OUT / "ac_outside", FakeTranslator(0.3), DictCache(), dict(TERMS), {},
                 PipelineOptions(detect_names=False))
    assert _cache_files(outside) == [] and list(tmp_path.rglob("analysis-*")) == []


# ---------------------------------------------------------------- lo guardado
def test_saved_blocks_have_no_translation_state(book_pdf):
    res = run_pipeline(book_pdf, OUT / "ac_saved", FakeTranslator(0.3), DictCache(), dict(TERMS), {},
                       PipelineOptions(detect_names=False))
    # en memoria sí se tradujo y se protegió (el guardado ocurrió antes)
    live = [s for p in res.pages for s in p.segments if s.action == "translate"]
    assert live and any(s.translation for s in live) and any(s.protected for s in live)
    (f,) = _cache_files(book_pdf)
    with gzip.open(f, "rt", encoding="utf-8") as fh:
        raw = json.load(fh)
    segs = [s for p in raw["pages"] for s in p["segments"]]
    assert segs
    assert all(s["translation"] is None and s["protected"] is None and s["fit_scale"] is None for s in segs)
    assert all(s["placeholders"] == {} for s in segs)


# ---------------------------------------------------------------- borrar el libro
def test_delete_job_removes_cache_file(book_pdf, tmp_path, monkeypatch):
    from app import playground as pg
    from app.db.models import Document, Job
    from app.db.session import session_scope

    monkeypatch.setattr(pg, "get_settings", lambda: _Settings(book_pdf.parent.parent, tmp_path / "outputs"))
    prepare_book(book_pdf, {}, PipelineOptions())
    (f,) = _cache_files(book_pdf)
    with session_scope() as s:
        doc = Document(original_name="libro.pdf", path=str(book_pdf), sha256="abc123-ac", page_count=5)
        job = Job(document=doc, status="done", options={})
        s.add(job)
        s.flush()
        paths = pg.delete_job(s, job)
    assert book_pdf.parent in paths  # la carpeta uploads/<sha> (con la caché dentro) se borra con el libro
    for p in paths:
        pg.remove_path(p)
    assert not f.exists() and not book_pdf.parent.exists()
