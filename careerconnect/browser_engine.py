import os
from pathlib import Path

from playwright.async_api import async_playwright

from .models import CandidateProfile, FillResult


class PhaseOneApplicationEngine:
    """Phase 1 deterministic engine for a local test application form."""

    def __init__(self, profile_directory: Path):
        self.profile_directory = profile_directory

    async def prepare_application(
        self,
        application_url: str,
        candidate: CandidateProfile,
        resume_path: Path,
        *,
        authorized_submit: bool = False,
        headless: bool = True,
        offline_review: bool = False,
    ) -> FillResult:
        if offline_review and authorized_submit:
            raise ValueError("Offline profile review cannot submit")
        if not resume_path.is_file():
            raise FileNotFoundError(f"Resume not found: {resume_path}")

        self.profile_directory.mkdir(parents=True, exist_ok=True)

        async with async_playwright() as playwright:
            context = await playwright.chromium.launch_persistent_context(
                str(self.profile_directory),
                headless=headless,
                accept_downloads=True,
                executable_path=os.getenv("CC_CHROMIUM"),
                service_workers="block",
                offline=offline_review,
            )
            page = context.pages[0] if context.pages else await context.new_page()

            if offline_review:
                from .test_app import test_form
                await page.set_content(await test_form())
                await page.locator("#submit-button").evaluate("b => b.disabled = true")
            else:
                await page.goto(application_url, wait_until="networkidle")

            await page.locator("#full-name").fill(candidate.full_name)
            await page.locator("#email").fill(str(candidate.email))
            await page.locator("#phone").fill(candidate.phone)
            await page.locator("#location").fill(candidate.location)
            await page.locator("#resume").set_input_files(str(resume_path.resolve()))

            filled_fields = ["full-name", "email", "phone", "location", "resume"]

            if authorized_submit:
                await page.locator("#submit-button").click()
                await page.locator("#confirmation").wait_for(state="visible")
                confirmation_id = await page.locator("#confirmation-id").inner_text()
                confirmation_text = await page.locator("#confirmation").inner_text()
                status = (
                    "SUBMITTED" if confirmation_id.strip() and "Application submitted" in confirmation_text
                    else "SUBMISSION_UNKNOWN"
                )
            else:
                confirmation_id = None
                confirmation_text = None
                status = "READY_TO_SUBMIT"

            result = FillResult(
                status=status,
                url=page.url,
                filled_fields=filled_fields,
                uploaded_resume=resume_path.name,
                confirmation_id=confirmation_id,
                confirmation_text=confirmation_text,
            )
            await context.close()
            return result
