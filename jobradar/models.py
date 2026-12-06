from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .text import fold

_TRACKING = {
    "gclid", "fbclid", "ref", "refid", "trk", "trackingid", "source", "src",
    "from", "mc_cid", "mc_eid", "gh_src", "lever-source", "vjk",
}


def canonical_url(url: str) -> str:
    """URL sin parámetros de rastreo, para comparar ofertas duplicadas."""
    parts = urlsplit((url or "").strip())
    host = parts.netloc.lower().removeprefix("www.")
    query = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query)
        if k.lower() not in _TRACKING and not k.lower().startswith("utm_")
    )
    scheme = "https" if parts.scheme in ("http", "https") else parts.scheme
    return urlunsplit((scheme, host, parts.path.rstrip("/"), urlencode(query), ""))


def host_of(url: str) -> str:
    return urlsplit((url or "").strip()).netloc.lower().removeprefix("www.")


def _slug(text: str) -> str:
    return re.sub(r"\W+", " ", fold(text)).strip()


@dataclass
class Job:
    title: str
    company: str
    location: str
    url: str
    source: str
    description: str = ""
    posted: str = ""
    salary: str = ""
    via: str = ""
    remote: bool | None = None  # None = la fuente no lo sabe; se deduce del texto
    # Resultados del análisis
    match_score: int = 0
    matched_skills: list[str] = field(default_factory=list)
    match_notes: list[str] = field(default_factory=list)
    trust_score: int = 100
    trust_flags: list[str] = field(default_factory=list)
    url_alive: bool | None = None
    english_required: str = ""   # 'B2', '' si no se pudo saber
    english_gap: int = 0         # niveles por encima de lo que aceptas
    english_assumed: bool = False
    # Enfoque por niveles (focus.py)
    focus: str = ""
    focus_label: str = ""
    tier: int = 0
    cv: str = ""                 # hoja de vida sugerida para este enfoque
    highlight: list[str] = field(default_factory=list)   # habilidades tuyas que conviene destacar
    gaps: list[str] = field(default_factory=list)        # términos de la oferta que no están en tu perfil
    sources_seen: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.sources_seen:
            self.sources_seen = [self.source]

    @property
    def dedupe_key(self) -> str:
        """Misma vacante publicada en varios portales -> misma clave."""
        company = _slug(self.company)
        if company:
            return f"{_slug(self.title)}|{company}"
        return canonical_url(self.url)

    @property
    def rank(self) -> float:
        """Prioridad final: afinidad ponderada por confianza."""
        return round(self.match_score * self.trust_score / 100, 1)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["rank"] = self.rank
        return data
