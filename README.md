# CareerConnect

Local-first AI-powered job application automation system.

## Current status

**Phase 1 complete locally:** a deterministic Playwright proof of concept fills a local test form, uploads a resume, prepares the application in review mode, and verifies a test confirmation only when submission is explicitly authorized.

This does **not** yet automate any genuine employer portal.

## Architecture

```text
Candidate profile (Pydantic)
        |
        v
FastAPI test form <-> Playwright adapter -> persistent local browser profile
        |
        v
Verified confirmation / review status
```

Later phases will add real resume/PDF generation, ATS adapters, AI form mapping, discovery, queue workers, and a React dashboard. The candidate profile will be the approved source of truth.

## Windows setup

```powershell
cd C:\Users\vits1\OneDrive\Desktop\projects\backend\job_automation
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m playwright install chromium
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

## Run both test suites

```powershell
python -m pytest -q
```

## Run a headed Phase 1 review

Terminal 1:

```powershell
python -m uvicorn careerconnect.test_app:app --host 127.0.0.1 --port 8000
```

Terminal 2:

```powershell
python phase1_poc.py
```

The POC opens a headed Chromium window and stops at `READY_TO_SUBMIT`. It does not click Submit.

## Security and data handling

- Browser profile and authentication data belong under `data/browser_profile/` and are Git-ignored.
- Resume files under `data/resumes/` are Git-ignored.
- `.env` and SQLite/database files are Git-ignored.
- No passwords or cookies are stored in source code.
- Review mode is the default; submission requires explicit `authorized_submit=True`.
- A confirmation is never inferred from a clicked button. The POC only reports `SUBMITTED` after a visible confirmation and confirmation ID are read.

## Phase 2 • Verified profile and Windows integration

Use the existing activated Python 3.12 environment in the project root.

```powershell
git fetch origin
git switch --track origin/windows-profile
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m pytest -q
python -m uvicorn phase2.server:create_app --factory --host 127.0.0.1 --port 8765 --no-access-log
```

Open http://127.0.0.1:8765/ and import your PDF and optional template. Check extracted details including phone and location, verify and save. Stop the server with Ctrl+C, then run

```powershell
python -m careerconnect.review
```

The latest verified SQLite revision supplies the four contact fields and matching original PDF to the Windows Playwright engine. It fills the bundled form offline in a temporary browser profile with Submit disabled, closes automatically and prints READY_TO_SUBMIT. This is a local check only. No employer connection or tailored PDF generation occurs. The older phase1_poc.py demo uses synthetic details.

See [profile storage and privacy](phase2/README.md). Nine tests passed on Linux with Python 3.12 and system Chromium, including two original Windows project scenarios, six profile tests and one combined review. Windows execution remains to be checked.
