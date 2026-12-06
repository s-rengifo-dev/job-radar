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

    def __init__(self, message: str, status: int | None = None, fatal: bool = False):
        super().__init__(message)
        self.status = status
        self.fatal = fatal  # True: repetir la consulta no sirve (p. ej. llave inválida)


_SECRET = re.compile(r"(api[_-]?key|token|key)=[^&\s'\"]+", re.I)
_RETRYABLE = (429, 500, 502, 503, 504)


def redact(text, secrets: tuple[str, ...] = ()) -> str:
    """Oculta llaves en mensajes de error.

    Cubre `api_key=...` en la URL y, para APIs que ponen la llave en la ruta
    (como Jooble), los textos exactos pasados en `secrets`.
    """
    out = _SECRET.sub(r"\1=***", str(text))
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    return out


def _send(method: str, url: str, *, params=None, headers=None, body=None,
          timeout: int = 20, retries: int = 2, secrets: tuple[str, ...] = ()):
    message, status = "", None
    for attempt in range(retries + 1):
        try:
            if method == "POST":
                resp = _session.post(url, params=params, headers=headers, json=body, timeout=timeout)
            else:
                resp = _session.get(url, params=params, headers=headers, timeout=timeout)
        except requests.RequestException as exc:
            message, status = redact(exc, secrets), None
        else:
            status = resp.status_code
            if status < 400:
                try:
                    return resp.json()
                except ValueError:
                    message = "la respuesta no es JSON"
                    break
            detail = redact(" ".join(resp.text[:200].split()), secrets)
            message = f"HTTP {status}: {detail}"
            if status not in _RETRYABLE:
                break  # 401/403/422...: reintentar no ayuda
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    shown = redact(url.split("?")[0], secrets)
    raise SourceError(f"{shown} falló: {message}", status=status)


def get_json(url: str, params: dict | None = None, headers: dict | None = None,
             timeout: int = 20, retries: int = 2, secrets: tuple[str, ...] = ()):
    return _send("GET", url, params=params, headers=headers, timeout=timeout,
                 retries=retries, secrets=secrets)


def post_json(url: str, body: dict, headers: dict | None = None, timeout: int = 20,
              retries: int = 2, secrets: tuple[str, ...] = ()):
    return _send("POST", url, headers=headers, body=body, timeout=timeout,
                 retries=retries, secrets=secrets)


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
