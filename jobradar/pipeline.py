"""Orquesta: recolectar -> deduplicar -> puntuar -> verificar -> ordenar."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import http
from .http import SourceError
from .models import Job
from .scoring import score_job
from .sources.base import Source
from .trust import assess, is_blocked


def collect(sources: list[Source], cfg: dict, log=print) -> tuple[list[Job], list[str]]:
    jobs: list[Job] = []
    errors: list[str] = []
    for src in sources:
        for query in src.queries_for(cfg):
            try:
                found = src.search(query, cfg)
                log(f"  · {src.name} [{query or 'feed'}]: {len(found)} ofertas")
                jobs.extend(found)
            except SourceError as exc:
                errors.append(f"{src.name} [{query or 'feed'}]: {exc}")
                if exc.fatal or exc.status in (401, 403):
                    break  # misma falla en todas las consultas: no la repitas
    return jobs, errors


def drop_blocked(jobs: list[Job], trust_cfg: dict | None = None) -> tuple[list[Job], list[Job]]:
    """Separa las ofertas de portales que exigen pago para postular."""
    kept, dropped = [], []
    for job in jobs:
        (dropped if is_blocked(job, trust_cfg) else kept).append(job)
    return kept, dropped


def dedupe(jobs: list[Job]) -> list[Job]:
    """Une la misma vacante vista en varias fuentes y conserva la versión más completa."""
    merged: dict[str, Job] = {}
    for job in jobs:
        keep = merged.get(job.dedupe_key)
        if keep is None:
            merged[job.dedupe_key] = job
            continue
        for name in job.sources_seen:
            if name not in keep.sources_seen:
                keep.sources_seen.append(name)
        if len(job.description) > len(keep.description):
            keep.description = job.description
        for attr in ("salary", "posted", "location", "via"):
            if not getattr(keep, attr) and getattr(job, attr):
                setattr(keep, attr, getattr(job, attr))
    return list(merged.values())


def hidden_reason(job: Job, profile: dict) -> str | None:
    """Motivo por el que un filtro de tu perfil oculta la oferta ('onsite' o 'english')."""
    if profile.get("remote_only") and not job.remote:
        return "onsite"
    if (profile.get("english_level") and profile.get("english_filter", True)
            and job.english_gap > 0 and not job.english_assumed):
        return "english"
    return None


def analyze(jobs: list[Job], cfg: dict, check_urls: bool = True,
            now: datetime | None = None, stats: dict | None = None) -> tuple[list[Job], list[Job]]:
    """Devuelve (aceptadas ordenadas, descartadas por sospechosas).

    Si se pasa `stats`, se llena con cuántas ofertas relevantes ocultaron los
    filtros del perfil (`hidden_onsite`, `hidden_english`).
    """
    stats = stats if stats is not None else {}
    profile = cfg.get("profile", {})
    out_cfg = cfg.get("output", {})
    trust_cfg = cfg.get("trust", {})
    min_match = out_cfg.get("min_match", 35)
    min_trust = trust_cfg.get("min_trust", 50)

    jobs, _ = drop_blocked(jobs, trust_cfg)
    scored = [score_job(j, profile) for j in dedupe(jobs)]
    relevant = []
    for job in scored:
        if job.match_score < min_match:
            continue
        reason = hidden_reason(job, profile)
        if reason:
            stats[f"hidden_{reason}"] = stats.get(f"hidden_{reason}", 0) + 1
        else:
            relevant.append(job)

    if check_urls and relevant:  # solo verificamos enlaces de lo que sí importa
        with ThreadPoolExecutor(max_workers=8) as pool:
            for job, alive in zip(relevant, pool.map(lambda j: http.check_url_alive(j.url), relevant)):
                job.url_alive = alive

    for job in relevant:
        assess(job, trust_cfg, now)

    accepted = [j for j in relevant if j.trust_score >= min_trust]
    suspicious = [j for j in relevant if j.trust_score < min_trust]
    accepted.sort(key=lambda j: (j.rank, j.match_score), reverse=True)
    return accepted[: out_cfg.get("max_results", 50)], suspicious
