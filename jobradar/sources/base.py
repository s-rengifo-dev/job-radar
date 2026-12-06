from __future__ import annotations

import os
from abc import ABC, abstractmethod

from ..focus import focus_queries
from ..models import Job


class Source(ABC):
    """Contrato común: cada fuente convierte su respuesta en objetos Job."""

    name: str = ""
    requires_env: tuple[str, ...] = ()
    uses_queries: bool = True  # False si la fuente devuelve un feed fijo
    query_language: str = "any"  # "en" si solo entiende consultas en inglés

    def available(self) -> bool:
        return all(os.getenv(key) for key in self.requires_env)

    def queries_for(self, cfg: dict) -> list[str]:
        """Palabras de búsqueda de esta fuente, en orden de prioridad:
        1) la lista propia de su sección del config (p. ej. `himalayas.queries`),
        2) las consultas de los enfoques por niveles (`focus[].queries`),
        3) la general `search.queries`.
        """
        if not self.uses_queries:
            return [""]
        own = cfg.get(self.name, {}).get("queries")
        if own:
            return own
        by_focus = focus_queries(cfg, english_only=self.query_language == "en")
        return by_focus or cfg.get("search", {}).get("queries", [])

    @abstractmethod
    def search(self, query: str, cfg: dict) -> list[Job]:
        ...
