import datetime
import json
import multiprocessing
import os
import re
import time

from filelock import FileLock
from playwright.sync_api import sync_playwright

from phase2.store import Store

from .ai import suggest
from .ats import Review, adapter
from .jobs import Job, Queue
from .resume import generate


def rules(root):
    path = root / "permissions.json"
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}


def fail(q, id, exc):
    row = q.rows("select status from jobs where id=?", (id,))[0]
    if row["status"] in ("SUBMITTED", "SUBMISSION_UNKNOWN"):
        return
    if row["status"] == "SUBMITTING":
        q.update(
            id, "SUBMISSION_UNKNOWN", "Check employer history before any further action"
        )
    elif isinstance(exc, Review):
        q.update(id, exc.status, exc.note)
    elif isinstance(exc, ValueError):
        q.update(
            id,
            "MANUAL_REVIEW",
            "Check verified profile, template, AI configuration and one-page fit",
        )
    else:
        q.update(id, "FAILED", type(exc).__name__)


def process(root, row):
    q = Queue(root)
    store = Store(root / "candidate.sqlite3")
    id = row["id"]
    job = Job.model_validate_json(row["payload"])
    try:
        if not store.verified_candidate():
            raise Review("MISSING_INFORMATION", "Verify profile")
        rule = rules(root).get(job.url, {})
        if rule.get("open") is not True:
            generate(store, q, row, job)
            raise Review(
                "MANUAL_REVIEW",
                "PDF prepared. Review official URL and portal rules locally.",
            )
        with sync_playwright() as pw:
            ctx = pw.chromium.launch_persistent_context(
                str(root / "browser"),
                headless=False,
                executable_path=os.getenv("CC_CHROMIUM"),
                accept_downloads=False,
            )
            try:
                page = ctx.new_page()
                page.set_default_timeout(8000)
                response = page.goto(job.url, timeout=30000)
                if response and response.status in (404, 410):
                    raise Review("EXPIRED")
                if response and response.status >= 400:
                    raise Review("MANUAL_REVIEW", "Access restricted")
                if page.url != job.url:
                    raise Review("MANUAL_REVIEW", "Redirect requires review")
                a = adapter(job.url)(page)
                a.detect_application_form()
                path, c, rev = generate(store, q, row, job)
                if rule.get("revision") != rev or rule.get("job_id") != job.job_id:
                    raise Review(
                        "MANUAL_REVIEW", "Approve the current profile revision locally"
                    )
                cover = root / "covers" / f"{id}.pdf"
                a.prepare(
                    c,
                    path,
                    suggest,
                    rule.get("answers", {}),
                    cover if cover.is_file() else None,
                )
                q.update(id, "READY_TO_SUBMIT", "Review open browser and PDF")
                automatic = (
                    rule.get("auto_submit") is True and rule.get("eligible") is True
                )
                if not automatic:
                    for _ in range(120):
                        if q.state() != "running" or page.is_closed():
                            return
                        if (
                            q.rows("select note from jobs where id=?", (id,))[0]["note"]
                            == "Approved once"
                        ):
                            break
                        time.sleep(1)
                    else:
                        return
                if (
                    q.state() != "running"
                    or store.latest().revision != rev
                    or rules(root).get(job.url) != rule
                    or page.url != job.url
                ):
                    raise Review()
                a.validate_application()
                if (
                    page.get_by_text(
                        re.compile(
                            "^(application submitted|thank you for applying|we have received your application|your application has been submitted)",
                            re.I,
                        )
                    )
                    .filter(visible=True)
                    .count()
                ):
                    raise Review()
                q.update(id, "SUBMITTING")
                a.submit_application()
                receipt = a.verify_submission()
                evidence = root / f"confirmation-{id}.png"
                page.screenshot(path=evidence)
                q.update(
                    id,
                    "SUBMITTED",
                    receipt=receipt,
                    evidence=str(evidence),
                    submitted=datetime.datetime.now(datetime.UTC).isoformat(),
                )
            finally:
                ctx.close()
    except Exception as exc:
        fail(q, id, exc)


def run(root, stop):
    with FileLock(str(root / "worker.lock")):
        q = Queue(root)
        q.recover()
        while not stop.wait(0.35):
            row = q.claim()
            if not row:
                continue
            child = multiprocessing.get_context("spawn").Process(
                target=process, args=(root, row)
            )
            try:
                child.start()
                deadline = time.monotonic() + 240
                while (
                    child.is_alive()
                    and not stop.wait(0.4)
                    and time.monotonic() < deadline
                    and q.state() != "stopped"
                ):
                    pass
                if child.is_alive():
                    child.terminate()
                child.join(5)
                if child.exitcode != 0:
                    fail(q, row["id"], TimeoutError())
                elif (
                    q.rows("select status from jobs where id=?", (row["id"],))[0][
                        "status"
                    ]
                    == "READY_TO_SUBMIT"
                ):
                    q.update(
                        row["id"],
                        "MANUAL_REVIEW",
                        "Approval window closed. Requeue to reopen.",
                    )
            except Exception as exc:
                fail(q, row["id"], exc)
