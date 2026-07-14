"""Wait until the operator opens a NEW editable ETA-9035 form, then fill it."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from playwright.sync_api import Frame, Page

from flag_autofill.reporting.screenshots import capture

logger = logging.getLogger(__name__)


def _input_count(root: Page | Frame) -> int:
    try:
        return root.locator("input:visible, select:visible, textarea:visible").count()
    except Exception:  # noqa: BLE001
        return 0


def application_id_from_url(url: str) -> str | None:
    m = re.search(r"/application/9035/([a-f0-9]+)", url or "", re.I)
    return m.group(1).lower() if m else None


def form_is_open(page: Page) -> bool:
    """Detect an editable FLAG 9035 application page."""
    try:
        url = (page.url or "").lower()
    except Exception:  # noqa: BLE001
        return False

    if "login.gov" in url or "user/login" in url:
        return False

    if "flag.dol.gov" in url and "/dashboard/application/9035" in url:
        return True
    if "flag.dol.gov" in url and re.search(r"/application/9035", url):
        return True

    if "flag.dol.gov" not in url:
        return False

    if re.search(r"/programs/lca/?$", url) and _input_count(page) < 3:
        return False

    roots: list[Page | Frame] = [page]
    try:
        roots.extend(page.frames)
    except Exception:  # noqa: BLE001
        pass

    total_inputs = sum(_input_count(r) for r in roots)
    if total_inputs < 2:
        return False

    for pattern in (
        r"Form ETA-9035",
        r"Employment-Based Nonimmigrant Visa",
        r"Indicate the type of visa classification",
        r"Temporary Need Information",
        r"Section\s*A",
        r"Visa Classification",
    ):
        try:
            if page.get_by_text(re.compile(pattern, re.I)).count() > 0:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def collect_open_application_ids(context) -> set[str]:
    ids: set[str] = set()
    for page in list(context.pages):
        try:
            aid = application_id_from_url(page.url or "")
            if aid:
                ids.add(aid)
        except Exception:  # noqa: BLE001
            continue
    return ids


def find_new_form_page(context, baseline_ids: set[str]) -> Page | None:
    """Return a form page whose application id is NOT in baseline_ids."""
    for page in list(context.pages):
        try:
            if not form_is_open(page):
                continue
            aid = application_id_from_url(page.url or "")
            if not aid:
                # Unidentified form — only accept if we had no baseline forms
                if not baseline_ids:
                    return page
                continue
            if aid not in baseline_ids:
                return page
            logger.debug("Ignoring already-open form application id=%s", aid)
        except Exception:  # noqa: BLE001
            continue
    return None


def dump_form_inventory(page: Page, run_dir) -> None:
    import json
    from pathlib import Path

    items: list[dict[str, Any]] = []
    roots: list[tuple[str, Page | Frame]] = [("page", page)]
    try:
        for i, frame in enumerate(page.frames):
            roots.append((f"frame:{i}:{frame.url}", frame))
    except Exception:  # noqa: BLE001
        pass

    for root_name, root in roots:
        try:
            controls = root.locator("input, select, textarea")
            n = min(controls.count(), 250)
        except Exception:  # noqa: BLE001
            continue
        for i in range(n):
            el = controls.nth(i)
            try:
                if not el.is_visible():
                    continue
                info = {
                    "root": root_name,
                    "tag": (el.evaluate("e => e.tagName") or "").lower(),
                    "type": el.get_attribute("type") or "",
                    "name": el.get_attribute("name") or "",
                    "id": el.get_attribute("id") or "",
                    "value": el.get_attribute("value") or "",
                    "placeholder": el.get_attribute("placeholder") or "",
                    "aria": el.get_attribute("aria-label") or "",
                }
                try:
                    info["label"] = el.evaluate(
                        """e => {
                          if (e.id) {
                            const l = document.querySelector(`label[for="${e.id}"]`);
                            if (l) return (l.innerText || '').trim().slice(0, 160);
                          }
                          const p = e.closest('label, .form-item, .js-form-item, .form-group, .MuiFormControl-root, div');
                          if (p) {
                            const lab = p.querySelector('label, span, p');
                            if (lab) return (lab.innerText || '').trim().slice(0, 160);
                          }
                          return '';
                        }"""
                    )
                except Exception:  # noqa: BLE001
                    info["label"] = ""
                items.append(info)
            except Exception:  # noqa: BLE001
                continue

    out = Path(run_dir) / "form_inventory.json"
    out.write_text(json.dumps(items, indent=2), encoding="utf-8")
    logger.info("Wrote %d visible controls to %s", len(items), out.name)


def wait_for_operator_form(
    page: Page,
    settings: dict[str, Any],
    run_dir,
    form_url: str | None = None,
    *,
    require_new: bool = True,
) -> Page:
    """
    Wait for the operator to open an ETA-9035 form in THIS Chromium window.

    By default (require_new=True):
      - Does NOT navigate to a previous application URL
      - Ignores any draft already open when the run starts
      - Starts filling only after a NEW /application/9035/<id> appears

    Pass form_url + require_new=False only when reusing a known draft intentionally.
    """
    flag_cfg = settings.get("flag", {})
    session_cfg = settings.get("session", {})
    base_url = flag_cfg.get("base_url", "https://flag.dol.gov").rstrip("/")
    timeout_s = int(session_cfg.get("auth_timeout_seconds", 1200))
    poll_s = float(session_cfg.get("auth_poll_seconds", 2))
    context = page.context

    # Snapshot drafts already open so we do not refill the previous case
    baseline_ids = collect_open_application_ids(context)
    if form_url and require_new:
        hinted = application_id_from_url(form_url)
        if hinted:
            baseline_ids.add(hinted)

    print("\n" + "=" * 72, flush=True)
    print("USE THIS CHROMIUM WINDOW ONLY (not a separate Chrome/Edge).", flush=True)
    print("  1. Finish Login.gov if shown", flush=True)
    print("  2. Open FLAG Dashboard", flush=True)
    if require_new:
        print("  3. Create a NEW ETA-9035 / LCA application (do NOT reopen the old draft)", flush=True)
        if baseline_ids:
            print(f"     (Ignoring previous app id(s): {', '.join(sorted(baseline_ids))})", flush=True)
        print("  4. Leave the NEW blank form visible — fill starts automatically", flush=True)
    else:
        print("  3. Open the ETA-9035 form here", flush=True)
        if form_url:
            print(f"     (Will open: {form_url})", flush=True)
        print("  4. Leave the form visible — fill starts automatically", flush=True)
    print("=" * 72 + "\n", flush=True)

    # Land on dashboard — never auto-open an old application when require_new
    start_url = f"{base_url}/dashboard"
    try:
        page.goto(start_url, wait_until="domcontentloaded")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Dashboard navigation issue: %s", exc)
        try:
            page.goto(base_url, wait_until="domcontentloaded")
        except Exception as exc2:  # noqa: BLE001
            logger.warning("Initial navigation issue: %s", exc2)

    capture(page, run_dir, "00_waiting_for_form")

    # Optional: only reopen a known draft when user explicitly opts out of new-form mode
    if form_url and not require_new:
        try:
            logger.info("Reusing provided form URL: %s", form_url)
            page.goto(form_url, wait_until="domcontentloaded")
            page.wait_for_timeout(1500)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not open form URL yet: %s", exc)

    deadline = time.time() + timeout_s
    last_log = 0.0

    while time.time() < deadline:
        if require_new:
            found = find_new_form_page(context, baseline_ids)
        else:
            found = None
            for p in list(context.pages):
                if form_is_open(p):
                    found = p
                    break

        if found is not None:
            found.bring_to_front()
            aid = application_id_from_url(found.url or "")
            logger.info(
                "NEW form detected at %s (app_id=%s) — starting fill",
                found.url,
                aid,
            )
            capture(found, run_dir, "04_eta9035_ready")
            dump_form_inventory(found, run_dir)
            return found

        now = time.time()
        if now - last_log >= 15:
            urls = []
            for p in context.pages:
                try:
                    urls.append(p.url)
                except Exception:  # noqa: BLE001
                    urls.append("(closed)")
            logger.info(
                "Waiting for NEW ETA-9035 form… baseline_ids=%s tabs=%s",
                sorted(baseline_ids) or ["(none)"],
                urls,
            )
            last_log = now
        time.sleep(poll_s)

    capture(page, run_dir, "04_form_wait_timeout")
    raise TimeoutError(
        "Timed out waiting for a NEW ETA-9035 form in the automation Chromium window. "
        "Create a new LCA in that window (do not reopen the previous draft)."
    )
