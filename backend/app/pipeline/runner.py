"""Orquestador del pipeline completo. Independiente de la API: lo usan la CLI y el worker."""
from __future__ import annotations

import html
import json
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pymupdf

from app.pipeline import analysis_cache
from app.pipeline.analyze import analyze
from app.pipeline.fonts import FontResolver
from app.pipeline.glossary import GlossaryProposal, discover_glossary, mine_candidates
from app.pipeline.ocr import OCR_DPI, ocr_available, ocr_segments
from app.pipeline.protect import Protector
from app.pipeline.rebuild import rebuild
from app.pipeline.translate import Cache, Translator, collect_proper_names, shorten_segments, translate_segments
from app.pipeline.types import PageInfo, Segment
from app.pipeline.validate import validate

log = logging.getLogger(__name__)

CREDITS_RE = re.compile(r"ISBN|©|copyright|all rights reserved|published by|publisher|editor|printed in|"
                        r"written by|illustrat|consultant|photograph|design(?:er|ed) by", re.I)
INVALID_FN_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

STAGES = ["analyze", "ocr", "protect", "translate", "rebuild", "validate"]

ProgressFn = Callable[[str, int, int, int | None], None]  # etapa, hechos, total, página


class Cancelled(Exception):
    pass


@dataclass
class PipelineOptions:
    min_font_scale: float = 0.75
    min_font_size_pt: float = 5.5
    concurrency: int = 4
    batch_chars: int = 6000
    batch_items: int = 40
    fonts_dirs: str = ""
    only_pages: set[int] | None = None  # para pruebas: traducir solo estas páginas
    detect_names: bool = True
    ocr: bool = True
    visual_check: bool = True
    discover_glossary: bool = False  # el libro aún no tiene glosario descubierto: se genera antes de traducir
    domain: str = ""  # especialidad ya conocida del libro (glosario descubierto antes)


@dataclass
class PipelineResult:
    output_pdf: Path
    report_path: Path
    report: dict
    pages: list[PageInfo] = field(default_factory=list)
    title: str = ""
    title_es: str = ""
    domain: str = ""
    glossary_auto: list[GlossaryProposal] = field(default_factory=list)  # descubierto en esta pasada


def _plain(h: str | None) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", h or "")).strip()


def _title_segments(pages: list[PageInfo], doc: pymupdf.Document) -> tuple[list[Segment], Segment | None]:
    """(partes del título, subtítulo) de la portada: el bloque más grande, los bloques destacados pegados a
    él (p. ej. "THE SECRETS OF" + "ASTROLOGY") y el bloque de texto que sigue justo debajo (subtítulo)."""
    for info in pages[:6]:
        cands = [s for s in info.segments if s.action == "translate" and len(s.text) > 2]
        if not cands:
            continue
        top = max(cands, key=lambda s: s.style.size)
        ordered = sorted(cands, key=lambda s: s.bbox[1])
        i = ordered.index(top)
        title = [top]
        # bloques contiguos (arriba/abajo) en mayúsculas o grandes forman parte del título
        for step in (-1, 1):
            j = i + step
            while 0 <= j < len(ordered):
                s = ordered[j]
                near = abs((s.bbox[1] if step > 0 else s.bbox[3]) - (title[-1].bbox[3] if step > 0 else title[0].bbox[1]))
                if near < 0.6 * top.style.size and (s.text.isupper() or s.style.size >= 0.3 * top.style.size):
                    title = title + [s] if step > 0 else [s] + title
                    j += step
                else:
                    break
        below = [s for s in ordered if s.bbox[1] >= title[-1].bbox[3] - 1 and s not in title and len(s.text) > 10]
        subtitle = below[0] if below and below[0].bbox[1] - title[-1].bbox[3] < 1.5 * top.style.size else None
        return title, subtitle
    return [], None


def _sentence_case(t: str) -> str:
    """'LOS SECRETOS DE LA ASTROLOGÍA' -> 'Los secretos de la astrología' (solo si viene todo en mayúsculas)."""
    t = re.sub(r"\s+", " ", t).strip(" :.")
    if t.isupper():
        t = t.lower()
        t = t[:1].upper() + t[1:]
    return t


def spanish_filename(title_es: str, fallback: str) -> str:
    name = INVALID_FN_RE.sub("", title_es).strip(" .") or fallback
    name = re.sub(r"\s+", " ", name)
    return f"{name[:150].rstrip()} (ES).pdf"


def _analyze_and_ocr(doc: pymupdf.Document, opts: PipelineOptions, tick, report_extra: dict,
                     pdf_path: Path | None = None) -> list[PageInfo]:
    """Análisis del PDF y OCR del texto dentro de imágenes (solo donde hace falta). No llama a ningún modelo.

    Con `pdf_path` bajo uploads_dir y sin only_pages, el resultado se guarda junto al PDF y se reutiliza."""
    use_cache = pdf_path is not None and not opts.only_pages and analysis_cache.enabled_for(pdf_path)
    ocr_key = f"ocr={int(bool(opts.ocr))}|dpi={OCR_DPI}|lang=eng"
    if use_cache:
        cached = analysis_cache.load(pdf_path, ocr_key)
        if cached is not None:
            pages, warns = cached
            tick("analyze", 0, len(doc))
            tick("analyze", len(doc), len(doc))
            if opts.ocr and ocr_available() and any(p.kind in ("image_only", "scanned", "mixed") for p in pages):
                tick("ocr", sum(p.kind in ("image_only", "scanned", "mixed") for p in pages),
                     sum(p.kind in ("image_only", "scanned", "mixed") for p in pages))
            report_extra["advertencias"].extend(warns)
            return pages
    n_warns_before = len(report_extra["advertencias"])
    ocr_failed = False

    tick("analyze", 0, len(doc))
    pages = analyze(doc, opts.only_pages or None)
    tick("analyze", len(doc), len(doc))

    # ---------------------------------------------------------------- OCR (solo donde hace falta)
    candidates = [p for p in pages if p.kind in ("image_only", "scanned", "mixed")
                  and (not opts.only_pages or p.number in opts.only_pages)]
    if candidates and opts.ocr:
        if ocr_available():
            from concurrent.futures import ThreadPoolExecutor

            from app.pipeline.ocr import ocr_lines_from_image, page_image

            # Tesseract es un proceso externo: varias páginas a la vez (el render se hace aquí, en serie)
            pool = ThreadPoolExecutor(max_workers=max(1, min(4, os.cpu_count() or 1)))
            futures: dict[int, object] = {}
            ahead = 8  # páginas renderizadas por adelantado (limita la memoria: ~8 MB por página)

            def submit(j: int) -> None:
                if j < len(candidates) and candidates[j].number not in futures:
                    n = candidates[j].number
                    futures[n] = pool.submit(ocr_lines_from_image, page_image(doc[n - 1]))

            for j in range(ahead):
                submit(j)
            for i, info in enumerate(candidates):
                submit(i + ahead)
                tick("ocr", i, len(candidates), info.number)
                try:
                    found = ocr_segments(doc[info.number - 1], info, futures.pop(info.number).result())
                except Exception as e:  # noqa: BLE001
                    log.warning("OCR falló en la página %s: %s", info.number, e)
                    info.flag("No se pudo aplicar OCR a esta página")
                    ocr_failed = True  # fallo posiblemente transitorio: no se congela en la caché
                    continue
                # lo que ya es texto real del PDF (en cualquier orientación, también curvo) no se lee por OCR
                page = doc[info.number - 1]
                digital = [pymupdf.Rect(s.bbox) for s in info.segments]
                digital += [pymupdf.Rect(l["bbox"]) for b in page.get_text("dict")["blocks"] if b.get("type") == 0
                            for l in b["lines"] if l["spans"] and "".join(sp["text"] for sp in l["spans"]).strip()]
                found = [s for s in found
                         if sum(abs(pymupdf.Rect(s.bbox) & d) for d in digital) < 0.3 * abs(pymupdf.Rect(s.bbox))]
                if found:
                    info.segments.extend(found)
                    low = [s for s in found if (s.ocr_confidence or 0) < 85]
                    if low:
                        info.flag(f"Texto reconocido en una imagen con baja confianza ({len(low)} bloque(s)); "
                                  "revisar el resultado")
                    else:
                        report_extra["advertencias"].append(
                            f"Página {info.number}: se tradujo texto dentro de una imagen ({len(found)} bloque(s))")
            pool.shutdown(wait=False, cancel_futures=True)
            tick("ocr", len(candidates), len(candidates))
        else:
            report_extra["advertencias"].append(
                f"OCR no disponible: {len(candidates)} página(s) con imágenes grandes no se revisaron en busca "
                "de texto dentro de imágenes (ejecuta con Docker para habilitarlo).")
    if opts.only_pages:
        for p in pages:
            if p.number not in opts.only_pages:
                p.segments = []
                p.needs_review, p.review_reasons = False, []

    if use_cache and not ocr_failed:  # antes de que nada mute los bloques (la traducción los modifica)
        analysis_cache.save(pdf_path, ocr_key, pages, report_extra["advertencias"][n_warns_before:])
    return pages


def merge_glossary(glossary: dict[str, str], proposals: list[GlossaryProposal]) -> dict[str, str]:
    """Glosario efectivo: las entradas manuales ganan a las descubiertas (sin distinguir mayúsculas)."""
    taken = {k.lower() for k in glossary}
    return {**{p.source: p.target for p in proposals if p.source.lower() not in taken}, **glossary}


def discover_book_glossary(segments: list[Segment], protector: Protector, translator, title: str,
                           concurrency: int, on_progress=None) -> tuple[str, list[GlossaryProposal]]:
    """Minería local de términos repetidos + el terminólogo elige los de traducción fija."""
    if on_progress:
        on_progress(0, 1)
    candidates = mine_candidates(segments)
    log.info("Glosario: %s candidatos", len(candidates))
    domain, entries = discover_glossary(candidates, title, translator, concurrency,
                                        protected=set(protector.terms), on_progress=on_progress)
    log.info("Glosario: especialidad %r, %s términos", domain, len(entries))
    return domain, entries


def run_pipeline(
    input_pdf: Path,
    out_dir: Path,
    translator: Translator,
    cache: Cache,
    protected_terms: dict[str, str] | None = None,
    glossary: dict[str, str] | None = None,
    options: PipelineOptions | None = None,
    progress: ProgressFn | None = None,
    should_stop: Callable[[], bool] | None = None,
    overrides: dict[str, str] | None = None,
    known_names: dict[str, str] | None = None,
    on_names: Callable[[dict[str, str]], None] | None = None,
    on_glossary: Callable[[str, list[GlossaryProposal]], None] | None = None,
) -> PipelineResult:
    """overrides: clave de segmento -> traducción corregida a mano (se impone tal cual, sin acortarla).

    Reanudación: known_names (término -> "NAME"|"BRAND") evita volver a detectar los nombres propios; on_names y
    on_glossary se invocan en cuanto se obtienen nombres / glosario (antes de traducir) para que el llamador los
    guarde. Sus excepciones se propagan."""
    opts = options or PipelineOptions()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report_extra: dict = {"advertencias": []}

    timings: dict[str, float] = {}
    current = {"stage": None, "t": time.time()}

    def tick(stage: str, done: int, total: int, page: int | None = None):
        if stage != current["stage"]:
            now = time.time()
            if current["stage"]:
                timings[current["stage"]] = round(timings.get(current["stage"], 0) + now - current["t"], 1)
                log.info("Etapa %s: %.1f s", current["stage"], now - current["t"])
            current["stage"], current["t"] = stage, now
        if should_stop and should_stop():
            raise Cancelled()
        if progress:
            progress(stage, done, total, page)

    # ---------------------------------------------------------------- análisis
    doc = pymupdf.open(input_pdf)
    if doc.is_encrypted:
        raise ValueError("El PDF está protegido con contraseña")
    pages = _analyze_and_ocr(doc, opts, tick, report_extra, input_pdf)

    # ---------------------------------------------------------------- protección
    tick("protect", 0, 1)
    protector = Protector(protected_terms or {})
    if opts.detect_names:
        if known_names is not None:  # reanudación: los mismos nombres que la primera pasada
            for term, category in known_names.items():
                protector.add(term, category)
        else:
            before = dict(protector.terms)
            credit_texts = [" / ".join(s.text for s in p.segments) for p in pages
                            if p.segments and (p.number <= 4 or CREDITS_RE.search(" ".join(s.text for s in p.segments)))]
            for n in collect_proper_names(credit_texts[:12], translator):
                protector.add(n["text"], "BRAND" if str(n.get("type", "")).upper() == "BRAND" else "NAME")
            if on_names:  # solo lo añadido ahora, en el orden en que entró al protector
                on_names({t: c for t, c in protector.terms.items() if t not in before})
    report_extra["terminos_protegidos"] = sorted(protector.terms)
    # con su categoría: recomponer una página debe proteger igual para reutilizar la caché
    report_extra["terminos_protegidos_categorias"] = dict(sorted(protector.terms.items()))
    tick("protect", 1, 1)

    segments = [s for p in pages for s in p.segments]
    title_segs, subtitle_seg = _title_segments(pages, doc)
    title = doc.metadata.get("title") or " ".join(s.text for s in title_segs)

    # ---------------------------------------------------------------- glosario
    glossary = dict(glossary or {})
    domain, glossary_auto = opts.domain, []
    if opts.discover_glossary:
        domain, glossary_auto = discover_book_glossary(
            segments, protector, translator, title, opts.concurrency, lambda d, t: tick("glossary", d, t))
        domain = domain or opts.domain
        if on_glossary:
            on_glossary(domain, glossary_auto)
        glossary = merge_glossary(glossary, glossary_auto)
        report_extra["glosario_descubierto"] = len(glossary_auto)
    if domain:
        report_extra["especialidad"] = domain

    # ---------------------------------------------------------------- traducción
    stats = translate_segments(
        segments, translator, cache, protector, glossary=glossary, title=title,
        concurrency=opts.concurrency, max_chars=opts.batch_chars, max_items=opts.batch_items,
        on_progress=lambda d, t: tick("translate", d, t), should_stop=should_stop, domain=domain,
    )
    if should_stop and should_stop():
        raise Cancelled()
    for s in segments:
        if overrides and s.key in overrides:
            s.translation, s.action, s.edited = overrides[s.key], "translate", True
            s.issues = []
    title_es = _sentence_case(" ".join(_plain(s.translation) or s.text for s in title_segs))
    if subtitle_seg is not None:
        sub = (_plain(subtitle_seg.translation) or subtitle_seg.text).strip(" .:")
        title_es = f"{title_es} - {sub[:1].upper()}{sub[1:]}" if title_es else sub
    title_es = title_es or Path(input_pdf).stem

    # ---------------------------------------------------------------- reconstrucción
    fonts = FontResolver(doc, out_dir / "_fonts", opts.fonts_dirs)
    def shorten(segs, limits):
        segs = [s for s in segs if not s.edited]  # lo escrito a mano no se reescribe con el modelo
        if segs:
            shorten_segments(segs, limits, translator, cache, title, concurrency=opts.concurrency,
                            should_stop=should_stop)

    # progreso: la mitad para preparar, la otra mitad para dibujar
    def on_page(n, phase):
        done = n if phase == "prepare" else len(pages) + n
        tick("rebuild", done, 2 * len(pages), n)

    rebuild(doc, pages, fonts, opts.min_font_scale, opts.min_font_size_pt, on_page=on_page, shorten=shorten)
    out_pdf = out_dir / spanish_filename(title_es, Path(input_pdf).stem + " ES")
    # No se usa doc.subset_fonts(): también vuelve a recortar las fuentes originales (subconjuntos CFF de
    # InDesign) y en algunos libros cambia sus glifos (un "81" pasaba a verse "28"). Cada fuente nueva se
    # incrusta una sola vez en el documento, así que el tamaño apenas crece.
    # garbage=1: elimina objetos sin uso sin renumerar. Con 2 o más (compactar/renumerar) algunos PDF de
    # InDesign pierden referencias (desaparecen números de página o fuentes); el tamaño es prácticamente igual.
    doc.save(out_pdf, garbage=1, deflate=True)
    doc.close()
    shutil.rmtree(out_dir / "_fonts", ignore_errors=True)

    # ---------------------------------------------------------------- validación
    tick("validate", 0, 1)
    report = validate(Path(input_pdf), out_pdf, pages, visual=opts.visual_check,
                      only_pages=opts.only_pages or None)
    report.update({
        "archivo_original": Path(input_pdf).name,
        "archivo_traducido": out_pdf.name,
        "titulo_original": title,
        "titulo_traducido": title_es,
        "estadisticas": {
            "segmentos_a_traducir": stats.total,
            "desde_cache": stats.cached,
            "traducidos": stats.translated,
            "fallidos": stats.failed,
            "llamadas_api": stats.api_calls,
            "segmentos_reducidos": sum(1 for s in segments if s.fit_scale and s.fit_scale < 0.999),
        },
        **report_extra,
    })
    timings["validate"] = round(time.time() - current["t"], 1)
    report["tiempos_por_etapa_s"] = timings
    report_path = out_dir / "reporte-traduccion.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    tick("validate", 1, 1)
    return PipelineResult(out_pdf, report_path, report, pages, title, title_es, domain, glossary_auto)


def recompose_page(
    input_pdf: Path,
    output_pdf: Path,
    report_path: Path | None,
    page_no: int,
    translator: Translator,
    cache: Cache,
    protected_terms: dict[str, str] | None = None,
    glossary: dict[str, str] | None = None,
    overrides: dict[str, str] | None = None,
    options: PipelineOptions | None = None,
    progress: ProgressFn | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> PageInfo:
    """Vuelve a maquetar una sola página del libro ya traducido (tras corregir bloques a mano) y la
    sustituye en el PDF de salida. El resto de páginas no se toca. Devuelve la página recompuesta."""
    input_pdf, output_pdf = Path(input_pdf), Path(output_pdf)
    opts = options or PipelineOptions()
    opts.only_pages = {page_no}
    opts.detect_names = False  # los nombres detectados en la primera pasada llegan en protected_terms
    opts.discover_glossary = False  # el glosario descubierto llega en glossary
    terms = dict(protected_terms or {})
    report: dict = {}
    if report_path and Path(report_path).exists():
        report = json.loads(Path(report_path).read_text(encoding="utf-8"))
        for term, cat in (report.get("terminos_protegidos_categorias")
                          or {t: "NAME" for t in report.get("terminos_protegidos", [])}).items():
            terms.setdefault(term, cat)
    tmp_dir = output_pdf.parent / f"_recompose_p{page_no}"
    shutil.rmtree(tmp_dir, ignore_errors=True)
    try:
        result = run_pipeline(input_pdf, tmp_dir, translator, cache, terms, glossary, opts, progress, should_stop,
                              overrides=overrides)
        info = next(p for p in result.pages if p.number == page_no)
        tmp_out = output_pdf.with_name(output_pdf.name + ".tmp")
        with pymupdf.open(output_pdf) as out, pymupdf.open(result.output_pdf) as new:
            if not 1 <= page_no <= len(out) or len(new) != len(out):
                raise ValueError("La página no existe en el libro traducido")
            toc = out.get_toc(simple=False)
            out.insert_pdf(new, from_page=page_no - 1, to_page=page_no - 1, start_at=page_no - 1)
            out.delete_page(page_no)  # la antigua quedó justo detrás de la nueva
            if toc:
                out.set_toc(toc)
            out.save(tmp_out, garbage=1, deflate=True)
        os.replace(tmp_out, output_pdf)
        if report:
            ok = set(report.get("paginas_correctas", [])) - {page_no}
            review = [r for r in report.get("paginas_para_revision", []) if r.get("pagina") != page_no]
            if info.needs_review:
                review.append({"pagina": page_no, "motivos": info.review_reasons})
            else:
                ok.add(page_no)
            report["paginas_correctas"] = sorted(ok)
            report["paginas_para_revision"] = sorted(review, key=lambda r: r["pagina"])
            report["paginas_recompuestas"] = sorted(set(report.get("paginas_recompuestas", [])) | {page_no})
            tmp_rep = Path(report_path).with_name(Path(report_path).name + ".tmp")
            tmp_rep.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp_rep, report_path)
        return info
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@dataclass
class PreparedBook:
    pages: list[PageInfo]
    title: str
    warnings: list[str]


def prepare_book(
    input_pdf: Path,
    protected_terms: dict[str, str] | None = None,
    options: PipelineOptions | None = None,
    progress: ProgressFn | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> PreparedBook:
    """Solo la preparación para el Playground: análisis, OCR donde hace falta y protección de números, glifos y
    términos. No traduce, no maqueta y no llama a ningún modelo: deja los bloques listos para evaluar variantes."""
    opts = options or PipelineOptions()
    report_extra: dict = {"advertencias": []}

    def tick(stage: str, done: int, total: int, page: int | None = None):
        if should_stop and should_stop():
            raise Cancelled()
        if progress:
            progress(stage, done, total, page)

    with pymupdf.open(input_pdf) as doc:
        if doc.is_encrypted:
            raise ValueError("El PDF está protegido con contraseña")
        pages = _analyze_and_ocr(doc, opts, tick, report_extra, input_pdf)
        title_segs, _ = _title_segments(pages, doc)
        title = doc.metadata.get("title") or " ".join(s.text for s in title_segs)
    tick("protect", 0, 1)
    protector = Protector(protected_terms or {})
    for p in pages:
        for s in p.segments:
            if s.action == "translate":
                pt = protector.protect(s.html)
                s.protected, s.placeholders = pt.text, pt.placeholders
    tick("protect", 1, 1)
    return PreparedBook(pages, title, report_extra["advertencias"])
