import re
import sqlite3

import pymupdf
import pytest
from fastapi.testclient import TestClient

from .profile import Candidate
from .server import create_app


def client(path):
    return TestClient(create_app(path), base_url="http://127.0.0.1")


def controls(c):
    html = c.get("/").text
    return dict(re.findall('name="(token|revision)" value="([^"]+)"', html))


def upload(c):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text(
            (40, 60),
            "Test User\nt@example.com\nSkills: Python\nProjects\n<script>bad</script>",
        )
        data = pdf.tobytes()
    result = c.post(
        "/import",
        data=controls(c),
        files={"pdf": ("resume.pdf", data), "tex": ("master.tex", b"original")},
    )
    assert result.status_code == 200
    assert ">Python</textarea>" in result.text and "<script>" not in result.text
    assert ">Test User</textarea>" in result.text
    assert ">t@example.com</textarea>" in result.text
    return data


def test_review_restart_and_reimport(tmp_path):
    c = client(tmp_path)
    original = upload(c)
    assert c.get("/verified").status_code == 409
    values = Candidate(
        full_name="Corrected Name", email="test@example.com"
    ).model_dump()
    assert c.post("/edit", data=controls(c) | values).status_code == 200
    assert c.get("/verified").status_code == 409
    approved = controls(c) | values | {"approve": "yes"}
    assert c.post("/edit", data=approved).status_code == 200
    assert c.post("/edit", data=approved).status_code == 409
    c = client(tmp_path)
    assert c.get("/verified").json() == {
        "full_name": "Corrected Name",
        "email": "test@example.com",
    }
    upload(c)
    assert c.get("/verified").status_code == 409
    with sqlite3.connect(tmp_path / "candidate.sqlite3") as db:
        assert db.execute("select pdf,template from masters where id=1").fetchone() == (
            original,
            b"original",
        )


@pytest.mark.parametrize(
    "field,value",
    [("email", "bad"), ("full_name", " "), ("professional_urls", "javascript:bad")],
)
def test_validation(tmp_path, field, value):
    c = client(tmp_path)
    upload(c)
    data = Candidate(full_name="Example", email="t@example.com").model_dump()
    data.update(controls(c))
    data.update({field: value, "approve": "yes"})
    assert c.post("/edit", data=data).status_code == 422
    assert c.get("/verified").status_code == 409


def test_upload_guards(tmp_path):
    c = client(tmp_path)
    assert c.get("/", headers={"host": "evil.example"}).status_code == 400
    assert c.post("/import", data={"token": "wrong"}).status_code == 403
    for file in [("wrong.pdf", b"%PDF-broken"), ("wrong.exe", b"bad")]:
        assert (
            c.post("/import", data=controls(c), files={"pdf": file}).status_code == 422
        )
    assert controls(c)["revision"] == "0"


def test_local_browser(tmp_path):
    import os
    import socket
    import threading
    import time

    import uvicorn
    from playwright.sync_api import sync_playwright

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(tmp_path), log_level="error"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with sync_playwright() as pw, pymupdf.open() as pdf:
                pdf.new_page().insert_text((40, 60), "Test User\nt@example.com")
                browser = pw.chromium.launch(executable_path=os.getenv("CC_CHROMIUM"))
                page = browser.new_page()
                page.set_default_timeout(5000)
                page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/")
                page.locator("[name=pdf]").set_input_files(
                    {
                        "name": "test.pdf",
                        "mimeType": "application/pdf",
                        "buffer": pdf.tobytes(),
                    }
                )
                page.get_by_text("Import for review").click()
                page.get_by_label("Full name").fill("Corrected User")
                page.get_by_role("checkbox").check()
                page.get_by_text("Save profile").click()
                page.get_by_text("Revision 2 · Verified").wait_for()
                assert page.get_by_label("Full name").input_value() == "Corrected User"
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)
