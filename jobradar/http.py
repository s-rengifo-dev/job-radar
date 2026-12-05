"""Capa HTTP mínima: reintentos, timeouts y verificación de enlaces."""
from __future__ import annotations

import re
import time

import requests

USER_AGENT = "JobRadar/1.0 (proyecto personal de busqueda de empleo QA)"
_session = requests.Session()
_session.headers["User-Agent"] = USER_AGENT


class SourceError(Exception):
    """Falla al consultar una fuente (red, auth, formato)."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


_SECRET = re.compile(r"(api[_-]?key|token|key)=[^&\s'\"]+", re.I)


def redact(text) -> str:
    """Oculta llaves en mensajes de error (las URLs de requests las incluyen)."""
    return _SECRET.sub(r"\1=***", str(text))


def get_json(url: str, params: dict | None = None, headers: dict | None = None,
             timeout: int = 20, retries: int = 2):
    message, status = "", None
    for attempt in range(retries + 1):
        try:
            resp = _session.get(url, params=params, headers=headers, timeout=timeout)
        except requests.RequestException as exc:
            message, status = redact(exc), None
        else:
            status = resp.status_code
            if status < 400:
                try:
                    return resp.json()
                except ValueError:
                    message = "la respuesta no es JSON"
                    break
            detail = redact(" ".join(resp.text[:200].split()))
            message = f"HTTP {status}: {detail}"
            if status not in (429, 500, 502, 503, 504):
                break  # 401/403/422...: reintentar no ayuda
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    raise SourceError(f"{url.split('?')[0]} falló: {message}", status=status)


def check_url_alive(url: str, timeout: int = 10) -> bool | None:
    """True si la oferta responde, False si está caída, None si no es concluyente.

    Portales como LinkedIn bloquean bots (401/403/429/999): eso NO significa que
    la oferta sea falsa, así que devolvemos None y no penalizamos.
    """
    try:
        resp = _session.get(url, allow_redirects=True, timeout=timeout, stream=True)
        resp.close()
    except requests.RequestException:
        return False
    if resp.status_code in (401, 403, 429, 999):
        return None
    return resp.status_code < 400
