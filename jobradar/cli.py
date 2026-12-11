from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .config import load_config, load_env
from . import notify
from .focus import active_today, build_focuses, local_now, select_focus
from .http import SourceError
from .models import Job
from .pipeline import analyze, collect, dedupe, drop_blocked, hidden_reason
from .report import write_reports
from .sources import REGISTRY, build_sources
from .storage import Storage
from .trust import verdict

DEMO_FILE = Path(__file__).resolve().parent.parent / "examples" / "sample_jobs.json"


def load_demo() -> list[Job]:
    return [Job(**item) for item in json.loads(DEMO_FILE.read_text(encoding="utf-8"))]


def _print_summary(accepted: list[Job], suspicious: list[Job]) -> None:
    print(f"\n✔ {len(accepted)} ofertas relevantes · ✖ {len(suspicious)} descartadas por sospechosas")
    for tier in sorted({j.tier for j in accepted}):
        group = [j for j in accepted if j.tier == tier]
        print(f"\n── Nivel {tier} · {group[0].focus_label} ({len(group)}) ──")
        for i, job in enumerate(group[:8], 1):
            print(f"{i:>2}. [{job.rank:>5}] {job.title} — {job.company or 's/e'} "
                  f"(afinidad {job.match_score}, confianza {job.trust_score}: {verdict(job.trust_score)})")
            print(f"      {job.url}")
            if job.cv or job.highlight:
                print(f"      CV: {job.cv or 's/e'} · destacar: {', '.join(job.highlight[:5]) or '—'}")
    for job in suspicious[:5]:
        print(f"  ✖ {job.title} — {'; '.join(job.trust_flags[:2])}")


def _tags(job: Job) -> str:
    parts = [f"N{job.tier}:{job.focus}", "remoto" if job.remote else "presencial/híbrido"]
    if job.english_required:
        parts.append(f"inglés {job.english_required}" + ("?" if job.english_assumed else ""))
    return ", ".join(parts)


def _print_debug(jobs: list[Job], cfg: dict, top: int = 15) -> None:
    """Muestra las mejores ofertas por afinidad, hayan pasado el filtro o no."""
    min_match = cfg.get("output", {}).get("min_match", 40)
    profiles = {f["id"]: f["profile"] for f in build_focuses(cfg)}
    kept, _ = drop_blocked(jobs, cfg.get("trust", {}))  # las bloqueadas nunca se puntúan
    ranked = sorted(dedupe(kept), key=lambda j: j.match_score, reverse=True)[:top]
    print(f"\n--- DEBUG: top {len(ranked)} por afinidad (umbral = {min_match}) ---")
    for job in ranked:
        if hidden_reason(job, profiles.get(job.focus, {})):
            mark = "⊘"  # oculta por un filtro de tu perfil (remoto / inglés)
        else:
            mark = "✔" if job.match_score >= min_match else "✖"
        print(f"{mark} {job.match_score:>3} | {job.title[:50]} | {job.company[:18]} | {_tags(job)}")
        if job.match_notes:
            print(f"        notas: {'; '.join(job.match_notes)}")
    print()


def _notify_telegram(cfg: dict, accepted: list[Job], suspicious: list[Job], errors: list[str], stats: dict) -> bool:
    """Envía el resumen a Telegram. True si se entregó; False si falló (y entonces NO se
    marcan las ofertas como vistas, para que la próxima corrida las reintente)."""
    creds = notify.credentials()
    if not creds:
        print("⚠ Telegram: faltan TELEGRAM_BOT_TOKEN y/o TELEGRAM_CHAT_ID (revisa .env o los secretos de GitHub)")
        return False
    settings = cfg.get("telegram", {})
    messages = notify.format_digest(
        accepted,
        suspicious_count=len(suspicious),
        errors=errors if settings.get("include_errors", True) else [],
        stats=stats,
        when=local_now(cfg),
        top_per_tier=settings.get("top_per_tier", 5),
        notify_empty=settings.get("notify_empty", True),
    )
    try:
        notify.send_digest(messages, *creds)
    except SourceError as exc:
        print(f"⚠ Telegram falló: {exc}")
        return False
    print(f"✉ {len(messages)} mensaje(s) enviado(s) a Telegram")
    return True


def cmd_telegram(args: argparse.Namespace) -> int:
    load_env()
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        print("✖ Falta TELEGRAM_BOT_TOKEN en .env (se obtiene con @BotFather en Telegram).")
        return 2
    try:
        if args.find_chat:
            chats = notify.find_chats(token)
            if not chats:
                print("No hay chats todavía: abre tu bot en Telegram, pulsa Start (o escríbele «hola») y repite.")
                return 1
            for chat in chats:
                print(f"TELEGRAM_CHAT_ID={chat['id']}   ({chat['type']}: {chat['name']})")
        if args.test:
            chat_id = os.getenv("TELEGRAM_CHAT_ID")
            if not chat_id:
                print("✖ Falta TELEGRAM_CHAT_ID en .env (usa --find-chat para descubrirlo).")
                return 2
            notify.send_message(token, chat_id, "✅ <b>Job Radar</b>: la conexión con Telegram funciona.")
            print("✔ Mensaje de prueba enviado.")
    except SourceError as exc:
        print(f"✖ Telegram falló: {exc}")
        return 1
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    load_env()
    cfg = load_config(args.config)
    if args.focus:
        try:
            cfg = select_focus(cfg, [x.strip() for x in args.focus.split(",")])
        except ValueError as exc:
            print(f"✖ {exc}")
            return 2
    if args.scheduled:
        cfg = active_today(cfg)
    if not build_focuses(cfg):
        print("ℹ Hoy no hay enfoques programados (revisa `days` en config.yaml): no se busca nada.")
        return 0
    errors: list[str] = []

    if args.demo:
        jobs, check_urls = load_demo(), False
    else:
        names = args.sources.split(",") if args.sources else cfg.get("sources", [])
        sources, warnings = build_sources(names)
        for w in warnings:
            print(f"⚠ {w}")
        if not sources:
            print("No hay fuentes disponibles. Copia .env.example a .env o prueba: python -m jobradar run --demo")
            return 2
        google = next((src for src in sources if src.name == "google_jobs"), None)
        if google:
            print(f"ℹ Google Jobs (SerpAPI): esta corrida gastará {len(google.queries_for(cfg))} "
                  "búsquedas de tu cuota mensual")
        jobs, errors = collect(sources, cfg)
        check_urls = cfg.get("trust", {}).get("check_urls", True) and not args.no_url_check

    for err in errors:
        print(f"⚠ {err}")
    print(f"Ofertas crudas: {len(jobs)}")
    _, blocked = drop_blocked(jobs, cfg.get("trust", {}))
    if blocked:
        print(f"⊘ {len(blocked)} ofertas ocultas por venir de portales que exigen pago para postular")
    stats: dict = {}
    accepted, suspicious = analyze(jobs, cfg, check_urls=check_urls, stats=stats)
    profile = cfg.get("profile", {})  # inglés y remoto compartidos por los enfoques
    if stats.get("hidden_onsite"):
        print(f"⊘ {stats['hidden_onsite']} ofertas relevantes ocultas por no ser remotas (profile.remote_only)")
    if stats.get("hidden_english"):
        print(f"⊘ {stats['hidden_english']} ofertas relevantes ocultas por exigir más inglés del que aceptas "
              f"({str(profile.get('english_level', '')).upper()} + {profile.get('english_tolerance', 1)} nivel)")
    if args.debug:
        _print_debug(jobs, cfg)

    db = None
    if not args.demo:
        db = Storage(cfg.get("output", {}).get("db_path", "data/seen.db"))
        if args.only_new:
            accepted = db.filter_new(accepted)
    delivered = _notify_telegram(cfg, accepted, suspicious, errors, stats) if args.telegram else True
    if db is not None:
        if delivered:  # si Telegram falló no se marcan como vistas: se reintentarán
            db.mark_seen(accepted)
        db.close()

    paths = write_reports(accepted, suspicious, args.out, cfg.get("profile", {}).get("name", ""))
    _print_summary(accepted, suspicious)
    print(f"\nReporte: {paths['html']}")
    return 0 if delivered else 1


def _mask(value: str | None) -> str:
    return f"definida, termina en …{value[-4:]}" if value and len(value) > 8 else "NO definida"


def cmd_sources(_: argparse.Namespace) -> int:
    env = Path(".env")
    if env.exists():
        print(f".env encontrado: {env.resolve()}")
    else:
        print(f"✖ No hay archivo .env en {Path.cwd()}")
        if Path(".env.txt").exists():
            print("  ⚠ Existe '.env.txt': renómbralo a '.env' (Windows suele añadir .txt).")
    load_env()
    print()
    for name, cls in REGISTRY.items():
        if cls().available():
            keys = ", ".join(f"{k} {_mask(os.getenv(k))}" for k in cls.requires_env)
            print(f"{name:<12} ✔ lista" + (f" ({keys})" if keys else ""))
        else:
            print(f"{name:<12} ✖ falta {', '.join(cls.requires_env)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobradar", description="Radar de ofertas QA con verificación de veracidad")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="busca, puntúa y genera el reporte")
    run.add_argument("--config", default="config.yaml")
    run.add_argument("--out", default="output")
    run.add_argument("--focus", help="solo estos enfoques, por id y separados por coma (p. ej. qa,android)")
    run.add_argument("--sources", help="lista separada por comas (por defecto, la del config)")
    run.add_argument("--only-new", action="store_true", help="oculta ofertas ya vistas")
    run.add_argument("--no-url-check", action="store_true", help="no verifica que los enlaces respondan")
    run.add_argument("--debug", action="store_true", help="muestra las mejores ofertas aunque no pasen el filtro")
    run.add_argument("--scheduled", action="store_true",
                     help="modo automático: solo los enfoques que tocan hoy según `days` del config")
    run.add_argument("--telegram", action="store_true", help="envía el resumen a Telegram")
    run.add_argument("--demo", action="store_true", help="usa datos de ejemplo, sin red ni llaves")
    run.set_defaults(func=cmd_run)

    tg = sub.add_parser("telegram", help="prepara y prueba la conexión con Telegram")
    tg.add_argument("--find-chat", action="store_true", help="muestra tu TELEGRAM_CHAT_ID (escríbele antes al bot)")
    tg.add_argument("--test", action="store_true", help="envía un mensaje de prueba")
    tg.set_defaults(func=cmd_telegram)

    src = sub.add_parser("sources", help="muestra qué fuentes están configuradas")
    src.set_defaults(func=cmd_sources)

    args = parser.parse_args(argv)
    return args.func(args)
