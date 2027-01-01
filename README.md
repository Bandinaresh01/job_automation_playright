# CareerConnect

Single-candidate, local-first application assistant. Phase 1 targets one controlled form only. No employer actions, Gmail access or AI calls.

## Implementation plan and exit checks

Each row extends the preceding data flow. Run the existing suite and the new check before moving on.

| Phase | Data flow and purpose | Exit check |
|---|---|---|
|1 • Browser|Local PDF → Chromium form → intercepted multipart request → receipt. Isolate file transfer from employer variability.|Check exact bytes, fields, approval and missing confirmation.|
|2 • Candidate|FastAPI upload → PyMuPDF extraction → Pydantic review → verified SQLAlchemy/SQLite profile and immutable master PDF/template. Keep sensitive files in user-private storage.|Correct an extracted fact, restart and verify only approved values are usable.|
|3 • Queue|Pandas/OpenPyXL import → normalized company + requisition + candidate unique key → transactional worker claim. Persist transitions, controls, timeouts and bounded retries.|Race two claims, interrupt and recover. Quarantine interrupted submissions as SUBMISSION_UNKNOWN.|
|4 • Tailoring|Full JD → required/preferred evidence and score → configurable OpenAI/Gemini structured selection of verified facts → escaped Jinja2 master → isolated LaTeX without shell escape → PyMuPDF checks → SQLite artifact record.|Reject unsupported facts, changed dates, missing text and extra pages. Save Naresh_CompanyName_JobRole_JobID.pdf.|
|5 • ATS|BaseATSAdapter → Greenhouse, Lever, Ashby and generic selectors → availability/history, form, upload, validation, approval and confirmation evidence. Use private persistent browser sessions only for trusted portals.|Test multi-step fixtures and cover letters. Stop for authentication, CAPTCHA, restrictions or declarations.|
|6 • Mapping|Rules → ATS mappings → validated LLM field-to-profile references. Page text has no authority to issue actions.|Test hostile labels and unanswered fields. Require review by default, explicit scoped rules for automatic submission.|
|7 • Dashboard|FastAPI → React/Tailwind overview, profile, discovery, queue, resumes, history, review, outreach, settings and logs.|Reconcile metrics, filters, previews, worker controls and Excel export against SQLite.|
|8 • Sources|Permitted official feeds → entry-level software and AI ranking → deduplication and availability checks. Verified public recruiter → job-specific Gmail draft → separate send authorization.|Check closed postings, duplicate outreach and send guard.|
|9 • Acceptance|Failure tests → one authorized genuine application → SQLite evidence → staged batches of 5, 10 and 50.|Verify employer confirmation and history before expanding. Never retry uncertain submissions automatically.|

## Phase 1 • Windows PowerShell

From the extracted project directory with Python 3.12 installed, run

```powershell
py -3.12 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m playwright install chromium
& $python -m pytest -q
& $python demo_pdf.py
& $python application.py .\private\sample.pdf
```

For your existing PDF use the following command, adjusting the filename as needed.

```powershell
& $python application.py "$HOME\Documents\Naresh.pdf"
```

Inspect the headed browser and type APPLY in PowerShell to submit **only to the test handler**. Enter skips submission. Sample contact values belong to the fixture. Keep personal documents outside the repo or under private/. This prototype does not encrypt files.

Playwright uses the local file input just as a user would. A browser route intercepts the reserved .invalid address before networking and rejects other requests. The handler parses the actual multipart body in memory. It issues a random test receipt only for matching data. The browser must display that same receipt. This separates request validation from outcome verification. No port is opened, no receipt is persisted and the temporary browser context closes after each run.

Tests run headless by default. Set $env:CC_HEADED = "1" for visible tests. CC_CHROMIUM optionally points to an existing trusted Chromium executable. Re-run the install commands only when setting up a new environment.

## Verification record

Python 3.12 on Linux with system Chromium passed all seven tests both headed (virtual display) and headless. The interactive CLI also produced a matching test receipt using the generated fixture. Tests cover an approved upload, declining without a POST, missing and incorrect receipts, malformed PDFs and size limits. Windows, a personal resume and live ATS behavior remain unverified. Phase 1 is a transport proof only. No actual applications have been submitted.

## Phase 2 • Private candidate review

The independent phase2 folder can run beside another Phase 1 implementation. It does not alter browser sessions or submit applications. [Windows setup and verification](phase2/README.md).
