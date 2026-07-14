"""Navigate authenticated FLAG session to a new ETA-9035 form."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from playwright.sync_api import Page

from flag_autofill.reporting.screenshots import capture

logger = logging.getLogger(__name__)


def _click_first_matching(page: Page, names: list[str]) -> bool:
    for name in names:
        patterns = [
            page.get_by_role("link", name=re.compile(name, re.I)),
            page.get_by_role("button", name=re.compile(name, re.I)),
        ]
        for loc in patterns:
            try:
                if loc.count() == 0:
                    continue
                target = loc.first
                if target.is_visible():
                    logger.info("Navigating via control matching %r", name)
                    target.click()
                    page.wait_for_load_state("domcontentloaded")
                    page.wait_for_timeout(1200)
                    return True
            except Exception:  # noqa: BLE001
                continue
    return False


def form_shell_ready(page: Page) -> bool:
    """
    True only when an editable ETA-9035 application shell is present.
    Public program/info pages must NOT match.
    """
    url = (page.url or "").lower()
    # Public marketing/program pages
    if "/programs/lca" in url and "form" not in url and "case" not in url:
        return False

    # Need actual inputs (draft form), not just page copy
    try:
        inputs = page.locator(
            "form input:visible, form select:visible, form textarea:visible, "
            ".form-item input:visible, .form-item select:visible"
        )
        if inputs.count() < 2:
            return False
    except Exception:  # noqa: BLE001
        return False

    text_probes = [
        page.get_by_text(re.compile(r"Section\s*A", re.I)),
        page.get_by_text(re.compile(r"Visa Classification", re.I)),
        page.get_by_text(re.compile(r"ETA[\s-]*9035E?", re.I)),
        page.get_by_text(re.compile(r"Employment-Based Nonimmigrant", re.I)),
    ]
    for probe in text_probes:
        try:
            if probe.count() > 0 and probe.first.is_visible():
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def navigate_to_eta_9035(page: Page, settings: dict[str, Any], run_dir: Any) -> Page:
    """
    Best-effort navigation into a new ETA-9035E application.
    Falls back to an operator pause when the live UI can't be auto-driven.
    Returns the page that has the form (may be unchanged).
    """
    flag_cfg = settings.get("flag", {})
    base = flag_cfg.get("base_url", "https://flag.dol.gov").rstrip("/")

    # Prefer dashboard / cases over the public LCA marketing page
    entry_paths = flag_cfg.get("lca_entry_paths") or [
        "/dashboard",
        "/my-cases",
        "/cases",
        "/programs/LCA",
    ]

    for path in entry_paths:
        url = path if str(path).startswith("http") else f"{base}{path}"
        logger.info("Trying entry URL: %s", url)
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(1500)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Navigation to %s failed/aborted: %s", url, exc)
            continue

        if form_shell_ready(page):
            capture(page, run_dir, "04_eta9035_ready")
            return page

        try:
            started = _click_first_matching(
                page,
                [
                    r"File an LCA",
                    r"New LCA",
                    r"Start.*LCA",
                    r"Create.*Case",
                    r"New Case",
                    r"Begin Application",
                    r"File Online",
                ],
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Entry click failed: %s", exc)
            started = False

        if started:
            try:
                _click_first_matching(
                    page,
                    [
                        r"ETA[\s-]*9035",
                        r"Labor Condition Application",
                        r"H-1B",
                        r"Continue",
                        r"Start",
                    ],
                )
                page.wait_for_timeout(1500)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Secondary entry click failed: %s", exc)
            if form_shell_ready(page):
                capture(page, run_dir, "04_eta9035_ready")
                return page

    capture(page, run_dir, "04_eta9035_manual_nav")
    print("\n" + "=" * 72, flush=True)
    print("ACTION REQUIRED (automation browser only):", flush=True)
    print("  1. Open a NEW ETA-9035E / LCA application from your dashboard.", flush=True)
    print("  2. Leave it on Section A (first editable page).", flush=True)
    print("  3. Press Enter here so filling can start.", flush=True)
    print("=" * 72 + "\n", flush=True)
    try:
        input(">>> Press Enter when the ETA-9035 form is visible... ")
    except EOFError:
        logger.warning("No stdin — waiting up to 180s for the form to appear")
        deadline = time.time() + 180
        while time.time() < deadline:
            if form_shell_ready(page):
                break
            time.sleep(3)

    if not form_shell_ready(page):
        logger.error(
            "ETA-9035 form shell not detected (need editable Section A inputs). "
            "Fill will likely fail until the real form is open."
        )
    else:
        logger.info("ETA-9035 form shell detected at %s", page.url)

    capture(page, run_dir, "04_eta9035_ready")
    return page
