"""Google Jobs (el panel de empleos de Google) a través de SerpAPI.

Scrapear google.com directamente viola sus términos y se bloquea rápido;
SerpAPI devuelve el mismo panel de empleos como JSON limpio.
"""
from __future__ import annotations

import os

from .. import http
from ..http import SourceError
from ..models import Job, host_of
from ..trust import is_blocked_url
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
        trust_cfg = cfg.get("trust", {})
        return [self._to_job(item, trust_cfg) for item in data.get("jobs_results", [])]

    @staticmethod
    def _pick_link(item: dict, trust_cfg: dict) -> tuple[str, bool]:
        """Elige dónde postular. Google suele listar varias opciones para la misma
        vacante (LinkedIn, Indeed, JobLeads, la empresa...): se prefiere la primera
        que no sea de un portal de pago. Devuelve (enlace, ¿no era la primera?)."""
        links = [o["link"] for o in item.get("apply_options") or [] if o.get("link")]
        links += [r["link"] for r in item.get("related_links") or [] if r.get("link")]
        for i, link in enumerate(links):
            if not is_blocked_url(link, trust_cfg):
                return link, i > 0
        return (links[0] if links else item.get("share_link", "")), False

    @staticmethod
    def _to_job(item: dict, trust_cfg: dict | None = None) -> Job:
        ext = item.get("detected_extensions", {})
        url, switched = GoogleJobsSource._pick_link(item, trust_cfg or {})
        highlights = " ".join(
            " ".join(h.get("items", [])) for h in item.get("job_highlights", [])
        )
        via = item.get("via", "").removeprefix("vía ").removeprefix("via ")
        return Job(
            title=item.get("title", ""),
            company=item.get("company_name", ""),
            location=item.get("location", ""),
            url=url,
            source="google_jobs",
            description=f"{item.get('description', '')} {highlights}".strip(),
            posted=ext.get("posted_at", ""),
            salary=ext.get("salary", ""),
            via=host_of(url) if switched else via,
            remote=True if ext.get("work_from_home") else None,
        )
