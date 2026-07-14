"""Application configuration helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "configs"


def project_root() -> Path:
    return ROOT


def load_settings(path: Path | None = None) -> dict[str, Any]:
    load_dotenv(ROOT / ".env")
    settings_path = path or (CONFIG_DIR / "settings.yaml")
    with settings_path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return data


def load_field_map(path: Path | None = None) -> dict[str, Any]:
    map_path = path or (CONFIG_DIR / "field_map.yaml")
    with map_path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return data
