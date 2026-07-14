"""Aggressive repair pass: clear red FLAG sections by filling every empty control, then submit."""

from __future__ import annotations

import logging
import re
from typing import Any

from playwright.sync_api import Frame, Page

from flag_autofill.reporting.screenshots import capture

logger = logging.getLogger(__name__)

SIDEBAR_SECTIONS = [
    "Employment-Based Nonimmigrant Visa Information",
    "Temporary Need Information",
    "Employer Information",
    "Employer Point of Contact Information",
    "Attorney or Agent Information",
    "Employment and Wage Information",
    "Employer Labor Condition Statements",
    "H-1B Additional Employer Labor Condition Statements",
    "Employer Obligations",
    "LCA Preparer",
]

SAMPLE = {
    "visa": "H-1B",
    "job_title": "Software Engineer",
    "soc": "15-1252",
    "soc_title": "Software Developers",
    "begin": "10/01/2026",
    "end": "09/30/2029",
    "workers": "1",
    "employer": "Test Corporation LLC",
    "dba": "TestCorp",
    "addr1": "123 Main St",
    "addr2": "Suite 100",
    "city": "New York",
    "state": "New York",
    "zip": "10001",
    "country": "UNITED STATES OF AMERICA",
    "phone": "5551234567",
    "phone_ext": "101",
    "fein": "12-3456789",
    "naics": "541511",
    "poc_last": "Smith",
    "poc_first": "Jane",
    "poc_middle": "A",
    "poc_title": "HR Manager",
    "poc_email": "hr@testcorp.com",
    "att_last": "Kennedy",
    "att_first": "Adaikala Mary",
    "att_middle": "M",
    "att_addr1": "1750 E Golf Rd",
    "att_addr2": "STE 1138",
    "att_city": "Schaumburg",
    "att_state": "Illinois",
    "att_zip": "60173",
    "att_phone": "8472201560",
    "att_email": "legal@mkimmigrationlaw.com",
    "att_firm": "Law Offices of Mary Kennedy, LLC",
    "att_fein": "82-3789282",
    "att_bar": "173876",
    "att_bar_state": "Oregon",
    "att_court": "Oregon Supreme Court",
    "work_addr": "456 Tech Blvd",
    "work_addr2": "Suite 200",
    "work_city": "San Francisco",
    "work_county": "San Francisco",
    "work_state": "California",
    "work_zip": "94105",
    "wage": "120000",
    "wage_unit": "Year",
    "pw_year": "2025",
    "pw_area": "San Francisco County",
    "pw_msa": "San Francisco-Oakland-Berkeley, CA",
    "pw_level": "II",
}

# Heuristic defaults when sweeping any leftover empty control
_TOKEN_DEFAULTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"job.?title|occupational.?title|poc.?title|official.?title|contact.?title", re.I), SAMPLE["poc_title"]),
    (re.compile(r"^title$|job_title", re.I), SAMPLE["job_title"]),
    (re.compile(r"soc|onet", re.I), SAMPLE["soc"]),
    (re.compile(r"begin|start.?date|from.?date", re.I), SAMPLE["begin"]),
    (re.compile(r"end.?date|to.?date", re.I), SAMPLE["end"]),
    (re.compile(r"total.?worker|worker.?position", re.I), SAMPLE["workers"]),
    (re.compile(r"legal.?name|employer.?name|business.?name|entity", re.I), SAMPLE["employer"]),
    (re.compile(r"trade|dba", re.I), SAMPLE["dba"]),
    (re.compile(r"address.?2|addr2|suite|line.?2", re.I), SAMPLE["addr2"]),
    (re.compile(r"address|street|addr1", re.I), SAMPLE["addr1"]),
    (re.compile(r"county", re.I), SAMPLE["work_county"]),
    (re.compile(r"city", re.I), SAMPLE["city"]),
    (re.compile(r"postal|zip", re.I), SAMPLE["zip"]),
    (re.compile(r"province", re.I), "N/A"),
    (re.compile(r"country", re.I), SAMPLE["country"]),
    (re.compile(r"state", re.I), SAMPLE["state"]),
    (re.compile(r"exten", re.I), SAMPLE["phone_ext"]),
    (re.compile(r"phone|tel", re.I), SAMPLE["phone"]),
    (re.compile(r"email|e-mail", re.I), SAMPLE["poc_email"]),
    (re.compile(r"fein|ein|federal", re.I), SAMPLE["fein"]),
    (re.compile(r"naics", re.I), SAMPLE["naics"]),
    (re.compile(r"last.?name|family", re.I), SAMPLE["poc_last"]),
    (re.compile(r"first.?name|given", re.I), SAMPLE["poc_first"]),
    (re.compile(r"middle", re.I), SAMPLE["poc_middle"]),
    (re.compile(r"firm|law.?office|organization", re.I), SAMPLE["att_firm"]),
    (re.compile(r"bar.?number|attorney.?bar", re.I), SAMPLE["att_bar"]),
    (re.compile(r"highest.?court|court", re.I), SAMPLE["att_court"]),
    (re.compile(r"wage|salary|rate", re.I), SAMPLE["wage"]),
    (re.compile(r"year|pw.?source.?year", re.I), SAMPLE["pw_year"]),
    (re.compile(r"area|msa|metropolitan", re.I), SAMPLE["pw_area"]),
    (re.compile(r"level", re.I), SAMPLE["pw_level"]),
]


def _roots(page: Page) -> list[Page | Frame]:
    roots: list[Page | Frame] = [page]
    try:
        for frame in page.frames:
            if frame is not page.main_frame:
                roots.append(frame)
    except Exception:  # noqa: BLE001
        pass
    return roots


def _form_root(page: Page) -> Page | Frame:
    """Prefer the FLAG application iframe when present."""
    for frame in page.frames:
        try:
            url = (frame.url or "").lower()
            if "application/9035" in url or "eta" in url:
                return frame
        except Exception:  # noqa: BLE001
            continue
    # Frame with the most visible inputs wins
    best: Page | Frame = page
    best_n = 0
    for root in _roots(page):
        try:
            n = root.locator("input:visible, select:visible, textarea:visible").count()
            if n > best_n:
                best_n = n
                best = root
        except Exception:  # noqa: BLE001
            continue
    return best


def _short_timeout(page: Page, ms: int = 4000) -> None:
    try:
        page.set_default_timeout(ms)
    except Exception:  # noqa: BLE001
        pass
    for frame in page.frames:
        try:
            frame.set_default_timeout(ms)
        except Exception:  # noqa: BLE001
            pass


def _click_sidebar(page: Page, label: str) -> bool:
    for root in _roots(page):
        patterns = [
            root.get_by_role("button", name=re.compile(re.escape(label), re.I)),
            root.get_by_role("link", name=re.compile(re.escape(label), re.I)),
            root.locator("nav, aside, [class*='sidebar'], [class*='step']").get_by_text(
                re.compile(re.escape(label), re.I)
            ),
            root.get_by_text(re.compile(re.escape(label), re.I)),
        ]
        for loc in patterns:
            try:
                if loc.count() == 0:
                    continue
                target = loc.first
                if target.is_visible():
                    target.click(force=True, timeout=5000)
                    page.wait_for_timeout(1000)
                    return True
            except Exception:  # noqa: BLE001
                continue
    return False


def _force_set(root: Page | Frame, selector: str, value: str) -> bool:
    try:
        loc = root.locator(selector)
        if loc.count() == 0:
            return False
        el = loc.first
        el.evaluate(
            """(el, v) => {
              el.removeAttribute('disabled');
              el.removeAttribute('readonly');
              el.classList.remove('usa-input-disabled');
              el.disabled = false;
              el.readOnly = false;
              if (el.tagName === 'SELECT') {
                const opts = Array.from(el.options || []);
                const hit = opts.find(o => (o.text||'').toLowerCase().includes(String(v).toLowerCase())
                  || (o.value||'').toLowerCase() === String(v).toLowerCase()
                  || (o.text||'').toLowerCase() === String(v).toLowerCase());
                if (hit) el.value = hit.value;
                else if (opts.length > 1) el.value = opts[1].value;
              } else {
                el.value = v;
              }
              el.dispatchEvent(new Event('input', { bubbles: true }));
              el.dispatchEvent(new Event('change', { bubbles: true }));
              el.dispatchEvent(new Event('blur', { bubbles: true }));
            }""",
            value,
        )
        return True
    except Exception as exc:  # noqa: BLE001
        logger.debug("force_set %s failed: %s", selector, exc)
        return False


def _fill_control(locator, value: str) -> bool:
    try:
        tag = (locator.evaluate("e => e.tagName") or "").lower()
        typ = (locator.get_attribute("type") or "").lower()
        if typ in {"hidden", "submit", "button", "file", "image"}:
            return False
        if tag == "select":
            try:
                from flag_autofill.forms.fillers import fill_select

                fill_select(locator, value)
                return True
            except Exception:  # noqa: BLE001
                locator.evaluate(
                    """(el, v) => {
                      el.removeAttribute('disabled');
                      const opts = Array.from(el.options||[]);
                      const hit = opts.find(o => (o.text||'').toLowerCase().includes(String(v).toLowerCase())
                        || (o.value||'').toLowerCase()===String(v).toLowerCase());
                      if (hit) el.value = hit.value;
                      else if (opts.length>1) el.value = opts[1].value;
                      el.dispatchEvent(new Event('change',{bubbles:true}));
                    }""",
                    value,
                )
                return True
        if typ in {"radio", "checkbox"}:
            return False
        try:
            if locator.is_disabled():
                locator.evaluate(
                    """(el, v) => {
                      el.removeAttribute('disabled'); el.disabled=false; el.readOnly=false;
                      el.value=v;
                      el.dispatchEvent(new Event('input',{bubbles:true}));
                      el.dispatchEvent(new Event('change',{bubbles:true}));
                    }""",
                    value,
                )
            else:
                locator.click(force=True, timeout=2000)
                locator.fill(value, timeout=3000)
            return True
        except Exception:  # noqa: BLE001
            locator.evaluate(
                """(el, v) => {
                  el.removeAttribute('disabled'); el.disabled=false;
                  el.value=v;
                  el.dispatchEvent(new Event('input',{bubbles:true}));
                  el.dispatchEvent(new Event('change',{bubbles:true}));
                }""",
                value,
            )
            return True
    except Exception as exc:  # noqa: BLE001
        logger.debug("fill_control failed: %s", exc)
        return False


def _guess_value(attrs: str) -> str:
    for pat, val in _TOKEN_DEFAULTS:
        if pat.search(attrs):
            return val
    if re.search(r"naics", attrs, re.I):
        return SAMPLE["naics"]
    if re.search(r"soc|onet", attrs, re.I):
        return SAMPLE["soc"]
    if re.search(r"legal|business.?name|employer.?name", attrs, re.I):
        return SAMPLE["employer"]
    if re.search(r"last|family", attrs, re.I):
        return SAMPLE["poc_last"]
    if re.search(r"first|given", attrs, re.I):
        return SAMPLE["poc_first"]
    if re.search(r"middle", attrs, re.I):
        return SAMPLE["poc_middle"]
    if re.search(r"\b7[b-f]\b|worker.?position|continuation|concurrent|amended", attrs, re.I):
        return "0"
    # Never litter text fields with "0" — that broke C.1 / NAICS / J names
    return SAMPLE["addr2"]


def _js_click_radio(root: Page | Frame, *, value: str | None = None, name_contains: str | None = None, id_contains: str | None = None) -> int:
    """Force-select radios via JS (USWDS hidden inputs often ignore Playwright check)."""
    try:
        return int(
            root.evaluate(
                """({ value, nameContains, idContains }) => {
                  const radios = Array.from(document.querySelectorAll("input[type='radio']"));
                  let n = 0;
                  for (const r of radios) {
                    const name = (r.name || '').toLowerCase();
                    const id = (r.id || '').toLowerCase();
                    const val = (r.value || '');
                    if (nameContains && !name.includes(String(nameContains).toLowerCase()) && !id.includes(String(nameContains).toLowerCase())) continue;
                    if (idContains && !id.includes(String(idContains).toLowerCase()) && !name.includes(String(idContains).toLowerCase())) continue;
                    if (value && val.toLowerCase() !== String(value).toLowerCase()) continue;
                    r.disabled = false;
                    r.checked = true;
                    r.click();
                    r.dispatchEvent(new Event('input', { bubbles: true }));
                    r.dispatchEvent(new Event('change', { bubbles: true }));
                    const lab = r.id ? document.querySelector(`label[for='${r.id}']`) : null;
                    if (lab) lab.click();
                    n++;
                  }
                  return n;
                }""",
                {"value": value, "nameContains": name_contains, "idContains": id_contains},
            )
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("js_click_radio failed: %s", exc)
        return 0


def _js_fill_empty_zeros(root: Page | Frame) -> int:
    """Fill empty B.7 worker-count inputs with 0 only (never names/codes)."""
    try:
        return int(
            root.evaluate(
                """() => {
                  let n = 0;
                  document.querySelectorAll('input:not([type=hidden]):not([type=radio]):not([type=checkbox])').forEach(el => {
                    const id = ((el.id||'') + ' ' + (el.name||'') + ' ' + (el.getAttribute('aria-label')||'')).toLowerCase();
                    const empty = !el.value || !String(el.value).trim() || el.value === '0' && /legal|naics|name/.test(id);
                    if (!el.value || !String(el.value).trim()) {
                      // ok empty
                    } else if (!(el.value === '0' || el.value === '00')) {
                      return;
                    }
                    if (/legal|business|naics|address|city|phone|email|fein|zip|last|first|middle|title|firm/.test(id)) return;
                    if (!/(b\\.?7[b-f]|continuation|concurrent|amended|new.?concurrent|change.?of.?employer|change.?in.?previously)/.test(id)) return;
                    el.removeAttribute('disabled'); el.disabled=false;
                    el.value = '0';
                    el.dispatchEvent(new Event('input',{bubbles:true}));
                    el.dispatchEvent(new Event('change',{bubbles:true}));
                    n++;
                  });
                  return n;
                }"""
            )
        )
    except Exception:  # noqa: BLE001
        return 0


def _fill_by_label(root: Page | Frame, label: str, value: str) -> bool:
    try:
        loc = root.get_by_label(re.compile(re.escape(label), re.I))
        if loc.count() > 0:
            return _fill_control(loc.first, value)
    except Exception:  # noqa: BLE001
        pass
    try:
        lab = root.locator("label").filter(has_text=re.compile(label, re.I)).first
        if lab.count() == 0:
            return False
        for_attr = lab.get_attribute("for")
        if for_attr:
            return _fill_control(root.locator(f"[id='{for_attr}']").first, value)
    except Exception:  # noqa: BLE001
        pass
    return False


def _select_autocomplete(root: Page | Frame, page: Page, token: str, query: str) -> bool:
    """Type into a combobox/search field and pick the first suggestion."""
    sels = [
        f"input[id*='{token}' i]",
        f"input[name*='{token}' i]",
        f"input[aria-label*='{token}' i]",
    ]
    box = None
    for sel in sels:
        try:
            loc = root.locator(sel)
            if loc.count() > 0 and loc.first.is_visible():
                box = loc.first
                break
        except Exception:  # noqa: BLE001
            continue
    if box is None:
        return False
    try:
        box.click(force=True, timeout=2000)
        box.fill("")
        box.type(query, delay=40)
        page.wait_for_timeout(1000)
        for opt in (
            root.get_by_role("option").first,
            root.locator("[role='listbox'] [role='option'], .usa-combo-box__list-option, li[role='option']").first,
        ):
            try:
                if opt.count() > 0 and opt.is_visible():
                    opt.click(force=True, timeout=2000)
                    return True
            except Exception:  # noqa: BLE001
                continue
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(100)
        page.keyboard.press("Enter")
        return True
    except Exception as exc:  # noqa: BLE001
        logger.debug("autocomplete %s failed: %s", token, exc)
        return False


def _fill_all_empty(root: Page | Frame) -> int:
    """Fill every empty visible text/select so required flags clear. Returns count filled."""
    filled = 0
    try:
        controls = root.locator(
            "input:not([type='hidden']):not([type='radio']):not([type='checkbox']):not([type='submit']):not([type='button']):not([type='file']), select, textarea"
        )
        n = min(controls.count(), 80)
    except Exception:  # noqa: BLE001
        return 0

    for i in range(n):
        loc = controls.nth(i)
        try:
            if not loc.is_visible():
                continue
            tag = (loc.evaluate("e => e.tagName") or "").lower()
            if tag == "select":
                val = loc.input_value()
                if val and val not in {"", "0", "-1", "null"}:
                    # Skip placeholder-only selects that already have a real option
                    text = ""
                    try:
                        text = loc.locator("option:checked").inner_text() or ""
                    except Exception:  # noqa: BLE001
                        pass
                    if text.strip() and "select" not in text.lower() and text.strip() != "-":
                        continue
                attrs = " ".join(
                    filter(
                        None,
                        [
                            loc.get_attribute("id"),
                            loc.get_attribute("name"),
                            loc.get_attribute("aria-label"),
                        ],
                    )
                )
                if _fill_control(loc, _guess_value(attrs)):
                    filled += 1
                continue

            cur = ""
            try:
                cur = (loc.input_value() or "").strip()
            except Exception:  # noqa: BLE001
                cur = ""
            # Treat litter "0"/"00" as empty for non-count fields so we can repair
            attrs = " ".join(
                filter(
                    None,
                    [
                        loc.get_attribute("id"),
                        loc.get_attribute("name"),
                        loc.get_attribute("aria-label"),
                        loc.get_attribute("placeholder"),
                    ],
                )
            )
            is_count = bool(re.search(r"7[b-f]|worker.?position|continuation|concurrent|amended", attrs, re.I))
            if cur and cur not in {"0", "00", "0.0"}:
                continue
            if cur in {"0", "00", "0.0"} and is_count:
                continue
            if _fill_control(loc, _guess_value(attrs)):
                filled += 1
        except Exception:  # noqa: BLE001
            continue
    return filled


def _check_unanswered_radios(root: Page | Frame, prefer_yes_keywords: list[str] | None = None) -> int:
    """For each radio name group with no selection, pick Yes/first sensible option."""
    prefer_yes_keywords = prefer_yes_keywords or [
        "agree",
        "read",
        "certify",
        "statement",
        "obligation",
        "full",
        "attorney",
        "agent",
        "notice",
        "post",
    ]
    clicked = 0
    try:
        names = root.evaluate(
            """() => {
              const map = {};
              document.querySelectorAll("input[type='radio']").forEach(r => {
                if (!r.name) return;
                if (!map[r.name]) map[r.name] = [];
                map[r.name].push({id:r.id,value:r.value,checked:r.checked});
              });
              return map;
            }"""
        )
    except Exception:  # noqa: BLE001
        return 0

    for name, opts in (names or {}).items():
        if any(o.get("checked") for o in opts):
            continue
        name_l = (name or "").lower()
        want_yes = any(k in name_l for k in prefer_yes_keywords)
        want_no = any(
            k in name_l
            for k in ("dependent", "willful", "stipend", "secondary", "h1_is", "h2_is")
        )
        target_vals = []
        if want_no:
            target_vals = ["No", "NO", "N"]
        elif want_yes:
            target_vals = ["Yes", "YES", "Y"]
        else:
            # Default: Yes for attestation-ish, else first non-empty
            target_vals = ["Yes", "YES", "No", "NO"]

        picked = False
        for tv in target_vals:
            try:
                loc = root.locator(f"input[type='radio'][name='{name}'][value='{tv}']")
                if loc.count() > 0:
                    loc.first.check(force=True, timeout=3000)
                    clicked += 1
                    picked = True
                    break
            except Exception:  # noqa: BLE001
                continue
        if not picked:
            try:
                root.locator(f"input[type='radio'][name='{name}']").first.check(
                    force=True, timeout=3000
                )
                clicked += 1
            except Exception:  # noqa: BLE001
                pass
    return clicked


def _click_yes_near(root: Page | Frame, nearby: str) -> bool:
    # Do NOT use bare "div" — that freezes Playwright on large FLAG pages.
    containers = root.locator(
        "fieldset, .usa-fieldset, .form-group, .usa-form-group, .js-form-item, .form-item"
    )
    try:
        matched = containers.filter(has_text=re.compile(nearby, re.I))
        count = min(matched.count(), 8)
        if count == 0:
            return False
        group = matched.nth(count - 1)
        for sel in (
            "input[type='radio'][value='Yes']",
            "input[type='radio'][value='YES']",
            "input[type='radio'][id$='_Yes']",
            "input[type='radio'][id$='_YES']",
        ):
            radio = group.locator(sel)
            if radio.count() > 0:
                radio.first.check(force=True, timeout=2000)
                return True
        yes = group.get_by_role("radio", name=re.compile(r"^Yes$", re.I))
        if yes.count() > 0:
            yes.first.check(force=True, timeout=2000)
            return True
        lab = group.locator("label").filter(has_text=re.compile(r"^Yes$", re.I))
        if lab.count() > 0:
            lab.first.click(force=True, timeout=2000)
            return True
    except Exception as exc:  # noqa: BLE001
        logger.debug("click_yes_near(%s) failed: %s", nearby, exc)
    return False


def _click_no_near(root: Page | Frame, nearby: str) -> bool:
    containers = root.locator(
        "fieldset, .usa-fieldset, .form-group, .usa-form-group, .js-form-item, .form-item"
    )
    try:
        matched = containers.filter(has_text=re.compile(nearby, re.I))
        count = min(matched.count(), 8)
        if count == 0:
            return False
        group = matched.nth(count - 1)
        for sel in (
            "input[type='radio'][value='No']",
            "input[type='radio'][value='NO']",
            "input[type='radio'][id$='_No']",
            "input[type='radio'][id$='_NO']",
        ):
            radio = group.locator(sel)
            if radio.count() > 0:
                radio.first.check(force=True, timeout=2000)
                return True
        no = group.get_by_role("radio", name=re.compile(r"^No$", re.I))
        if no.count() > 0:
            no.first.check(force=True, timeout=2000)
            return True
    except Exception as exc:  # noqa: BLE001
        logger.debug("click_no_near(%s) failed: %s", nearby, exc)
    return False


def _fill_by_id_contains(root: Page | Frame, token: str, value: str) -> bool:
    sels = [
        f"input[id*='{token}' i]:not([type='radio']):not([type='checkbox'])",
        f"textarea[id*='{token}' i]",
        f"select[id*='{token}' i]",
        f"input[name*='{token}' i]:not([type='radio']):not([type='checkbox'])",
        f"select[name*='{token}' i]",
    ]
    for sel in sels:
        try:
            loc = root.locator(sel)
            if loc.count() == 0:
                continue
            target = loc.first
            if not target.is_visible():
                # Still try force for disabled/hidden-but-required address fields
                if _force_set(root, sel, value):
                    return True
                continue
            if _fill_control(target, value):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _agree_all_statements(root: Page | Frame) -> int:
    clicked = 0
    for pattern in (r"^Yes$", r"I agree", r"I have read and agree", r"Agree"):
        try:
            radios = root.get_by_role("radio", name=re.compile(pattern, re.I))
            for i in range(min(radios.count(), 20)):
                r = radios.nth(i)
                try:
                    if r.is_visible() and not r.is_checked():
                        r.check(force=True, timeout=3000)
                        clicked += 1
                except Exception:  # noqa: BLE001
                    continue
        except Exception:  # noqa: BLE001
            continue
    try:
        boxes = root.locator("input[type='checkbox']:visible")
        for i in range(min(boxes.count(), 30)):
            b = boxes.nth(i)
            try:
                if not b.is_checked():
                    b.check(force=True, timeout=3000)
                    clicked += 1
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return clicked


def _continue(page: Page) -> None:
    for root in _roots(page):
        for label in (r"Save\s*(&|and)?\s*Continue", r"Continue", r"Next", r"Save and Next"):
            try:
                btn = root.get_by_role("button", name=re.compile(label, re.I))
                if btn.count() == 0 or not btn.first.is_visible():
                    continue
                text = (btn.first.inner_text() or "").lower()
                if "submit application" in text or "file application" in text:
                    continue
                btn.first.click(force=True, timeout=5000)
                page.wait_for_timeout(1200)
                return
            except Exception:  # noqa: BLE001
                continue


def _fill_soc_search(root: Page | Frame, page: Page) -> None:
    queries = [SAMPLE["soc"], "15-1252", "Software Developers", SAMPLE["job_title"]]
    candidates = [
        root.get_by_label(re.compile(r"SOC|ONET|Occupation", re.I)),
        root.get_by_placeholder(re.compile(r"Search|SOC|ONET", re.I)),
        root.locator("input[id*='soc' i], input[name*='soc' i], input[id*='onet' i]"),
        root.locator("input[role='combobox'], .usa-combo-box input"),
    ]
    box = None
    for loc in candidates:
        try:
            if loc.count() > 0 and loc.first.is_visible():
                box = loc.first
                break
        except Exception:  # noqa: BLE001
            continue
    if box is None:
        return

    for q in queries:
        try:
            box.click(force=True, timeout=3000)
            box.fill("")
            box.type(q, delay=35)
            page.wait_for_timeout(1100)
            options = [
                root.get_by_role("option").first,
                root.locator(
                    "[role='listbox'] [role='option'], .usa-combo-box__list-option, li[role='option']"
                ).first,
            ]
            picked = False
            for opt in options:
                try:
                    if opt.count() > 0 and opt.is_visible():
                        opt.click(force=True, timeout=3000)
                        picked = True
                        break
                except Exception:  # noqa: BLE001
                    continue
            if not picked:
                page.keyboard.press("ArrowDown")
                page.wait_for_timeout(150)
                page.keyboard.press("Enter")
            page.wait_for_timeout(600)
            try:
                val = box.input_value()
                if val and len(val) > 3:
                    logger.info("SOC search set to %r", val)
                    return
            except Exception:  # noqa: BLE001
                return
        except Exception as exc:  # noqa: BLE001
            logger.debug("SOC query %r failed: %s", q, exc)


def _sweep(root: Page | Frame) -> None:
    n_text = _fill_all_empty(root)
    n_radio = _check_unanswered_radios(root)
    logger.info("Sweep filled %s empty fields, %s radio groups", n_text, n_radio)


# ---- Section repairers ----


def repair_section_a(root: Page | Frame, page: Page) -> None:
    # A.1 must be H-1B — USWDS radios often need JS + label click
    n = _js_click_radio(root, value="H-1B", name_contains="visa")
    if not n:
        n = _js_click_radio(root, value="H-1B", id_contains="a1")
    try:
        n += int(
            root.evaluate(
                """() => {
                  const r = document.querySelector('#a1_visa_type_H-1B')
                    || document.querySelector('input[name="a1_visa_type"][value="H-1B"]')
                    || document.querySelector('input[type=radio][value="H-1B"]');
                  if (!r) return 0;
                  r.disabled = false;
                  r.checked = true;
                  r.click();
                  r.dispatchEvent(new Event('input', {bubbles:true}));
                  r.dispatchEvent(new Event('change', {bubbles:true}));
                  const lab = r.id ? document.querySelector(`label[for="${r.id}"]`) : null;
                  if (lab) lab.click();
                  return 1;
                }"""
            )
        )
    except Exception:  # noqa: BLE001
        pass
    try:
        root.get_by_role("radio", name=re.compile(r"^H-1B$", re.I)).first.check(force=True, timeout=2000)
        n += 1
    except Exception:  # noqa: BLE001
        try:
            root.locator("label").filter(has_text=re.compile(r"^H-1B$", re.I)).first.click(
                force=True, timeout=2000
            )
            n += 1
        except Exception:  # noqa: BLE001
            pass
    logger.info("Section A.1 H-1B clicks=%s", n)
    _sweep(root)
    # Re-assert after sweep (sweep must never clear A.1)
    _js_click_radio(root, value="H-1B")


def repair_section_b(root: Page | Frame, page: Page) -> None:
    _fill_by_id_contains(root, "job", SAMPLE["job_title"])
    _fill_by_label(root, "Job Title", SAMPLE["job_title"])
    _fill_soc_search(root, page)
    n = _js_click_radio(root, value="Yes", name_contains="full")
    if not n:
        _click_yes_near(root, r"full-time position|B\.4")
    _fill_by_id_contains(root, "begin", SAMPLE["begin"])
    _fill_by_id_contains(root, "start", SAMPLE["begin"])
    _fill_by_id_contains(root, "end", SAMPLE["end"])
    _fill_by_id_contains(root, "total", SAMPLE["workers"])
    for token in ("7a", "new_employment", "b7a"):
        _fill_by_id_contains(root, token, "1")
    for token in ("7b", "7c", "7d", "7e", "7f", "continuation", "concurrent", "amended"):
        _fill_by_id_contains(root, token, "0")
    _js_fill_empty_zeros(root)
    try:
        root.evaluate(
            """() => {
              document.querySelectorAll('input').forEach(el => {
                const t = ((el.id||'')+' '+(el.name||'')+' '+(el.getAttribute('aria-label')||'')).toLowerCase();
                if (!/(b\\.?7[a-f]|basis for the visa|new.?employment|continuation|concurrent|amended|change.?of.?employer)/.test(t)) return;
                if (/legal|business|naics|address|city|phone|email|fein/.test(t)) return;
                if (el.type === 'radio' || el.type === 'checkbox' || el.type === 'hidden') return;
                if (el.value && String(el.value).trim() && el.value !== '0') return;
                el.value = /7a|new.?employment/.test(t) ? '1' : '0';
                el.dispatchEvent(new Event('input',{bubbles:true}));
                el.dispatchEvent(new Event('change',{bubbles:true}));
              });
            }"""
        )
    except Exception:  # noqa: BLE001
        pass
    _sweep(root)


def repair_section_c(root: Page | Frame, page: Page) -> None:
    # Legal business name — wipe litter "0" then set real name
    _fill_by_label(root, "Legal Business Name", SAMPLE["employer"])
    _fill_by_id_contains(root, "legal", SAMPLE["employer"])
    _fill_by_id_contains(root, "business_name", SAMPLE["employer"])
    _fill_by_id_contains(root, "employer_name", SAMPLE["employer"])
    _force_set(root, "input[id*='c1' i], input[name*='c1' i], input[id*='legal' i]", SAMPLE["employer"])
    _fill_by_id_contains(root, "trade", SAMPLE["dba"])
    _fill_by_id_contains(root, "dba", SAMPLE["dba"])
    _fill_by_label(root, "Address 1", SAMPLE["addr1"])
    _fill_by_id_contains(root, "address1", SAMPLE["addr1"])
    _fill_by_id_contains(root, "address2", SAMPLE["addr2"])
    _force_set(root, "input[id*='city' i]", SAMPLE["city"])
    _force_set(root, "select[id*='state' i]", SAMPLE["state"])
    _force_set(root, "input[id*='postal' i], input[id*='zip' i]", SAMPLE["zip"])
    _fill_by_id_contains(root, "country", SAMPLE["country"])
    _fill_by_id_contains(root, "phone", SAMPLE["phone"])
    _fill_by_id_contains(root, "fein", SAMPLE["fein"])
    # NAICS autocomplete — clear "0" then pick 541511
    try:
        naics = root.locator("input[id*='naics' i], input[name*='naics' i], input[id*='c13' i]")
        if naics.count() > 0:
            naics.first.click(force=True, timeout=2000)
            naics.first.fill("")
    except Exception:  # noqa: BLE001
        pass
    ok = _select_autocomplete(root, page, "naics", "541511")
    if not ok:
        ok = _select_autocomplete(root, page, "c13", "541511")
    if not ok:
        _fill_by_label(root, "NAICS", SAMPLE["naics"])
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(200)
        page.keyboard.press("Enter")
    logger.info("Section C NAICS autocomplete=%s", ok)
    _sweep(root)
    # Re-assert after sweep — sweep previously overwrote these with "0"
    _fill_by_label(root, "Legal Business Name", SAMPLE["employer"])
    _force_set(root, "input[id*='c1' i], input[id*='legal' i], input[name*='legal' i]", SAMPLE["employer"])
    _select_autocomplete(root, page, "naics", "541511")


def repair_section_d(root: Page | Frame, page: Page) -> None:
    _fill_by_id_contains(root, "last", SAMPLE["poc_last"])
    _fill_by_id_contains(root, "first", SAMPLE["poc_first"])
    _fill_by_id_contains(root, "middle", SAMPLE["poc_middle"])
    _fill_by_id_contains(root, "job_title", SAMPLE["poc_title"])
    _fill_by_id_contains(root, "title", SAMPLE["poc_title"])
    _fill_by_id_contains(root, "address1", SAMPLE["addr1"])
    _fill_by_id_contains(root, "address2", SAMPLE["addr2"])
    _force_set(root, "input[id*='city' i]", SAMPLE["city"])
    _force_set(root, "select[id*='state' i]", SAMPLE["state"])
    _force_set(root, "input[id*='postal' i], input[id*='zip' i]", SAMPLE["zip"])
    _fill_by_id_contains(root, "country", SAMPLE["country"])
    _fill_by_id_contains(root, "phone", SAMPLE["phone"])
    _fill_by_id_contains(root, "ext", SAMPLE["phone_ext"])
    _fill_by_id_contains(root, "email", SAMPLE["poc_email"])
    _sweep(root)


def repair_section_e(root: Page | Frame, page: Page) -> None:
    # E.1 options are Attorney | Agent | None — not Yes/No
    n = _js_click_radio(root, value="Attorney")
    if not n:
        n = _js_click_radio(root, value="ATTORNEY")
    if not n:
        try:
            root.get_by_role("radio", name=re.compile(r"^Attorney$", re.I)).first.check(
                force=True, timeout=2000
            )
            n = 1
        except Exception:  # noqa: BLE001
            try:
                root.locator("label").filter(has_text=re.compile(r"^Attorney$", re.I)).first.click(
                    force=True, timeout=2000
                )
                n = 1
            except Exception:  # noqa: BLE001
                pass
    logger.info("Section E.1 Attorney clicks=%s", n)
    page.wait_for_timeout(1000)
    _fill_by_id_contains(root, "last", SAMPLE["att_last"])
    _fill_by_id_contains(root, "first", SAMPLE["att_first"])
    _fill_by_id_contains(root, "middle", SAMPLE["att_middle"])
    _fill_by_id_contains(root, "address1", SAMPLE["att_addr1"])
    _fill_by_id_contains(root, "address2", SAMPLE["att_addr2"])
    _fill_by_id_contains(root, "city", SAMPLE["att_city"])
    _fill_by_id_contains(root, "state", SAMPLE["att_state"])
    _fill_by_id_contains(root, "postal", SAMPLE["att_zip"])
    _fill_by_id_contains(root, "zip", SAMPLE["att_zip"])
    _fill_by_id_contains(root, "country", SAMPLE["country"])
    _fill_by_id_contains(root, "phone", SAMPLE["att_phone"])
    _fill_by_id_contains(root, "email", SAMPLE["att_email"])
    _fill_by_id_contains(root, "firm", SAMPLE["att_firm"])
    _fill_by_id_contains(root, "law", SAMPLE["att_firm"])
    _fill_by_id_contains(root, "fein", SAMPLE["att_fein"])
    _fill_by_id_contains(root, "bar", SAMPLE["att_bar"])
    _fill_by_id_contains(root, "court", SAMPLE["att_court"])
    # State of highest court / bar state selects
    _force_set(root, "select[id*='bar' i], select[name*='bar' i]", SAMPLE["att_bar_state"])
    _sweep(root)


def repair_section_f(root: Page | Frame, page: Page) -> None:
    logger.info("Section F: filling worksite/wages")
    _fill_by_id_contains(root, "worker", "1")
    _js_click_radio(root, value="No", name_contains="stipend")
    _js_click_radio(root, value="No", name_contains="secondary")
    _fill_by_label(root, "Address 1", SAMPLE["work_addr"])
    _fill_by_id_contains(root, "address1", SAMPLE["work_addr"])
    _fill_by_id_contains(root, "address2", SAMPLE["work_addr2"])
    _fill_by_label(root, "City", SAMPLE["work_city"])
    _fill_by_id_contains(root, "city", SAMPLE["work_city"])
    # County is required + often autocomplete
    _fill_by_label(root, "County", SAMPLE["work_county"])
    _select_autocomplete(root, page, "county", "San Francisco")
    _fill_by_id_contains(root, "county", SAMPLE["work_county"])
    _fill_by_id_contains(root, "state", SAMPLE["work_state"])
    _force_set(root, "select[id*='state' i], select[name*='state' i]", SAMPLE["work_state"])
    _fill_by_id_contains(root, "postal", SAMPLE["work_zip"])
    wage_from, wage_to = SAMPLE["wage"], "130000"
    _fill_by_label(root, "Wage Rate Paid to Nonimmigrant Workers From", wage_from)
    _fill_by_label(root, "Wage Rate Paid to Nonimmigrant Workers To", wage_to)
    for token in ("wage_from", "f10", "wageRateFrom"):
        _fill_by_id_contains(root, token, wage_from)
    for token in ("wage_to", "f11", "wageRateTo", "prevailing"):
        _fill_by_id_contains(root, token, wage_to)
    # F.10a / F.11a Per = Year (radios) — scroll then click every Year radio in section
    try:
        root.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(300)
    yr = _js_click_radio(root, value="Year")
    try:
        labs = root.locator("label").filter(has_text=re.compile(r"^Year$", re.I))
        for i in range(min(labs.count(), 4)):
            labs.nth(i).click(force=True, timeout=1500)
            yr += 1
    except Exception:  # noqa: BLE001
        pass
    logger.info("Section F Year radio clicks=%s", yr)
    # Source Type required — OES
    src = _js_click_radio(root, value="OES")
    if not src:
        src = _js_click_radio(root, id_contains="oes")
    if not src:
        try:
            root.get_by_text(re.compile(r"^OES\b", re.I)).first.click(force=True, timeout=2000)
            src = 1
        except Exception:  # noqa: BLE001
            _force_set(root, "select[id*='source' i], select[name*='source' i]", "OES")
    logger.info("Section F source/OES=%s", src)
    _fill_by_id_contains(root, "year", SAMPLE["pw_year"])
    _select_autocomplete(root, page, "area", SAMPLE["pw_area"])
    _fill_by_id_contains(root, "area", SAMPLE["pw_area"])
    _fill_by_id_contains(root, "msa", SAMPLE["pw_msa"])
    _fill_by_id_contains(root, "level", SAMPLE["pw_level"])
    for label in (r"Add Place of Employment", r"Add.*Place.*Employment"):
        try:
            btn = root.get_by_role("button", name=re.compile(label, re.I))
            if btn.count() and btn.first.is_visible():
                btn.first.click(force=True, timeout=3000)
                page.wait_for_timeout(1200)
                logger.info("Clicked Add Place of Employment")
                break
        except Exception:  # noqa: BLE001
            continue
    _sweep(root)
    # Re-assert critical F fields after sweep
    _select_autocomplete(root, page, "county", "San Francisco")
    _js_click_radio(root, value="Year")
    _js_click_radio(root, value="OES")


def repair_section_g(root: Page | Frame, page: Page) -> None:
    n = _js_click_radio(root, value="Yes")
    ok = _click_yes_near(root, r"G\.1|Labor Condition Statements 1,\s*2,\s*3,\s*and\s*4|I have read and agree")
    agree = _agree_all_statements(root)
    try:
        root.locator("label").filter(has_text=re.compile(r"^Yes$", re.I)).first.click(force=True, timeout=2000)
        n += 1
    except Exception:  # noqa: BLE001
        pass
    logger.info("Section G js_yes=%s near=%s agree=%s", n, ok, agree)
    _sweep(root)


def repair_section_h(root: Page | Frame, page: Page) -> None:
    d = _js_click_radio(root, value="No", name_contains="dependent")
    if not d:
        d = _js_click_radio(root, value="NO", id_contains="dependent")
        _click_no_near(root, r"H-1B.?dependent|H\.1")
    w = _js_click_radio(root, value="No", name_contains="willful")
    if not w:
        w = _js_click_radio(root, value="NO", id_contains="willful")
        _click_no_near(root, r"willful violator|H\.2")
    _js_click_radio(root, value="Yes", name_contains="agree")
    _agree_all_statements(root)
    logger.info("Section H dependent_no=%s willful_no=%s", d, w)
    _sweep(root)


def repair_section_obligations(root: Page | Frame, page: Page) -> None:
    # J.1–J.4 are NAME/TITLE fields (not Yes/No) — do not leave "0" or "Yes"
    _fill_by_label(root, "Last", SAMPLE["poc_last"])
    _fill_by_label(root, "First", SAMPLE["poc_first"])
    _fill_by_label(root, "Middle", SAMPLE["poc_middle"])
    _fill_by_label(root, "title", SAMPLE["poc_title"])
    _fill_by_id_contains(root, "last", SAMPLE["poc_last"])
    _fill_by_id_contains(root, "first", SAMPLE["poc_first"])
    _fill_by_id_contains(root, "middle", SAMPLE["poc_middle"])
    _fill_by_id_contains(root, "title", SAMPLE["poc_title"])
    _force_set(root, "input[id*='j1' i], input[name*='j1' i]", SAMPLE["poc_last"])
    _force_set(root, "input[id*='j2' i], input[name*='j2' i]", SAMPLE["poc_first"])
    _force_set(root, "input[id*='j3' i], input[name*='j3' i]", SAMPLE["poc_middle"])
    _force_set(root, "input[id*='j4' i], input[name*='j4' i]", SAMPLE["poc_title"])
    # Any I. / notice attestation radios → Yes
    _js_click_radio(root, value="Yes")
    _click_yes_near(root, r"Obligation|I agree|I certify|notice")
    _agree_all_statements(root)
    _sweep(root)
    # Re-assert names after sweep
    _force_set(root, "input[id*='j1' i], input[name*='last' i]", SAMPLE["poc_last"])
    _force_set(root, "input[id*='j2' i], input[name*='first' i]", SAMPLE["poc_first"])
    _fill_by_label(root, "Last", SAMPLE["poc_last"])
    _fill_by_label(root, "First", SAMPLE["poc_first"])
    _fill_by_label(root, "title", SAMPLE["poc_title"])


def repair_section_preparer(root: Page | Frame, page: Page) -> None:
    _fill_by_id_contains(root, "last", SAMPLE["att_last"])
    _fill_by_id_contains(root, "first", SAMPLE["att_first"])
    _fill_by_id_contains(root, "middle", SAMPLE["att_middle"])
    _fill_by_id_contains(root, "email", SAMPLE["att_email"])
    _fill_by_id_contains(root, "firm", SAMPLE["att_firm"])
    _sweep(root)


SECTION_REPAIRERS = {
    "Employment-Based Nonimmigrant Visa Information": repair_section_a,
    "Temporary Need Information": repair_section_b,
    "Employer Information": repair_section_c,
    "Employer Point of Contact Information": repair_section_d,
    "Attorney or Agent Information": repair_section_e,
    "Employment and Wage Information": repair_section_f,
    "Employer Labor Condition Statements": repair_section_g,
    "H-1B Additional Employer Labor Condition Statements": repair_section_h,
    "Employer Obligations": repair_section_obligations,
    "LCA Preparer": repair_section_preparer,
}


def submit_application(page: Page) -> str:
    """Navigate Review & Submit and click final submit."""
    _click_sidebar(page, "Review & Submit")
    page.wait_for_timeout(1500)
    for root in _roots(page):
        for label in (
            r"Submit Application",
            r"Submit for Processing",
            r"File Application",
            r"Certify and Submit",
            r"^Submit$",
        ):
            try:
                btn = root.get_by_role("button", name=re.compile(label, re.I))
                if btn.count() and btn.first.is_visible():
                    text = (btn.first.inner_text() or "").strip()
                    logger.info("Submitting via: %s", text)
                    btn.first.click(force=True, timeout=8000)
                    page.wait_for_timeout(3000)
                    for conf in (r"^Confirm$", r"^Yes$", r"^OK$", r"Submit"):
                        try:
                            c = root.get_by_role("button", name=re.compile(conf, re.I))
                            if c.count() and c.first.is_visible():
                                c.first.click(force=True, timeout=5000)
                                page.wait_for_timeout(2000)
                        except Exception:  # noqa: BLE001
                            continue
                    return text
            except Exception:  # noqa: BLE001
                continue
    page.get_by_text(re.compile(r"Submit", re.I)).first.click(force=True, timeout=8000)
    page.wait_for_timeout(3000)
    return "Submit"


def _count_empty_required(root: Page | Frame) -> int:
    try:
        return root.evaluate(
            """() => {
              let n = 0;
              document.querySelectorAll('input:not([type=hidden]):not([type=radio]):not([type=checkbox]), select, textarea').forEach(el => {
                const req = el.required || el.getAttribute('aria-required') === 'true'
                  || (el.className||'').includes('required')
                  || !!el.closest('.form-required, .usa-form-group--error, [class*=error]');
                const empty = !el.value || el.value === '00' || el.value === '';
                if (req && empty) n++;
              });
              // unanswered radio groups
              const names = {};
              document.querySelectorAll('input[type=radio]').forEach(r => {
                if (!r.name) return;
                if (!names[r.name]) names[r.name] = false;
                if (r.checked) names[r.name] = true;
              });
              Object.values(names).forEach(ok => { if (!ok) n++; });
              return n;
            }"""
        )
    except Exception:  # noqa: BLE001
        return -1


def run_repair_and_submit(page: Page, run_dir: Any, do_submit: bool = True) -> dict[str, Any]:
    results: dict[str, Any] = {"sections": {}, "submitted": False}
    _short_timeout(page, 4000)

    # Two passes so Continue-gated fields become visible after first fills
    for pass_i in (1, 2):
        logger.info("=== Complete pass %s/2 ===", pass_i)
        for label in SIDEBAR_SECTIONS:
            logger.info("=== Repair: %s ===", label)
            _click_sidebar(page, label)
            page.wait_for_timeout(700)
            root = _form_root(page)
            repairer = SECTION_REPAIRERS.get(label)
            if repairer:
                try:
                    repairer(root, page)
                    # Second sweep on page too (in case controls are outside iframe)
                    if root is not page:
                        _sweep(page)
                    empty = _count_empty_required(root)
                    results["sections"][label] = f"repaired_pass{pass_i}_empty={empty}"
                    logger.info("After %s: empty/required≈%s", label, empty)
                except Exception as exc:  # noqa: BLE001
                    logger.exception("Repair failed for %s", label)
                    results["sections"][label] = f"error:{exc}"
            else:
                results["sections"][label] = "skipped"
            capture(page, run_dir, f"repair_p{pass_i}_{re.sub(r'[^a-z0-9]+', '_', label.lower())[:36]}")
            _continue(page)

    if do_submit:
        try:
            control = submit_application(page)
            results["submitted"] = True
            results["submit_control"] = control
            capture(page, run_dir, "99_submitted")
        except Exception as exc:  # noqa: BLE001
            logger.exception("Submit failed")
            results["submit_error"] = str(exc)
            capture(page, run_dir, "99_submit_failed")
    return results
