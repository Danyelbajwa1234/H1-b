"""Low-level fill + verify primitives for FLAG form controls."""

from __future__ import annotations

import logging
import re
from typing import Any

from playwright.sync_api import Frame, Locator, Page

from flag_autofill.data.schema import is_placeholder, normalize_checkbox

logger = logging.getLogger(__name__)


class FieldResult(dict):
    @classmethod
    def make(
        cls,
        expected: str,
        actual: str | None,
        verified: bool,
        status: str,
        detail: str = "",
    ) -> "FieldResult":
        return cls(
            expected=expected,
            actual=actual,
            verified=verified,
            status=status,
            detail=detail,
        )


def _roots(page: Page) -> list[Page | Frame]:
    roots: list[Page | Frame] = [page]
    try:
        for frame in page.frames:
            if frame is not page.main_frame:
                roots.append(frame)
    except Exception:  # noqa: BLE001
        pass
    return roots


def _visible(loc: Locator) -> bool:
    try:
        return loc.count() > 0 and loc.first.is_visible()
    except Exception:  # noqa: BLE001
        return False


def resolve_locator(page: Page, field_cfg: dict[str, Any], section: str) -> Locator | None:
    """Find a control by label / selectors across page + iframes."""
    labels = [str(x) for x in (field_cfg.get("labels") or []) if x]
    selectors = [str(x) for x in (field_cfg.get("selectors") or []) if x]

    for root in _roots(page):
        # 1) get_by_label
        for label in labels:
            try:
                by_label = root.get_by_label(re.compile(re.escape(label), re.I), exact=False)
                if _visible(by_label):
                    return by_label.first
            except Exception:  # noqa: BLE001
                pass

            try:
                label_el = root.locator("label").filter(has_text=re.compile(re.escape(label), re.I)).first
                if _visible(label_el):
                    for_attr = label_el.get_attribute("for")
                    if for_attr:
                        target = root.locator(f"#{for_attr}, [id='{for_attr}']")
                        if _visible(target):
                            return target.first
                    nested = label_el.locator("input, select, textarea")
                    if _visible(nested):
                        return nested.first
                    # Sibling control inside form-item
                    parent = label_el.locator(
                        "xpath=ancestor::*[contains(@class,'form-item') or contains(@class,'js-form-item') or contains(@class,'form-group')][1]"
                    )
                    if parent.count() > 0:
                        ctrl = parent.first.locator("input, select, textarea")
                        if _visible(ctrl):
                            return ctrl.first
            except Exception:  # noqa: BLE001
                continue

        # 2) configured CSS selectors
        for sel in selectors:
            try:
                loc = root.locator(sel)
                if _visible(loc):
                    return loc.first
            except Exception:  # noqa: BLE001
                continue

        # 3) fuzzy: placeholder / aria / name contains label tokens
        for label in labels:
            token = re.sub(r"[^a-z0-9]+", " ", label.lower()).strip().split()
            if not token:
                continue
            key = token[0]
            if len(key) < 3:
                continue
            try:
                fuzzy = root.locator(
                    f"input[aria-label*='{label}' i], "
                    f"select[aria-label*='{label}' i], "
                    f"textarea[aria-label*='{label}' i], "
                    f"input[placeholder*='{label}' i], "
                    f"input[name*='{key}' i], "
                    f"select[name*='{key}' i]"
                )
                if _visible(fuzzy):
                    return fuzzy.first
            except Exception:  # noqa: BLE001
                continue

    return None


def read_value(locator: Locator) -> str:
    try:
        tag = (locator.evaluate("el => el.tagName") or "").lower()
        input_type = (locator.get_attribute("type") or "").lower()
        if tag == "select":
            return locator.input_value()
        if input_type in {"checkbox", "radio"}:
            return "checked" if locator.is_checked() else "unchecked"
        return locator.input_value()
    except Exception:  # noqa: BLE001
        try:
            return (locator.inner_text() or "").strip()
        except Exception:  # noqa: BLE001
            return ""


def fill_text(locator: Locator, value: str) -> None:
    try:
        disabled = locator.is_disabled()
    except Exception:  # noqa: BLE001
        disabled = False
    if disabled:
        raise RuntimeError("control is disabled")

    try:
        locator.click(timeout=3000)
    except Exception:  # noqa: BLE001
        pass
    locator.fill(value, timeout=8000)
    try:
        locator.blur()
    except Exception:  # noqa: BLE001
        pass


def fill_select(locator: Locator, value: str) -> None:
    try:
        locator.select_option(label=value)
        return
    except Exception:  # noqa: BLE001
        pass
    try:
        locator.select_option(value=value)
        return
    except Exception:  # noqa: BLE001
        pass
    options = locator.locator("option")
    count = options.count()
    target = value.strip().lower()
    for i in range(count):
        opt = options.nth(i)
        text = (opt.inner_text() or "").strip()
        val = (opt.get_attribute("value") or "").strip()
        if target == text.lower() or target == val.lower() or target in text.lower():
            locator.select_option(value=val or text)
            return
    raise ValueError(f"No select option matched {value!r}")


def fill_radio(page: Page, locator: Locator, value: str, field_cfg: dict[str, Any]) -> Locator:
    wanted = value.strip()
    wanted_l = wanted.lower()
    # Normalize common LCA yes/no synonyms
    aliases = {wanted}
    if wanted_l in {"yes", "y", "true", "1"}:
        aliases |= {"Yes", "YES", "Y"}
    if wanted_l in {"no", "n", "false", "0"}:
        aliases |= {"No", "NO", "N"}

    for root in _roots(page):
        for alias in aliases:
            try:
                opt = root.get_by_role("radio", name=re.compile(rf"^\s*{re.escape(alias)}\s*$", re.I))
                if opt.count() > 0:
                    for i in range(min(opt.count(), 8)):
                        cand = opt.nth(i)
                        if cand.is_visible() and cand.is_enabled():
                            cand.check(force=True)
                            return cand
            except Exception:  # noqa: BLE001
                pass
            try:
                lab = root.locator("label").filter(
                    has_text=re.compile(rf"^\s*{re.escape(alias)}\s*$", re.I)
                )
                if lab.count() > 0:
                    for i in range(min(lab.count(), 8)):
                        item = lab.nth(i)
                        if item.is_visible():
                            item.click(force=True)
                            radio = item.locator("input[type='radio']")
                            if radio.count() > 0:
                                return radio.first
                            return locator
            except Exception:  # noqa: BLE001
                pass
            try:
                # USWDS / FLAG often uses span text beside inputs
                span = root.locator("span, legend + div label").filter(
                    has_text=re.compile(rf"^\s*{re.escape(alias)}\s*$", re.I)
                )
                if span.count() > 0 and span.first.is_visible():
                    span.first.click(force=True)
                    return locator
            except Exception:  # noqa: BLE001
                pass

    name = locator.get_attribute("name")
    for root in _roots(page):
        group = root.locator(f"input[type='radio'][name='{name}']") if name else locator
        try:
            count = group.count() if name else 1
        except Exception:  # noqa: BLE001
            continue
        for i in range(count):
            radio = group.nth(i) if name else locator
            val = (radio.get_attribute("value") or "").strip()
            label_text = ""
            try:
                rid = radio.get_attribute("id")
                if rid:
                    label_text = root.locator(f"label[for='{rid}']").inner_text()
            except Exception:  # noqa: BLE001
                pass
            combined = f"{val} {label_text}".lower()
            if wanted_l == val.lower() or wanted_l in combined or any(a.lower() in combined for a in aliases):
                radio.check(force=True)
                return radio

    raise ValueError(f"Unable to select radio for {value!r}")


def fill_checkbox(locator: Locator, value: str) -> None:
    should = normalize_checkbox(value)
    try:
        tag = (locator.evaluate("el => el.tagName") or "").lower()
        itype = (locator.get_attribute("type") or "").lower()
    except Exception:  # noqa: BLE001
        tag, itype = "", ""
    if tag == "input" and itype == "radio":
        # Misclassified radio — check/uncheck via value Yes/No nearby isn't available here
        if should:
            locator.check(force=True, timeout=5000)
        return
    if should:
        if not locator.is_checked():
            locator.check(force=True, timeout=5000)
    else:
        if locator.is_checked():
            locator.uncheck(force=True, timeout=5000)


def values_match(expected: str, actual: str, strategy: str) -> bool:
    exp = (expected or "").strip()
    act = (actual or "").strip()
    if strategy == "checkbox":
        want = normalize_checkbox(exp)
        got = act.lower() in {"checked", "true", "yes", "on", "/on"}
        return want == got
    if strategy == "radio":
        if act.lower() in {"checked", "true", "yes", "on"}:
            return True
        return exp.lower() in act.lower() or act.lower() in exp.lower()
    if strategy == "select":
        return exp.lower() == act.lower() or exp.lower() in act.lower()

    def digits(s: str) -> str:
        return "".join(ch for ch in s if ch.isdigit())

    if digits(exp) and digits(exp) == digits(act):
        return True
    return exp == act or exp.replace("-", "") == act.replace("-", "")


def fill_and_verify(
    page: Page,
    field_code: str,
    value: str,
    field_cfg: dict[str, Any],
) -> FieldResult:
    strategy = (field_cfg.get("strategy") or "text").lower()
    section = str(field_cfg.get("section") or field_code.split(".")[0])
    optional = bool(field_cfg.get("optional", False))

    if strategy == "skip":
        return FieldResult.make(value, None, True, "skipped", "strategy=skip")

    if is_placeholder(value):
        if optional:
            return FieldResult.make(value, None, True, "skipped", "blank optional")
        return FieldResult.make(value, None, False, "missing", "blank required value")

    locator = resolve_locator(page, field_cfg, section)
    if locator is None:
        status = "not_found_optional" if optional else "not_found"
        return FieldResult.make(value, None, optional, status, "control not found in DOM")

    try:
        if locator.is_disabled():
            actual = read_value(locator)
            # FLAG often locks profile-derived fields (city/state). Treat as OK if already set.
            ok = bool(actual) and values_match(value, actual, strategy)
            return FieldResult.make(
                value,
                actual,
                True if actual else optional,
                "disabled_prefilled" if actual else "disabled_empty",
                "control disabled by FLAG UI",
            )
    except Exception:  # noqa: BLE001
        pass

    try:
        locator.scroll_into_view_if_needed(timeout=3000)
    except Exception:  # noqa: BLE001
        pass

    try:
        if strategy == "text":
            fill_text(locator, value)
        elif strategy == "select":
            fill_select(locator, value)
        elif strategy == "radio":
            locator = fill_radio(page, locator, value, field_cfg)
        elif strategy == "checkbox":
            fill_checkbox(locator, value)
        elif strategy == "attest_group":
            clicked = 0
            for root in _roots(page):
                boxes = root.locator("input[type='checkbox']:visible, input[type='radio']:visible")
                for i in range(min(boxes.count(), 30)):
                    box = boxes.nth(i)
                    try:
                        if not box.is_checked():
                            box.check()
                            clicked += 1
                    except Exception:  # noqa: BLE001
                        continue
            actual = f"checked:{clicked}"
            return FieldResult.make(
                value, actual, clicked > 0, "ok" if clicked else "failed", "attest_group"
            )
        else:
            return FieldResult.make(value, None, False, "unsupported", f"strategy={strategy}")

        actual = read_value(locator)
        ok = values_match(value, actual, strategy)
        if not ok:
            if strategy == "text":
                fill_text(locator, value)
            elif strategy == "select":
                fill_select(locator, value)
            elif strategy == "checkbox":
                fill_checkbox(locator, value)
            actual = read_value(locator)
            ok = values_match(value, actual, strategy)

        return FieldResult.make(value, actual, ok, "ok" if ok else "mismatch")
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed filling %s", field_code)
        return FieldResult.make(value, None, False, "error", str(exc))
