"""Create an explicitly synthetic file for upload tests."""
from pathlib import Path

import pymupdf


def create(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        doc.new_page().insert_text((55, 75), "TEST ONLY - CareerConnect upload fixture")
        with path.open("xb") as output:
            output.write(doc.tobytes())


if __name__ == "__main__":
    target = Path("private/sample.pdf")
    if not target.exists():
        create(target)
