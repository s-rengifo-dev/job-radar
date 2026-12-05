"""Google Jobs (el panel de empleos de Google) a través de SerpAPI.

Scrapear google.com directamente viola sus términos y se bloquea rápido;
SerpAPI devuelve el mismo panel de empleos como JSON limpio.
"""
from __future__ import annotations

import os

from .. import http
from ..http import SourceError
from ..models import Job
from .base import Source


class GoogleJobsSource(Source):
    name = "google_jobs"
    requires_env = ("SERPAPI_KEY",)
    URL = "https://serpapi.com/search.json"

    def search(self, query: str, cfg: dict) -> list[Job]:
        s = cfg.get("search", {})
        data = http.get_json(
            self.URL,
            params={
                "engine": "google_jobs",
                "q": query,
                "location": s.get("location", "Colombia"),
                "hl": s.get("language", "es"),
                "gl": s.get("country", "co").lower(),
                "api_key": os.environ["SERPAPI_KEY"],
            },
        )
        error = data.get("error")
        if error:
            # SerpAPI responde 200 con {"error": ...}; "sin resultados" no es una falla.
            if "hasn't returned any results" in error or "no results" in error.lower():
                return []
            raise SourceError(f"SerpAPI: {error}")
        return [self._to_job(item) for item in data.get("jobs_results", [])]

    @staticmethod
    def _to_job(item: dict) -> Job:
        ext = item.get("detected_extensions", {})
        options = item.get("apply_options") or []
        related = item.get("related_links") or []
        url = (options[0]["link"] if options else "") or (related[0]["link"] if related else "") \
            or item.get("share_link", "")
        highlights = " ".join(
            " ".join(h.get("items", [])) for h in item.get("job_highlights", [])
        )
        return Job(
            title=item.get("title", ""),
            company=item.get("company_name", ""),
            location=item.get("location", ""),
            url=url,
            source="google_jobs",
            description=f"{item.get('description', '')} {highlights}".strip(),
            posted=ext.get("posted_at", ""),
            salary=ext.get("salary", ""),
            via=item.get("via", "").removeprefix("vía ").removeprefix("via "),
        )
