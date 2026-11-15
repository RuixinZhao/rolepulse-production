from typing import Any
from pydantic import BaseModel, StrictBool, Field

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse, FileResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_candidate_user
from app.api.v1.placeholders import api_error_response, api_response
from app.core.config import settings
from app.db.session import get_db
from app.domain.talent_profile.resume import Resume
from app.domain.auth.models import AuthUser
from app.integrations.storage.local_storage import LocalResumeStorage
from app.repositories.talent_profile.resume_repository import ResumeRepository
from app.schemas.talent_profile.resume import (
    ConfirmProfileRequest,
    ProfileUpdateRequest,
    ResumeUploadData,
    ResumeUploadResponse,
)
from app.services.talent_profile.profile_service import (
    ProfileService,
    ProfileServiceError,
    run_parse_task,
    serialize_profile,
)
from sqlalchemy import select
from app.domain.talent_profile.profile import ResumeProfile
from app.services.talent_profile.resume_privacy import skill_tags
from app.services.talent_profile.resume_service import ResumeService, ResumeUploadError

router = APIRouter()


@router.post("", response_model=ResumeUploadResponse, status_code=201)
async def upload_resume(
    file: UploadFile = File(...),
    storage_policy: str = Form("private"),
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    service = ResumeService(
        repository=ResumeRepository(session),
        storage=LocalResumeStorage(
            settings.resume_storage_dir, settings.max_resume_size_bytes
        ),
    )
    try:
        resume = await service.upload(file, current_user.id, storage_policy)
    except ResumeUploadError as error:
        return JSONResponse(
            status_code=error.http_status,
            content=api_error_response(
                message=error.message, code=error.code, details=error.details
            ),
        )

    data = ResumeUploadData(
        resume_id=resume.id,
        filename=resume.original_filename,
        original_filename=resume.original_filename,
        content_type=resume.content_type,
        size_bytes=resume.size_bytes,
        sha256=resume.sha256,
        security_scan_status=resume.security_scan_status,
        security_scan_details=resume.security_scan_details,
        status=resume.status,
        storage_policy=resume.storage_policy,
        talent_pool_visible=resume.talent_pool_visible,
        original_file_retained=resume.original_file_retained,
        created_at=resume.created_at,
    )
    return api_response(data.model_dump(mode="json"), message="Resume uploaded")


@router.get("")
async def list_resumes(
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    resumes = session.execute(select(Resume, ResumeProfile.skills)
                             .outerjoin(ResumeProfile, ResumeProfile.resume_id == Resume.id)
                             .where(Resume.owner_id == current_user.id).order_by(Resume.created_at.desc()))
    return api_response([{
        "resume_id": resume.id,
        "filename": resume.original_filename,
        "original_filename": resume.original_filename,
        "content_type": resume.content_type,
        "size_bytes": resume.size_bytes,
        "sha256": resume.sha256,
        "security_scan_status": resume.security_scan_status,
        "status": resume.status,
        "storage_policy": resume.storage_policy,
        "talent_pool_visible": resume.talent_pool_visible,
        "original_file_retained": resume.original_file_retained,
        "created_at": resume.created_at.isoformat(),
        "updated_at": resume.updated_at.isoformat(),
        "tags": skill_tags(skills),
    } for resume, skills in resumes])


def _service_error(error: ProfileServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=error.http_status,
        content=api_error_response(error.message, error.code),
    )


@router.post("/{resume_id}/parse", status_code=202)
async def parse_resume(
    resume_id: str,
    background_tasks: BackgroundTasks,
    reparse: bool = False,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    service = ProfileService(session, current_user.id)
    try:
        task = service.create_parse_task(resume_id, reparse=reparse)
    except ProfileServiceError as error:
        return _service_error(error)
    if task.status == "pending":
        background_tasks.add_task(run_parse_task, task.id)
    return api_response({
        "task_id": task.id,
        "resume_id": task.resume_id,
        "status": task.status,
        "stage": task.stage,
        "progress": task.progress,
        "created_at": task.created_at.isoformat(),
    }, message="Resume parse task created")


@router.post("/{resume_id}/parse/cancel")
async def cancel_resume_parse(
    resume_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        task = ProfileService(session, current_user.id).cancel_parse_task(resume_id)
    except ProfileServiceError as error:
        return _service_error(error)
    return api_response({
        "task_id": task.id,
        "resume_id": task.resume_id,
        "status": task.status,
        "stage": task.stage,
        "progress": task.progress,
        "message": task.message,
        "updated_at": task.updated_at.isoformat(),
    }, message="Resume parse task cancelled")


@router.get("/{resume_id}")
async def get_resume(
    resume_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    resume = ResumeRepository(session).get_for_owner(resume_id, current_user.id)
    if resume is None:
        return JSONResponse(status_code=404, content=api_error_response("Resume not found", 404101))
    return api_response({
        "resume_id": resume.id,
        "filename": resume.original_filename,
        "original_filename": resume.original_filename,
        "content_type": resume.content_type,
        "size_bytes": resume.size_bytes,
        "sha256": resume.sha256,
        "security_scan_status": resume.security_scan_status,
        "security_scan_details": resume.security_scan_details,
        "status": resume.status,
        "storage_policy": resume.storage_policy,
        "talent_pool_visible": resume.talent_pool_visible,
        "original_file_retained": resume.original_file_retained,
        "created_at": resume.created_at.isoformat(),
        "updated_at": resume.updated_at.isoformat(),
    })


@router.get("/{resume_id}/parse-status")
async def get_parse_status(
    resume_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        task = ProfileService(session, current_user.id).latest_task(resume_id)
    except ProfileServiceError as error:
        return _service_error(error)
    if task is None:
        return JSONResponse(status_code=404, content=api_error_response("Parse task not found", 404103))
    return api_response({
        "task_id": task.id, "resume_id": task.resume_id, "status": task.status,
        "stage": task.stage, "progress": task.progress, "message": task.message,
        "error": task.error, "created_at": task.created_at.isoformat(),
        "updated_at": task.updated_at.isoformat(),
    })


@router.get("/{resume_id}/profile")
async def get_resume_profile(
    resume_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        profile = ProfileService(session, current_user.id).get_profile(resume_id)
    except ProfileServiceError as error:
        return _service_error(error)
    return api_response(serialize_profile(profile))


class ClassifySegmentsRequest(BaseModel):
    block_ids: list[str] = Field(min_length=1, max_length=80)


@router.post("/{resume_id}/classify-segments")
def classify_segments(
    resume_id: str,
    payload: ClassifySegmentsRequest,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    from app.services.talent_profile.resume_blocks import ResumeTextBlock
    from app.services.talent_profile.resume_semantic_assistant import assist_unclassified

    try:
        profile = ProfileService(session, current_user.id).get_profile(resume_id)
    except ProfileServiceError as error:
        return _service_error(error)
    ignored = (profile.basic_info or {}).get("_dismissed_unclassified") or []
    targets = set(payload.block_ids).intersection(profile.unclassified_blocks or []).difference(ignored)
    blocks = tuple(
        ResumeTextBlock(block_id=row["block_id"], line=row["line"], text=row["text"])
        for row in profile.source_blocks or [] if row["block_id"] in targets
    )
    if not blocks:
        return api_response({})
    result = assist_unclassified(blocks, [block.block_id for block in blocks])
    if not result.response_received:
        return JSONResponse(status_code=503, content=api_error_response("语义归类暂不可用，请稍后再试", 503101))
    return api_response({key: row["category"] for key, row in result.classifications.items()
                         if row["category"] != "其他"})


@router.put("/{resume_id}/profile")
async def update_resume_profile(
    resume_id: str,
    payload: ProfileUpdateRequest,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        profile = ProfileService(session, current_user.id).update_profile(
            resume_id, payload.model_dump(exclude_none=True)
        )
    except ProfileServiceError as error:
        return _service_error(error)
    return api_response(serialize_profile(profile), message="Resume profile updated")


@router.post("/{resume_id}/confirm")
async def confirm_resume(
    resume_id: str,
    payload: ConfirmProfileRequest | None = None,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        profile = ProfileService(session, current_user.id).confirm(
            resume_id, payload.confirmed if payload else True
        )
    except ProfileServiceError as error:
        return _service_error(error)
    return api_response(serialize_profile(profile), message="Resume profile confirmed")


@router.delete("/{resume_id}")
async def delete_resume(
    resume_id: str,
    session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    try:
        stored_path = ProfileService(session, current_user.id).delete_resume(resume_id)
    except ProfileServiceError as error:
        return _service_error(error)
    LocalResumeStorage(settings.resume_storage_dir, settings.max_resume_size_bytes).delete(stored_path)
    return api_response({"resume_id": resume_id, "deleted": True}, message="Resume deleted")


class ResumeVisibilityRequest(BaseModel):
    talent_pool_visible: StrictBool


@router.put("/{resume_id}/visibility")
def set_resume_visibility(
    resume_id: str, payload: ResumeVisibilityRequest,
    session: Session = Depends(get_db), current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    from app.services.talent_profile.resume_privacy import resume_metadata, remove_from_reports
    resume = ResumeRepository(session).get_for_owner(resume_id, current_user.id)
    if resume is None:
        return JSONResponse(status_code=404, content=api_error_response("Resume not found", 404101))
    resume.talent_pool_visible = payload.talent_pool_visible
    resume.storage_policy = "talent_pool" if payload.talent_pool_visible else "private"
    if not payload.talent_pool_visible:
        remove_from_reports(session, resume_id)
    session.commit()
    session.refresh(resume)
    return api_response(resume_metadata(resume))


@router.get("/{resume_id}/file")
def download_resume(
    resume_id: str, session: Session = Depends(get_db),
    current_user: AuthUser = Depends(get_candidate_user),
) -> Any:
    from app.services.talent_profile.resume_privacy import original_file
    resume = ResumeRepository(session).get_for_owner(resume_id, current_user.id)
    if resume is None:
        return JSONResponse(status_code=404, content=api_error_response("Resume not found", 404101))
    try:
        path = original_file(resume)
    except ProfileServiceError as error:
        return _service_error(error)
    return FileResponse(path, filename=resume.original_filename, media_type="application/octet-stream",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
