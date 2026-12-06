"""Reportes: HTML (para leer), CSV (para Excel) y JSON (para otros programas)."""
from __future__ import annotations

import csv
import json
from datetime import datetime
from html import escape
from pathlib import Path

from .models import Job
from .trust import verdict

CSV_FIELDS = ["tier", "focus", "rank", "match_score", "trust_score", "title", "company", "location",
              "source", "via", "posted", "salary", "url", "cv", "highlight", "gaps",
              "matched_skills", "trust_flags"]

_CSS = """
:root{--bg:#f7f7f5;--card:#fff;--text:#1d1d1b;--muted:#6b6b66;--line:#e4e4df;
--ok:#1a7f4b;--warn:#a86a00;--bad:#b3261e;--accent:#2457c5}
@media(prefers-color-scheme:dark){:root{--bg:#161615;--card:#1f1f1e;--text:#ececea;
--muted:#9a9a94;--line:#33332f;--ok:#4cc38a;--warn:#e0a63a;--bad:#f2766e;--accent:#7aa2f7}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;padding:24px}
main{max-width:1100px;margin:0 auto}h1{margin:0 0 4px;font-size:24px}
.sub{color:var(--muted);margin:0 0 20px}
.job{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin:0 0 12px}
.top{display:flex;gap:12px;justify-content:space-between;flex-wrap:wrap}
.job h2{margin:0;font-size:17px}.job h2 a{color:var(--accent);text-decoration:none}
.meta{color:var(--muted);font-size:13px;margin-top:2px}
.badges{display:flex;gap:6px;flex-wrap:wrap;align-items:flex-start}
.b{border:1px solid var(--line);border-radius:999px;padding:2px 10px;font-size:12px;white-space:nowrap}
.confiable{color:var(--ok)}.revisar{color:var(--warn)}.sospechosa{color:var(--bad)}
.skills{margin-top:8px;font-size:13px}.flags{margin:8px 0 0;padding-left:18px;font-size:13px;color:var(--muted)}
h3{margin:28px 0 10px;font-size:16px}
@media(max-width:600px){body{padding:14px}}
"""


def _card(job: Job) -> str:
    v = verdict(job.trust_score)
    skills = ", ".join(escape(s) for s in job.matched_skills) or "—"
    flags = "".join(f"<li>{escape(f)}</li>" for f in job.trust_flags + job.match_notes)
    safe_url = escape(job.url, quote=True) if job.url.startswith(("http://", "https://")) else "#"
    meta = " · ".join(escape(x) for x in (job.company, job.location, job.via or job.source, job.posted) if x)
    salary = f"<div class='meta'>💰 {escape(job.salary)}</div>" if job.salary else ""
    extra = ("<span class='b'>Remoto</span>" if job.remote else "")
    if job.english_required:
        guess = " (supuesto)" if job.english_assumed else ""
        extra += f"<span class='b'>Inglés {escape(job.english_required)}{guess}</span>"
    cv_bits = []
    if job.cv:
        cv_bits.append(f"<strong>CV sugerido:</strong> {escape(job.cv)}")
    if job.highlight:
        cv_bits.append("<strong>Destaca:</strong> " + ", ".join(escape(h) for h in job.highlight))
    if job.gaps:
        cv_bits.append("<strong>La oferta también menciona:</strong> " + ", ".join(escape(g) for g in job.gaps))
    cv_line = f"<div class='skills'>{' · '.join(cv_bits)}</div>" if cv_bits else ""
    return (
        f"<article class='job'><div class='top'><div>"
        f"<h2><a href='{safe_url}' target='_blank' rel='noopener noreferrer'>{escape(job.title)}</a></h2>"
        f"<div class='meta'>{meta}</div>{salary}</div>"
        f"<div class='badges'>{extra}<span class='b'>Afinidad {job.match_score}</span>"
        f"<span class='b {v}'>Confianza {job.trust_score} · {v}</span></div></div>"
        f"<div class='skills'><strong>Coincide con:</strong> {skills}</div>{cv_line}"
        f"{'<ul class=flags>' + flags + '</ul>' if flags else ''}</article>"
    )


def write_reports(accepted: list[Job], suspicious: list[Job], out_dir: str,
                  profile_name: str = "") -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d")
    paths = {k: out / f"ofertas_{stamp}.{k}" for k in ("html", "csv", "json")}

    sections = []
    for tier in sorted({j.tier for j in accepted}):
        group = [j for j in accepted if j.tier == tier]
        sections.append(f"<h3>Nivel {tier} · {escape(group[0].focus_label)} ({len(group)})</h3>"
                        + "".join(_card(j) for j in group))
    cards = "".join(sections) or "<p class='sub'>Sin ofertas nuevas que cumplan los filtros.</p>"
    flagged = (
        "<h3>Descartadas por sospechosas</h3>" + "".join(_card(j) for j in suspicious)
        if suspicious else ""
    )
    paths["html"].write_text(
        "<!doctype html><html lang='es'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>Job Radar · {stamp}</title><style>{_CSS}</style></head><body><main>"
        f"<h1>Job Radar</h1><p class='sub'>{escape(profile_name)} · {stamp} · "
        f"{len(accepted)} ofertas · {len(suspicious)} descartadas por sospechosas</p>"
        f"{cards}{flagged}</main></body></html>",
        encoding="utf-8",
    )

    with paths["csv"].open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for job in accepted:
            row = job.to_dict()
            row["matched_skills"] = "; ".join(job.matched_skills)
            row["highlight"] = "; ".join(job.highlight)
            row["gaps"] = "; ".join(job.gaps)
            row["trust_flags"] = "; ".join(job.trust_flags)
            writer.writerow(row)

    paths["json"].write_text(
        json.dumps({"accepted": [j.to_dict() for j in accepted],
                    "suspicious": [j.to_dict() for j in suspicious]},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return paths
