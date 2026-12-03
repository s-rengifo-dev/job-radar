"""Capa HTTP mínima: reintentos, timeouts y verificación de enlaces."""
from __future__ import annotations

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


def get_json(url: str, params: dict | None = None, headers: dict | None = None,
             timeout: int = 20, retries: int = 2):
    last: Exception | None = None
    status: int | None = None
    for attempt in range(retries + 1):
        try:
            resp = _session.get(url, params=params, headers=headers, timeout=timeout)
            status = resp.status_code
            if status in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as exc:
            last = exc
            if attempt < retries:
                time.sleep(1.0 * (attempt + 1))
    raise SourceError(f"{url.split('?')[0]} falló: {last}", status=status) from last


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
