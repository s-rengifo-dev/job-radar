"""Afinidad oferta <-> perfil (0-100), explicable punto por punto.

Título (hasta 40) + habilidades (hasta 45) + ubicación (+15 / -20)
- penalizaciones por seniority o área ajena.
"""
from __future__ import annotations

import re

from .models import Job
from .text import contains_term, fold

_YEARS = re.compile(r"(\d+)\s*\+?\s*(?:years?|anos?)\b")
_SENIOR_WORDS = ("senior", "sr", "lead", "principal", "manager", "head", "director", "architect", "staff")


def _location_points(location: str, accepted: list[str]) -> tuple[int, str | None]:
    loc = fold(location)
    if not loc:
        return 5, None
    if any(contains_term(loc, term) for term in accepted):
        return 15, None
    return -30, f"Ubicación fuera de tu alcance: {location}"


def score_job(job: Job, profile: dict) -> Job:
    title = fold(job.title)
    body = fold(f"{job.title} {job.description}")
    points, notes = 0, []

    if any(contains_term(title, t) for t in profile.get("target_titles", [])):
        points += 40
    elif any(contains_term(title, t) for t in profile.get("title_hints", [])):
        points += 25
        notes.append("Título relacionado, no exacto")

    matched, weight_sum = [], 0
    for skill, weight in profile.get("skills", {}).items():
        if contains_term(body, skill):
            matched.append(skill)
            weight_sum += weight
    points += min(weight_sum, 45)

    loc_points, loc_note = _location_points(job.location, profile.get("accepted_locations", []))
    points += loc_points
    if loc_note:
        notes.append(loc_note)

    if any(contains_term(title, n) for n in profile.get("negative_keywords", [])):
        points -= 60
        notes.append("Área ajena a QA")

    if any(contains_term(title, w) for w in _SENIOR_WORDS):
        points -= 15
        notes.append("Cargo senior/lead")

    years = [int(n) for n in _YEARS.findall(body)]
    max_years = profile.get("max_years_experience", 4)
    if years and max(years) > max_years:
        points -= 20
        notes.append(f"Pide {max(years)}+ años de experiencia")

    job.match_score = max(0, min(100, points))
    job.matched_skills = matched
    job.match_notes = notes
    return job
