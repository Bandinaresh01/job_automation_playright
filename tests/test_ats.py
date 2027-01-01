import os

import pytest
from playwright.sync_api import sync_playwright

from careerconnect.ats import Review, adapter
from phase2.profile import Candidate


@pytest.fixture
def page():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CC_CHROMIUM"))
        yield browser.new_page()
        browser.close()


@pytest.mark.parametrize(
    "host,field",
    [
        ("boards.greenhouse.io", "first_name"),
        ("jobs.lever.co", "name"),
        ("jobs.ashbyhq.com", "_systemfield_name"),
        ("example.org", "full_name"),
    ],
)
def test_forms(page, tmp_path, host, field):
    file = tmp_path / "cv.pdf"
    file.write_bytes(b"test")
    page.set_content(f"""<form id="application-form" data-testid="application-form">
    <input id="{field}" required><label>Resume<input type=file required></label>
    <input type=checkbox aria-label="Choice" value="yes" required>
    <select aria-label="City"><option>Paris</option></select>
    <button type=button onclick="this.form.innerHTML='<button type=submit>Submit</button>'">Next</button>
    </form><script>document.forms[0].onsubmit=e=>{{e.preventDefault();document.body.innerHTML='<h2>Application submitted</h2>'}}</script>""")
    a = adapter("https://" + host)(page)
    a.prepare(
        Candidate(full_name="Test User", location="Paris"),
        file,
        answers={"choice": "yes"},
    )
    a.submit_application()
    assert "submitted" in a.verify_submission()


def test_security(page):
    page.set_content("CAPTCHA")
    with pytest.raises(Review) as exc:
        adapter("")(page).verify_job()
    assert exc.value.status == "AUTH_REQUIRED"


def test_ai(monkeypatch):
    from careerconnect import ai

    with pytest.raises(ValueError):
        ai.Mapping(key="click_submit")
    monkeypatch.setenv("CC_AI", "openai")
    monkeypatch.setattr(ai, "ask", lambda *args: ai.Mapping(key="email"))
    with pytest.raises(Review):
        ai.suggest({"id": "unknown"})


@pytest.mark.parametrize("confirm", [True, False])
def test_worker_receipt(tmp_path, monkeypatch, confirm):
    import json

    from playwright.sync_api import BrowserType
    from test_jobs import setup_job

    from careerconnect import worker

    store, q, row, job = setup_job(tmp_path)
    (tmp_path / "permissions.json").write_text(
        json.dumps(
            {
                job.url: dict(
                    open=True,
                    revision=1,
                    eligible=True,
                    job_id=job.job_id,
                    auto_submit=True,
                )
            }
        )
    )
    original = BrowserType.launch_persistent_context

    def local(self, *args, **kwargs):
        kwargs["headless"] = True
        ctx = original(self, *args, **kwargs)
        message = "Application submitted" if confirm else "Pending"
        ctx.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body=f"""<form onsubmit="event.preventDefault();document.body.innerHTML='<h1>{message}</h1>'"><input aria-label="Full name" required><input type=file aria-label="Resume" required><button>Submit</button></form>""",
            ),
        )
        return ctx

    monkeypatch.setattr(BrowserType, "launch_persistent_context", local)
    worker.process(tmp_path, row)
    status = q.rows()[0]["status"]
    assert status == ("SUBMITTED" if confirm else "SUBMISSION_UNKNOWN"), q.rows()[0][
        "note"
    ]
    assert (tmp_path / "confirmation-1.png").exists() == confirm
