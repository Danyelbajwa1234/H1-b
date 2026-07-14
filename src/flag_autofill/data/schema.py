"""Pydantic schema and value helpers for ETA-9035 JSON payloads."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


SECTION_KEYS = {
    "A": ["A.1"],
    "B": ["B.1", "B.2", "B.3", "B.4", "B.5", "B.6", "B.7", "B.7a", "B.7b", "B.7c", "B.7d", "B.7e", "B.7f"],
    "C": ["C.1", "C.2", "C.3", "C.4", "C.5", "C.6", "C.7", "C.8", "C.9", "C.10", "C.11", "C.12", "C.13"],
    "D": ["D.1", "D.2", "D.3", "D.4", "D.5", "D.6", "D.7", "D.8", "D.9", "D.10", "D.11", "D.12", "D.13", "D.14"],
    "E": [
        "E.1", "E.2", "E.3", "E.4", "E.5", "E.6", "E.7", "E.8", "E.9", "E.10",
        "E.11", "E.12", "E.13", "E.14", "E.15", "E.16", "E.17", "E.18", "E.19",
    ],
    "F": [
        "F.1", "F.2", "F.3", "F.4", "F.5", "F.6", "F.7", "F.8", "F.9",
        "F.10", "F.10a", "F.11", "F.11a", "F.12", "F.13", "F.14a", "F.14c", "F.14d",
    ],
    "G": ["G.1"],
    "H": ["H.1", "H.2", "H.3", "H.4"],
    "I": ["I.1"],
    "J": ["J.1", "J.2", "J.3", "J.4", "J.6"],
    "K": ["K.1", "K.2", "K.3", "K.4", "K.5"],
}

# Treat these as required for a viable draft; blank/placeholder values get sample fallbacks.
REQUIRED_FOR_DRAFT = {
    "A.1", "B.1", "B.2", "B.3", "B.4", "B.5", "B.6", "B.7",
    "C.1", "C.3", "C.5", "C.6", "C.7", "C.8", "C.10", "C.12", "C.13",
    "D.1", "D.2", "D.4", "D.5", "D.7", "D.8", "D.9", "D.10", "D.12", "D.14",
    "F.1", "F.4", "F.6", "F.8", "F.9", "F.10", "F.10a", "F.11", "F.11a",
}

PLACEHOLDER_VALUES = {"", "00", "0.0", "N/A", "n/a", "null", "None"}


class LCAData(BaseModel):
    """Flexible model keyed by ETA-9035 collection item codes."""

    model_config = ConfigDict(extra="allow")

    values: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> "LCAData":
        cleaned: dict[str, str] = {}
        for key, value in raw.items():
            if value is None:
                cleaned[str(key)] = ""
            else:
                cleaned[str(key)] = str(value).strip()
        return cls(values=cleaned)

    def get(self, key: str, default: str = "") -> str:
        return self.values.get(key, default)

    def set(self, key: str, value: str) -> None:
        self.values[key] = value

    def as_dict(self) -> dict[str, str]:
        return dict(self.values)


def normalize_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) == 10:
        return f"{digits[0:3]}-{digits[3:6]}-{digits[6:10]}"
    return value


def normalize_yes_no(value: str) -> str:
    v = value.strip().lower()
    if v in {"yes", "y", "true", "1", "/on", "on"}:
        return "Yes"
    if v in {"no", "n", "false", "0", "/off", "off"}:
        return "No"
    if value.startswith("Yes"):
        return "Yes"
    return value


def normalize_checkbox(value: str) -> bool:
    v = value.strip().lower()
    return v in {"yes", "y", "true", "1", "/on", "on", "checked"}


def normalize_country(value: str) -> str:
    v = value.strip().lower()
    if v in {"united states", "united states of america", "usa", "us", "u.s.", "u.s.a."}:
        return "United States Of America"
    return value.strip()


def is_placeholder(value: str | None) -> bool:
    if value is None:
        return True
    return value.strip() in PLACEHOLDER_VALUES
