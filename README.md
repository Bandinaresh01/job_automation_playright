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

Later phases will add SQLite, real resume/PDF generation, ATS adapters, AI form mapping, discovery, queue workers, and a React dashboard. The candidate profile will be the approved source of truth.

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

## Run Phase 1 tests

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
