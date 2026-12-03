"""Caché en disco del análisis + OCR de un PDF subido (ficha rendimiento 05).

El resultado de `analyze` + OCR es determinista para un mismo archivo y un mismo código; se guarda junto al PDF
(`uploads/<sha256>/analysis-<hash16>.json.gz`) y se reutiliza al preparar, traducir, reanudar o retraducir.

- La clave del archivo combina `fingerprint()` (fuentes que determinan el resultado + versión de PyMuPDF +
  disponibilidad de OCR) y `ocr_key` (opciones de OCR de la ejecución): si cambia cualquiera, el archivo es otro.
- La serialización es exacta: tuplas y sets se etiquetan para volver con su tipo (también anidados). Si algún valor
  no se puede guardar de forma fiel (tipo desconocido, clave de dict no textual), no se guarda nada: antes
  resultado correcto que caché.
- Solo biblioteca estándar. Escritura atómica (`.tmp` + `os.replace`). Los fallos se registran y nunca se propagan.
"""
from __future__ import annotations

import dataclasses
import gzip
import hashlib
import json
import logging
import os
import uuid
from pathlib import Path

import pymupdf

from app.config import get_settings
from app.pipeline.types import PageInfo, Segment, Style

log = logging.getLogger(__name__)

FORMAT_VERSION = 1
CACHE_GLOB = "analysis-*.json.gz"
# fuentes que determinan el resultado del análisis y del OCR
_SOURCES = ("analyze.py", "curved.py", "ocr.py", "types.py", "layout.py")
_T, _S = "$t", "$s"  # etiquetas de tupla y de set


class NotFaithful(Exception):
    """Un valor no se puede serializar de forma exacta: no se guarda caché."""


# ---------------------------------------------------------------- huella y clave
def fingerprint() -> str:
    """Hash de los fuentes que determinan el resultado + versión de PyMuPDF + disponibilidad de OCR."""
    from app.pipeline.ocr import ocr_available

    h = hashlib.sha256()
    here = Path(__file__).resolve().parent
    for name in _SOURCES:
        h.update(name.encode())
        h.update((here / name).read_bytes())
    h.update(f"pymupdf={pymupdf.VersionBind}|ocr_available={int(bool(ocr_available()))}|fmt={FORMAT_VERSION}".encode())
    return h.hexdigest()


def enabled_for(pdf_path: Path) -> bool:
    """La caché solo se usa con PDFs dentro de `uploads_dir` (no con rutas arbitrarias de la CLI)."""
    try:
        Path(pdf_path).resolve().relative_to(Path(get_settings().uploads_dir).resolve())
        return True
    except (ValueError, OSError):
        return False


def cache_path(pdf_path: Path, ocr_key: str, fp: str | None = None) -> Path:
    digest = hashlib.sha256(f"{fp if fp is not None else fingerprint()}|{ocr_key}".encode()).hexdigest()[:16]
    return Path(pdf_path).parent / f"analysis-{digest}.json.gz"


# ---------------------------------------------------------------- serialización exacta
def _enc(v):
    t = type(v)
    if v is None or t in (bool, int, float, str):
        return v
    if t is tuple:
        return {_T: [_enc(x) for x in v]}
    if t is list:
        return [_enc(x) for x in v]
    if t is set:
        return {_S: sorted((_enc(x) for x in v), key=lambda x: json.dumps(x, sort_keys=True))}
    if t is dict:
        out = {}
        for k, x in v.items():
            if type(k) is not str or k in (_T, _S):
                raise NotFaithful(f"clave de dict no serializable: {k!r}")
            out[k] = _enc(x)
        return out
    raise NotFaithful(f"tipo no serializable: {t.__name__}")


def _dec(v):
    if isinstance(v, list):
        return [_dec(x) for x in v]
    if isinstance(v, dict):
        if len(v) == 1 and _T in v:
            return tuple(_dec(x) for x in v[_T])
        if len(v) == 1 and _S in v:
            return {_dec(x) for x in v[_S]}
        return {k: _dec(x) for k, x in v.items()}
    return v


def _enc_dc(obj, cls) -> dict:
    if type(obj) is not cls:
        raise NotFaithful(f"se esperaba {cls.__name__}, hay {type(obj).__name__}")
    return {f.name: _enc(getattr(obj, f.name)) for f in dataclasses.fields(cls)}


def _dec_dc(data: dict, cls, **over):
    names = {f.name for f in dataclasses.fields(cls)}
    if set(data) != names:
        raise ValueError(f"campos de {cls.__name__} distintos de los guardados")
    return cls(**{k: _dec(x) for k, x in data.items() if k not in over}, **over)


def _enc_segment(sg: Segment) -> dict:
    d = {f.name: (_enc_dc(sg.style, Style) if f.name == "style" else _enc(getattr(sg, f.name)))
         for f in dataclasses.fields(Segment)}
    if type(sg) is not Segment:
        raise NotFaithful("subclase de Segment")
    return d


def _dec_segment(d: dict) -> Segment:
    return _dec_dc(d, Segment, style=_dec_dc(d["style"], Style))


def _enc_page(p: PageInfo) -> dict:
    if type(p) is not PageInfo:
        raise NotFaithful("subclase de PageInfo")
    return {f.name: ([_enc_segment(s) for s in p.segments] if f.name == "segments" else _enc(getattr(p, f.name)))
            for f in dataclasses.fields(PageInfo)}


def _dec_page(d: dict) -> PageInfo:
    return _dec_dc(d, PageInfo, segments=[_dec_segment(s) for s in d["segments"]])


def dumps(pages: list[PageInfo], advertencias: list[str]) -> dict:
    """Estructura JSON exacta del resultado (lanza NotFaithful si algo no se puede guardar fielmente)."""
    return {"pages": [_enc_page(p) for p in pages], "advertencias": [_enc(a) for a in advertencias]}


def loads(data: dict) -> tuple[list[PageInfo], list[str]]:
    advertencias = _dec(data["advertencias"])
    if not isinstance(advertencias, list) or not all(isinstance(a, str) for a in advertencias):
        raise ValueError("advertencias inválidas")
    return [_dec_page(p) for p in data["pages"]], advertencias


# ---------------------------------------------------------------- API
def load(pdf_path: Path, ocr_key: str) -> tuple[list[PageInfo], list[str]] | None:
    """(páginas, advertencias) guardadas para este PDF, huella y opciones de OCR; None si no hay o no valen.
    Cualquier fallo se registra y devuelve None (el llamador calcula)."""
    try:
        fp = fingerprint()
        path = cache_path(pdf_path, ocr_key, fp)
        if not path.is_file():
            return None
        with gzip.open(path, "rt", encoding="utf-8") as f:
            data = json.load(f)
        if (data.get("v") != FORMAT_VERSION or data.get("fingerprint") != fp or data.get("ocr_key") != ocr_key
                or data.get("pdf_size") != Path(pdf_path).stat().st_size):
            return None
        return loads(data)
    except Exception as e:  # noqa: BLE001
        log.warning("Caché de análisis ilegible para %s (se recalcula): %s", pdf_path, e)
        return None


def save(pdf_path: Path, ocr_key: str, pages: list[PageInfo], advertencias: list[str]) -> None:
    """Guarda el resultado junto al PDF. Debe llamarse antes de que nada mute los bloques. No propaga fallos."""
    tmp: Path | None = None
    try:
        fp = fingerprint()
        path = cache_path(pdf_path, ocr_key, fp)
        payload = {"v": FORMAT_VERSION, "fingerprint": fp, "ocr_key": ocr_key,
                   "pdf_size": Path(pdf_path).stat().st_size, **dumps(pages, advertencias)}
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
        with open(tmp, "wb") as raw_f, gzip.GzipFile(fileobj=raw_f, mode="wb", compresslevel=3, mtime=0) as gz:
            gz.write(raw)
        os.replace(tmp, path)
        tmp = None
    except NotFaithful as e:
        log.warning("Análisis de %s no guardado en caché (no se serializa de forma exacta): %s", pdf_path, e)
    except Exception as e:  # noqa: BLE001
        log.warning("No se pudo guardar la caché de análisis de %s: %s", pdf_path, e)
    finally:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
