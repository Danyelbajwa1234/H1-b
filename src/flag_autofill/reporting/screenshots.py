"""Screenshot helpers."""

from __future__ import annotations

import logging
from pathlib import Path

from playwright.sync_api import Page

logger = logging.getLogger(__name__)


def capture(page: Page, run_dir: Path, name: str) -> Path | None:
    shots = Path(run_dir) / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    path = shots / f"{name}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        logger.info("Screenshot saved: %s", path.name)
        return path
    except Exception as exc:  # noqa: BLE001
        logger.warning("Screenshot failed (%s): %s", name, exc)
        return None
