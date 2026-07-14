"""Section-by-section ETA-9035 form orchestration."""

from __future__ import annotations

import logging
import re
from typing import Any

from playwright.sync_api import Page

from flag_autofill.data.schema import LCAData
from flag_autofill.forms.fillers import fill_and_verify
from flag_autofill.reporting.screenshots import capture
from flag_autofill.safety import save_draft

logger = logging.getLogger(__name__)


def _fields_for_section(field_map: dict[str, Any], section: str) -> list[tuple[str, dict[str, Any]]]:
    fields = field_map.get("fields") or {}
    ordered: list[tuple[str, dict[str, Any]]] = []
    for code, cfg in fields.items():
        if str(cfg.get("section", "")).upper() == section.upper():
            ordered.append((code, cfg))

    def _code_key(item: tuple[str, dict[str, Any]]) -> tuple:
        code = item[0]
        # Natural order: C.1, C.2, … C.9, C.10 (not C.1, C.10, C.2)
        parts = code.replace("-", ".").split(".")
        key: list = []
        for p in parts:
            key.append((0, int(p)) if p.isdigit() else (1, p))
        return tuple(key)

    ordered.sort(key=_code_key)
    return ordered


def _try_advance_section(page: Page) -> None:
    """Click Next / Continue / Save & Continue if present (never final submit)."""
    labels = [
        r"Save\s*(and|&)?\s*Continue",
        r"Next",
        r"Continue",
        r"Save and Next",
    ]
    forbidden = ["submit application", "file application", "certify and submit"]
    for label in labels:
        loc = page.get_by_role("button", name=re.compile(label, re.I))
        try:
            if loc.count() == 0:
                continue
            text = (loc.first.inner_text() or "").strip().lower()
            if any(f in text for f in forbidden):
                continue
            loc.first.click()
            page.wait_for_load_state("domcontentloaded")
            page.wait_for_timeout(1000)
            logger.info("Advanced form via %r", text or label)
            return
        except Exception:  # noqa: BLE001
            continue


def fill_section(
    page: Page,
    section: str,
    data: LCAData,
    field_map: dict[str, Any],
    run_dir: Any,
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    errors: list[str] = []

    logger.info("=== Filling Section %s ===", section)
    for code, cfg in _fields_for_section(field_map, section):
        value = data.get(code, "")
        # Skip OEWS interactive lookups explicitly
        if code in {"F.14c", "F.14d"}:
            results[code] = {
                "expected": value,
                "actual": None,
                "verified": True,
                "status": "skipped",
                "detail": "OEWS interactive lookup skipped in v1",
            }
            continue

        result = fill_and_verify(page, code, value, cfg)
        results[code] = result
        logger.info(
            "Field %s status=%s verified=%s expected=%r actual=%r",
            code,
            result.get("status"),
            result.get("verified"),
            result.get("expected"),
            result.get("actual"),
        )
        if not result.get("verified") and result.get("status") not in {
            "skipped",
            "not_found_optional",
        }:
            errors.append(f"{code}: {result.get('status')} — {result.get('detail')}")

    capture(page, run_dir, f"section_{section}_filled")

    status = "ok" if not errors else "partial" if any(r.get("verified") for r in results.values()) else "failed"
    # Soft-pass: not_found on live DOM should not abort remaining sections
    if all(
        r.get("status") in {"not_found", "not_found_optional", "skipped", "missing"}
        for r in results.values()
    ) and results:
        status = "selectors_unmatched"

    return {
        "status": status,
        "fields": results,
        "error": "; ".join(errors) if errors else None,
    }


def fill_all_sections(
    page: Page,
    data: LCAData,
    field_map: dict[str, Any],
    settings: dict[str, Any],
    run_dir: Any,
    save_each_section: bool = False,
) -> dict[str, Any]:
    section_order = field_map.get("section_order") or list("ABCDEFGHIJK")
    section_reports: dict[str, Any] = {}

    for section in section_order:
        report = fill_section(page, str(section), data, field_map, run_dir)
        section_reports[str(section)] = report

        if save_each_section:
            try:
                save_draft(page, settings)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Intermediate save skipped/failed for section %s: %s", section, exc)

        # Multi-page wizards: try next after each section
        _try_advance_section(page)

    return section_reports
