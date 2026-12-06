"""Heurísticas de veracidad: ¿esta oferta parece real?

Ninguna heurística garantiza nada; el puntaje (0-100) prioriza qué revisar
primero y qué descartar de entrada. Cada penalización queda explicada en
`job.trust_flags`.
"""
from __future__ import annotations

import re
from datetime import datetime

from .models import Job, host_of
from .text import fold, parse_age_days

SCAM_PHRASES = (
    "pago por adelantado", "inversion inicial", "costo de capacitacion",
    "kit de inicio", "ganancias ilimitadas", "gana dinero rapido",
    "sin experiencia ganas", "multinivel", "deposito de garantia",
    "registration fee", "pay to apply", "training fee", "wire transfer",
    "western union", "gift cards", "send your passport", "envia tu cedula",
    "envia tu pasaporte", "buy your own equipment", "cheque para comprar equipo",
)
FREE_EMAIL = re.compile(r"[\w.+-]+@(?:gmail|hotmail|outlook|yahoo|live|proton)\.\w+", re.I)
MESSAGING = ("whatsapp", "telegram", "wa.me", "t.me")
WEEKLY_USD = re.compile(
    r"(\d[\d.,]{2,})\s*(?:usd|dolares|dollars|\$)\s*(?:semanales|por semana|a la semana|weekly|/\s*week|per week)", re.I
)
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "cutt.ly", "is.gd", "rb.gy", "shorturl.at", "ow.ly"}
RISKY_TLDS = (".xyz", ".top", ".click", ".work", ".shop", ".icu", ".buzz", ".monster", ".rest")
TRUSTED_DOMAINS = (
    "linkedin.com", "indeed.com", "glassdoor.com", "computrabajo.com", "elempleo.com",
    "getonbrd.com", "torre.ai", "torre.co", "wellfound.com", "greenhouse.io", "lever.co",
    "workable.com", "ashbyhq.com", "smartrecruiters.com", "myworkdayjobs.com", "bamboohr.com",
    "recruitee.com", "teamtailor.com", "himalayas.app", "weworkremotely.com", "remotive.com",
    "remoteok.com", "jooble.org", "magneto365.com", "occ.com.mx",
)


# Portales que exigen membresía de pago para postular: se ocultan por completo.
BLOCKED_DOMAINS = ("jobleads.com", "jobleads.io", "jobleads.de")


def is_blocked_url(url: str, cfg: dict | None = None) -> str | None:
    """Dominio bloqueado al que apunta un enlace, o None."""
    host = host_of(url)
    for domain in BLOCKED_DOMAINS + tuple((cfg or {}).get("blocked_domains", [])):
        if _on(host, (domain,)):
            return domain
    return None


def is_blocked(job: Job, cfg: dict | None = None) -> str | None:
    """Devuelve el dominio bloqueado que corresponde a la oferta, o None.

    Mira el enlace y también `via` (el portal de origen que informan agregadores
    como Jooble, cuyo enlace propio solo redirige).
    """
    cfg = cfg or {}
    by_link = is_blocked_url(job.url, cfg)
    if by_link:
        return by_link
    via = fold(job.via).replace(" ", "")
    for domain in BLOCKED_DOMAINS + tuple(cfg.get("blocked_domains", [])):
        if domain in via or via == domain.split(".")[0]:
            return domain
    return None


def _on(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def verdict(score: int) -> str:
    if score >= 75:
        return "confiable"
    if score >= 50:
        return "revisar"
    return "sospechosa"


def assess(job: Job, cfg: dict | None = None, now: datetime | None = None) -> Job:
    cfg = cfg or {}
    score, flags = 100, []

    def hit(penalty: int, message: str) -> None:
        nonlocal score
        score -= penalty
        flags.append(message)

    text = fold(f"{job.title} {job.description} {job.salary}")
    host = host_of(job.url)

    phrases = tuple(fold(p) for p in SCAM_PHRASES + tuple(cfg.get("extra_scam_phrases", [])))
    found = [p for p in phrases if p in text]
    if found:
        hit(min(35 * len(found), 70), "Frases típicas de estafa: " + ", ".join(found[:3]))
    if WEEKLY_USD.search(job.description + " " + job.salary):
        hit(30, "Pago semanal en USD poco realista para el cargo")
    if FREE_EMAIL.search(job.description):
        hit(20, "Contacto por correo personal (gmail/hotmail…)")
    if any(m in text for m in MESSAGING):
        hit(15, "Pide contacto por WhatsApp/Telegram")

    if not host:
        hit(40, "Sin enlace a la oferta")
    else:
        if host in SHORTENERS:
            hit(30, "Enlace acortado: oculta el destino real")
        if job.url.lower().startswith("http://"):
            hit(15, "Enlace sin HTTPS")
        if host.endswith(RISKY_TLDS):
            hit(25, f"Dominio de riesgo ({host})")
        elif not _on(host, TRUSTED_DOMAINS + tuple(cfg.get("extra_trusted_domains", []))):
            hit(10, f"Dominio no reconocido ({host})")

    if not job.company.strip():
        hit(15, "No identifica a la empresa")
    if job.url_alive is False:
        hit(50, "El enlace no responde (404/caído)")

    age = parse_age_days(job.posted, now)
    max_age = cfg.get("max_age_days", 45)
    if age is not None and age > max_age:
        hit(10, f"Publicada hace {int(age)} días")

    if len(job.sources_seen) > 1:
        score += 10
        flags.append(f"✓ Encontrada en {len(job.sources_seen)} fuentes")

    job.trust_score = max(0, min(100, score))
    job.trust_flags = flags
    return job
