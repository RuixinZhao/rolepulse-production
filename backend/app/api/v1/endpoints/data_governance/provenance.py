from collections.abc import Iterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import require_roles
from app.api.v1.placeholders import api_error_response, api_response
from app.core.config import settings
from app.domain.auth.models import AuthUser
from app.repositories.data_governance.governance_storage import GovernanceStorageRepository
from app.repositories.data_governance.jd_library import JdEditConflict, JdLibraryRepository
from app.services.auth import ROLE_ADMIN
from app.services.data_governance.library_overview import get_library_overview
from app.services.data_governance.provenance import get_batch, get_batch_execution, get_batch_storage_receipt, list_batches

require_admin = require_roles(ROLE_ADMIN)
router = APIRouter(dependencies=[Depends(require_admin)])

LibraryStatus = Literal["active", "archived"]
FreshnessFilter = Literal["all", "fresh", "aging", "stale", "expired", "unknown", "invalid_time"]
RecordId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
JdEditField = Literal["title", "company", "city"]
JdEditText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class JdLibraryEdit(BaseModel):
    changes: dict[JdEditField, JdEditText] = Field(min_length=1, max_length=3)
    edit_version: AwareDatetime
    reason: JdEditText


class JdLibraryChange(BaseModel):
    record_ids: list[RecordId] = Field(min_length=1, max_length=100)
    status: LibraryStatus
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""

    @model_validator(mode="after")
    def validate_reason(self) -> "JdLibraryChange":
        if self.status == "archived" and not self.reason:
            raise ValueError("请填写下架原因")
        return self


def jd_library() -> Iterator[JdLibraryRepository]:
    storage = None
    try:
        storage = GovernanceStorageRepository(settings.governance_storage_database_url)
        if storage.engine.dialect.name != "postgresql":
            raise ValueError("JD library requires PostgreSQL")
        yield JdLibraryRepository(storage.engine)
    except (SQLAlchemyError, ImportError, ValueError) as error:
        raise HTTPException(
            status_code=503,
            detail=api_error_response("入库 JD 暂不可访问，请检查 PostgreSQL 连接及数据库迁移", 503001),
        ) from error
    finally:
        if storage is not None:
            storage.engine.dispose()


@router.get("/jds")
def list_library_jds(
    repository: Annotated[JdLibraryRepository, Depends(jd_library)],
    status: Literal["all", "active", "archived"] = "active",
    freshness: FreshnessFilter = "all",
    keyword: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1, le=1000000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    return api_response(repository.list_records(
        page=page, page_size=page_size, keyword=keyword.strip(), status=status, freshness=freshness,
    ))


@router.patch("/jds/status")
def update_library_jds(
    payload: JdLibraryChange,
    user: Annotated[AuthUser, Depends(require_admin)],
    repository: Annotated[JdLibraryRepository, Depends(jd_library)],
) -> dict[str, Any]:
    try:
        changed = repository.change_status(
            list(dict.fromkeys(payload.record_ids)), payload.status, payload.reason, user.id,
        )
    except KeyError as error:
        raise HTTPException(
            status_code=404,
            detail=api_error_response("部分入库 JD 已不存在，请刷新清单", 404001),
        ) from error
    return api_response({"changed_count": changed, "status": payload.status})


@router.patch("/jds/{record_id}")
def edit_library_jd(
    record_id: RecordId,
    payload: JdLibraryEdit,
    user: Annotated[AuthUser, Depends(require_admin)],
    repository: Annotated[JdLibraryRepository, Depends(jd_library)],
) -> dict[str, Any]:
    try:
        changed = repository.edit_record(
            record_id, payload.changes, payload.edit_version, payload.reason, user.id,
        )
    except KeyError as error:
        raise HTTPException(
            status_code=404,
            detail=api_error_response("入库 JD 已不存在，请刷新清单", 404001),
        ) from error
    except JdEditConflict as error:
        raise HTTPException(
            status_code=409,
            detail=api_error_response("这条 JD 已更新，请重新读取后再编辑", 409001),
        ) from error
    return api_response({"changed": changed})


@router.get("/overview")
def get_provenance_overview() -> dict[str, Any]:
    return api_response(get_library_overview())


@router.get("/batches")
def list_provenance_batches() -> dict[str, Any]:
    return api_response(list_batches())


@router.get("/batches/{task_id}")
def get_provenance_batch(task_id: str) -> dict[str, Any]:
    batch = get_batch(task_id)
    if batch is None:
        raise HTTPException(
            status_code=404,
            detail=api_error_response("治理批次未找到", 404001),
        )
    return api_response(batch)


@router.get("/batches/{task_id}/storage-receipt")
def get_provenance_storage_receipt(task_id: str) -> dict[str, Any]:
    receipt = get_batch_storage_receipt(task_id)
    if receipt is None:
        raise HTTPException(
            status_code=404,
            detail=api_error_response("治理批次未找到", 404001),
        )
    return api_response(receipt)


@router.get("/batches/{task_id}/execution")
def get_provenance_execution(task_id: str) -> dict[str, Any]:
    execution = get_batch_execution(task_id)
    if execution is None:
        raise HTTPException(
            status_code=404,
            detail=api_error_response("治理批次未找到", 404001),
        )
    return api_response(execution)
