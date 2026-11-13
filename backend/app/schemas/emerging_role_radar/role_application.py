from pydantic import BaseModel, Field


class RoleApplicationCreate(BaseModel):
    role_name: str = Field(min_length=2, max_length=120)
    applicant_company: str = Field(min_length=2, max_length=160)
    applicant_name: str | None = Field(default=None, max_length=80)
    industry: str = Field(min_length=2, max_length=120)
    scenario: str = Field(min_length=2, max_length=2000)
    reason: str = Field(min_length=2, max_length=3000)
    responsibilities: list[str] = Field(min_length=1, max_length=50)
    tech_stacks: list[str] = Field(default_factory=list, max_length=50)
    skill_points: list[str] = Field(min_length=1, max_length=100)
    evidence_summary: str = Field(min_length=2, max_length=3000)
    evidence_count: int = Field(default=0, ge=0, le=9999)
    source_candidate_id: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")


class RoleApplicationReview(BaseModel):
    review_note: str | None = Field(default=None, max_length=2000)
