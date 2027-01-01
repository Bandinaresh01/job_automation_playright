from pydantic import BaseModel, EmailStr, Field


class CandidateProfile(BaseModel):
    """Approved candidate facts used by the form engine."""

    full_name: str = Field(min_length=1)
    email: EmailStr
    phone: str = Field(min_length=1)
    location: str = Field(min_length=1)


class FillResult(BaseModel):
    status: str
    url: str
    filled_fields: list[str]
    uploaded_resume: str | None = None
    confirmation_id: str | None = None
    confirmation_text: str | None = None
