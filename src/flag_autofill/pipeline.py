"""End-to-end ETA-9035 autofill pipeline."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from flag_autofill.browser import BrowserSession
from flag_autofill.config import load_field_map, load_settings, project_root
from flag_autofill.data import prepare_lca_data
from flag_autofill.forms import fill_all_sections
from flag_autofill.forms.complete_pass import run_repair_and_submit
from flag_autofill.forms.wait_for_form import wait_for_operator_form
from flag_autofill.reporting import ExecutionReport, new_run_dir, setup_logging
from flag_autofill.reporting.screenshots import capture
from flag_autofill.safety import SafetyError, save_draft

logger = logging.getLogger("flag_autofill")


def run_pipeline(
    data_file: Path | None = None,
    *,
    dry_run_validate_only: bool = False,
    save_each_section: bool = False,
    form_url: str | None = None,
    complete: bool = False,
    submit: bool = False,
    require_new_form: bool = True,
) -> Path:
    root = project_root()
    settings = load_settings()
    field_map = load_field_map()

    output_root = root / settings.get("reporting", {}).get("output_dir", "output")
    run_dir = new_run_dir(output_root)
    setup_logging(run_dir)

    report = ExecutionReport(run_id=run_dir.name, run_dir=run_dir)

    default_data = settings.get("data", {}).get("default_file", "data/lca_test_data.json")
    data_path = Path(data_file) if data_file else root / default_data
    if not data_path.is_absolute():
        data_path = (root / data_path).resolve()

    report.input_file = str(data_path)
    logger.info("Starting FLAG ETA-9035 autofill run %s", run_dir.name)

    sample_fallbacks = settings.get("data", {}).get("sample_fallbacks") or {}
    data, meta = prepare_lca_data(data_path, sample_fallbacks)
    report.validation = meta

    if meta["errors"]:
        for err in meta["errors"]:
            logger.error("Validation error: %s", err)
            report.errors.append(err)
        report.finalize("validation_failed")
        report.write()
        raise ValueError(f"Validation failed: {meta['errors']}")

    with (run_dir / "effective_payload.json").open("w", encoding="utf-8") as fh:
        json.dump(data.as_dict(), fh, indent=2)

    if dry_run_validate_only:
        report.finalize("validated_only")
        report.write()
        return run_dir

    session_dir = root / settings.get("session", {}).get("dir", ".flag_session")

    try:
        with BrowserSession(settings, session_dir) as session:
            page = session.page
            assert page is not None

            page = wait_for_operator_form(
                page,
                settings,
                run_dir,
                form_url=form_url,
                require_new=require_new_form,
            )
            session.page = page
            report.auth = "operator_opened_form"

            if complete:
                logger.info("Running repair/complete pass (submit=%s)", submit)
                repair_results = run_repair_and_submit(page, run_dir, do_submit=submit)
                report.sections = {"repair": repair_results}
                report.draft_saved = not submit
                report.submitted = bool(repair_results.get("submitted"))
                if repair_results.get("submit_error"):
                    report.errors.append(repair_results["submit_error"])
                report.finalize("submitted" if report.submitted else "repaired")
            else:
                logger.info("Filling form from JSON…")
                section_reports = fill_all_sections(
                    page,
                    data,
                    field_map,
                    settings,
                    run_dir,
                    save_each_section=save_each_section,
                )
                report.sections = section_reports

                try:
                    label = save_draft(page, settings)
                    report.draft_saved = True
                    logger.info("Draft saved via control: %s", label)
                    capture(page, run_dir, "99_draft_saved")
                except SafetyError as exc:
                    report.errors.append(str(exc))
                    logger.error("Draft save blocked/failed: %s", exc)
                    capture(page, run_dir, "99_draft_save_failed")

                if submit:
                    from flag_autofill.forms.complete_pass import submit_application

                    try:
                        submit_application(page)
                        report.submitted = True
                        capture(page, run_dir, "99_submitted")
                    except Exception as exc:  # noqa: BLE001
                        report.errors.append(str(exc))
                        logger.exception("Submit failed")
                else:
                    report.submitted = False

                report.finalize(
                    "submitted"
                    if report.submitted
                    else ("draft_saved" if report.draft_saved else "completed")
                )

            print("\n" + "=" * 72, flush=True)
            print(f"DONE — submitted={report.submitted}", flush=True)
            print(f"Report: {run_dir}", flush=True)
            print("=" * 72 + "\n", flush=True)
            time.sleep(45)

    except Exception as exc:  # noqa: BLE001
        logger.exception("Pipeline failed")
        report.errors.append(str(exc))
        report.finalize("failed")
        report.write()
        raise

    report.write()
    return run_dir
