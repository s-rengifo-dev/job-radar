from __future__ import annotations

import os
from abc import ABC, abstractmethod

from ..models import Job


class Source(ABC):
    """Contrato común: cada fuente convierte su respuesta en objetos Job."""

    name: str = ""
    requires_env: tuple[str, ...] = ()
    uses_queries: bool = True  # False si la fuente devuelve un feed fijo

    def available(self) -> bool:
        return all(os.getenv(key) for key in self.requires_env)

    def queries_for(self, cfg: dict) -> list[str]:
        """Palabras de búsqueda de esta fuente.

        Usa la lista propia de su sección del config (p. ej. `himalayas.queries`)
        y, si no existe, la general `search.queries`.
        """
        if not self.uses_queries:
            return [""]
        own = cfg.get(self.name, {}).get("queries")
        return own or cfg.get("search", {}).get("queries", [])

    @abstractmethod
    def search(self, query: str, cfg: dict) -> list[Job]:
        ...
