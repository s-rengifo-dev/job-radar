"""Himalayas: API pública y gratuita de empleo remoto, sin llave.

Pide un uso razonable (máx. 20 ofertas por llamada) y dar crédito a Himalayas.
Una lista de restricciones de ubicación vacía significa «disponible en todo el mundo».
"""
from __future__ import annotations

from datetime import datetime, timezone

from .. import http
from ..models import Job
from ..text import strip_html
from .base import Source


def _posted(value) -> str:
    """pubDate puede venir como fecha ISO o como marca de tiempo Unix."""
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
    return str(value or "")


class HimalayasSource(Source):
    name = "himalayas"
    query_language = "en"
    URL = "https://himalayas.app/jobs/api/search"

    def search(self, query: str, cfg: dict) -> list[Job]:
        params = {"q": query, "sort": "recent"}
        country = cfg.get("himalayas", {}).get("country")
        if country:
            params["country"] = country
        data = http.get_json(self.URL, params=params)
        return [self._to_job(item) for item in data.get("jobs", [])]

    @staticmethod
    def _to_job(item: dict) -> Job:
        regions = item.get("locationRestrictions") or []
        low, high = item.get("minSalary"), item.get("maxSalary")
        salary = f"{item.get('currency', '')} {low:,}–{high:,}".strip() if low and high else ""
        return Job(
            title=item.get("title", ""),
            company=item.get("companyName", ""),
            location=", ".join(regions) if regions else "Worldwide",
            url=item.get("applicationLink") or item.get("guid") or "",
            source="himalayas",
            description=strip_html(item.get("description") or item.get("excerpt", "")),
            posted=_posted(item.get("pubDate")),
            salary=salary,
            via="himalayas.app",
            remote=True,
        )
