"""Logging and structured execution reports."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def setup_logging(run_dir: Path) -> logging.Logger:
    run_dir.mkdir(parents=True, exist_ok=True)
    log_path = run_dir / "run.log"

    logger = logging.getLogger("flag_autofill")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)
    fh.setLevel(logging.INFO)

    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh.setLevel(logging.INFO)

    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def new_run_dir(output_root: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = output_root / stamp
    path.mkdir(parents=True, exist_ok=True)
    (path / "screenshots").mkdir(exist_ok=True)
    return path


class ExecutionReport:
    def __init__(self, run_id: str, run_dir: Path) -> None:
        self.run_id = run_id
        self.run_dir = run_dir
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.finished_at: str | None = None
        self.auth: str | None = None
        self.input_file: str | None = None
        self.validation: dict[str, Any] = {}
        self.sections: dict[str, Any] = {}
        self.draft_saved = False
        self.submitted = False
        self.errors: list[str] = []
        self.status = "started"

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "status": self.status,
            "auth": self.auth,
            "input_file": self.input_file,
            "validation": self.validation,
            "sections": self.sections,
            "draft_saved": self.draft_saved,
            "submitted": self.submitted,
            "errors": self.errors,
        }

    def finalize(self, status: str) -> None:
        self.status = status
        self.finished_at = datetime.now(timezone.utc).isoformat()

    def write(self) -> tuple[Path, Path]:
        data = self.to_dict()
        json_path = self.run_dir / "execution_report.json"
        md_path = self.run_dir / "execution_report.md"

        with json_path.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)

        lines = [
            f"# FLAG ETA-9035 Autofill Report — `{self.run_id}`",
            "",
            f"- **Status:** {self.status}",
            f"- **Started:** {self.started_at}",
            f"- **Finished:** {self.finished_at}",
            f"- **Auth:** {self.auth}",
            f"- **Input:** `{self.input_file}`",
            f"- **Draft saved:** {self.draft_saved}",
            f"- **Submitted:** {self.submitted} (must always be false)",
            "",
            "## Validation",
            "```json",
            json.dumps(self.validation, indent=2),
            "```",
            "",
            "## Sections",
        ]
        for section, payload in self.sections.items():
            lines.append(f"### Section {section}")
            lines.append(f"- Status: `{payload.get('status')}`")
            fields = payload.get("fields") or {}
            for code, result in fields.items():
                verified = result.get("verified")
                mark = "OK" if verified else "FAIL"
                lines.append(
                    f"  - `{code}` [{mark}] expected=`{result.get('expected')}` actual=`{result.get('actual')}`"
                )
            if payload.get("error"):
                lines.append(f"  - Error: {payload['error']}")
            lines.append("")

        if self.errors:
            lines.append("## Errors")
            for err in self.errors:
                lines.append(f"- {err}")
            lines.append("")

        md_path.write_text("\n".join(lines), encoding="utf-8")
        return json_path, md_path
