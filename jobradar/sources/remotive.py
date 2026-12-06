"""Remotive: API pública de empleos remotos (categoría QA).

Sus términos piden no abusar: este proyecto hace 1 llamada por ejecución
y conserva el enlace a la oferta original (atribución).
"""
from __future__ import annotations

from .. import http
from ..models import Job
from ..text import strip_html
from .base import Source


class RemotiveSource(Source):
    name = "remotive"
    uses_queries = False
    URL = "https://remotive.com/api/remote-jobs"

    def search(self, query: str, cfg: dict) -> list[Job]:
        data = http.get_json(self.URL, params={"category": "qa", "limit": 100})
        return [self._to_job(j) for j in data.get("jobs", [])]

    @staticmethod
    def _to_job(item: dict) -> Job:
        return Job(
            title=item.get("title", ""),
            company=item.get("company_name", ""),
            location=item.get("candidate_required_location", ""),
            url=item.get("url", ""),
            source="remotive",
            description=strip_html(item.get("description", "")),
            posted=item.get("publication_date", ""),
            salary=item.get("salary", ""),
            via="remotive.com",
            remote=True,
        )
