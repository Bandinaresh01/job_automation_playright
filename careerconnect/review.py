"""Run only the bundled form offline with verified details."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from phase2.server import default_directory
from phase2.store import Store
from .browser_engine import PhaseOneApplicationEngine
from .models import CandidateProfile


async def review(directory, *, headless=True):
    candidate, pdf = Store(directory / "candidate.sqlite3").review_material()
    if not candidate.phone or not candidate.location:
        raise ValueError("Add phone and location, then verify again.")
    contact = CandidateProfile(**candidate.model_dump(include=set(CandidateProfile.model_fields)))
    with TemporaryDirectory(dir=directory) as temp:
        resume = Path(temp) / "master.pdf"
        resume.write_bytes(pdf)
        engine = PhaseOneApplicationEngine(Path(temp) / "browser")
        return await engine.prepare_application(
            "about:blank", contact, resume, offline_review=True,
            authorized_submit=False, headless=headless
        )


if __name__ == "__main__":
    try:
        print(asyncio.run(review(default_directory(), headless=False)).status)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
