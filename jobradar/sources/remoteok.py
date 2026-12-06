"""RemoteOK: feed JSON público. Pide enlazar de vuelta a la oferta (se respeta)."""
from __future__ import annotations

from .. import http
from ..models import Job
from ..text import strip_html
from .base import Source


class RemoteOKSource(Source):
    name = "remoteok"
    uses_queries = False
    URL = "https://remoteok.com/api"

    def search(self, query: str, cfg: dict) -> list[Job]:
        data = http.get_json(self.URL)
        # El primer elemento es un aviso legal, no una oferta.
        return [self._to_job(j) for j in data if isinstance(j, dict) and j.get("position")]

    @staticmethod
    def _to_job(item: dict) -> Job:
        low, high = item.get("salary_min"), item.get("salary_max")
        salary = f"${low:,}–${high:,} USD/año" if low and high else ""
        tags = " ".join(item.get("tags", []))
        return Job(
            title=item.get("position", ""),
            company=item.get("company", ""),
            location=item.get("location") or "Remote",
            url=item.get("url") or item.get("apply_url", ""),
            source="remoteok",
            description=f"{strip_html(item.get('description', ''))} {tags}".strip(),
            posted=item.get("date", ""),
            salary=salary,
            via="remoteok.com",
            remote=True,
        )
