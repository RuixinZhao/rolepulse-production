from datetime import date

from pydantic import BaseModel, Field


class CreatePathPlanRequest(BaseModel):
    resume_id: str
    job_id: str
    job_version_id: str | None = None
    plan_weeks: int = Field(default=8, ge=4, le=12)
    hours_per_week: int = Field(default=12, ge=4, le=30)
    difficulty_preference: str = "balanced"
    course_type_preference: str = "mixed"
    cost_preference: str = "low"
    industry: str | None = None
    accept_projects: bool = True
    plan_goal: str = "close_gap"
    start_date: date | None = None


class SimulateSkillRequest(BaseModel):
    skill: str | None = None
    skill_id: str | None = None


class LearningGuideRequest(BaseModel):
    skill_id: str | None = None
    skill: str | None = None


class RecalculatePathPlanRequest(BaseModel):
    plan_weeks: int | None = Field(default=None, ge=4, le=12)
    hours_per_week: int | None = Field(default=None, ge=4, le=30)
    difficulty_preference: str | None = None
    course_type_preference: str | None = None
    cost_preference: str | None = None
    accept_projects: bool | None = None
    plan_goal: str | None = None
    start_date: date | None = None
