"""Interactive login for explicitly allowed portals. Never fills or submits a form."""

import os

from filelock import FileLock
from playwright.sync_api import sync_playwright

from phase2.server import default_directory

from .jobs import Job, Queue
from .worker import rules


def main():
    root = default_directory()
    q = Queue(root)
    job = Job.model_validate_json(
        q.rows(
            "select payload from jobs where id=?", (int(input("Local job number: ")),)
        )[0]["payload"]
    )
    if rules(root).get(job.url, {}).get("open") is not True:
        raise SystemExit("Review and allow this URL first.")
    with FileLock(str(root / "worker.lock"), timeout=1), sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(root / "browser"),
            headless=False,
            executable_path=os.getenv("CC_CHROMIUM"),
        )
        try:
            page = ctx.new_page()
            page.goto(job.url)
            input(
                "Complete login manually, then press Enter here. Do not submit an application."
            )
        finally:
            ctx.close()


if __name__ == "__main__":
    main()
