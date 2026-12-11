"""Envío de resultados a Telegram.

Se usa la Bot API oficial: https://api.telegram.org/bot<TOKEN>/<método>.
El token va DENTRO de la URL, así que se pasa siempre como `secrets=` para que
cualquier mensaje de error lo oculte (ver http.redact).

Reglas de Telegram que condicionan el diseño:
- un mensaje admite como máximo 4096 caracteres: se agrupan las ofertas en mensajes
  de ~3800 sin partir nunca una oferta por la mitad;
- con parse_mode HTML hay que escapar <, > y &: todo texto que viene de internet
  pasa por `escape`;
- un bot no puede escribirte primero: tú debes enviarle un mensaje (/start).
"""
from __future__ import annotations

import os
import time
from datetime import datetime
from html import escape

from . import http
from .models import Job

API = "https://api.telegram.org/bot{token}/{method}"
LIMIT = 3800  # Telegram permite 4096; se deja margen
_MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}
_DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def credentials() -> tuple[str, str] | None:
    """(token, chat_id) desde el entorno, o None si falta alguno."""
    token, chat_id = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    return (token, chat_id) if token and chat_id else None


def _call(token: str, method: str, *, body: dict | None = None):
    url = API.format(token=token, method=method)
    if body is None:
        return http.get_json(url, secrets=(token,))
    return http.post_json(url, body, secrets=(token,))


def send_message(token: str, chat_id: str, text: str) -> None:
    data = _call(token, "sendMessage", body={
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},  # sin tarjetas de vista previa
    })
    if not data.get("ok"):
        raise http.SourceError(f"Telegram rechazó el mensaje: {data.get('description', 'sin detalle')}")


def send_digest(messages: list[str], token: str, chat_id: str, pause: float = 1.0) -> None:
    """Envía varios mensajes con una pausa (Telegram pide ~1 mensaje/segundo por chat)."""
    for i, text in enumerate(messages):
        if i:
            time.sleep(pause)
        send_message(token, chat_id, text)


def find_chats(token: str) -> list[dict]:
    """Chats que le han escrito al bot (para descubrir tu TELEGRAM_CHAT_ID)."""
    data = _call(token, "getUpdates")
    chats: dict[int, dict] = {}
    for update in data.get("result", []):
        message = update.get("message") or update.get("edited_message") or {}
        chat = message.get("chat")
        if not chat:
            continue
        name = chat.get("title") or " ".join(
            p for p in (chat.get("first_name"), chat.get("last_name")) if p) or chat.get("username", "")
        chats[chat["id"]] = {"id": chat["id"], "type": chat.get("type", ""), "name": name}
    return list(chats.values())


def _esc(text: str) -> str:
    return escape(text or "", quote=False)


def _offer_block(index: int, job: Job) -> str:
    bits = [f"Afinidad {job.match_score}", f"Confianza {job.trust_score}"]
    if job.english_required:
        bits.append(f"Inglés {job.english_required}" + ("?" if job.english_assumed else ""))
    if job.remote:
        bits.append("Remoto")
    lines = [f"{index}. <b>{_esc(job.title[:150])}</b> — {_esc(job.company or 's/e')}",
             "   " + " · ".join(bits) + f" · {_esc(job.via or job.source)}"]
    if job.cv or job.highlight:
        lines.append(f"   CV: {_esc(job.cv or 's/e')} · Destaca: {_esc(', '.join(job.highlight[:5]) or '—')}")
    if job.gaps:
        lines.append("   También menciona: " + _esc(", ".join(job.gaps[:4])))
    if job.url.startswith(("http://", "https://")):  # nunca javascript: ni otros esquemas
        lines.append(f'   <a href="{escape(job.url, quote=True)}">Ver oferta</a>')
    return "\n".join(lines)


def _pack(blocks: list[str], limit: int = LIMIT) -> list[str]:
    """Agrupa bloques en mensajes de hasta `limit` caracteres sin partir ninguno."""
    messages, current = [], ""
    for block in blocks:
        candidate = f"{current}\n\n{block}" if current else block
        if current and len(candidate) > limit:
            messages.append(current)
            current = block
        else:
            current = candidate
    if current:
        messages.append(current)
    return messages


def format_digest(accepted: list[Job], *, suspicious_count: int = 0, errors: list[str] | tuple = (),
                  stats: dict | None = None, when: datetime | None = None, top_per_tier: int = 5,
                  notify_empty: bool = True) -> list[str]:
    """Convierte los resultados en mensajes de Telegram (lista vacía = no enviar nada)."""
    when = when or datetime.now()
    stats = stats or {}
    head = (f"🎯 <b>Job Radar</b> · {_DAYS[when.weekday()]} {when.day} {_MONTHS[when.month - 1]}")
    footer = []
    if stats.get("hidden_onsite"):
        footer.append(f"⊘ {stats['hidden_onsite']} ocultas por no ser remotas")
    if stats.get("hidden_english"):
        footer.append(f"⊘ {stats['hidden_english']} ocultas por exigir más inglés del que aceptas")
    if suspicious_count:
        footer.append(f"✖ {suspicious_count} descartadas por sospechosas")
    for err in list(errors)[:5]:
        footer.append(f"⚠ {_esc(str(err)[:200])}")

    if not accepted:
        if not notify_empty and not errors:
            return []
        body = ["🔎 Hoy no hay ofertas nuevas que cumplan tus filtros."] + footer
        return _pack([head, "\n".join(body)])

    blocks = [f"{head}\n✔ {len(accepted)} ofertas nuevas"]
    for tier in sorted({j.tier for j in accepted}):
        group = [j for j in accepted if j.tier == tier]
        shown = group[:top_per_tier]
        title = f"{_MEDALS.get(tier, '▫️')} <b>Nivel {tier} · {_esc(group[0].focus_label)}</b> ({len(group)})"
        blocks.append(title)
        blocks.extend(_offer_block(i, job) for i, job in enumerate(shown, 1))
        if len(group) > len(shown):
            blocks.append(f"… y {len(group) - len(shown)} más en el reporte de este nivel")
    if footer:
        blocks.append("\n".join(footer))
    return _pack(blocks)
