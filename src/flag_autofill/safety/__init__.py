"""Safety guards — never final-submit the LCA."""

from __future__ import annotations

import logging
import re
from typing import Any

from playwright.sync_api import Locator, Page

logger = logging.getLogger(__name__)


class SafetyError(RuntimeError):
    """Raised when an action would violate draft-only safety rules."""


def is_forbidden_label(text: str, patterns: list[str]) -> bool:
    needle = (text or "").strip().lower()
    for pattern in patterns:
        if pattern.lower() in needle:
            return True
    return False


def assert_not_forbidden_click(label: str, settings: dict[str, Any]) -> None:
    patterns = settings.get("safety", {}).get("forbidden_click_patterns", [])
    if is_forbidden_label(label, patterns):
        raise SafetyError(f"Blocked forbidden click target: {label!r}")


def find_save_draft_button(page: Page, settings: dict[str, Any]) -> Locator | None:
    patterns = settings.get("safety", {}).get("save_draft_patterns", ["Save Draft", "Save"])
    forbidden = settings.get("safety", {}).get("forbidden_click_patterns", [])

    candidates: list[Locator] = []
    for label in patterns:
        candidates.append(page.get_by_role("button", name=re.compile(re.escape(label), re.I)))
        candidates.append(page.get_by_role("link", name=re.compile(re.escape(label), re.I)))
        candidates.append(page.locator(f"input[type='submit'][value*='{label}' i]"))
        candidates.append(page.locator(f"button:has-text('{label}')"))

    for loc in candidates:
        try:
            if loc.count() == 0:
                continue
            for i in range(min(loc.count(), 5)):
                item = loc.nth(i)
                if not item.is_visible():
                    continue
                text = (item.inner_text() or item.get_attribute("value") or "").strip()
                if is_forbidden_label(text, forbidden):
                    logger.warning("Skipping forbidden control: %s", text)
                    continue
                # Prefer explicit "draft" wording when available
                return item
        except Exception:  # noqa: BLE001
            continue
    return None


def save_draft(page: Page, settings: dict[str, Any]) -> str:
    btn = find_save_draft_button(page, settings)
    if btn is None:
        raise SafetyError(
            "Could not find a Save Draft control. Refusing to click unknown submit buttons."
        )
    label = (btn.inner_text() or btn.get_attribute("value") or "Save Draft").strip()
    assert_not_forbidden_click(label, settings)
    logger.info("Clicking Save Draft control: %s", label)
    btn.click()
    page.wait_for_timeout(2000)
    return label
