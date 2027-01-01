# CareerConnect • Windows workflow

**Local development build.** Phases 1–9 have code and local checks. Employer acceptance, Windows integration, custom template fidelity, live AI and Gmail are unverified. The original Phase 1 demo remains separate. Keep your personal documents and tokens outside this public repository.

## Start here

From your clean Windows project folder with the existing Python 3.12 environment active, run the following once to get the branch. If already on application-workflow, skip the first two commands.

```powershell
git fetch origin
git switch --track origin/application-workflow
python -m pip install -r requirements.txt
python -m playwright install chromium
Get-Command pdflatex
```

If the last command fails, install [TeX Live for Windows](https://tug.org/texlive/windows.html) with the LaTeX, geometry and T1 font packages and restart the terminal. The dashboard assets are already built.

```powershell
python -m pytest -q
python -m uvicorn careerconnect.dashboard:create --factory --host 127.0.0.1 --port 8765 --no-access-log
```

Open [the dashboard](http://127.0.0.1:8765/dashboard). Use one local server, without reload or multiple Uvicorn workers. If another profile server uses port 8765, stop it first. Select Candidate profile to inspect your current revision. Return to /dashboard after saving. Do not reimport just to upgrade. The profile database remains in the same local directory.

1. Open Job discovery, paste one public HTTPS posting URL and click Get job details. You can also upload a spreadsheet containing only a url column. Check the URL, requisition and history. Import existing history before starting the worker. Applied entries are held out of processing.
2. With no permissions file, Start worker analyzes postings and builds PDFs locally. Inspect Manual review, Customized resumes and the job detail panel. A PDF is not an application. Older artifacts stay available. Unsupported templates, unreadable documents and page overflow require correction. Separate projects and internships with blank lines. The layout in careerconnect/resume.py is a fallback, not a reconstruction of a personal template.
3. Check ambiguous fields yourself. Include salary currency and period, joining date or notice units, and the country for work authorization. The application never infers legal eligibility from a short answer.
4. The SQLite stores, PDF and JSON artifacts, browser session and confirmation screenshots are under %LOCALAPPDATA%\CareerConnect. These are local, unencrypted files. Never expose this unauthenticated service to a network.

## Grant portal access only after local review

No live portal is configured by default. Check employer rules and manually confirm you have not applied. An allowed page can receive personal data during filling or upload, before Submit. Keep the worker stopped while changing permissions. Edit a local file outside Git using this command.

```powershell
notepad "$env:LOCALAPPDATA\CareerConnect\permissions.json"
```

Example only. Replace the key with the exact permitted HTTPS form URL, the job_id with the employer's ID string, and revision with your verified revision number. Never copy secrets into this file.

```json
{
  "https://example.invalid/application/123": {
    "open": true,
    "revision": 4,
    "job_id": "123",
    "eligible": false,
    "auto_submit": false,
    "answers": {},
    "recruiter_domain": "example.invalid"
  }
}
```

- Requeue the reviewed job, then start the worker. The browser opens headed. Inspect all fields and the exact PDF. For a permitted submission use the dashboard's one-time approval button during the 120-second review window. Never click Submit manually while the worker owns the browser. Closing review leaves the job for manual attention.
- Eligibility is a human decision. Only mark eligible true after checking mandatory criteria. Setting both eligible and auto_submit true explicitly authorizes automatic submission for this one URL, employer ID and profile revision. Keep automatic mode off until you have verified the employer flow. Changing revision invalidates old approvals.
- Map normalized lowercase labels under answers to verified profile keys for text and dropdowns. Use an exact option value for an individually approved checkbox or radio. No blanket consent. A required cover letter can be placed under covers in the data directory as the local numeric job ID followed by .pdf.
- For login, stop the server and run python -m careerconnect.login. Complete authentication yourself and close the session as prompted. Restart the dashboard. CAPTCHAs, restrictions, ambiguous controls, URL changes and unsupported forms require manual handling. Never bypass a portal restriction.
- Pause stops new claims. Stop interrupts work. Jobs time out after four minutes. Retry failed handles pre-submission failures with fewer than three attempts. After interruption, review the paused queue. SUBMISSION_UNKNOWN is quarantined. Check employer records independently. Never reimport under a different ID to retry.
- Local data flow is verified profile and master → job analysis → one-page PDF and facts → approved portal → verified receipt and screenshot. Optional AI and Gmail require separate configuration below.

## Phase 9 • Acceptance boundary

Tests use synthetic data, controlled Playwright routes, temporary databases and simulated provider responses. The 50-job test exercises PDF preparation and review holds at cumulative checkpoints 5, 10 and 50. It does not submit employer applications. For genuine acceptance, start with a single authorized URL. Verify the employer's confirmation, matching PDF and SQLite record before progressively testing batches. Test individual portals before relying on selectors. Embedded forms, custom widgets and employer-specific histories may require new adapters.

## Earlier milestones and reference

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
git switch application-workflow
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

See [profile storage and privacy](phase2/README.md).

## Phase 3 • Job storage
Excel → validated HTTPS postings → SQLite unique employer/requisition and normalized URL → atomic claim. The dashboard exports blank headers. For direct queue imports use company, title, job_id, description and url. A URL alone starts a lookup instead. Use text IDs. Recovery pauses unfinished work and quarantines uncertain submissions. Run python -m pytest tests/test_jobs.py.

## Phase 4 • Tailoring
Full description → grouped sentences and skill overlap → verified lines sorted by relevance → JSON and a one-page PDF in the local data folder. Original files remain immutable. Install TeX Live with pdflatex, geometry and T1 fonts on PATH. Only the audited layouts in careerconnect/resume.py are executable. Other templates stop for review. The score measures profile skill overlap, not eligibility. Check dates and grouped lines before use.

## Phase 5 • Employer forms
Adapter selection uses the hostname. Each adapter checks availability, authentication and duplicate notices before using native fields. Unsupported controls stop for review. Next buttons must be non-submit buttons. Confirmation requires an explicit visible message. Run python -m pytest tests/test_ats.py. These are synthetic DOM tests only.

## Phase 6 • Optional AI
Set CC_AI to openai or gemini and the corresponding OPENAI_API_KEY or GEMINI_API_KEY in your process environment only. CC_MODEL overrides the provider default. Default off. This sends job descriptions and unmatched field metadata to that provider. Suggestions must be reviewed. Only exact JD excerpts survive AI analysis. No model-generated claim enters a résumé. Test with python -m pytest tests/test_ats.py -k ai.

## Phase 7 • Dashboard
Run python -m uvicorn careerconnect.dashboard:create --factory --host 127.0.0.1 --port 8765 --no-access-log and open http://127.0.0.1:8765/dashboard. The root route remains the private profile editor. React reads SQLite through FastAPI. Use npm ci and npm run build inside web after changing the UI. Run python -m pytest tests/test_dashboard.py.

## Phase 8 • Public sources and optional contact
Enter an employer's documented board slug for Greenhouse, Lever or Ashby. Use only permitted public feeds. Check the returned company, full description, date and URL manually. Some feeds expose only a board slug or timestamp. Test with python -m pytest tests/test_sources.py. Set CC_GMAIL_TOKEN to a short-lived Gmail OAuth access token with gmail.compose only on your local machine. Configure recruiter_domain per posting, verify the employer and enter its HTTPS page containing the public email. The app creates one draft per job. Review and send in Gmail, or individually confirm the reviewed draft with python -m careerconnect.sources. Uncertain outreach locks further attempts. No bulk sends.

## Troubleshooting Excel and compact A4 imports

Pause before uploading a tracker. Use the first sheet and put headers within its first 15 rows. Only the url column is needed to look up leads. The importer recognizes common aliases such as Company Name, Job Role, Req ID, Apply Link and Job Description (JD). Native Excel hyperlinks are supported. Use a complete HTTPS application URL and a real job description. Do not fill missing IDs with invented numbers. The banner groups problems by field and lists example spreadsheet row numbers. Correct those cells and select the same workbook again.

For the supported 10pt A4 layout, import the original PDF together with the matching .tex file. The app recognizes the preamble and uses a built-in format with the same margins, header and section rules. The uploaded body is never executed or used as qualification evidence. The PDF supplies draft facts, including suggested header links, location and achievements. Review the fields. Reimporting creates a fresh draft and resets preferences. Save a verified revision before trying a single posting. Check that lmodern, microtype, titlesec, enumitem, tabularx and hyperref are installed in TeX Live.

### Link-only discovery

Paste a public HTTPS posting into Job discovery → Get job details. CareerConnect reads public pages and supported job feeds, extracts JobPosting data and follows an unambiguous employer link from supported listing sites. It records the employer, published role, posting ID, description, location, relevant dates, pay and listed contact when disclosed. A board or company name does not establish a recruiter’s identity. Some IDs are ATS posting IDs. The review screen identifies the source.

For a batch, pause the worker and upload the first sheet with a url column. Keep the dashboard open during sequential public lookups. Stop after this link interrupts the batch after the current lookup. Existing tracker users can choose Check remaining links without uploading the workbook again. The app stores results in local SQLite. It does not send your profile, résumé or browser cookies during lookup. Only use permitted public URLs. Do not paste signed links, credentials or private URLs. The HTTP client uses the configured HTTPS proxy if present.

Review the returned listing, employer destination and previous applications. Confirm and queue queues one posting. Lookup never authorizes submission. Closed, restricted, ambiguous or incomplete listings stay on hold. Refresh a listing to check it again. Some dynamic career sites and login-only job boards cannot be read. Existing completed tracker rows still follow the direct queue import process.

### Updating an existing Windows installation

Stop the server with Ctrl+C. In the activated environment on application-workflow run

```powershell
git pull --ff-only origin application-workflow
python -m pip install -r requirements.txt
python -m uvicorn careerconnect.dashboard:create --factory --host 127.0.0.1 --port 8765 --no-access-log
```

Refresh /dashboard with Ctrl+F5. Run python -m pytest tests/test_lookup.py tests/test_dashboard.py to check the feature with local fixtures.
