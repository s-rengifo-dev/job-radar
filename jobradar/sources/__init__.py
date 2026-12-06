from __future__ import annotations

from .base import Source
from .brave import BraveSource
from .google_jobs import GoogleJobsSource
from .himalayas import HimalayasSource
from .jooble import JoobleSource
from .remoteok import RemoteOKSource
from .remotive import RemotiveSource

REGISTRY: dict[str, type[Source]] = {
    cls.name: cls for cls in (GoogleJobsSource, BraveSource, JoobleSource, HimalayasSource, RemotiveSource, RemoteOKSource)
}


def build_sources(names: list[str]) -> tuple[list[Source], list[str]]:
    """Instancia las fuentes pedidas. Devuelve (activas, avisos de las omitidas)."""
    active, warnings = [], []
    for name in names:
        cls = REGISTRY.get(name)
        if cls is None:
            warnings.append(f"Fuente desconocida: {name}")
            continue
        src = cls()
        if src.available():
            active.append(src)
        else:
            warnings.append(f"{name}: omitida (falta {', '.join(src.requires_env)} en .env)")
    return active, warnings
