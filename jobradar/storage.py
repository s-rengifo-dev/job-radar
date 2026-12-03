"""SQLite local para no repetir ofertas ya vistas entre ejecuciones."""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Job


def _uid(job: Job) -> str:
    return hashlib.sha1(job.dedupe_key.encode("utf-8")).hexdigest()


class Storage:
    def __init__(self, path: str = "data/seen.db"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS seen ("
            "uid TEXT PRIMARY KEY, first_seen TEXT, title TEXT, company TEXT, url TEXT, "
            "match INTEGER, trust INTEGER)"
        )

    def filter_new(self, jobs: list[Job]) -> list[Job]:
        known = {row[0] for row in self.db.execute("SELECT uid FROM seen")}
        return [j for j in jobs if _uid(j) not in known]

    def mark_seen(self, jobs: list[Job]) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.db.executemany(
            "INSERT OR IGNORE INTO seen VALUES (?,?,?,?,?,?,?)",
            [(_uid(j), now, j.title, j.company, j.url, j.match_score, j.trust_score) for j in jobs],
        )
        self.db.commit()

    def close(self) -> None:
        self.db.close()
