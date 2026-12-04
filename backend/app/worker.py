"""Worker local: toma trabajos de la cola (tabla jobs en SQLite) y ejecuta el pipeline.

python -m app.worker
"""
from __future__ import annotations

import logging
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import DateTime, bindparam, select, text, update

from app import playground, runtime_settings
from app.config import get_settings
from app.db.cache import SqlCache
from app.db.models import Document, Job, Page, ProtectedTerm, Segment
from app.db.session import SessionLocal
from app.glossary_service import effective_glossary, save_auto
from app.pipeline.digitize import DigitizeOptions, run_digitize
from app.pipeline.epub import build_epub_for_job
from app.pipeline.protect import Protector
from app.pipeline.runner import (
    Cancelled,
    PipelineOptions,
    discover_book_glossary,
    prepare_book,
    recompose_page,
    run_pipeline,
)
from app.pipeline.translate import FatalAPIError
from app.pipeline.types import ensure_unique_keys

log = logging.getLogger("worker")


def _flush_cache(cache: SqlCache) -> None:
    """Confirma lo pendiente de la caché (también si el trabajo se cancela o falla: lo ya pagado no se pierde).
    Un fallo del flush se registra y no tapa la excepción original."""
    try:
        cache.flush()
    except Exception:
        log.exception("No se pudo guardar en la caché lo traducido pendiente")

# peso de cada etapa en el progreso global (%)
STAGE_WEIGHTS = {"analyze": (0, 4), "ocr": (4, 10), "protect": (10, 12), "glossary": (12, 16), "translate": (16, 78),
                 "rebuild": (78, 93), "validate": (93, 100)}
# modo digitalizar (OCR sin traducir); sin corrección con el modelo, la etapa "correct" no aparece
# modo preparar (Playground): solo análisis, OCR y protección; sin traducir ni maquetar
PREPARE_WEIGHTS = {"analyze": (0, 35), "ocr": (35, 85), "protect": (85, 88), "glossary": (88, 100)}
DIGITIZE_WEIGHTS = {"analyze": (0, 2), "ocr": (2, 60), "correct": (60, 85), "compose": (85, 98),
                    "validate": (98, 100)}


def friendly_error(e: Exception) -> str:
    msg = str(e)
    if isinstance(e, FatalAPIError):
        if "DEEPSEEK_API_KEY" in msg:
            return "Falta la llave de DeepSeek. Agrégala en Administración › Configuración."
        if "401" in msg:
            return "La llave de DeepSeek no es válida. Revisa la configuración."
        if "402" in msg:
            return "La cuenta de DeepSeek no tiene saldo suficiente."
        return "El servicio de traducción rechazó la solicitud. Revisa la configuración."
    if "OCR_MISSING" in msg:
        return "Falta OCRmyPDF/Tesseract en el equipo del servidor; no se puede digitalizar."
    if "OCRmyPDF falló" in msg:
        return "El OCR no pudo procesar este PDF. Revisa que no esté dañado e inténtalo de nuevo."
    if "contraseña" in msg:
        return msg
    return "Ocurrió un error inesperado al procesar el libro. Puedes intentar reanudar el proceso."


LANES = ("all", "long", "short")
HEARTBEAT_INTERVAL_S = 15.0  # cada cuánto marca el worker que sigue vivo
STALE_AFTER_S = 300.0  # sin latido durante tanto tiempo, otro worker puede retomar el trabajo (aguanta suspensiones)
RECOVER_EVERY_S = 60.0
RETRY_WAIT_S = 5.0  # espera tras un fallo puntual del bucle (p. ej. `database is locked`)
# misma condición que `process` (options.get("recompose") con páginas): lista no vacía
_IS_RECOMPOSE = "COALESCE(json_array_length(options, '$.recompose'), 0) > 0"
_TS = DateTime(timezone=True)


def validate_lane(lane: str | None) -> str:
    """Carril del worker: all (todo), long (libros) o short (recomposiciones y Playground). Valor inválido ⇒ error."""
    value = (lane or "all").strip().lower()
    if value not in LANES:
        raise ValueError(f"WORKER_LANE inválido: {lane!r}. Valores posibles: {', '.join(LANES)}.")
    return value


def worker_identity() -> str:
    return get_settings().worker_id.strip() or socket.gethostname()


def _lane_sql(lane: str | None, dialect: str = "sqlite") -> str:
    lane = validate_lane(lane)
    condition = _IS_RECOMPOSE
    if dialect == "postgresql":
        condition = ("CASE WHEN json_typeof(options->'recompose') = 'array' "
                     "THEN json_array_length(options->'recompose') > 0 ELSE false END")
    return {"all": "", "short": f" AND ({condition})", "long": f" AND NOT ({condition})"}[lane]


def claim_job(worker_id: str | None = None, lane: str | None = None) -> int | None:
    """Toma el siguiente trabajo en cola de su carril con un único UPDATE atómico que lo deja a nombre del worker."""
    with SessionLocal() as s:
        sql = text(
            "UPDATE jobs SET status='running', error=NULL, worker_id=:wid, heartbeat_at=:now WHERE id = ("
            f"SELECT id FROM jobs WHERE status='queued'{_lane_sql(lane, s.get_bind().dialect.name)} ORDER BY id LIMIT 1) AND status='queued' "
            "RETURNING id").bindparams(bindparam("now", type_=_TS))
        row = s.execute(sql, {"wid": worker_id, "now": datetime.now(timezone.utc)}).first()
        s.commit()
        return row[0] if row else None


class Heartbeat:
    """Latido del trabajo en curso: hilo demonio con sesión propia que marca `heartbeat_at` cada `interval` s
    mientras dure el `with`. Un fallo se registra y no afecta al trabajo."""

    def __init__(self, table: str, row_id: int, worker_id: str | None, interval: float | None = None):
        self.table, self.row_id, self.worker_id = table, row_id, worker_id
        self.interval = HEARTBEAT_INTERVAL_S if interval is None else interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def beat(self) -> None:
        sql = text(f"UPDATE {self.table} SET heartbeat_at=:now WHERE id=:id AND worker_id=:wid AND status='running'"
                   ).bindparams(bindparam("now", type_=_TS))
        with SessionLocal() as s:
            s.execute(sql, {"now": datetime.now(timezone.utc), "id": self.row_id, "wid": self.worker_id})
            s.commit()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.beat()
            except Exception:
                log.exception("No se pudo registrar el latido de %s %s", self.table, self.row_id)

    def __enter__(self) -> Heartbeat:
        if self.worker_id is not None:
            self._thread = threading.Thread(target=self._run, name=f"heartbeat-{self.table}-{self.row_id}",
                                            daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)


def close_job(s, job_id: int, **values) -> bool:
    """Cierra un trabajo solo si sigue 'running': la API pudo cancelarlo (o reanudarlo) después de la última
    consulta de should_stop. Si ya no está en curso, descarta lo pendiente de la sesión y no toca nada más."""
    if s.execute(update(Job).where(Job.id == job_id, Job.status == "running").values(**values)).rowcount:
        s.commit()
        return True
    s.rollback()
    log.info("Trabajo %s: ya no está en curso (cancelado); no se cierra como %s", job_id, values.get("status"))
    return False


def save_results(s, job: Job, pages, only: set[int] | None = None) -> None:
    """Guarda páginas y segmentos. only: sustituir solo esas páginas (recomposición)."""
    old = select(Page).where(Page.job_id == job.id)
    if only is not None:
        old = old.where(Page.number.in_(only))
    for row in s.scalars(old).all():  # por el ORM, para que se borren también sus segmentos
        s.delete(row)
    s.flush()
    for info in pages:
        if only is not None and info.number not in only:
            continue
        ensure_unique_keys(info)  # red de seguridad: un id repetido haría que una traducción pise a otra
        page = Page(job_id=job.id, number=info.number, width=info.width, height=info.height,
                    rotation=info.rotation, kind=info.kind, image_count=info.image_count,
                    drawing_count=info.drawing_count, status="done", needs_review=info.needs_review,
                    review_reasons=info.review_reasons)
        page.segments = [Segment(seg_key=sg.key, bbox=list(sg.bbox), block_type=sg.block_type, role=sg.role,
                                 style=sg.style.to_dict(), source_text=sg.text, source_html=sg.html,
                                 protected_text=sg.protected, placeholders=sg.placeholders,
                                 translation=sg.translation, action=sg.action, status="done",
                                 fit_scale=sg.fit_scale, issues=sg.issues, ocr_confidence=sg.ocr_confidence,
                                 edited=sg.edited)
                         for sg in info.segments]
        s.add(page)


def process(job_id: int) -> None:
    st = get_settings()
    s = SessionLocal()
    job = s.get(Job, job_id)
    doc: Document = job.document
    last_commit = [0.0]
    last_check = [0.0, False]

    def should_stop() -> bool:
        now = time.time()
        if now - last_check[0] > 2:
            last_check[0] = now
            with SessionLocal() as s2:
                status = s2.execute(select(Job.status).where(Job.id == job_id)).scalar()
            last_check[1] = status in ("cancelled", "paused")
        return last_check[1]

    options = dict(job.options or {})
    digitize = options.get("mode") == "digitize"
    prepare = options.get("mode") == "prepare"
    weights = DIGITIZE_WEIGHTS if digitize else PREPARE_WEIGHTS if prepare else STAGE_WEIGHTS

    def progress(stage: str, done: int, total: int, page: int | None) -> None:
        a, b = weights.get(stage, (0, 100))
        job.stage = stage
        job.progress = round(a + (b - a) * (done / total if total else 1), 1)
        if page:
            job.current_page = page
        now = time.time()
        if now - last_commit[0] > 1 or done == total:
            last_commit[0] = now
            s.commit()

    try:
        rs = runtime_settings.load()  # se lee en cada trabajo: cambiar el modo en Ajustes no exige reiniciar
        if digitize:
            process_digitize(s, job, rs, options, progress, should_stop)
            return
        terms = {t.term: t.category for t in s.scalars(select(ProtectedTerm).where(
            (ProtectedTerm.document_id.is_(None)) | (ProtectedTerm.document_id == doc.id)))}
        glossary, has_auto = effective_glossary(s, doc.id)
        opts = PipelineOptions(min_font_scale=st.min_font_scale, min_font_size_pt=st.min_font_size_pt,
                               concurrency=rs.concurrency, batch_chars=st.translation_batch_chars,
                               batch_items=st.translation_batch_max_segments, fonts_dirs=st.fonts_dirs,
                               detect_names=rs.provider != "fake",
                               # el glosario se descubre una vez por libro; después se revisa en Términos
                               discover_glossary=(rs.provider != "fake" and not has_auto
                                                  and not options.get("glossary_discovered")),
                               domain=doc.domain or "")
        if prepare:  # no traduce: el modelo solo se usa (si hay llave) para generar el glosario del libro
            process_prepare(s, job, rs, terms, opts, progress, should_stop)
            return
        translator = runtime_settings.make_translator(rs)
        if options.get("recompose"):
            process_recompose(s, job, options, translator, terms, glossary, opts, progress, should_stop)
            return
        log.info("Trabajo %s: modo de traducción %s (%s)", job_id, rs.provider, translator.model)
        out_dir = st.outputs_dir / f"job_{job.id}"
        # nombres y glosario se guardan en cuanto se obtienen: al reanudar se reutilizan (y la caché acierta)
        known = options.get("detected_names")
        known_names = known if isinstance(known, dict) else None

        def on_names(names: dict[str, str]) -> None:
            job.options = {**(job.options or {}), "detected_names": names}
            s.commit()

        def on_glossary(domain: str, proposals) -> None:
            save_auto(s, doc, domain, proposals)
            job.options = {**(job.options or {}), "glossary_discovered": True}
            s.commit()

        with SessionLocal() as cache_s:
            cache = SqlCache(cache_s)
            try:
                result = run_pipeline(Path(doc.path), out_dir, translator, cache, terms, glossary,
                                      opts, progress, should_stop, known_names=known_names,
                                      on_names=on_names, on_glossary=on_glossary)
            finally:
                _flush_cache(cache)
        save_results(s, job, result.pages)
        doc.title, doc.title_es = result.title, result.title_es
        job.output_path, job.report_path = str(result.output_pdf), str(result.report_path)
        if not close_job(s, job.id, status="done", stage="done", progress=100.0):
            return
        log.info("Trabajo %s terminado: %s", job.id, result.output_pdf)
        try:  # EPUB para Kindle; si falla, el PDF sigue disponible y el EPUB se genera al descargarlo
            log.info("EPUB listo: %s", build_epub_for_job(s, job))
        except Exception:
            log.exception("No se pudo generar el EPUB del trabajo %s", job.id)
    except Cancelled:
        s.rollback()
        job = s.get(Job, job_id)
        log.info("Trabajo %s detenido (%s)", job_id, job.status)
    except Exception as e:
        log.exception("Trabajo %s falló", job_id)
        s.rollback()
        close_job(s, job_id, status="failed", error=friendly_error(e))
    finally:
        s.close()


def process_recompose(s, job: Job, options: dict, translator, terms, glossary, opts, progress, should_stop) -> None:
    """Recompone las páginas pedidas desde el admin con las traducciones corregidas a mano. Si falla, el
    libro ya traducido sigue disponible: el trabajo vuelve a 'done' y el motivo queda en las opciones."""
    numbers = [int(n) for n in options.get("recompose") or []]
    try:
        if not job.output_path or not Path(job.output_path).exists():
            raise FileNotFoundError("No existe el PDF traducido")
        for n in numbers:
            overrides = {sg.seg_key: sg.translation for sg in s.scalars(
                select(Segment).join(Page).where(Page.job_id == job.id, Page.number == n, Segment.edited.is_(True)))
                if sg.translation}
            log.info("Trabajo %s: recomponiendo la página %s (%s bloque(s) editados)", job.id, n, len(overrides))
            with SessionLocal() as cache_s:
                cache = SqlCache(cache_s)
                try:
                    info = recompose_page(Path(job.document.path), Path(job.output_path),
                                          Path(job.report_path) if job.report_path else None, n, translator,
                                          cache, terms, glossary, overrides, opts, progress, should_stop)
                finally:
                    _flush_cache(cache)
            save_results(s, job, [info], only={n})
        options.pop("recompose_error", None)
    except Cancelled:
        raise
    except Exception as e:
        log.exception("Trabajo %s: no se pudo recomponer", job.id)
        s.rollback()
        options["recompose_error"] = ("No se pudo recomponer la página. " + friendly_error(e)
                                      if isinstance(e, FatalAPIError) else "No se pudo recomponer la página.")
    options.pop("recompose", None)
    job.options = options
    close_job(s, job.id, status="done", stage="done", progress=100.0, current_page=None)


def process_prepare(s, job: Job, rs, terms, opts, progress, should_stop) -> None:
    """Prepara un libro para el Playground: guarda páginas y bloques (con su protección) sin traducir nada y,
    si el libro aún no tiene glosario descubierto, lo genera para que las evaluaciones ya lo usen."""
    log.info("Trabajo %s: preparar para el Playground (sin traducir)", job.id)
    book = prepare_book(Path(job.document.path), terms, opts, progress, should_stop)
    save_results(s, job, book.pages)
    job.document.title = book.title
    s.commit()  # los bloques quedan guardados aunque falle el glosario
    if opts.discover_glossary:
        prepare_glossary(s, job, rs, terms, book, opts, progress)
    if not close_job(s, job.id, status="done", stage="done", progress=100.0, current_page=None):
        return
    log.info("Trabajo %s preparado: %s páginas, %s bloques", job.id, len(book.pages),
             sum(1 for p in book.pages for sg in p.segments if sg.action == "translate"))


def prepare_glossary(s, job: Job, rs, terms, book, opts, progress) -> None:
    """Glosario del libro al prepararlo. Si falla (sin llave, sin saldo...) el libro queda preparado igual y el
    glosario se puede generar después desde Términos."""
    try:
        translator = runtime_settings.make_translator(rs)
        segments = [sg for p in book.pages for sg in p.segments]
        domain, proposals = discover_book_glossary(segments, Protector(terms), translator, book.title,
                                                   opts.concurrency, lambda d, t: progress("glossary", d, t, None))
        n = save_auto(s, job.document, domain, proposals)
        s.commit()
        log.info("Trabajo %s: glosario con %s términos (%s)", job.id, n, domain or "sin especialidad")
    except Exception:
        s.rollback()
        log.exception("Trabajo %s: no se pudo generar el glosario al preparar", job.id)


def process_digitize(s, job: Job, rs, options: dict, progress, should_stop) -> None:
    """Modo digitalizar: OCR sin traducir (+ corrección opcional con el modelo) y EPUB."""
    st = get_settings()
    translator = runtime_settings.make_translator(rs) if options.get("correct") else None
    log.info("Trabajo %s: digitalizar (idioma %s, corrección %s)", job.id, options.get("ocr_lang"),
             translator.model if translator else "no")
    opts = DigitizeOptions(lang=options.get("ocr_lang", "en"), correct=bool(translator),
                           concurrency=rs.concurrency, batch_chars=st.translation_batch_chars,
                           batch_items=st.translation_batch_max_segments)
    with SessionLocal() as cache_s:
        cache = SqlCache(cache_s)
        try:
            result = run_digitize(Path(job.document.path), st.outputs_dir / f"job_{job.id}", opts, translator,
                                  cache, progress, should_stop, display_name=job.document.original_name,
                                  fonts_dirs=st.fonts_dirs)
        finally:
            _flush_cache(cache)
    save_results(s, job, result.pages)
    job.document.title = result.title
    options["ocr_pages"] = result.report["estadisticas"]["paginas_ocr_lista"]
    job.options = options
    job.output_path, job.report_path = str(result.output_pdf), str(result.report_path)
    if not close_job(s, job.id, status="done", stage="done", progress=100.0):
        return
    log.info("Trabajo %s digitalizado: %s", job.id, result.output_pdf)
    try:
        log.info("EPUB listo: %s", build_epub_for_job(s, job))
    except Exception:
        log.exception("No se pudo generar el EPUB del trabajo %s", job.id)


def recover_orphans(worker_id: str | None = None, stale_after_s: float = STALE_AFTER_S,
                    include_own: bool = False) -> None:
    """Trabajos que quedaron 'running' vuelven a la cola (la caché evita repetir costos); al devolverlos se
    limpian dueño y latido. Sin worker_id devuelve todo lo 'running' (un solo worker). Con worker_id solo
    devuelve lo caducado (latido más viejo que el umbral; con latido nulo, si `updated_at` también lo es) y,
    con include_own (arranque), lo propio."""
    now = datetime.now(timezone.utc)
    where = "status='running'"
    params: dict = {}
    if worker_id is not None:
        clauses = ["(heartbeat_at IS NOT NULL AND heartbeat_at < :cutoff)",
                   "(heartbeat_at IS NULL AND (updated_at IS NULL OR updated_at < :cutoff))"]
        params["cutoff"] = now - timedelta(seconds=stale_after_s)
        if include_own:
            clauses.append("worker_id = :wid")
            params["wid"] = worker_id
        where += " AND (" + " OR ".join(clauses) + ")"
    with SessionLocal() as s:
        for table in ("jobs", "playground_runs"):
            sql = text(f"UPDATE {table} SET status='queued', worker_id=NULL, heartbeat_at=NULL WHERE {where}")
            if "cutoff" in params:
                sql = sql.bindparams(bindparam("cutoff", type_=_TS))
            n = s.execute(sql, params).rowcount
            if n:
                log.info("Recuperados %s elemento(s) de %s que estaban en curso", n, table)
        s.commit()


def step(lane: str | None, worker_id: str | None) -> bool:
    """Un paso del bucle: toma y ejecuta un trabajo de su carril (los libros van antes que el Playground, que
    solo se atiende en los carriles all y short). Devuelve False si no había nada que hacer."""
    lane = validate_lane(lane)
    job_id = claim_job(worker_id, lane)
    if job_id is not None:
        log.info("Procesando trabajo %s", job_id)
        with Heartbeat("jobs", job_id, worker_id):
            process(job_id)
        return True
    if lane == "long":
        return False
    run_id = playground.claim_run(worker_id)
    if run_id is None:
        return False
    log.info("Playground: evaluación %s", run_id)
    with Heartbeat("playground_runs", run_id, worker_id):
        playground.execute(run_id)
    return True


def safe_step(lane: str | None, worker_id: str | None) -> bool:
    """`step` que no tumba el bucle: un fallo puntual (p. ej. `database is locked`) se registra y se espera un
    poco. Devuelve False si no hubo trabajo o si falló."""
    try:
        return step(lane, worker_id)
    except Exception:
        log.exception("Falló un paso del worker; se reintenta en %s s", RETRY_WAIT_S)
        time.sleep(RETRY_WAIT_S)
        return False


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    lane = validate_lane(get_settings().worker_lane)  # error claro al arrancar si el carril no existe
    worker_id = worker_identity()
    recover_orphans(worker_id, include_own=True)  # lo que dejó este mismo worker al caer + lo caducado
    log.info("Worker %s iniciado (carril %s), esperando trabajos...", worker_id, lane)
    last_recover = time.monotonic()
    while True:
        if time.monotonic() - last_recover >= RECOVER_EVERY_S:
            last_recover = time.monotonic()
            try:
                recover_orphans(worker_id)  # solo lo caducado: lo de otro worker vivo no se toca
            except Exception:
                log.exception("No se pudo recuperar trabajos caducados")
                time.sleep(RETRY_WAIT_S)
        if not safe_step(lane, worker_id):
            time.sleep(2)


if __name__ == "__main__":
    main()
