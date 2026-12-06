"""Nivel de inglés que exige una oferta, en la escala CEFR (A1 a C2).

Estrategia, de lo más a lo menos fiable:
1. Un código CEFR o una palabra de nivel pegada a «English/inglés»
   («B2», «inglés avanzado», «basic English»). Si hay varias palabras cerca, gana
   la más próxima a «English»: en «advanced Excel and basic English» es básico.
2. «Bilingüe/bilingual» => C1.
3. «Inglés requerido» sin nivel => supuesto B1 (B2 si la oferta está en inglés).
4. Oferta escrita entera en inglés sin mencionarlo => supuesto B2.
Los supuestos se marcan `assumed=True`: se penalizan poco y nunca se ocultan.
Si el inglés es «deseable / a plus», no cuenta como requisito.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Job
from .text import fold

LEVELS = ["a1", "a2", "b1", "b2", "c1", "c2"]

_BEFORE, _AFTER = 45, 60  # caracteres que se miran alrededor de «english»
_EN = re.compile(r"\b(?:english|ingles)\b")
_CEFR = re.compile(r"\b([abc][12])\b")
_OPTIONAL = re.compile(
    r"\b(?:plus|nice to have|deseable|deseables|valorable|valorado|se valora|opcional|"
    r"optional|preferred|preferible|ventaja|not required|no es requisito|no requerido|no indispensable)\b")
_REQUIRED = re.compile(
    r"\b(?:required|requerido|requerida|obligatorio|indispensable|excluyente|must|mandatory|"
    r"necesario|se requiere|requisito)\b")
_BILINGUAL = re.compile(r"\b(?:bilingue|bilingual)\b")

# (expresión, nivel). Se elige la coincidencia más cercana a «English».
_KEYWORDS: list[tuple[str, str]] = [
    (r"upper[\s-]?intermediate|intermedio[\s-]?alto|intermedia[\s-]?alta", "b2"),
    (r"pre[\s-]?intermediate|pre[\s-]?intermedi[oa]|elementary|elemental|basic|basico|basica|"
     r"beginner|principiante", "a2"),
    (r"advanced|avanzado|avanzada|fluent|fluido|fluida|fluency|fluidez|native|nativo|excellent|"
     r"excelente|business english|full professional|professional working", "c1"),
    (r"strong|solid|good|buen|buena|bueno|solido|solida|alto nivel|high level|nivel alto|"
     r"proficient|proficiency", "b2"),
    (r"intermediate|intermedio|intermedia|conversational|conversacional|working knowledge", "b1"),
]

_EN_STOP = {"the", "and", "with", "for", "you", "our", "will", "are", "is", "of", "to", "in",
            "we", "have", "your", "this", "that", "as", "be", "or", "on", "an"}
_ES_STOP = {"el", "la", "de", "y", "con", "para", "en", "los", "las", "un", "una", "del", "que",
            "se", "por", "nuestro", "tu", "al", "es", "su"}


@dataclass
class EnglishRequirement:
    level: str | None = None      # 'a2'...'c2', o None si no se pudo saber
    assumed: bool = False         # True si es un supuesto y no algo escrito en la oferta
    optional: bool = False        # el inglés es solo «deseable»
    evidence: str = ""


def level_index(level: str) -> int:
    return LEVELS.index(level.lower())


def posting_language(folded_text: str) -> str:
    """'en', 'es' o 'unknown', contando palabras vacías frecuentes de cada idioma."""
    words = re.findall(r"[a-z]+", folded_text[:1500])
    en = sum(w in _EN_STOP for w in words)
    es = sum(w in _ES_STOP for w in words)
    if en >= 8 and en > 1.5 * es:
        return "en"
    if es >= 8 and es > 1.5 * en:
        return "es"
    return "unknown"


def _window_level(window: str, lo: int, hi: int) -> str | None:
    codes = _CEFR.findall(window)
    if codes:  # «B1-B2» o «B1/B2»: es un rango, se toma el piso
        return LEVELS[min(LEVELS.index(c) for c in codes)]
    best: tuple[tuple[int, int], str] | None = None
    for pattern, level in _KEYWORDS:
        for m in re.finditer(pattern, window):
            dist = 0 if (m.start() < hi and m.end() > lo) else min(abs(m.start() - hi), abs(lo - m.end()))
            key = (dist, -LEVELS.index(level))  # empate: gana el nivel más alto
            if best is None or key < best[0]:
                best = (key, level)
    return best[1] if best else None


def required_english(job: Job) -> EnglishRequirement:
    text = fold(f"{job.title} {job.description}")
    found: list[tuple[int, str]] = []
    optional = required_hint = False
    for m in _EN.finditer(text):
        start, end = max(0, m.start() - _BEFORE), min(len(text), m.end() + _AFTER)
        window = text[start:end]
        if _OPTIONAL.search(window):
            optional = True
            continue
        level = _window_level(window, m.start() - start, m.end() - start)
        if level:
            found.append((LEVELS.index(level), " ".join(window.split())))
        elif _REQUIRED.search(window):
            required_hint = True

    lang = posting_language(text)
    if found:
        idx, window = max(found)
        return EnglishRequirement(LEVELS[idx], evidence=window)
    if _BILINGUAL.search(text):
        return EnglishRequirement("c1", evidence="bilingüe")
    if required_hint:
        return EnglishRequirement("b2" if lang == "en" else "b1", assumed=True,
                                  evidence="inglés requerido, sin indicar nivel")
    if optional:
        return EnglishRequirement(optional=True)
    if lang == "en":
        return EnglishRequirement("b2", assumed=True, evidence="oferta escrita en inglés")
    return EnglishRequirement()
