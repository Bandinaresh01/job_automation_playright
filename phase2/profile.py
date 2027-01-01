"""Candidate data and conservative suggestions from text-based PDFs."""

import re

import pymupdf
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    HttpUrl,
    TypeAdapter,
    ValidationError,
)


class Candidate(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, str_max_length=20000
    )
    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    achievements: str = ""
    education: str = ""
    technical_skills: str = ""
    projects: str = ""
    internships: str = ""
    employment_history: str = ""
    certifications: str = ""
    professional_urls: str = ""
    salary_expectations: str = ""
    notice_period: str = ""
    joining_availability: str = ""
    work_authorization: str = ""
    relocation_preferences: str = ""

    def verify(self):
        if not self.full_name or len(self.full_name) > 150:
            raise ValueError("Enter your full name.")
        try:
            TypeAdapter(EmailStr).validate_python(self.email)
        except ValidationError:
            raise ValueError("Enter a valid email address.") from None
        for line in self.professional_urls.splitlines():
            if line.strip():
                try:
                    url = TypeAdapter(HttpUrl).validate_python(line.strip())
                    if url.username or url.password:
                        raise ValueError
                except ValueError:
                    raise ValueError(
                        "Use one HTTP or HTTPS profile URL per line without credentials."
                    ) from None


SECTIONS = {
    "achievements": "achievements",
    "education": "education",
    "academic qualifications": "education",
    "skills": "technical_skills",
    "technical skills": "technical_skills",
    "projects": "projects",
    "personal projects": "projects",
    "internships": "internships",
    "internship experience": "internships",
    "experience": "employment_history",
    "work experience": "employment_history",
    "employment history": "employment_history",
    "professional experience": "employment_history",
    "certifications": "certifications",
    "certificates": "certifications",
}


def extract(data: bytes):
    if not data.startswith(b"%PDF-"):
        raise ValueError("Select a PDF.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or not 1 <= len(doc) <= 20:
                raise ValueError
            first = doc[0]
            links = [
                link["uri"]
                for link in first.get_links()
                if link.get("uri", "").startswith(("https://", "http://"))
                and link["from"].y0 < first.rect.height * 0.15
            ]
            text = "\n".join(page.get_text(sort=True) for page in doc).strip()
    except (RuntimeError, ValueError):
        raise ValueError("Use a readable, unlocked PDF of 1–20 pages.") from None
    if len(text) > 150000:
        raise ValueError("Too much extracted text.")
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    values = {}
    if (
        lines
        and re.fullmatch(r"[^\d@|:/]{2,100}", lines[0])
        and lines[0].lower()
        not in {"resume", "résumé", "cv", "curriculum vitae", *SECTIONS}
    ):
        values["full_name"] = lines[0]
    for key, pattern in (
        ("email", r"[\w.+-]+@[\w.-]+\.\w+"),
        ("phone", r"(?<!\w)\+?\d[ ()\d.-]{7,18}\d(?!\w)"),
        ("location", r"(?im)^location:[ \t]*(.+)$"),
    ):
        match = re.search(pattern, "\n".join(lines[:7]))
        if match:
            values[key] = match.group(1) if key == "location" else match.group()
    if not values.get("location"):
        for line in lines[:4]:
            if "|" in line and re.fullmatch(
                r"[A-Za-z .'-]+, *[A-Za-z .'-]+", line.split("|")[0].strip()
            ):
                values["location"] = line.split("|")[0].strip()
                break
    values["professional_urls"] = "\n".join(
        dict.fromkeys(links + re.findall(r"https?://[^\s|]+", text))
    )
    section = None
    for line in lines:
        heading, _, rest = line.partition(":")
        key = heading.strip().lower()
        if key in SECTIONS:
            section = SECTIONS[key]
            line = rest.strip()
        elif line.endswith(":") or key in {
            "summary",
            "languages",
            "interests",
            "awards",
            "achievements",
        }:
            section = None
        if section and line:
            values[section] = (values.get(section, "") + "\n" + line).strip()
    return text, Candidate(
        **{k: v if len(v) <= 20000 else "" for k, v in values.items()}
    )
