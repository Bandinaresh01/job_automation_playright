import asyncio
import pymupdf
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from careerconnect.browser_engine import PhaseOneApplicationEngine
from careerconnect.models import CandidateProfile


ROOT = Path(__file__).resolve().parents[1]
def get_free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def resume(tmp_path):
    path = tmp_path / "sample_resume.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((40, 70), "Synthetic upload test")
        pdf.save(path)
    return path


@pytest.fixture(scope="session")
def test_server():
    port = get_free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "careerconnect.test_app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    for _ in range(100):
        try:
            response = httpx.get(f"http://127.0.0.1:{port}/test-form", timeout=0.25)
            if response.status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.05)
    else:
        process.kill()
        raise RuntimeError("Could not start local test application")

    yield f"http://127.0.0.1:{port}/test-form"
    process.terminate()
    process.wait(timeout=10)


def test_phase1_review_mode_prepares_but_does_not_submit(test_server, resume, tmp_path):
    candidate = CandidateProfile(
        full_name="Test Candidate",
        email="candidate@example.com",
        phone="+1-555-0100",
        location="Test City",
    )
    engine = PhaseOneApplicationEngine(tmp_path / "browser")

    result = asyncio.run(engine.prepare_application(
        test_server,
        candidate,
        resume,
        authorized_submit=False,
        headless=True,
    ))

    assert result.status == "READY_TO_SUBMIT"
    assert result.confirmation_id is None
    assert set(result.filled_fields) == {"full-name", "email", "phone", "location", "resume"}
    assert result.uploaded_resume == "sample_resume.pdf"


def test_phase1_authorized_submit_verifies_confirmation(test_server, resume, tmp_path):
    candidate = CandidateProfile(
        full_name="Test Candidate",
        email="candidate@example.com",
        phone="+1-555-0100",
        location="Test City",
    )
    engine = PhaseOneApplicationEngine(tmp_path / "browser")

    result = asyncio.run(engine.prepare_application(
        test_server,
        candidate,
        resume,
        authorized_submit=True,
        headless=True,
    ))

    assert result.status == "SUBMITTED"
    assert result.confirmation_id == "CC-TEST-0001"
    assert "Application submitted" in result.confirmation_text


def test_verified_review(tmp_path, resume):
    from careerconnect.review import review
    from phase2.profile import Candidate
    from phase2.store import Store

    store = Store(tmp_path / "candidate.sqlite3")
    facts = Candidate(full_name="Example User", email="user@example.com")
    store.save(0, facts, upload={"pdf": resume.read_bytes(), "source": "Synthetic"})
    with pytest.raises(ValueError, match="Verify"):
        asyncio.run(review(tmp_path))
    store.save(1, facts, verified=True)
    with pytest.raises(ValueError, match="phone"):
        asyncio.run(review(tmp_path))
    facts.phone = "+1-555-0100"
    facts.location = "Test City"
    store.save(2, facts, verified=True)
    result = asyncio.run(review(tmp_path))
    assert result.status == "READY_TO_SUBMIT"
    assert result.url == "about:blank"
    assert result.confirmation_id is None
    assert result.uploaded_resume == "master.pdf"
    assert not list(tmp_path.rglob("master.pdf"))
