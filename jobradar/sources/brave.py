"""Búsqueda web general con el índice independiente de Brave.

Reemplaza a la API de Google Custom Search (cerrada a cuentas nuevas y
descontinuada el 1-ene-2027). Se restringe a portales de empleo con `site:`.
"""
from __future__ import annotations

import os
import re

from .. import http
from ..http import SourceError
from ..models import Job, host_of
from ..text import fold
from .base import Source

_SITE_NAMES = (
    "linkedin", "computrabajo", "indeed", "glassdoor", "elempleo", "getonbrd",
    "get on board", "torre", "wellfound", "greenhouse", "lever", "workable",
    "himalayas", "weworkremotely", "remotive", "ashby",
)


def split_title(raw: str) -> tuple[str, str]:
    """Separa 'QA Engineer - Acme | LinkedIn' en ('QA Engineer', 'Acme').

    Si no está seguro de la empresa devuelve '' (mejor vacío que inventado).
    """
    text = raw.strip()
    # "Acme hiring QA Engineer in Bogotá" (formato LinkedIn)
    m = re.match(r"^(.+?) (?:is )?hiring (.+?)(?: in .+)?$", text, re.I)
    if m:
        return m.group(2).strip(), m.group(1).strip()
    parts = [p.strip() for p in re.split(r"\s+[-–—|·]\s+", text) if p.strip()]
    parts = [p for p in parts if not any(site in fold(p) for site in _SITE_NAMES)] or parts[:1]
    if len(parts) >= 2:
        return parts[0], parts[1]
    # Solo " at ": " en " suele introducir una ciudad ("Analista QA en Bogotá"), no una empresa.
    m = re.match(r"^(.+?)\s+at\s+(.+)$", parts[0], re.I)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return parts[0], ""


class BraveSource(Source):
    name = "brave"
    requires_env = ("BRAVE_API_KEY",)
    URL = "https://api.search.brave.com/res/v1/web/search"

    def search(self, query: str, cfg: dict) -> list[Job]:
        s, b = cfg.get("search", {}), cfg.get("brave", {})
        sites = b.get("sites", [])
        q = query
        if sites:
            q += " (" + " OR ".join(f"site:{site}" for site in sites) + ")"
        params = {
            "q": q,
            "count": b.get("count", 20),
            "search_lang": s.get("language", "es"),
            "country": s.get("country", "co").upper(),
            "freshness": b.get("freshness", "pm"),
        }
        headers = {"X-Subscription-Token": os.environ["BRAVE_API_KEY"], "Accept": "application/json"}
        try:
            data = http.get_json(self.URL, params=params, headers=headers)
        except SourceError as exc:
            if "TOKEN_INVALID" in str(exc) or exc.status in (401, 403):
                raise SourceError(
                    "Brave rechazó la llave BRAVE_API_KEY. Cada plan tiene sus propias llaves: "
                    "activa el plan «Search» y crea la llave DESPUÉS, en API Keys; luego pégala en "
                    ".env sin espacios ni comillas (o quita 'brave' de `sources`).",
                    status=exc.status, fatal=True,
                ) from exc
            if exc.status != 422:
                raise
            params.pop("country")  # país no soportado: reintenta sin él
            data = http.get_json(self.URL, params=params, headers=headers)
        return [self._to_job(r) for r in data.get("web", {}).get("results", [])]

    @staticmethod
    def _to_job(item: dict) -> Job:
        title, company = split_title(item.get("title", ""))
        url = item.get("url", "")
        return Job(
            title=title,
            company=company,
            location="",
            url=url,
            source="brave",
            description=re.sub(r"</?strong>", "", item.get("description", "")),
            posted=item.get("page_age", ""),
            via=host_of(url),
        )
