"""Load, validate, and transform ETA-9035 JSON input."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from flag_autofill.data.schema import (
    REQUIRED_FOR_DRAFT,
    LCAData,
    is_placeholder,
    normalize_checkbox,
    normalize_country,
    normalize_phone,
    normalize_yes_no,
)

logger = logging.getLogger(__name__)

PHONE_KEYS = {"C.10", "D.12", "E.12"}
YES_NO_KEYS = {"B.4", "E.1", "F.2", "J.1"}
COUNTRY_KEYS = {"C.8", "D.10", "E.10"}
CHECKBOX_KEYS = {"H.1", "H.2", "H.3"}


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return raw


def apply_sample_fallbacks(
    data: LCAData,
    fallbacks: dict[str, str],
) -> list[str]:
    """Fill blank/placeholder required fields from config sample_fallbacks."""
    applied: list[str] = []
    for key, sample in fallbacks.items():
        current = data.get(key)
        if is_placeholder(current) and sample not in (None, ""):
            data.set(key, str(sample))
            applied.append(f"{key} <- sample '{sample}'")
            logger.info("Applied sample fallback %s=%s", key, sample)
    return applied


def transform_values(data: LCAData) -> None:
    for key in list(data.values.keys()):
        value = data.get(key)
        if is_placeholder(value):
            continue
        if key in PHONE_KEYS:
            data.set(key, normalize_phone(value))
        elif key in YES_NO_KEYS:
            data.set(key, normalize_yes_no(value))
        elif key in COUNTRY_KEYS:
            data.set(key, normalize_country(value))
        elif key == "G.1":
            # Yes_4 means agree to all four labor condition statements
            data.set(key, "Yes")
        elif key in CHECKBOX_KEYS:
            # FLAG Section H uses Yes/No radios; map /On -> Yes, /Off -> No
            data.set(key, "Yes" if normalize_checkbox(value) else "No")
        elif key == "E.10":
            data.set(key, normalize_country(value))


def validate_lca(data: LCAData) -> tuple[list[str], list[str]]:
    """Return (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []

    for key in REQUIRED_FOR_DRAFT:
        if is_placeholder(data.get(key)):
            errors.append(f"Required field {key} is blank or placeholder after fallbacks")

    # Soft checks
    if data.get("E.1") == "Yes":
        for key in ("E.2", "E.3", "E.5", "E.7", "E.8", "E.9", "E.14", "E.15"):
            if is_placeholder(data.get(key)):
                warnings.append(f"Attorney selected (E.1=Yes) but {key} is empty")

    b5, b6 = data.get("B.5"), data.get("B.6")
    try:
        from datetime import datetime

        start = datetime.strptime(b5, "%m/%d/%Y")
        end = datetime.strptime(b6, "%m/%d/%Y")
        if start >= end:
            warnings.append(f"Employment dates look inverted or equal: B.5={b5}, B.6={b6}")
    except (TypeError, ValueError):
        if b5 and b6:
            warnings.append(f"Could not parse employment dates: B.5={b5}, B.6={b6}")

    wage_from, wage_to = data.get("F.10"), data.get("F.11")
    if wage_from in PLACEHOLDER_LIKE or wage_to in PLACEHOLDER_LIKE:
        warnings.append("Wage fields still look like placeholders")

    return errors, warnings


PLACEHOLDER_LIKE = {"", "00", "0", "0.00"}


def prepare_lca_data(
    path: Path,
    sample_fallbacks: dict[str, str] | None = None,
) -> tuple[LCAData, dict[str, Any]]:
    raw = load_json(path)
    data = LCAData.from_raw(raw)
    applied = apply_sample_fallbacks(data, sample_fallbacks or {})
    transform_values(data)
    errors, warnings = validate_lca(data)
    meta = {
        "source": str(path),
        "fallbacks_applied": applied,
        "errors": errors,
        "warnings": warnings,
        "field_count": len(data.values),
    }
    return data, meta
