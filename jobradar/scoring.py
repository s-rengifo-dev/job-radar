"""Afinidad oferta <-> perfil (0-100), explicable punto por punto.

Título (hasta 40) + habilidades (hasta 45) + ubicación (+15 / -20)
- penalizaciones por seniority o área ajena.
"""
from __future__ import annotations

import re

from .english import LEVELS, level_index, required_english
from .models import Job
from .remote import detect_remote
from .text import contains_term, fold

_EXP = r"(?:experience|experiencia)"
# «3+ years of (professional) experience» / «4 años de experiencia»
_YEARS_BEFORE = re.compile(rf"(\d+)\s*\+?\s*(?:years?|anos?)['’]?\s+(?:of\s+|de\s+)?(?:[a-z]+\s+){{0,2}}{_EXP}")
# «experience: 3+ years» / «experiencia mínima de 2 años»
_YEARS_AFTER = re.compile(rf"{_EXP}:?(?:\s+[a-z]+){{0,3}}?\s*:?\s*(\d+)\s*\+?\s*(?:years?|anos?)")
MAX_PLAUSIBLE_YEARS = 12  # cifras mayores suelen ser la antigüedad de la empresa, no un requisito


def required_years(folded_body: str) -> list[int]:
    """Años de experiencia que pide la oferta, ignorando cifras que no son requisitos.

    Solo cuenta números pegados a la palabra «experience/experiencia»; así
    «somos una empresa con 15 años en el mercado» no penaliza.
    """
    found = _YEARS_BEFORE.findall(folded_body) + _YEARS_AFTER.findall(folded_body)
    return [n for n in map(int, found) if 0 < n <= MAX_PLAUSIBLE_YEARS]
_SENIOR_WORDS = ("senior", "sr", "lead", "principal", "manager", "head", "director", "architect", "staff")


def _location_points(location: str, accepted: list[str]) -> tuple[int, str | None]:
    loc = fold(location)
    if not loc:
        return 5, None
    if any(contains_term(loc, term) for term in accepted):
        return 15, None
    return -30, f"Ubicación fuera de tu alcance: {location}"


def _english_points(job: Job, profile: dict, notes: list[str]) -> int:
    """Compara el inglés que pide la oferta con tu nivel (`profile.english_level`)."""
    mine = str(profile.get("english_level") or "").lower()
    if mine not in LEVELS:
        return 0  # sin nivel configurado: no se evalúa el idioma
    req = required_english(job)
    job.english_required = (req.level or "").upper()
    if req.optional and not req.level:
        notes.append("Inglés deseable, no obligatorio")
        return 0
    if not req.level:
        return 0
    gap = level_index(req.level) - level_index(mine) - int(profile.get("english_tolerance", 1))
    job.english_gap, job.english_assumed = max(gap, 0), req.assumed
    label = req.level.upper() + (" (supuesto)" if req.assumed else "")
    if gap <= 0:
        if req.assumed:
            return 0
        notes.append(f"Inglés {label}: compatible con tu nivel")
        return 8
    if req.assumed:
        notes.append(f"Probablemente pide inglés alto: {req.evidence}")
        return -15
    notes.append(f"Exige inglés {label} (tu nivel: {mine.upper()})")
    if profile.get("english_filter", True):
        return 0  # con el filtro activo la oferta se oculta; no hace falta además hundir su puntaje
    return -int(profile.get("english_penalty_per_level", 25)) * gap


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

    years = required_years(body)
    max_years = profile.get("max_years_experience", 4)
    if years and max(years) > max_years:
        points -= 20
        notes.append(f"Pide {max(years)}+ años de experiencia")

    points += _english_points(job, profile, notes)
    job.remote = detect_remote(job)

    job.match_score = max(0, min(100, points))
    job.matched_skills = matched
    job.match_notes = notes
    return job
