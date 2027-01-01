import asyncio
from pathlib import Path

from careerconnect.browser_engine import PhaseOneApplicationEngine
from careerconnect.models import CandidateProfile


PROFILE_DIRECTORY = Path.cwd() / "data" / "browser_profile"


async def main():
    resume = Path.cwd() / "tests" / "fixtures" / "sample_resume.pdf"
    candidate = CandidateProfile(
        full_name="Test Candidate",
        email="candidate@example.com",
        phone="+1-555-0100",
        location="Test City",
    )
    engine = PhaseOneApplicationEngine(PROFILE_DIRECTORY)
    result = await engine.prepare_application(
        "http://127.0.0.1:8000/test-form",
        candidate,
        resume,
        authorized_submit=False,
        headless=False,
    )
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
