"""Phase 1. All browser requests are handled in this process."""
import argparse
import os
from email import policy
from email.parser import BytesParser
from pathlib import Path
from uuid import uuid4

import pymupdf
from playwright.sync_api import Error, sync_playwright

URL = "https://careerconnect.invalid/"
CONTACT = {"name": "Test Candidate", "email": "candidate@example.invalid"}


def read_pdf(path):
    if path.suffix.lower() != ".pdf" or not path.is_file():
        raise ValueError("Choose an existing PDF")
    with path.open("rb") as source:
        data = source.read(10_000_001)
    if len(data) > 10_000_000 or not data.startswith(b"%PDF-"):
        raise ValueError("Expected PDF up to 10 MB")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or not doc.page_count:
                raise ValueError
            doc.load_page(0)
    except (RuntimeError, ValueError) as exc:
        raise ValueError("Cannot read PDF") from exc
    return data


def matches(request, pdf):
    header = request.headers.get("content-type", "")
    message = BytesParser(policy=policy.default).parsebytes(
        f"Content-Type: {header}\r\n\r\n".encode() + (request.post_data_buffer or b"")
    )
    parts = list(message.iter_parts())
    fields = {p.get_param("name", header="content-disposition"): p for p in parts}
    expected = {key: value.encode() for key, value in CONTACT.items()}
    expected["resume"] = pdf
    return (len(parts) == 3 and fields.keys() == expected.keys()
            and fields["resume"].get_content_type() == "application/pdf"
            and all(fields[k].get_payload(decode=True) == v for k, v in expected.items()))


class TestPortal:
    def __init__(self, pdf):
        self.pdf = pdf
        self.receipt = None
        self.approved = False

    def handle(self, route):
        req = route.request
        if req.url == URL and req.method == "GET":
            route.fulfill(path=Path(__file__).with_name("form.html"))
        elif (req.url == URL + "receipt" and req.method == "POST"
              and self.approved and not self.receipt and matches(req, self.pdf)):
            self.receipt = uuid4().hex
            route.fulfill(content_type="text/html", body=self.confirmation())
        else:
            route.fulfill(status=403, body="Rejected")

    def confirmation(self):
        return f'<main>Test application received <code>{self.receipt}</code></main>'


def run(path, approve, *, headless=False):
    pdf = read_pdf(path)
    portal = TestPortal(pdf)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=headless, executable_path=os.getenv("CC_CHROMIUM"))
        try:
            context = browser.new_context(service_workers="block")
            context.route("**/*", portal.handle)
            page = context.new_page()
            page.set_default_timeout(6000)
            page.goto(URL)
            page.get_by_label("Full name").fill(CONTACT["name"])
            page.get_by_label("Email").fill(CONTACT["email"])
            page.get_by_label("Resume PDF").set_input_files(
                {"name": path.name, "mimeType": "application/pdf", "buffer": pdf})
            if not page.locator("form").evaluate("form => form.reportValidity()"):
                return "MANUAL_REVIEW"
            if not approve():
                return "READY_TO_SUBMIT"
            portal.approved = True
            try:
                button = page.get_by_role("button", name="Submit test application")
                button.evaluate("b => b.disabled = false")
                button.click()
                page.wait_for_url(URL + "receipt")
                if portal.receipt and page.locator("code").all_text_contents() == [portal.receipt]:
                    return "TEST_CONFIRMED " + portal.receipt
            except Error:
                pass
            return "SUBMISSION_UNKNOWN"
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("resume", type=Path)
    args = parser.parse_args()
    try:
        result = run(args.resume, lambda: input("Local test only. Type APPLY to confirm: ") == "APPLY")
    except (ValueError, OSError, Error, EOFError):
        parser.exit(1, "Check the local PDF, Chromium installation and terminal.\n")
    print(result)
    if result in {"SUBMISSION_UNKNOWN", "MANUAL_REVIEW"}:
        raise SystemExit(2)
