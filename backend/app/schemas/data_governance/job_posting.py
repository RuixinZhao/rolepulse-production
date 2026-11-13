"""Validated contract for the job crawlers from commit c682aba."""

from __future__ import annotations

from datetime import datetime

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class ScrapedJobPosting(BaseModel):
    """One raw job posting emitted by the historical crawler implementation.

    The canonical field names match ``c682aba:app/utils/schemas.py``. A small
    set of aliases is accepted so the storage boundary remains compatible with
    later crawler renames. Unknown fields are preserved in ``model_extra`` and
    included in the immutable evidence payload instead of being discarded.
    """

    model_config = ConfigDict(
        extra="allow",
        populate_by_name=True,
    )

    jd_id: str = Field(
        validation_alias=AliasChoices("jd_id", "id", "source_id"),
    )
    title: str = Field(
        validation_alias=AliasChoices("title", "job_title", "position_name"),
    )
    company: str = Field(
        validation_alias=AliasChoices("company", "company_name", "employer"),
    )
    source: str | None = Field(
        default=None,
        validation_alias=AliasChoices("source", "source_platform", "platform"),
    )
    city: str | None = Field(
        default=None,
        validation_alias=AliasChoices("city", "location", "work_location"),
    )
    salary: str | None = Field(
        default=None,
        validation_alias=AliasChoices("salary", "salary_range"),
    )
    publish_date: datetime | None = Field(
        default=None,
        validation_alias=AliasChoices("publish_date", "published_at", "posted_at"),
    )
    description: str = Field(
        validation_alias=AliasChoices("description", "content"),
    )
    raw_text: str | None = Field(
        default=None,
        validation_alias="raw_text",
    )
    url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("url", "source_url", "link"),
    )
