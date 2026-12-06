"""Jooble: buscador internacional de empleo con API oficial y gratuita.

Se pide una llave en https://jooble.org/api/about (llega por correo). La llave va
en la ruta de la URL, así que se enmascara en cualquier mensaje de error.
Jooble agrega ofertas de miles de portales; su enlace redirige al portal de
origen, que queda guardado en `via` (así se pueden filtrar portales de pago).
"""
from __future__ import annotations

import os

from .. import http
from ..models import Job
from ..text import strip_html
from .base import Source


class JoobleSource(Source):
    name = "jooble"
    requires_env = ("JOOBLE_API_KEY",)
    URL = "https://jooble.org/api/"

    def search(self, query: str, cfg: dict) -> list[Job]:
        key = os.environ["JOOBLE_API_KEY"]
        default_location = cfg.get("search", {}).get("location", "Colombia")
        locations = cfg.get("jooble", {}).get("locations", [default_location])
        found: list[Job] = []
        for location in locations:
            data = http.post_json(
                self.URL + key,
                {"keywords": query, "location": location, "page": 1},
                secrets=(key,),
            )
            found.extend(self._to_job(item) for item in data.get("jobs", []))
        return found

    @staticmethod
    def _to_job(item: dict) -> Job:
        return Job(
            title=strip_html(item.get("title", "")),
            company=item.get("company", ""),
            location=item.get("location", ""),
            url=item.get("link", ""),
            source="jooble",
            description=strip_html(item.get("snippet", "")),
            posted=item.get("updated", ""),
            salary=item.get("salary", ""),
            via=item.get("source", ""),
        )
