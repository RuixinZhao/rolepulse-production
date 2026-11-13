from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel


T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    code: int
    message: str
    data: T
    request_id: str
    timestamp: datetime


class ResumeUploadData(BaseModel):
    resume_id: str
    filename: str
    original_filename: str
    content_type: str | None
    size_bytes: int
    sha256: str | None = None
    security_scan_status: str | None = None
    security_scan_details: dict | None = None
    status: str
    storage_policy: str = "private"
    talent_pool_visible: bool = False
    original_file_retained: bool = True
    created_at: datetime


class ResumeUploadResponse(ApiResponse[ResumeUploadData]):
    pass


class ProfileUpdateRequest(BaseModel):
    revision: int | None = None
    basic_info: dict | None = None
    education: list[dict] | None = None
    experience: list[dict] | None = None
    projects: list[dict] | None = None
    skills: list[dict] | None = None
    tools: list[str] | None = None
    certificates: list[dict] | None = None
    industries: list[str] | None = None


class ConfirmProfileRequest(BaseModel):
    confirmed: bool = True
