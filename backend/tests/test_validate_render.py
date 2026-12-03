"""La validación de vectores perdidos renderiza cada página sin texto como mucho una vez por llamada."""
import pymupdf

from app.pipeline import validate as v
from app.pipeline.types import PageInfo

RECTS = [pymupdf.Rect(40 + 60 * (i % 5), 100 + 60 * (i // 5), 80 + 60 * (i % 5), 140 + 60 * (i // 5))
         for i in range(6)]


_DOCS: list = []


def _info() -> PageInfo:
    return PageInfo(number=1, width=612, height=792, rotation=0, kind="digital")


def _pages(hidden: tuple[int, ...] = ()):
    """Original con 6 vectores; traducida sin ellos (los de `hidden` quedan tapados por una caja blanca
    en el original, así que su ausencia no se nota)."""
    doc = pymupdf.open()
    pa = doc.new_page()
    for i, r in enumerate(RECTS):
        pa.draw_rect(r, fill=(1, 0, 0))
        if i in hidden:
            pa.draw_rect(pymupdf.Rect(r.x0 - 5, r.y0 - 5, r.x1 + 5, r.y1 + 5), fill=(1, 1, 1))
    doc.new_page()
    _DOCS.append(doc)  # las páginas dejan de ser válidas si el documento se libera
    return doc[0], doc[1]


def _count_without_text(monkeypatch, fail: bool = False) -> list[int]:
    calls: list[int] = []
    original = v._without_text

    def fake(page, dpi=100):
        calls.append(page.number)
        if fail:
            raise RuntimeError("fallo de render")
        return original(page, dpi)

    monkeypatch.setattr(v, "_without_text", fake)
    return calls


def _as_keys(rects):
    return sorted(tuple(round(c) for c in r) for r in rects)


def test_many_lost_candidates_render_each_page_once(monkeypatch):
    pa, pb = _pages()
    naive = [r for r in RECTS if v._graphics_differ(pa, pb, r)]  # cálculo ingenuo, sin contador
    calls = _count_without_text(monkeypatch)
    lost = v._lost_drawings(pa, pb, _info())
    assert len(calls) <= 2
    assert len(lost) == len(RECTS) == 6
    assert _as_keys(lost) == _as_keys(naive)


def test_result_matches_naive_when_some_are_hidden(monkeypatch):
    pa, pb = _pages(hidden=(1, 4))
    # candidatos: todos los dibujos del original (también las cajas blancas, que tampoco están en la traducida)
    candidates = [pymupdf.Rect(d["rect"]) for d in pa.get_drawings()]
    naive = [r for r in candidates if v._graphics_differ(pa, pb, r)]
    calls = _count_without_text(monkeypatch)
    lost = v._lost_drawings(pa, pb, _info())
    assert len(calls) <= 2
    assert 0 < len(naive) < len(candidates)
    assert _as_keys(lost) == _as_keys(naive)


def test_no_lost_drawings_does_not_render(monkeypatch):
    doc = pymupdf.open()
    _DOCS.append(doc)
    for _ in range(2):
        pg = doc.new_page()
        for r in RECTS:
            pg.draw_rect(r, fill=(1, 0, 0))
    pa, pb = doc[0], doc[1]
    calls = _count_without_text(monkeypatch)
    assert v._lost_drawings(pa, pb, _info()) == []
    assert calls == []


def test_render_failure_reports_candidates_as_lost(monkeypatch):
    pa, pb = _pages()
    calls = _count_without_text(monkeypatch, fail=True)
    lost = v._lost_drawings(pa, pb, _info())  # no propaga la excepción
    assert _as_keys(lost) == _as_keys(RECTS)
    assert len(calls) <= 2
