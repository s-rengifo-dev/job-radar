from __future__ import annotations

import os
from pathlib import Path

import yaml


def load_env(path: str = ".env") -> None:
    """Carga variables de un archivo .env sin dependencias extra."""
    env_file = Path(path)
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if value and not os.environ.get(key):  # una variable vacía del sistema no debe tapar al .env
            os.environ[key] = value


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}
