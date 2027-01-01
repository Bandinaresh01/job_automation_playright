import asyncio
import shutil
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
FIXTURE_RESUME = ROOT / "tests" / "fixtures" / "sample_resume.pdf"


def get_free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def ensure_pdf_fixture():
    existing_resume = Path.home() / "Documents" / "onedrive" / "Documents" / "naresh_resume.pdf"
    if existing_resume.is_file():
        shutil.copy2(existing_resume, FIXTURE_RESUME)
        return

    existing_resume = Path.home() / "Documents" / "naresh_resume.pdf"
    if existing_resume.is_file():
        shutil.copy2(existing_resume, FIXTURE_RESUME)
        return

    # Minimal valid PDF used only for upload mechanics when no existing resume is present.
    FIXTURE_RESUME.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE_RESUME.write_bytes(
        b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n"
        b"xref\n0 4\n0000000000 65535 f \ntrailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n0\n%%EOF\n"
    )


@pytest.fixture(scope="session")
def test_server():
    ensure_pdf_fixture()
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


def test_phase1_review_mode_prepares_but_does_not_submit(test_server):
    candidate = CandidateProfile(
        full_name="Test Candidate",
        email="candidate@example.com",
        phone="+1-555-0100",
        location="Test City",
    )
    engine = PhaseOneApplicationEngine(ROOT / "data" / "browser_profile")

    result = asyncio.run(engine.prepare_application(
        test_server,
        candidate,
        FIXTURE_RESUME,
        authorized_submit=False,
        headless=True,
    ))

    assert result.status == "READY_TO_SUBMIT"
    assert result.confirmation_id is None
    assert set(result.filled_fields) == {"full-name", "email", "phone", "location", "resume"}
    assert result.uploaded_resume == "sample_resume.pdf"


def test_phase1_authorized_submit_verifies_confirmation(test_server):
    candidate = CandidateProfile(
        full_name="Test Candidate",
        email="candidate@example.com",
        phone="+1-555-0100",
        location="Test City",
    )
    engine = PhaseOneApplicationEngine(ROOT / "data" / "browser_profile")

    result = asyncio.run(engine.prepare_application(
        test_server,
        candidate,
        FIXTURE_RESUME,
        authorized_submit=True,
        headless=True,
    ))

    assert result.status == "SUBMITTED"
    assert result.confirmation_id == "CC-TEST-0001"
    assert "Application submitted" in result.confirmation_text
