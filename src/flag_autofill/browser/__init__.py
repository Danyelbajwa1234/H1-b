"""Persistent Playwright browser session for FLAG."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from playwright.sync_api import BrowserContext, Page, Playwright, sync_playwright

logger = logging.getLogger(__name__)


class BrowserSession:
    """Launches headed Chromium with a reusable user-data directory."""

    def __init__(self, settings: dict[str, Any], session_dir: Path) -> None:
        self.settings = settings
        self.session_dir = session_dir
        self._pw: Playwright | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None

    def __enter__(self) -> "BrowserSession":
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def start(self) -> Page:
        browser_cfg = self.settings.get("browser", {})
        self.session_dir.mkdir(parents=True, exist_ok=True)

        self._pw = sync_playwright().start()
        viewport = browser_cfg.get("viewport", {"width": 1440, "height": 900})
        self.context = self._pw.chromium.launch_persistent_context(
            user_data_dir=str(self.session_dir),
            headless=bool(browser_cfg.get("headless", False)),
            slow_mo=int(browser_cfg.get("slow_mo_ms", 0) or 0),
            viewport={"width": int(viewport.get("width", 1440)), "height": int(viewport.get("height", 900))},
            args=["--disable-blink-features=AutomationControlled"],
        )
        timeout = int(browser_cfg.get("default_timeout_ms", 30000))
        self.context.set_default_timeout(timeout)
        self.context.set_default_navigation_timeout(
            int(browser_cfg.get("navigation_timeout_ms", 60000))
        )

        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        logger.info("Browser launched with session dir %s", self.session_dir)
        return self.page

    def close(self) -> None:
        if self.context is not None:
            try:
                self.context.close()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Error closing browser context: %s", exc)
            self.context = None
            self.page = None
        if self._pw is not None:
            self._pw.stop()
            self._pw = None
            logger.info("Browser closed")
