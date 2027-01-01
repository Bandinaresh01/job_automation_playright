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
