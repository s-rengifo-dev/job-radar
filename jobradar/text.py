"""Utilidades de texto: limpieza de HTML, normalización y fechas relativas."""
from __future__ import annotations

import html
import re
import unicodedata
from datetime import datetime, timezone

_TAGS = re.compile(r"<[^>]+>")
_BREAKS = re.compile(r"<(?:br|/p|/li|/div|/h\d)\s*/?>", re.I)


def strip_html(raw: str) -> str:
    """Quita etiquetas HTML y deja texto plano legible."""
    text = _BREAKS.sub("\n", raw or "")
    text = _TAGS.sub(" ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def fold(text: str) -> str:
    """Minúsculas y sin tildes: 'Automatización' -> 'automatizacion'."""
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).lower()


def contains_term(folded_text: str, term: str) -> bool:
    """True si `term` aparece como palabra/frase completa (evita que 'qa' case con 'aqa')."""
    pattern = r"(?<!\w)" + re.escape(fold(term)) + r"(?!\w)"
    return re.search(pattern, folded_text) is not None


_UNIT_DAYS = (
    ("minut", 1 / 1440),
    ("min", 1 / 1440),
    ("hour", 1 / 24),
    ("hora", 1 / 24),
    ("day", 1),
    ("dia", 1),
    ("week", 7),
    ("seman", 7),
    ("month", 30),
    ("mes", 30),
)
_REL = re.compile(r"(\d+)\+?\s*(minut\w*|min\b|hour\w*|hora\w*|day\w*|dia\w*|week\w*|seman\w*|month\w*|mes\w*)")


def parse_age_days(posted: str, now: datetime | None = None) -> float | None:
    """Antigüedad en días de una publicación.

    Acepta ISO-8601 ('2026-11-20T10:00:00Z') y relativas en español/inglés
    ('hace 3 días', '5 days ago', '12 hours ago'). Devuelve None si no entiende.
    """
    if not posted:
        return None
    now = now or datetime.now(timezone.utc)
    raw = posted.strip()
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max((now - dt).total_seconds() / 86400, 0.0)
    except ValueError:
        pass
    folded = fold(raw)
    if any(w in folded for w in ("today", "hoy", "just posted", "recien")):
        return 0.0
    m = _REL.search(folded)
    if not m:
        return None
    qty, unit = int(m.group(1)), m.group(2)
    for prefix, days in _UNIT_DAYS:
        if unit.startswith(prefix):
            return qty * days
    return None
