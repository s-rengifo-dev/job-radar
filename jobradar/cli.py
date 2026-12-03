from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import load_config, load_env
from .models import Job
from .pipeline import analyze, collect
from .report import write_reports
from .sources import REGISTRY, build_sources
from .storage import Storage
from .trust import verdict

DEMO_FILE = Path(__file__).resolve().parent.parent / "examples" / "sample_jobs.json"


def load_demo() -> list[Job]:
    return [Job(**item) for item in json.loads(DEMO_FILE.read_text(encoding="utf-8"))]


def _print_summary(accepted: list[Job], suspicious: list[Job]) -> None:
    print(f"\n✔ {len(accepted)} ofertas relevantes · ✖ {len(suspicious)} descartadas por sospechosas\n")
    for i, job in enumerate(accepted[:10], 1):
        print(f"{i:>2}. [{job.rank:>5}] {job.title} — {job.company or 's/e'} "
              f"(afinidad {job.match_score}, confianza {job.trust_score}: {verdict(job.trust_score)})")
        print(f"      {job.url}")
    for job in suspicious[:5]:
        print(f"  ✖ {job.title} — {'; '.join(job.trust_flags[:2])}")


def cmd_run(args: argparse.Namespace) -> int:
    load_env()
    cfg = load_config(args.config)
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
        jobs, errors = collect(sources, cfg)
        check_urls = cfg.get("trust", {}).get("check_urls", True) and not args.no_url_check

    for err in errors:
        print(f"⚠ {err}")
    print(f"Ofertas crudas: {len(jobs)}")
    accepted, suspicious = analyze(jobs, cfg, check_urls=check_urls)

    if not args.demo:
        db = Storage(cfg.get("output", {}).get("db_path", "data/seen.db"))
        if args.only_new:
            accepted = db.filter_new(accepted)
        db.mark_seen(accepted)
        db.close()

    paths = write_reports(accepted, suspicious, args.out, cfg.get("profile", {}).get("name", ""))
    _print_summary(accepted, suspicious)
    print(f"\nReporte: {paths['html']}")
    return 0


def cmd_sources(_: argparse.Namespace) -> int:
    load_env()
    for name, cls in REGISTRY.items():
        ok = "✔ lista" if cls().available() else f"✖ falta {', '.join(cls.requires_env)}"
        print(f"{name:<12} {ok}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobradar", description="Radar de ofertas QA con verificación de veracidad")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="busca, puntúa y genera el reporte")
    run.add_argument("--config", default="config.yaml")
    run.add_argument("--out", default="output")
    run.add_argument("--sources", help="lista separada por comas (por defecto, la del config)")
    run.add_argument("--only-new", action="store_true", help="oculta ofertas ya vistas")
    run.add_argument("--no-url-check", action="store_true", help="no verifica que los enlaces respondan")
    run.add_argument("--demo", action="store_true", help="usa datos de ejemplo, sin red ni llaves")
    run.set_defaults(func=cmd_run)

    src = sub.add_parser("sources", help="muestra qué fuentes están configuradas")
    src.set_defaults(func=cmd_sources)

    args = parser.parse_args(argv)
    return args.func(args)
