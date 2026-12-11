"""Enfoques por niveles: varios perfiles de búsqueda ordenados por prioridad.

Ejemplo: nivel 1 = QA, nivel 2 = backend, nivel 3 = Android. Cada enfoque tiene
sus propios cargos objetivo, habilidades, consultas y CV sugerido. Cada oferta se
puntúa contra todos los enfoques y se asigna al que mejor encaja (si empatan, al de
número más bajo, que es el de mayor prioridad).

El bloque `profile` del config guarda lo COMPARTIDO (ubicaciones, inglés, remoto…) y
cada enfoque puede sobrescribirlo. Sin bloque `focus` el config sigue funcionando
como un único enfoque, así que los config anteriores no se rompen.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

from .models import Job
from .scoring import score_job
from .text import contains_term, fold

# Claves del enfoque que reemplazan a las del perfil compartido
_OVERRIDABLE = (
    "target_titles", "title_hints", "skills", "max_years_experience", "accepted_locations",
    "remote_only", "english_level", "english_tolerance", "english_filter",
    "english_penalty_per_level",
)
# Resultados del análisis que se copian de la mejor candidata a la oferta original
_ANALYSIS_FIELDS = ("match_score", "matched_skills", "match_notes", "remote",
                    "english_required", "english_gap", "english_assumed")


def build_focuses(cfg: dict) -> list[dict]:
    """Enfoques activos, cada uno con su perfil ya combinado con el compartido."""
    shared = cfg.get("profile", {})
    default_min = cfg.get("output", {}).get("min_match", 40)
    raw = cfg.get("focus") or []
    if not raw:
        return [{"id": "default", "label": "Ofertas relevantes", "tier": 1, "cv": "",
                 "profile": shared, "min_match": default_min, "watch_terms": []}]
    focuses = []
    for tier, item in enumerate(raw, start=1):  # el nivel es la posición en la lista completa
        if not item.get("enabled", True):
            continue
        merged = dict(shared)
        merged.update({k: item[k] for k in _OVERRIDABLE if k in item})
        merged["negative_keywords"] = (list(shared.get("negative_keywords", []))
                                       + list(item.get("negative_keywords", [])))
        focuses.append({
            "id": item.get("id", f"nivel{tier}"),
            "label": item.get("label", item.get("id", f"Nivel {tier}")),
            "tier": tier,
            "cv": item.get("cv", ""),
            "profile": merged,
            "min_match": item.get("min_match", default_min),
            "watch_terms": item.get("watch_terms", []),
        })
    return focuses


def select_focus(cfg: dict, ids: list[str]) -> dict:
    """Copia del config con solo los enfoques pedidos (conservan su número de nivel)."""
    known = [f.get("id") for f in cfg.get("focus") or []]
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise ValueError(f"Enfoque desconocido: {', '.join(unknown)}. Disponibles: {', '.join(known)}")
    new = copy.deepcopy(cfg)
    for item in new["focus"]:
        item["enabled"] = item.get("id") in ids and item.get("enabled", True)
    return new


def focus_queries(cfg: dict, english_only: bool = False) -> list[str]:
    """Consultas de todos los enfoques activos, en orden de nivel y sin repetir.

    Las fuentes que solo entienden inglés (p. ej. Himalayas) usan `queries_en`.
    """
    seen: list[str] = []
    for focus in cfg.get("focus") or []:
        if not focus.get("enabled", True):
            continue
        queries = (focus.get("queries_en") if english_only else None) or focus.get("queries", [])
        seen.extend(q for q in queries if q not in seen)
    return seen


def cv_hints(job: Job, focus: dict) -> tuple[list[str], list[str]]:
    """Ayuda para adaptar la hoja de vida a esta oferta.

    - destacar: tus habilidades que la oferta pide, las de más peso primero.
    - ausentes: términos que la oferta menciona (de `watch_terms`) y que no están en tu
      perfil. Úsalos solo si de verdad los conoces; si no, son una lista de estudio.
    """
    skills = focus["profile"].get("skills", {})
    highlight = sorted(job.matched_skills, key=lambda s: -skills.get(s, 0))[:8]
    owned = {fold(s) for s in skills}
    text = fold(f"{job.title} {job.description}")
    missing = [t for t in focus.get("watch_terms", []) if fold(t) not in owned and contains_term(text, t)]
    return highlight, missing[:6]


def assign_focus(job: Job, focuses: list[dict]) -> Job:
    """Puntúa la oferta contra cada enfoque y la deja asignada al que mejor encaja."""
    best = None
    for focus in focuses:
        candidate = copy.copy(job)
        candidate.matched_skills, candidate.match_notes = [], []
        score_job(candidate, focus["profile"])
        key = (candidate.match_score, -focus["tier"])  # empate: gana el nivel de mayor prioridad
        if best is None or key > best[0]:
            best = (key, candidate, focus)
    _, candidate, focus = best
    for attr in _ANALYSIS_FIELDS:
        setattr(job, attr, getattr(candidate, attr))
    job.focus, job.focus_label, job.tier, job.cv = focus["id"], focus["label"], focus["tier"], focus["cv"]
    job.highlight, job.gaps = cv_hints(job, focus)
    return job


# ---------------------------------------------------------------- horario por días
DAY_KEYS = ("lun", "mar", "mie", "jue", "vie", "sab", "dom")


def local_now(cfg: dict, now: datetime | None = None) -> datetime:
    """Fecha y hora de tu zona. Colombia es UTC-5 todo el año (sin horario de verano),
    así que basta un desfase fijo, sin la base de zonas horarias que Windows no trae."""
    if now is not None:
        return now
    offset = cfg.get("schedule", {}).get("utc_offset", -5)
    return datetime.now(timezone(timedelta(hours=offset)))


def active_today(cfg: dict, now: datetime | None = None) -> dict:
    """Copia del config con solo los enfoques que tocan HOY según su lista `days`.

    `days` usa abreviaturas en español (lun, mar, mie, jue, vie, sab, dom); sin `days`
    el enfoque corre todos los días. Un config sin enfoques no se modifica.
    """
    today = DAY_KEYS[local_now(cfg, now).weekday()]
    new = copy.deepcopy(cfg)
    for item in new.get("focus") or []:
        days = [fold(str(d))[:3] for d in item.get("days", DAY_KEYS)]
        item["enabled"] = item.get("enabled", True) and today in days
    return new
