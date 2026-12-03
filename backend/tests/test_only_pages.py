"""only_pages: analyze y validate trabajan solo sobre las páginas pedidas (recomponer una página no reprocesa el libro)."""
import hashlib
import shutil

import pymupdf

from app.pipeline import analyze as analyze_mod
from app.pipeline import runner
from app.pipeline import validate as validate_mod
from app.pipeline.analyze import analyze
from app.pipeline.runner import PipelineOptions, recompose_page, run_pipeline
from app.pipeline.translate import DictCache, FakeTranslator
from app.pipeline.validate import validate

from .conftest import OUT

TERMS = {"Kim Farley": "NAME", "Carole Taylor": "NAME", "Jane Ewart": "NAME"}
PAGE = 4  # dos columnas, caja de color, diagrama vectorial: lleva _layout_pictures


def _run(pdf, out, only=None):
    opts = PipelineOptions(detect_names=False, only_pages=only)
    return run_pipeline(pdf, out, FakeTranslator(0.3), DictCache(), dict(TERMS), {}, opts)


def _page_texts(path):
    with pymupdf.open(path) as d:
        return [p.get_text() for p in d]


def _low_res_hashes(path):
    """Hash del render a 40 dpi de cada página."""
    with pymupdf.open(path) as d:
        return [hashlib.sha256(p.get_pixmap(dpi=40).samples).hexdigest() for p in d]


def _blocks(res, n):
    p = next(p for p in res.pages if p.number == n)
    return [(s.key, s.translation, s.fit_scale, list(s.issues), s.action) for s in p.segments]


def test_run_pipeline_only_page_analyzes_one_page(sample_pdf, monkeypatch):
    """CA-1: extract_segments 1 vez y _layout_pictures como mucho 1 con only_pages={n}."""
    calls = {"extract": 0, "pictures": 0}
    real_extract, real_pictures = analyze_mod.extract_segments, analyze_mod._layout_pictures

    def extract(*a, **k):
        calls["extract"] += 1
        return real_extract(*a, **k)

    def pictures(*a, **k):
        calls["pictures"] += 1
        return real_pictures(*a, **k)

    monkeypatch.setattr(analyze_mod, "extract_segments", extract)
    monkeypatch.setattr(analyze_mod, "_layout_pictures", pictures)
    res = _run(sample_pdf, OUT / "only_ca1", {PAGE})
    assert calls["extract"] == 1
    assert calls["pictures"] <= 1
    assert len(res.pages) == 5
    assert [p.number for p in res.pages] == [1, 2, 3, 4, 5]
    assert all(not p.segments for p in res.pages if p.number != PAGE)

    # sin filtro se analizan todas las páginas con texto
    calls.update(extract=0, pictures=0)
    analyze(pymupdf.open(sample_pdf))
    assert calls["extract"] > 1


def test_analyze_only_pages_classifies_others(sample_pdf):
    full = analyze(pymupdf.open(sample_pdf))
    part = analyze(pymupdf.open(sample_pdf), {PAGE})
    assert [p.number for p in part] == [p.number for p in full]
    assert [p.kind for p in part] == [p.kind for p in full]
    assert [(s.key, s.text) for s in part[PAGE - 1].segments] == [(s.key, s.text) for s in full[PAGE - 1].segments]
    for p in part:
        if p.number != PAGE:
            assert not p.segments and not p.needs_review and not p.review_reasons
    assert [p.segments and 1 for p in analyze(pymupdf.open(sample_pdf), set())] == \
        [p.segments and 1 for p in full]


def test_validate_only_pages_inspects_only_that_page(sample_pdf, monkeypatch):
    """CA-2: solo se inspecciona la página pedida y las validaciones globales mantienen sus claves."""
    res = _run(sample_pdf, OUT / "only_ca2_full")
    visited = []
    real = validate_mod._visual_diff_outside_text

    def spy(pa, pb, info, *a, **k):
        visited.append(info.number)
        return real(pa, pb, info, *a, **k)

    monkeypatch.setattr(validate_mod, "_visual_diff_outside_text", spy)
    full = validate(sample_pdf, res.output_pdf, res.pages)
    assert len(set(visited)) > 1
    visited.clear()
    part = validate(sample_pdf, res.output_pdf, res.pages, only_pages={PAGE})
    assert visited == [PAGE]
    assert set(part) == set(full)
    assert set(part["validaciones"]) == set(full["validaciones"])
    for k in ("abre_correctamente", "abre_con_pypdf", "mismo_numero_de_paginas"):
        assert part["validaciones"][k] == full["validaciones"][k]
    assert part["paginas_totales"] == full["paginas_totales"]


def test_only_pages_equivalent_to_full_processing(sample_pdf, monkeypatch):
    """CA-3: para la página pedida, el resultado con filtro es igual al del camino antiguo (análisis y validación completos)."""
    new = _run(sample_pdf, OUT / "only_ca3_new", {PAGE})

    real_analyze, real_validate = runner.analyze, runner.validate
    monkeypatch.setattr(runner, "analyze", lambda doc, only_pages=None: real_analyze(doc))
    monkeypatch.setattr(runner, "validate", lambda *a, only_pages=None, **k: real_validate(*a, **k))
    old = _run(sample_pdf, OUT / "only_ca3_old", {PAGE})

    assert _blocks(new, PAGE) and _blocks(new, PAGE) == _blocks(old, PAGE)
    pn = next(p for p in new.pages if p.number == PAGE)
    po = next(p for p in old.pages if p.number == PAGE)
    assert (pn.needs_review, pn.review_reasons) == (po.needs_review, po.review_reasons)
    assert _page_texts(new.output_pdf)[PAGE - 1] == _page_texts(old.output_pdf)[PAGE - 1]


def test_recompose_page_leaves_other_pages_and_toc(sample_pdf):
    """CA-4: recomponer una página deja intactas las demás y conserva el TOC."""
    full = _run(sample_pdf, OUT / "only_ca4_full")
    book = OUT / "only_ca4_book.pdf"
    shutil.copy(full.output_pdf, book)
    with pymupdf.open(book) as d:
        d.set_toc([[1, "Uno", 1], [1, "Cuatro", PAGE]])
        d.saveIncr()
    before = _page_texts(book)
    before_pix = _low_res_hashes(book)
    recompose_page(sample_pdf, book, None, PAGE, FakeTranslator(0.3), DictCache(), dict(TERMS), {})
    after = _page_texts(book)
    assert len(after) == len(before)
    for i, (a, b) in enumerate(zip(before, after, strict=True), start=1):
        if i != PAGE:
            assert a == b, f"cambió la página {i}"
    after_pix = _low_res_hashes(book)
    assert len(after_pix) == len(before_pix)
    for i, (a, b) in enumerate(zip(before_pix, after_pix, strict=True), start=1):
        if i != PAGE:
            assert a == b, f"cambió el render a baja resolución de la página {i}"
    with pymupdf.open(book) as d:
        assert [(t[1], t[2]) for t in d.get_toc()] == [("Uno", 1), ("Cuatro", PAGE)]
