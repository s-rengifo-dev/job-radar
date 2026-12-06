"""¿La oferta es 100 % remota?

Las fuentes que lo saben con certeza (Remotive, RemoteOK, Himalayas, o el filtro
«work from home» de Google Jobs) lo declaran en `job.remote`. Para el resto se
deduce del texto: «remoto» en el título o la ubicación basta; en la descripción
se exigen frases específicas («100 % remoto», «remote role»…) o que «remote» aparezca
en sus primeros 150 caracteres, para no confundir «ofrecemos trabajo remoto
ocasional» con una vacante remota. Híbrido y presencial cuentan como NO remoto.
"""
from __future__ import annotations

import re

from .models import Job
from .text import contains_term, fold

_LOOSE = ("remote", "remoto", "remota", "remotely", "teletrabajo", "work from home",
          "home office", "wfh", "anywhere", "worldwide")
_HEADLINE = ("remote", "remoto", "remota")  # basta en el arranque de la descripción
_HEADLINE_CHARS = 150
_STRICT = ("100% remoto", "100% remote", "fully remote", "full remote", "full-remote",
           "totalmente remoto", "completamente remoto", "trabajo remoto", "modalidad remota",
           "work remotely", "remote position", "remote role", "remote work", "remote-first",
           "work from home", "trabajo desde casa", "teletrabajo", "home office", "desde casa")
_FULL = ("100% remoto", "100% remote", "fully remote", "full remote", "full-remote",
         "totalmente remoto", "completamente remoto", "remoto 100")
_HYBRID = ("hibrido", "hibrida", "hybrid", "presencial", "on-site", "onsite", "on site")
_NEGATION = re.compile(r"\b(?:no|not|sin)\s+(?:es\s+|is\s+)?(?:remote|remoto|teletrabajo|home office)\b")


def detect_remote(job: Job) -> bool:
    if job.remote is not None:  # la fuente ya lo sabe
        return job.remote
    head = fold(f"{job.title} {job.location}")
    body = fold(job.description).replace("no presencial", "")
    text = f"{head} {body}"
    if _NEGATION.search(text):
        return False
    mentions_remote = (
        any(contains_term(head, t) for t in _LOOSE)
        or any(contains_term(body, t) for t in _STRICT)
        or any(contains_term(body[:_HEADLINE_CHARS], t) for t in _HEADLINE)  # «Remote QA Engineer. …»
    )
    if not mentions_remote:
        return False
    if any(contains_term(text, t) for t in _HYBRID) and not any(contains_term(text, t) for t in _FULL):
        return False
    return True
