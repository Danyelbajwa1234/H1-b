# FLAG ETA-9035E Autofill

Secure Python + Playwright automation that reads structured LCA JSON, fills Form **ETA-9035E** on [flag.dol.gov](https://flag.dol.gov) in a **real headed Chromium** window, **saves a draft**, and **never final-submits**.

## What it does

1. Launches Chromium with a reusable session (`.flag_session/`)
2. Reuses a valid FLAG login when possible; otherwise pauses for **manual login + OTP**
3. Navigates to a new ETA-9035 form (with a manual fallback prompt if the UI changed)
4. Loads / validates / transforms JSON (`data/lca_test_data.json`)
5. Applies **sample fallbacks** for blank/placeholder required fields (e.g. Section D names, `F.10`/`F.11` wages)
6. Fills **section by section** (A→K), verifies each value when possible
7. Skips interactive OEWS wage lookups (`F.14c` / `F.14d`) in v1
8. Clicks **Save Draft** only — hard-blocks final submit patterns
9. Writes logs, screenshots, and `execution_report.json` / `.md` under `output/<run_id>/`

## Setup (Windows)

```powershell
cd "C:\Users\abdul\OneDrive\Desktop\Assessments\H1-b"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
playwright install chromium
```

Optional: copy `.env.example` to `.env`.

## Run

Validate JSON only (no browser):

```powershell
python -m flag_autofill validate --data data/lca_test_data.json
```

Full draft autofill:

```powershell
python -m flag_autofill run --data data/lca_test_data.json
```

On first run (or expired session), complete Login.gov / OTP in the opened browser. The script polls until authenticated, then continues.

If it cannot find the ETA-9035 entry points automatically, follow the console prompt: open a **new** ETA-9035 form in the browser and press Enter.

## Safety

- Headed browser by default (`configs/settings.yaml` → `browser.headless: false`)
- Credentials / OTP are **never** automated or stored by this tool
- Session cookies live only in local `.flag_session/` (gitignored)
- `safety.forbidden_click_patterns` blocks submit/file/certify actions
- Report always records `"submitted": false`

## Config

| File | Purpose |
|------|---------|
| `configs/settings.yaml` | URLs, timeouts, sample fallbacks, safety labels |
| `configs/field_map.yaml` | JSON key → labels/selectors/strategy |
| `data/lca_test_data.json` | LCA field payload keyed as `A.1`, `B.1`, … |

If FLAG's DOM differs from the label/selector map, update `field_map.yaml` — fillers prefer **accessible labels**, then CSS fallbacks, scoped by section when headings exist.

## Outputs

Each run creates:

```
output/<UTC-timestamp>/
  run.log
  effective_payload.json      # data after transforms + sample fallbacks
  execution_report.json
  execution_report.md
  screenshots/
```

## Notes

- v1 fills what is in the JSON (plus configured sample fallbacks for empty required fields).
- Interactive OFLC/OEWS wage search is skipped; provide wage values directly in JSON (`F.10`, `F.11`, units, year).
- Always review the draft in FLAG before any human submission.
