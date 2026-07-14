"""Authentication gate: reuse session or pause for manual login + OTP."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from playwright.sync_api import BrowserContext, Page

from flag_autofill.reporting.screenshots import capture

logger = logging.getLogger(__name__)


def _any_visible(page: Page, selectors: list[str]) -> bool:
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible():
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _sign_in_visible(page: Page) -> bool:
    """Detect FLAG header Sign In (logged-out chrome)."""
    try:
        # Exact-ish header control; FLAG uses an external-link icon beside the text
        header = page.locator("header, .region-header, #header, .navbar, body")
        link = header.locator("a").filter(has_text=re.compile(r"Sign\s*In", re.I)).first
        if link.count() > 0 and link.is_visible():
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        if page.get_by_role("link", name=re.compile(r"Sign\s*In", re.I)).first.is_visible():
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _positive_logged_in_signals(page: Page, auth_cfg: dict[str, Any]) -> bool:
    """Require affirmative logged-in UI — never trust 'Sign In missing' alone."""
    selectors = list(auth_cfg.get("authenticated_selectors") or [])
    selectors.extend(
        [
            "text=My Cases",
            "text=My Account",
            "text=My Network",
            "text=My Profiles",
            "text=Sign Out",
            "text=Log Out",
            "a[href*='user/logout']",
            "a[href*='/logout']",
            "body.user-logged-in",
        ]
    )
    if _any_visible(page, selectors):
        return True
    try:
        body_class = page.locator("body").get_attribute("class") or ""
        if "user-logged-in" in body_class:
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def is_authenticated(page: Page, auth_cfg: dict[str, Any]) -> bool:
    try:
        url = (page.url or "").lower()
    except Exception:  # noqa: BLE001
        return False

    if any(
        token in url
        for token in ("login.gov", "secure.login.gov", "/openid-connect", "/saml", "user/login")
    ):
        return False

    if "flag.dol.gov" not in url:
        return False

    # If header Sign In is present, definitely logged out
    if _sign_in_visible(page):
        return False

    return _positive_logged_in_signals(page, auth_cfg)


def _form_looks_open(page: Page) -> bool:
    """True when an editable ETA-9035 / FLAG case form is already open."""
    try:
        url = (page.url or "").lower()
    except Exception:  # noqa: BLE001
        return False
    if "flag.dol.gov" not in url:
        return False
    if any(x in url for x in ("login.gov", "user/login", "/programs/lca")):
        # /programs/LCA marketing page is not the form
        if "/programs/lca" in url and "form" not in url and "case" not in url:
            return False
    try:
        inputs = page.locator(
            "form input:visible, form select:visible, form textarea:visible, "
            ".form-item input:visible, .form-item select:visible"
        )
        if inputs.count() < 2:
            return False
    except Exception:  # noqa: BLE001
        return False
    for pattern in (
        r"Section\s*A",
        r"Visa Classification",
        r"ETA[\s-]*9035",
        r"Labor Condition Application",
        r"Temporary Need Information",
    ):
        try:
            if page.get_by_text(re.compile(pattern, re.I)).count() > 0:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def find_authenticated_page(context: BrowserContext, auth_cfg: dict[str, Any]) -> Page | None:
    for candidate in list(context.pages):
        try:
            if is_authenticated(candidate, auth_cfg):
                return candidate
            # Operator already opened the form — treat as ready even if
            # dashboard chrome selectors differ from our defaults.
            if _form_looks_open(candidate):
                logger.info("ETA-9035 form detected as open on %s", candidate.url)
                return candidate
        except Exception:  # noqa: BLE001
            continue
    return None


def click_header_sign_in(page: Page) -> Page:
    context = page.context
    candidates = [
        page.locator("header a").filter(has_text=re.compile(r"Sign\s*In", re.I)),
        page.locator("a").filter(has_text=re.compile(r"Sign\s*In", re.I)),
        page.get_by_role("link", name=re.compile(r"Sign\s*In", re.I)),
    ]

    target = None
    for loc in candidates:
        try:
            if loc.count() == 0:
                continue
            item = loc.first
            if item.is_visible():
                target = item
                break
        except Exception:  # noqa: BLE001
            continue

    if target is None:
        raise RuntimeError("Header Sign In control not found")

    href = target.get_attribute("href") or ""
    logger.info("Clicking header Sign In (href=%s)", href or "(none)")

    try:
        with context.expect_page(timeout=8000) as popup_info:
            target.click()
        new_page = popup_info.value
        new_page.wait_for_load_state("domcontentloaded")
        logger.info("Sign In opened a new tab: %s", new_page.url)
        return new_page
    except Exception:  # noqa: BLE001
        page.wait_for_timeout(2000)
        logger.info("Sign In stayed in same tab: %s", page.url)
        return page


def _wait_for_operator_confirm(prompt: str) -> None:
    print("\n" + "=" * 72, flush=True)
    print(prompt, flush=True)
    print("=" * 72 + "\n", flush=True)
    try:
        input(">>> Press Enter here when ready... ")
    except EOFError:
        # Non-interactive: give the operator time to finish in the browser
        logger.warning("No stdin available — waiting 90s for manual login/navigation")
        time.sleep(90)


def ensure_authenticated(
    page: Page,
    settings: dict[str, Any],
    run_dir: Any,
) -> tuple[str, Page]:
    """Return (auth_mode, page). Requires real logged-in FLAG chrome."""
    flag_cfg = settings.get("flag", {})
    session_cfg = settings.get("session", {})
    auth_cfg = settings.get("auth", {})

    base_url = flag_cfg.get("base_url", "https://flag.dol.gov")
    timeout_s = int(session_cfg.get("auth_timeout_seconds", 600))
    poll_s = float(session_cfg.get("auth_poll_seconds", 2))
    context = page.context

    logger.info("Opening FLAG home: %s", base_url)
    page.goto(base_url, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)

    authed = find_authenticated_page(context, auth_cfg)
    if authed is not None:
        logger.info("Existing session appears valid — reusing (%s)", authed.url)
        capture(authed, run_dir, "01_session_reused")
        authed.bring_to_front()
        return "reused_session", authed

    logger.warning("Not logged in (Sign In visible or no dashboard signals)")
    capture(page, run_dir, "01_session_invalid")

    print("\n" + "=" * 72, flush=True)
    print("IMPORTANT: Log in inside the Chromium window THIS script opened.", flush=True)
    print("A separate Chrome/Edge window will NOT be detected.", flush=True)
    print("=" * 72 + "\n", flush=True)

    try:
        page = click_header_sign_in(page)
        capture(page, run_dir, "02_after_sign_in_click")
    except Exception as exc:  # noqa: BLE001
        logger.error("Automatic Sign In click failed: %s", exc)
        print("Click top-right Sign In in the automation browser.", flush=True)

    print("\n" + "=" * 72, flush=True)
    print("1) Complete Login.gov email / password / OTP", flush=True)
    print("2) Wait until you see FLAG dashboard (My Cases / My Account / Sign Out)", flush=True)
    print(f"Polling up to {timeout_s}s, or press Enter once dashboard is ready.", flush=True)
    print("=" * 72 + "\n", flush=True)

    deadline = time.time() + timeout_s
    last_log = 0.0
    while time.time() < deadline:
        # Login.gov often finishes in-place; also probe every FLAG tab
        for candidate in list(context.pages):
            try:
                url = (candidate.url or "").lower()
            except Exception:  # noqa: BLE001
                continue
            if "flag.dol.gov" in url and "login" not in url:
                try:
                    candidate.wait_for_timeout(500)
                except Exception:  # noqa: BLE001
                    pass

        authed = find_authenticated_page(context, auth_cfg)
        if authed is not None:
            logger.info("Ready to continue — %s", authed.url)
            capture(authed, run_dir, "03_login_complete")
            authed.bring_to_front()
            return "manual_login", authed

        now = time.time()
        if now - last_log > 15:
            urls = []
            for p in context.pages:
                try:
                    urls.append(p.url)
                except Exception:  # noqa: BLE001
                    urls.append("(closed)")
            logger.info("Still waiting for dashboard/form… tabs=%s", urls)
            # Do NOT navigate away while Login.gov is open — that aborts the login.
            last_log = now
        time.sleep(poll_s)

    # Operator confirmation fallback — reload FLAG and re-check
    _wait_for_operator_confirm(
        "If you are already on the FLAG dashboard in the automation browser,\n"
        "press Enter to continue. Otherwise finish login first."
    )
    try:
        # Prefer an existing FLAG tab
        flag_tabs = [p for p in context.pages if "flag.dol.gov" in (p.url or "").lower()]
        page = flag_tabs[-1] if flag_tabs else page
        page.bring_to_front()
        page.goto(base_url, wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
    except Exception:  # noqa: BLE001
        pass

    authed = find_authenticated_page(context, auth_cfg)
    if authed is not None:
        capture(authed, run_dir, "03_login_complete")
        return "manual_login", authed

    # Last resort: operator asserts they are logged in — continue but warn
    if not _sign_in_visible(page) and "flag.dol.gov" in (page.url or "").lower():
        logger.warning(
            "No strong dashboard selectors found; Sign In absent. Continuing with operator confirmation."
        )
        capture(page, run_dir, "03_login_operator_confirmed")
        return "manual_login_confirmed", page

    capture(page, run_dir, "03_login_timeout")
    raise TimeoutError(
        "Could not confirm FLAG login in the automation Chromium window. "
        "Log in there (header Sign In → Login.gov), reach the dashboard, then re-run."
    )
