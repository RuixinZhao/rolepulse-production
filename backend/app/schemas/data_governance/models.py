from typing import Any

from pydantic import BaseModel, Field


ExternalEvidenceSource = str


class IngestionTaskOptions(BaseModel):
    deduplicate: bool = True
    filter_soft_skills: bool = True
    normalize_skills: bool = True
    discover_emerging_roles: bool = True
    write_graph: bool = True
    use_llm_normalizer: bool = True
    persist_to_db: bool = True
    llm_concurrency: int = Field(default=20, ge=1, le=20)
    normalize_delay: float = Field(default=0.5, ge=0, le=60)
    timeout: int = Field(default=90, ge=5, le=600)
    max_retries: int = Field(default=2, ge=0, le=10)
    max_tokens: int = Field(default=6000, ge=512, le=32000)


class IngestionTaskCreateRequest(BaseModel):
    dataset_id: str = Field(min_length=1)
    options: IngestionTaskOptions = Field(default_factory=IngestionTaskOptions)


class LlmUpdateTaskCreateRequest(BaseModel):
    source: str | None = None
    sources: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    detail_urls: list[str] = Field(default_factory=list)
    detail_urls_file: str | None = None
    discover_from: list[str] = Field(default_factory=list)
    pages: int = Field(default=1, ge=1, le=20)
    page_size: int = Field(default=10, ge=1, le=100)
    crawl_limit: int = Field(default=30, ge=1, le=3000)
    per_source_limit: int = Field(default=10, ge=1, le=200)
    crawl_delay: float = Field(default=3.0, ge=0, le=60)
    crawl_jitter: float = Field(default=1.5, ge=0, le=30)
    user_agent: str | None = None
    strict_robots: bool = True
    enable_ocr: bool = False
    ocr_images: list[str] = Field(default_factory=list)
    ocr_image_dir: str | None = None
    ocr_screenshot_url: str | None = None
    raw_output_path: str | None = None
    normalized_output_path: str | None = None
    model: str = Field(default="xsparkx2", min_length=1)
    base_url: str = Field(default="https://maas-api.cn-huabei-1.xf-yun.com/v2", min_length=1)
    normalize_limit: int = Field(default=5, ge=0, le=3000)
    llm_concurrency: int = Field(default=20, ge=1, le=20)
    normalize_delay: float = Field(default=0.5, ge=0, le=60)
    timeout: int = Field(default=90, ge=5, le=600)
    max_retries: int = Field(default=2, ge=0, le=10)
    max_tokens: int = Field(default=6000, ge=512, le=32000)
    persist_to_db: bool = True


class ExternalEvidenceTaskCreateRequest(BaseModel):
    sources: list[ExternalEvidenceSource] = Field(min_length=1)
    keywords: list[str] = Field(default_factory=list)
    infoq_keywords: list[str] = Field(default_factory=list)
    github_queries: list[str] = Field(default_factory=list)
    github_token_env: str = Field(default="GITHUB_TOKEN", min_length=1, max_length=128)
    stackoverflow_queries: list[str] = Field(default_factory=list)
    cnblogs_keywords: list[str] = Field(default_factory=list)
    juejin_keywords: list[str] = Field(default_factory=list)
    total_limit: int = Field(default=100, ge=1, le=3000)
    limit_per_source: int = Field(default=30, ge=1, le=500)
    per_page: int = Field(default=10, ge=1, le=100)
    pages: int = Field(default=1, ge=1, le=20)
    delay: float = Field(default=3.0, ge=0, le=60)
    timeout: float = Field(default=30, ge=5, le=180)
    persist_to_db: bool = True
    use_llm_normalizer: bool = True
    llm_concurrency: int = Field(default=20, ge=1, le=20)


class RecordActionRequest(BaseModel):
    reason: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
