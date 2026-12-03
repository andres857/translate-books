"""La pasada real de rebuild reutiliza el cálculo de layout.try_layout de la pasada en seco (rendimiento #06)."""
import hashlib
import math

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


# ---- identidad con memo activado/desactivado sobre el PDF de muestra y PDFs sintéticos tipo test_corrections.py
# (los constructores de test_corrections.py son cierres dentro de cada prueba y no se pueden importar: se copian aquí)

def _pdf_icon(page):
    page.insert_text((20, 120), "+", fontsize=30)
    for i, t in enumerate(["The positive signs have an extroverted", "and upbeat quality. They need activity",
                           "and people time with friends."]):
        page.insert_text((50, 100 + i * 14), t, fontsize=11)


def _pdf_ellipsis(page):
    page.insert_text((20, 100), "Mercury in Sagittarius, and so on.... Together,", fontsize=11)
    page.insert_text((20, 114), "they create a unique birth chart.", fontsize=11)


def _pdf_toc(page):
    for i, (t, n) in enumerate([("What Is Astrology?", "12"), ("In the Beginning", "14"), ("Astrology Today", "16")]):
        page.insert_text((20, 100 + i * 20), t, fontsize=12)
        page.insert_text((300, 100 + i * 20), n, fontsize=12)


def _pdf_curved(page):
    font = pymupdf.Font("helv")
    cx, cy, rad = 300, 400, 120
    for i, ch in enumerate("SAGITTARIUS"):
        ang = math.radians(-120 + i * 6)
        x, y = cx + rad * math.cos(ang), cy + rad * math.sin(ang)
        t = ang + math.pi / 2
        tw = pymupdf.TextWriter(page.rect)
        tw.append((x, y), ch, font=font, fontsize=9)
        tw.write_text(page, morph=(pymupdf.Point(x, y),
                                   pymupdf.Matrix(math.cos(t), -math.sin(t), math.sin(t), math.cos(t), 0, 0)))


def _pdf_rotated(page):
    page.insert_text((40, 60), "Planetary rulerships of the zodiac", fontsize=14, fontname="hebo")
    page.insert_text((60, 300), "The zodiac wheel label", fontsize=10, fontname="helv", rotate=90)
    page.insert_text((340, 300), "Another vertical caption", fontsize=10, fontname="helv", rotate=270)
    page.insert_textbox(pymupdf.Rect(90, 100, 300, 160), PARA, fontsize=10, fontname="helv")


def _synthetic(builder):
    def make():
        doc = pymupdf.open()
        builder(doc.new_page(width=400, height=500) if builder is not _pdf_curved else doc.new_page())
        return doc
    return make


SYNTHETIC = {"icon": _pdf_icon, "ellipsis": _pdf_ellipsis, "toc": _pdf_toc, "curved": _pdf_curved,
             "rotated": _pdf_rotated}


def _translate_all(pages):
    for info in pages:
        for s in info.segments:
            if s.action != "translate":
                continue
            if s.block_type == "curved":
                s.translation = "SAGITARIO"
            else:
                s.translation = s.html + " con algunas palabras añadidas para alargar el texto"


def _rebuild_doc(doc, tmp_path, memo_on, monkeypatch, shorten_to=None):
    monkeypatch.setattr(rebuild_mod, "LAYOUT_MEMO", memo_on)
    pages = analyze(doc)
    _translate_all(pages)
    fonts = FontResolver(doc, tmp_path / "fonts")
    shortened: list[str] = []

    def shorten(segs, limits):
        shortened.extend(s.key for s in segs)
        if shorten_to is not None:
            for s in segs:
                s.translation = shorten_to

    rebuild_mod.rebuild(doc, pages, fonts, 0.75, 5.5, shorten=shorten)
    return doc, pages, shortened


def _block_boxes(doc):
    return [[tuple(b[:4]) for b in p.get_text("blocks")] for p in doc]


def _assert_same_boxes(a, b, tol=0.01):
    assert len(a) == len(b)
    for n, (pa, pb) in enumerate(zip(a, b, strict=True), start=1):
        assert len(pa) == len(pb), f"distinto número de bloques en la página {n}"
        for ba, bb in zip(pa, pb, strict=True):
            assert all(abs(x - y) <= tol for x, y in zip(ba, bb, strict=True)), (n, ba, bb)


def _assert_same_pixels(doc_a, doc_b):
    for n, (pa, pb) in enumerate(zip(doc_a, doc_b, strict=True), start=1):
        assert pa.get_pixmap(dpi=72).samples == pb.get_pixmap(dpi=72).samples, f"píxeles distintos en la página {n}"


@pytest.mark.parametrize("name", ["sample", *SYNTHETIC])
def test_identity_memo_on_off_sample_and_synthetic_pdfs(tmp_path, monkeypatch, sample_pdf, name):
    """Ficha 06 (identidad). «sample» es el PDF de muestra de conftest/test_pipeline (el libro de data/uploads
    que usa test_corrections se salta si no existe, así que no se usa)."""
    def make():
        return pymupdf.open(sample_pdf) if name == "sample" else _synthetic(SYNTHETIC[name])()

    doc_on, pages_on, _ = _rebuild_doc(make(), tmp_path / "on", True, monkeypatch)
    doc_off, pages_off, _ = _rebuild_doc(make(), tmp_path / "off", False, monkeypatch)
    assert len(doc_on) == len(doc_off)
    assert _texts(doc_on) == _texts(doc_off)
    _assert_same_boxes(_block_boxes(doc_on), _block_boxes(doc_off))
    _assert_same_pixels(doc_on, doc_off)
    assert _outcome(pages_on) == _outcome(pages_off)
    assert any(s.action == "translate" for p in pages_on for s in p.segments)


@pytest.mark.parametrize("new_text", ["Texto breve nuevo", None])
def test_outcome_identity_with_shortened_rotated_and_curved(tmp_path, monkeypatch, new_text):
    """Ficha 06: fit_scale/issues/needs_review/review_reasons iguales con y sin memo en un documento con
    bloques que no caben (se acortan), una página con texto rotado 90/270 y una con texto curvo."""
    def make():
        doc = _build_pdf()  # bloques estrechos y apretados que se acortan
        _pdf_rotated(doc.new_page(width=400, height=500))
        _pdf_curved(doc.new_page())
        return doc

    doc_on, pages_on, short_on = _rebuild_doc(make(), tmp_path / "on", True, monkeypatch, shorten_to=new_text)
    doc_off, pages_off, short_off = _rebuild_doc(make(), tmp_path / "off", False, monkeypatch, shorten_to=new_text)
    segs = [s for p in pages_on for s in p.segments]
    assert short_on and short_on == short_off  # (i) hay bloques que se acortan
    assert {s.rotation for s in segs if s.rotation} >= {90, 270}  # (ii) texto rotado detectado
    assert any(s.block_type == "curved" for s in segs)  # texto curvo detectado por el analizador
    assert _outcome(pages_on) == _outcome(pages_off)
    if new_text is None:  # sin sustituir la traducción, los bloques apretados se reducen (fit_scale < 1)
        assert any(s.fit_scale is not None and s.fit_scale < 1 for s in segs)
    assert _texts(doc_on) == _texts(doc_off)
    _assert_same_boxes(_block_boxes(doc_on), _block_boxes(doc_off))
    _assert_same_pixels(doc_on, doc_off)
