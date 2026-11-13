from pydantic import BaseModel, Field


class DatasetScope(BaseModel):
    industries: list[str] = Field(default_factory=list)
    regions: list[str] = Field(default_factory=list)
    include_emerging_roles: bool = True
    include_knowledge_graph: bool = True
    include_historical_benchmarks: bool = True


class CreateMatchRequest(BaseModel):
    resume_id: str
    job_id: str
    job_version_id: str | None = None
    target_level: str | None = "mid"
    industry: str | None = None
    region: str | None = None
    work_mode: str | None = None
    dataset_scope: DatasetScope = Field(default_factory=DatasetScope)


class RankMatchesRequest(BaseModel):
    """Request for the read-only Top-N matching projection."""

    resume_id: str
    target_level: str | None = "mid"
    industry: str | None = None
    region: str | None = None
    limit: int = Field(default=6, ge=1, le=20)
    dataset_scope: DatasetScope = Field(default_factory=DatasetScope)


class JdAnalyzeRequest(BaseModel):
    text: str = Field(min_length=10, max_length=50000)
    role_name: str | None = None
    industry: str | None = None


class CapabilityModelUpdateRequest(BaseModel):
    required_skills: list[dict] | None = None
    optional_skills: list[dict] | None = None
    industry: str | None = None
    version: str | None = None


class TalentReportRequest(BaseModel):
    job_id: str | None = None
    candidate_ids: list[str] = Field(default_factory=list)
