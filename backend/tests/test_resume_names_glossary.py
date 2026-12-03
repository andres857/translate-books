"""Reanudar un trabajo no repite la detección de nombres ni el descubrimiento de glosario: se guardan en cuanto se
obtienen (job.options["detected_names"], entradas automáticas) y la caché de traducciones acierta al reanudar.
Traductor de prueba con contadores; nunca se llama a un modelo real."""
import json
import threading
import time
import uuid

import pytest

from app import runtime_settings as rsmod
from app import worker
from app.pipeline.runner import PipelineOptions, run_pipeline
from app.pipeline.translate import DictCache, FakeTranslator, FatalAPIError

from .conftest import OUT

NAMES = ["Carole Taylor", "Kim Farley", "Jane Ewart", "Dorling Kindersley"]


class CountingTranslator(FakeTranslator):
    """extract_names devuelve nombres DISTINTOS en cada llamada (salvo fixed_names); extract_glossary, un glosario
    fijo; translate_batch falla (FatalAPIError) a partir de la llamada fail_from."""

    def __init__(self, fail_from: int | None = None, fixed_names: list[str] | None = None,
                 glossary_terms: bool = True, probe=None):
        super().__init__(0.3)
        self.model = f"contador-{uuid.uuid4().hex[:8]}"  # la caché de la BD de pruebas persiste: modelo único
        self.fail_from, self.fixed_names, self.glossary_terms, self.probe = fail_from, fixed_names, glossary_terms, probe
        self.names_calls = self.glossary_calls = self.batch_calls = 0
        self.ok_ids: list[str] = []      # bloques traducidos con éxito
        self.batch_ids: list[str] = []   # bloques pedidos en todas las llamadas
        self._lock = threading.Lock()

    def extract_names(self, text):
        self.names_calls += 1
        if self.fixed_names is not None:
            return [{"text": n, "type": "NAME"} for n in self.fixed_names]
        return [{"text": NAMES[(self.names_calls - 1) % len(NAMES)], "type": "NAME"}]

    def extract_glossary(self, payload):
        self.glossary_calls += 1
        if not self.glossary_terms:
            return {"domain": "", "terms": []}
        cands = payload["candidates"]
        return {"domain": "astrología",
                "terms": [{"source": cands[0]["term"], "target": "término fijo", "category": "concept"}]}

    def translate_batch(self, items, context):
        with self._lock:
            self.batch_calls += 1
            n = self.batch_calls
            self.batch_ids += [it["id"] for it in items]
        if n == 1 and self.probe:
            self.probe()
        if self.fail_from is not None and n >= self.fail_from:
            time.sleep(0.4)  # deja que el hilo principal procese (y guarde en la caché) los lotes anteriores
            raise FatalAPIError("fallo simulado")
        res = super().translate_batch(items, context)
        with self._lock:
            self.ok_ids += [it["id"] for it in items]
        return res


@pytest.fixture(autouse=True)
def no_ocr(monkeypatch):
    """La portada del PDF de muestra es una imagen: sin OCR (Tesseract tarda ~30 s por pasada) y sin cambiar
    lo que se comprueba aquí."""
    from app.pipeline import runner

    monkeypatch.setattr(runner, "ocr_available", lambda: False)


# ------------------------------------------------------------------ worker

@pytest.fixture(scope="module")
def db():
    from app.cli import migrate

    migrate()
    from app.db.session import SessionLocal

    return SessionLocal


@pytest.fixture
def make_job(db, sample_pdf, monkeypatch):
    """Monta un trabajo en cola sobre el PDF de muestra y hace que process use `translator` (proveedor no
    'fake'), con lotes pequeños para tener varias llamadas a translate_batch."""
    st = worker.get_settings().model_copy(update={"translation_batch_max_segments": 4})
    monkeypatch.setattr(worker, "get_settings", lambda: st)
    monkeypatch.setattr(worker, "build_epub_for_job", lambda *a, **k: None)
    monkeypatch.setattr(rsmod, "load", lambda: rsmod.RuntimeSettings(provider="deepseek", deepseek_concurrency=1))

    def make(translator, options=None) -> int:
        from app.db.models import Document, Job

        monkeypatch.setattr(rsmod, "make_translator", lambda rs=None, prompts=None: translator)
        with db() as s:
            job = Job(document=Document(original_name="libro.pdf", path=str(sample_pdf), sha256=uuid.uuid4().hex,
                                        page_count=5), status="running", options=options or {})
            s.add(job)
            s.commit()
            return job.id

    return make


def _job(db, job_id: int):
    from app.db.models import Job

    with db() as s:
        j = s.get(Job, job_id)
        return SimpleJob(j.status, dict(j.options or {}), j.report_path, j.document_id)


class SimpleJob:
    def __init__(self, status, options, report_path, document_id):
        self.status, self.options, self.report_path, self.document_id = status, options, report_path, document_id


def _resume(db, job_id: int) -> None:
    """Como reanudar desde la API + claim_job: el trabajo vuelve a 'running' con sus options intactas."""
    from app.db.models import Job

    with db() as s:
        s.get(Job, job_id).status = "running"
        s.commit()


def _report(job) -> dict:
    return json.loads(open(job.report_path, encoding="utf-8").read())


def test_resume_does_not_repeat_names_nor_glossary(db, make_job):
    """CA-1 y CA-2."""
    t = CountingTranslator(fail_from=2)
    job_id = make_job(t)
    worker.process(job_id)
    first = _job(db, job_id)
    assert first.status == "failed"
    assert t.names_calls == 1 and t.glossary_calls >= 1
    glossary_calls, done_before = t.glossary_calls, list(t.ok_ids)
    assert done_before, "la prueba necesita bloques traducidos antes del fallo"
    assert first.options["detected_names"] == {NAMES[0]: "NAME"}

    t.fail_from = None
    t.batch_ids.clear()
    _resume(db, job_id)
    worker.process(job_id)
    job = _job(db, job_id)
    assert job.status == "done"
    assert t.names_calls == 1  # CA-1: nombres solo una vez en total
    assert t.glossary_calls == glossary_calls  # CA-1: glosario solo en la primera pasada
    stats = _report(job)["estadisticas"]
    assert stats["desde_cache"] == len(done_before)  # CA-2
    assert not set(t.batch_ids) & set(done_before)  # translate_batch solo para los restantes
    assert stats["desde_cache"] + stats["traducidos"] == stats["segmentos_a_traducir"]
    assert _report(job)["terminos_protegidos"] == [NAMES[0]]


def test_empty_glossary_discovery_is_not_repeated(db, make_job):
    """H-6: el descubrimiento sin términos tampoco se repite al reanudar."""
    t = CountingTranslator(fail_from=2, glossary_terms=False)
    job_id = make_job(t)
    worker.process(job_id)
    first = _job(db, job_id)
    assert first.status == "failed" and first.options["glossary_discovered"] is True
    calls = t.glossary_calls
    assert calls >= 1
    t.fail_from = None
    _resume(db, job_id)
    worker.process(job_id)
    assert _job(db, job_id).status == "done"
    assert t.glossary_calls == calls and t.names_calls == 1


def test_detected_names_committed_and_options_preserved(db, make_job):
    """CA-3: el trabajo falla en la primera llamada de traducción y los nombres ya están confirmados."""
    t = CountingTranslator(fail_from=1)
    job_id = make_job(t, {"recompose_error": "previo"})
    worker.process(job_id)
    job = _job(db, job_id)
    assert job.status == "failed"
    assert job.options["detected_names"] == {NAMES[0]: "NAME"}
    assert job.options["recompose_error"] == "previo"
    assert job.options["glossary_discovered"] is True


def test_names_and_glossary_in_db_before_translating(db, make_job):
    """CA-4: en la primera llamada a translate_batch ya están el glosario automático y la especialidad."""
    from app.db.models import Document, GlossaryEntry, Job

    seen: dict = {}
    box: dict = {}

    def probe():
        with db() as s2:  # otra sesión: solo ve lo confirmado
            doc_id = s2.get(Job, box["id"]).document_id
            seen["auto"] = [g.source for g in s2.query(GlossaryEntry).filter_by(document_id=doc_id, origin="auto")]
            seen["domain"] = s2.get(Document, doc_id).domain
            seen["status"] = s2.get(Job, box["id"]).status
            seen["names"] = (s2.get(Job, box["id"]).options or {}).get("detected_names")

    t = CountingTranslator(probe=probe)
    box["id"] = make_job(t)
    worker.process(box["id"])
    assert seen["auto"] and seen["domain"] == "astrología" and seen["status"] == "running"
    assert seen["names"] == {NAMES[0]: "NAME"}
    assert _job(db, box["id"]).status == "done"


def test_internal_keys_not_exposed_and_no_protected_terms_rows(db, make_job):
    """CA-6: la API no muestra las claves internas y no se escribe en protected_terms."""
    from app.api.routes_jobs import job_status
    from app.db.models import Job, ProtectedTerm

    with db() as s:
        before = s.query(ProtectedTerm).count()
    t = CountingTranslator(fail_from=2)
    job_id = make_job(t)
    worker.process(job_id)
    with db() as s:
        status = job_status(s.get(Job, job_id))
        assert "detected_names" in (s.get(Job, job_id).options or {})
        assert s.query(ProtectedTerm).count() == before
    dumped = json.dumps(status, default=str)
    assert "detected_names" not in dumped and "glossary_discovered" not in dumped
    from app.api.routes_jobs import JobRead  # el esquema de respuesta tampoco los declara
    assert "detected_names" not in JobRead.model_fields and "glossary_discovered" not in JobRead.model_fields


# ------------------------------------------------------------------ run_pipeline

def _run(sample_pdf, translator, name, **kw):
    opts = PipelineOptions(detect_names=True, discover_glossary=kw.pop("discover", True), concurrency=1)
    return run_pipeline(sample_pdf, OUT / f"resume_{name}_{uuid.uuid4().hex[:6]}", translator, DictCache(), {}, {},
                        opts, **kw)


def _protected(res):
    return [(s.key, s.protected) for p in res.pages for s in p.segments]


def test_hooks_do_not_change_report_and_known_names_restore_protection(sample_pdf):
    """CA-5: mismos reporte y texto protegido con ganchos; con known_names no se vuelve a detectar."""
    order = ["Kim Farley", "Carole Taylor"]  # a propósito, fuera de orden alfabético
    plain_t = CountingTranslator(fixed_names=order)
    base = _run(sample_pdf, plain_t, "base")

    hooked_t = CountingTranslator(fixed_names=order)
    got: dict = {}
    calls: list = []
    hooked = _run(sample_pdf, hooked_t, "hooked",
                  on_names=lambda n: calls.append(("names", dict(n), hooked_t.batch_calls)),
                  on_glossary=lambda d, g: calls.append(("glossary", d, len(g), hooked_t.batch_calls)))
    for k in ("terminos_protegidos", "terminos_protegidos_categorias", "glosario_descubierto", "especialidad"):
        assert hooked.report[k] == base.report[k], k
    assert _protected(hooked) == _protected(base)
    # cada gancho una vez, en orden de inserción y antes de traducir
    assert [c[0] for c in calls] == ["names", "glossary"]
    got = calls[0][1]
    assert list(got) == order and all(c == "NAME" for c in got.values())
    assert calls[0][2] == 0 and calls[1][3] == 0 and calls[1][1] == "astrología" and calls[1][2] >= 1

    resumed_t = CountingTranslator(fixed_names=["Otro Nombre"])  # si se llamara, cambiaría el resultado
    resumed = _run(sample_pdf, resumed_t, "resumed", known_names=got, discover=False)
    assert resumed_t.names_calls == 0
    assert _protected(resumed) == _protected(base)
    assert resumed.report["terminos_protegidos"] == base.report["terminos_protegidos"]
    assert resumed.report["terminos_protegidos_categorias"] == base.report["terminos_protegidos_categorias"]


def test_known_names_empty_skips_detection_and_on_names_receives_empty(sample_pdf):
    t = CountingTranslator(fixed_names=[])
    seen: list = []
    _run(sample_pdf, t, "vacio", discover=False, on_names=seen.append)
    assert t.names_calls == 1 and seen == [{}]
    t2 = CountingTranslator(fixed_names=["Kim Farley"])
    seen2: list = []
    res = _run(sample_pdf, t2, "conocidos_vacios", discover=False, known_names={}, on_names=seen2.append)
    assert t2.names_calls == 0 and seen2 == [] and res.report["terminos_protegidos"] == []
