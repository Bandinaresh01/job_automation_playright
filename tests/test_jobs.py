from concurrent.futures import ThreadPoolExecutor

from careerconnect.jobs import Queue, tracker, workbook


def sample(i=1):
    return dict(
        company="A Co",
        title="Python Developer",
        description="Required: Python and SQL",
        url=f"https://example.org/jobs/{i}",
        job_id=str(i),
    )


def test_queue(tmp_path):
    q = Queue(tmp_path)
    assert q.add(tracker(workbook([sample(i) for i in range(50)])))["added"] == 50
    assert (
        q.add(
            [
                dict(sample(), company="A.Co", url="https://example.org/foo"),
                dict(sample(99), url=sample()["url"] + "?utm_x=a"),
            ]
        )["duplicates"]
        == 2
    )
    assert q.add([{}])["invalid_rows"] == [2]
    q.command("start")
    with ThreadPoolExecutor(4) as pool:
        assert len(set(pool.map(lambda _: q.claim()["id"], range(50)))) == 50
    q.update(1, "SUBMITTING")
    q.recover()
    q.command("retry")
    assert not q.claim()
    assert (
        q.rows("select status from jobs where id=1")[0]["status"]
        == "SUBMISSION_UNKNOWN"
    )
    q.command("resume")
    assert q.claim()["id"] == 2


def setup_job(tmp_path):
    from careerconnect.jobs import Job
    from phase2.profile import Candidate
    from phase2.store import Store

    store = Store(tmp_path / "candidate.sqlite3")
    c = Candidate(
        full_name="Test Person",
        email="test@example.com",
        technical_skills="Rust, Python",
        projects="Built A&B",
        phone="1234567890",
        location="City",
    )
    store.save(0, c, True, dict(pdf=b"original", source="test"))
    q = Queue(tmp_path)
    q.add([sample()])
    q.command("start")
    return store, q, q.claim(), Job(**sample())


def test_generate(tmp_path):
    import pymupdf

    from careerconnect.resume import generate

    path, _, _ = generate(*setup_job(tmp_path))
    with pymupdf.open(path) as doc:
        text = doc[0].get_text()
        assert len(doc) == 1 and "Python, Rust" in text and "SQL" not in text


def test_overflow(tmp_path):
    import pytest

    from careerconnect.resume import generate

    store, q, row, job = setup_job(tmp_path)
    c = store.verified_candidate()
    c.projects = "Project description\n" * 180
    store.save(1, c, True)
    with pytest.raises(ValueError):
        generate(store, q, row, job)
    assert not q.rows("select * from resumes")


def test_local_batch(tmp_path):
    from careerconnect.worker import process

    store, q, row, job = setup_job(tmp_path)
    q.add([sample(i) for i in range(2, 51)])
    for target in [5, 10, 50]:
        while len(q.rows("select * from resumes")) < target:
            assert row
            process(tmp_path, row)
            assert (
                q.rows("select status from jobs where id=?", (row["id"],))[0]["status"]
                == "MANUAL_REVIEW"
            )
            row = q.claim()
    assert not row


def test_history(tmp_path):
    q = Queue(tmp_path)
    q.add(
        [sample(), dict(sample(), status="Applied"), dict(sample(2), status="unknown")]
    )
    q.command("start")
    assert not q.claim()
    assert {j["status"] for j in q.rows()} == {"ALREADY_APPLIED", "SUBMISSION_UNKNOWN"}


def test_tracker_aliases_and_diagnostics(tmp_path):
    from openpyxl import Workbook
    from io import BytesIO

    book = Workbook()
    sheet = book.active
    sheet.append(["Weekly tracker"])
    sheet.append(
        ["Company Name", "Job Role", "Req ID", "Apply Link", "Job Description (JD)"]
    )
    for i in range(52):
        sheet.append(["Example", "Developer", i, "Apply", "Python"])
        sheet.cell(i + 3, 4).hyperlink = f"https://example.org/jobs/{i}"
        sheet.cell(i + 3, 3).number_format = "000"
    sheet.append(["Example", "Developer", None, "Apply", None])
    out = BytesIO()
    book.save(out)
    rows = tracker(out.getvalue())
    assert rows[0]["job_id"] == "000"
    result = Queue(tmp_path).add(rows)
    assert result["added"] == 52
    assert result["issues"] == {"Missing or invalid job_id, description": [55]}


def test_compact_layout(tmp_path, monkeypatch):
    import hashlib
    import pymupdf
    from careerconnect import resume

    store, q, row, job = setup_job(tmp_path)
    c = store.verified_candidate()
    c.achievements = "• Verified achievement"
    c.professional_urls = "https://example.org/profile"
    source = resume.COMPACT + "\nTemplate-only claim\\input{not_allowed}"
    monkeypatch.setattr(
        resume, "COMPACT_SIGNATURE", hashlib.sha256(resume.COMPACT.encode()).hexdigest()
    )
    store.save(
        1, c, True, dict(pdf=b"original", source="text", template=source.encode())
    )
    path, _, _ = resume.generate(store, q, row, job)
    with pymupdf.open(path) as doc:
        assert len(doc) == 1
        assert "Verified achievement" in doc[0].get_text()
        assert "Template-only" not in doc[0].get_text()


def test_lead_review(tmp_path):
    from io import BytesIO
    from openpyxl import Workbook
    import pytest

    book = Workbook()
    sheet = book.active
    sheet.append(["Tracker"])
    sheet.append(["Notes"])
    sheet.append(
        [
            "#",
            "Job Title",
            "Company",
            "City",
            "Link Token (from Claude Tab)",
            "Notes / Matching Skills",
            "Status",
        ]
    )
    sheet.append(
        [
            1,
            "Developer",
            "Example",
            "City",
            "https://example.org/1",
            "Python",
            "Not Applied",
        ]
    )
    sheet.append(
        [
            2,
            "Developer",
            "Example",
            "City",
            "https://example.org/2",
            "Python",
            "Applied",
        ]
    )
    out = BytesIO()
    book.save(out)
    q = Queue(tmp_path)
    data = tracker(out.getvalue())
    assert q.add(data)["leads"] == 2
    assert q.add(data)["duplicates"] == 2
    q.command("start")
    assert not q.claim()
    verified = dict(sample(), checked="on")
    with pytest.raises(ValueError):
        q.complete(1, verified)
    q.command("pause")
    with pytest.raises(ValueError):
        q.complete(2, verified)
    q.complete(1, verified)
    assert len(q.rows()) == 1
    assert q.add(data)["duplicates"] == 2
    assert len(q.rows("select * from leads where job is null")) == 1
