from fastapi.testclient import TestClient
from test_jobs import sample

from careerconnect.dashboard import create
from careerconnect.jobs import workbook


def test_dashboard(tmp_path):
    with TestClient(create(tmp_path), base_url="http://localhost") as c:
        assert c.get("/dashboard").status_code == 200
        assert c.post("/api/start", json={}).status_code == 403
        assert (
            c.post(
                "/api/import",
                headers={"x-careerconnect": "local"},
                content=workbook([sample()]),
            ).json()["added"]
            == 1
        )
        assert c.get("/state").json()["jobs"][0]["job_id"] == "1"
        assert c.get("/excel/export").content.startswith(b"PK")


def test_ui(tmp_path):
    import os
    import socket
    import threading
    import time

    import uvicorn
    from playwright.sync_api import sync_playwright
    from test_jobs import setup_job

    store, q, row, job = setup_job(tmp_path)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create(tmp_path), log_level="error"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv("CC_CHROMIUM"))
                page = browser.new_page()
                page.set_default_timeout(16000)
                page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/dashboard")
                page.get_by_text("Python Developer", exact=True).wait_for()
                page.get_by_role("button", name="Resume", exact=True).click()
                page.locator("button span").filter(has_text="manual review").wait_for()
                page.get_by_text("Python Developer", exact=True).click()
                page.get_by_text("Preview PDF").wait_for()
                page.get_by_text("Close", exact=True).click()
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                browser.close()
        finally:
            server.should_exit = True
            thread.join(8)
