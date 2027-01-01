# Phase 2 • Candidate profile

Follow the [integrated Windows instructions](../README.md#phase-2--verified-profile-and-windows-integration).

1. Open http://127.0.0.1:8765/ on the same computer. Choose a trusted original PDF and optionally its .tex source. The template is stored without execution.
2. Compare suggestions with the original. Extraction uses common English headings and contact patterns. Multi-column text may be scrambled and scanned images require manual entry. Correct misclassified sections, check dates and add missing details. Include currency and pay period for salary, country for work authorization and one professional URL per line.
3. Save with the box unchecked for a draft. When satisfied, check the verification box and save. Name and email are required to verify. Leave unknowns blank. Verification grants no submission permission.
4. Stop with Ctrl+C. Repeat the uvicorn command and check the revision and details. A new import starts a fresh draft, including preferences. Each new PDF needs its own optional template.

## Data flow and privacy

FastAPI receives a bounded upload → PyMuPDF reads text → Pydantic validates the form → SQLAlchemy commits a new SQLite revision. Original bytes are inserted once per import. Edits reference the same master. The revision primary key rejects competing saves and rolls back the transaction. Reload a stale tab before editing.

Future consumers should call Store.verified_candidate() or GET /verified. A missing or unapproved current revision returns None or HTTP 409. Missing answers must trigger review. The API omits empty fields. Never use extracted text directly to fill applications.

Data lives in %LOCALAPPDATA%\CareerConnect\candidate.sqlite3 on Windows. Old versions and originals remain in this file. It is unencrypted. Use a private Windows account and disk encryption. Local processes can access the unauthenticated server while it runs. Keep it on loopback and stop when finished. Keep personal files outside the public repository and OneDrive. No credentials are needed.

Tests use synthetic documents and temporary databases. Coverage includes local Chromium upload and verification, validation, stale edits, persistence, master preservation and draft access controls. No Windows or real employer verification has been performed here.
