"""Cancelar o un error fatal no inicia lotes nuevos contra la API (traductores falsos, sin red)."""
import threading
import time

import pytest

from app.pipeline.digitize import correct_segments
from app.pipeline.glossary import Candidate, discover_glossary
from app.pipeline.pools import cancellable_pool
from app.pipeline.protect import Protector
from app.pipeline.runner import Cancelled
from app.pipeline.translate import DictCache, FatalAPIError, shorten_segments, translate_segments
from app.pipeline.types import Segment, Style

N = 30
CONC = 2
MAX_STARTED = 1 + 2 * CONC
DELAY = 0.05


class Counter:
    def __init__(self):
        self._lock = threading.Lock()
        self.n = 0

    def hit(self) -> int:
        with self._lock:
            self.n += 1
            return self.n


def seg(i: int) -> Segment:
    t = f"Hello world number {i}"
    return Segment(key=f"p001_s{i:03d}", page_no=1, bbox=(0, 0, 100, 20), line_rects=[], style=Style(), text=t,
                   html=t)


def _tick_cancelling(counter: Counter):
    def should_stop():
        return counter.n >= 1

    def on_progress(done, total):  # como `tick` de runner.py
        if should_stop():
            raise Cancelled()

    return should_stop, on_progress


class Fake:
    """Traductor falso: cuenta las llamadas iniciadas (con lock), tarda ~50 ms y puede fallar al primer lote."""

    model = "fake"

    def __init__(self, fatal_first: bool = False):
        self.counter = Counter()
        self.fatal_first = fatal_first

    def _start(self) -> None:
        k = self.counter.hit()
        time.sleep(DELAY)
        if self.fatal_first and k == 1:
            raise FatalAPIError("sin saldo")

    def translate_batch(self, items, context):
        self._start()
        return {it["id"]: {"id": it["id"], "translation": it["text"] + " ES ES", "issues": []} for it in items}

    def shorten_batch(self, items, context):
        self._start()
        return {it["id"]: {"id": it["id"], "translation": it["current"][:5]} for it in items}

    def extract_glossary(self, payload):
        self._start()
        return {"domain": "", "terms": []}

    def correct_batch(self, items, context):
        self._start()
        return {it["id"]: {"id": it["id"], "text": it["text"]} for it in items}


# ------------------------------------------------------------------ helper


def test_pool_normal_exit_waits_and_error_exit_cancels_pending():
    done = []
    with cancellable_pool(0) as pool:  # max_workers se normaliza a 1
        for i in range(3):
            pool.submit(lambda i=i: (time.sleep(0.02), done.append(i)))
    assert done == [0, 1, 2]

    started = Counter()

    def job():
        started.hit()
        time.sleep(DELAY)

    with pytest.raises(ValueError):
        with cancellable_pool(1) as pool:
            for _ in range(10):
                pool.submit(job)
            time.sleep(0.01)
            raise ValueError("corte")
    time.sleep(3 * DELAY)
    assert started.n <= 2


# ------------------------------------------------------------------ translate_segments


def test_translate_cancel_starts_no_new_batches():
    tr = Fake()
    should_stop, on_progress = _tick_cancelling(tr.counter)
    with pytest.raises(Cancelled):
        translate_segments([seg(i) for i in range(N)], tr, DictCache(), Protector(), concurrency=CONC,
                           max_items=1, on_progress=on_progress, should_stop=should_stop)
    time.sleep(3 * DELAY)  # deja terminar las que estaban en vuelo
    assert tr.counter.n <= MAX_STARTED


def test_translate_fatal_error_starts_no_new_batches():
    tr = Fake(fatal_first=True)
    with pytest.raises(FatalAPIError):
        translate_segments([seg(i) for i in range(N)], tr, DictCache(), Protector(), concurrency=CONC, max_items=1)
    time.sleep(3 * DELAY)
    assert tr.counter.n <= MAX_STARTED


# ------------------------------------------------------------------ shorten_segments


def _shorten_inputs():
    segs = [seg(i) for i in range(N)]
    for s in segs:
        s.protected = s.html
        s.translation = "Una traducción bastante larga para acortar"
    return segs, {s.key: 10 for s in segs}


def test_shorten_stops_when_should_stop():
    tr = Fake()
    segs, targets = _shorten_inputs()
    shorten_segments(segs, targets, tr, DictCache(), concurrency=CONC, batch_size=1,
                     should_stop=lambda: tr.counter.n >= 1)
    time.sleep(3 * DELAY)
    assert 1 <= tr.counter.n <= MAX_STARTED


def test_shorten_without_should_stop_processes_everything():
    tr = Fake()
    segs, targets = _shorten_inputs()
    shorten_segments(segs, targets, tr, DictCache(), concurrency=CONC, batch_size=1)
    assert tr.counter.n == N


# ------------------------------------------------------------------ discover_glossary


def test_glossary_cancel_starts_no_new_batches():
    tr = Fake()
    cands = [Candidate(f"term{i}", 5) for i in range(80 * N)]  # 30 lotes de 80
    _, on_progress = _tick_cancelling(tr.counter)
    with pytest.raises(Cancelled):
        discover_glossary(cands, "Libro", tr, concurrency=CONC, on_progress=on_progress)
    time.sleep(3 * DELAY)
    assert tr.counter.n <= MAX_STARTED


def test_glossary_fatal_error_starts_no_new_batches():
    tr = Fake(fatal_first=True)
    cands = [Candidate(f"term{i}", 5) for i in range(80 * N)]
    with pytest.raises(FatalAPIError):
        discover_glossary(cands, "Libro", tr, concurrency=CONC)
    time.sleep(3 * DELAY)
    assert tr.counter.n <= MAX_STARTED


# ------------------------------------------------------------------ correct_segments


def test_correct_cancel_starts_no_new_batches():
    tr = Fake()
    with pytest.raises(Cancelled):
        correct_segments([seg(i) for i in range(N)], tr, DictCache(), "en", concurrency=CONC, max_items=1,
                         should_stop=lambda: tr.counter.n >= 1)
    time.sleep(3 * DELAY)
    assert tr.counter.n <= MAX_STARTED


def test_correct_fatal_error_starts_no_new_batches():
    tr = Fake(fatal_first=True)
    with pytest.raises(FatalAPIError):
        correct_segments([seg(i) for i in range(N)], tr, DictCache(), "en", concurrency=CONC, max_items=1)
    time.sleep(3 * DELAY)
    assert tr.counter.n <= MAX_STARTED
