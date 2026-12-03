"""La pasada real de rebuild reutiliza el cálculo de layout.try_layout de la pasada en seco (rendimiento #06)."""
import hashlib

import pymupdf
import pytest

from app.pipeline import layout
from app.pipeline import rebuild as rebuild_mod
from app.pipeline.analyze import analyze
from app.pipeline.fonts import FontResolver

PARA = ("The planets move through the signs of the zodiac and each placement adds a layer of meaning to the "
        "birth chart of every person who studies the sky")


def _build_pdf() -> pymupdf.Document:
    doc = pymupdf.open()
    for n in range(3):
        page = doc.new_page(width=400, height=500)
        page.insert_text((40, 50), f"Chapter {n + 1} of the guide", fontsize=16, fontname="hebo")
        y = 90
        for _ in range(4):
            page.insert_textbox(pymupdf.Rect(40, y, 360, y + 46), PARA, fontsize=10, fontname="helv")
            y += 54
        # bloque estrecho y apretado: con la traducción larga solo cabe reduciendo mucho
        page.insert_textbox(pymupdf.Rect(40, y, 200, y + 26), PARA[:60], fontsize=10, fontname="helv")
        page.insert_text((40, 470), "A closing line for the page", fontsize=9, fontname="helv")
    return doc


def _translations(seg_html: str, long: bool) -> str:
    extra = " con bastantes palabras añadidas para alargar" * (4 if long else 1)
    return seg_html + extra


def _run(tmp_path, memo_on: bool, monkeypatch, shorten_to: str | None = None):
    """Reconstruye el PDF sintético. Devuelve (doc, pages, calls_total, calls_real, shortened)."""
    monkeypatch.setattr(rebuild_mod, "LAYOUT_MEMO", memo_on)
    counts = {"total": 0, "real": 0}
    real_try = layout.try_layout

    def counting(*a, **kw):
        counts["total"] += 1
        return real_try(*a, **kw)

    monkeypatch.setattr(layout, "try_layout", counting)
    real_render = rebuild_mod.PageJob.render

    def counting_render(self):
        before = counts["total"]
        try:
            return real_render(self)
        finally:
            counts["real"] += counts["total"] - before

    monkeypatch.setattr(rebuild_mod.PageJob, "render", counting_render)

    doc = _build_pdf()
    pages = analyze(doc)
    for info in pages:
        for i, s in enumerate(info.segments):
            if s.action == "translate":
                s.translation = _translations(s.html, long=(i % 3 == 0))
    fonts = FontResolver(doc, tmp_path / "fonts")
    shortened: list[str] = []

    def shorten(segs, limits):
        shortened.extend(s.key for s in segs)
        if shorten_to is not None:
            for s in segs:
                s.translation = shorten_to

    rebuild_mod.rebuild(doc, pages, fonts, 0.75, 5.5, shorten=shorten)
    return doc, pages, counts["total"], counts["real"], shortened


def _texts(doc):
    return [p.get_text() for p in doc]


def _render_hash(doc) -> str:
    h = hashlib.sha256()
    for p in doc:
        h.update(p.get_pixmap(dpi=72).samples)
    return h.hexdigest()


def _outcome(pages):
    return [(s.key, s.fit_scale, tuple(s.issues)) for p in pages for s in p.segments] + \
           [(p.number, p.needs_review, tuple(p.review_reasons)) for p in pages]


def test_real_pass_reuses_dry_layout(tmp_path, monkeypatch):
    _, _, total_on, real_on, shortened_on = _run(tmp_path / "on", True, monkeypatch)
    _, _, total_off, real_off, shortened_off = _run(tmp_path / "off", False, monkeypatch)
    assert total_off > 0 and real_off > 0
    assert shortened_on == shortened_off
    assert real_on == 0  # CA-1: entradas iguales -> ningún cálculo real en la pasada real
    assert total_on <= total_off * 0.55


def test_same_pdf_and_outcome_with_and_without_memo(tmp_path, monkeypatch):
    doc_on, pages_on, *_ = _run(tmp_path / "on", True, monkeypatch)
    doc_off, pages_off, *_ = _run(tmp_path / "off", False, monkeypatch)
    assert _texts(doc_on) == _texts(doc_off)  # CA-2
    assert _render_hash(doc_on) == _render_hash(doc_off)
    assert _outcome(pages_on) == _outcome(pages_off)  # CA-3
    assert any(s.fit_scale is not None and s.fit_scale < 1 for p in pages_on for s in p.segments)


def test_changed_translation_is_recalculated(tmp_path, monkeypatch):
    new_text = "Texto breve nuevo"
    doc_on, pages_on, total_on, real_on, shortened = _run(tmp_path / "on", True, monkeypatch, shorten_to=new_text)
    assert shortened, "el caso de prueba debe producir bloques apretados que se acortan"
    doc_off, pages_off, *_ = _run(tmp_path / "off", False, monkeypatch, shorten_to=new_text)
    assert real_on > 0  # CA-4: los bloques acortados se recalculan
    assert any(new_text in t for t in _texts(doc_on))
    assert _texts(doc_on) == _texts(doc_off)
    assert _render_hash(doc_on) == _render_hash(doc_off)
    assert _outcome(pages_on) == _outcome(pages_off)


def test_memo_is_released_after_render(tmp_path, monkeypatch):
    monkeypatch.setattr(rebuild_mod, "LAYOUT_MEMO", True)
    doc = _build_pdf()
    pages = analyze(doc)
    for info in pages:
        for s in info.segments:
            if s.action == "translate":
                s.translation = s.html
    fonts = FontResolver(doc, tmp_path / "fonts")
    job = rebuild_mod.prepare_page(doc[0], pages[0], fonts)
    job.tight()
    assert job._memo
    job.render()
    assert not job._memo


@pytest.mark.parametrize("flag", [True, False])
def test_flag_disables_memo(tmp_path, monkeypatch, flag):
    monkeypatch.setattr(rebuild_mod, "LAYOUT_MEMO", flag)
    doc = _build_pdf()
    pages = analyze(doc)
    for s in pages[0].segments:
        if s.action == "translate":
            s.translation = s.html
    job = rebuild_mod.prepare_page(doc[0], pages[0], FontResolver(doc, tmp_path / "fonts"))
    assert (job._memo is not None) is flag
