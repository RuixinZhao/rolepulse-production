from typing import Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.api.v1.placeholders import api_error_response, api_response
from app.core.config import settings
from app.domain.auth.models import AuthUser
from app.db.session import SessionLocal, get_db
from app.services.auth import AuthError
from app.services.emerging_role_radar.prototype_definition import PrototypeDefinitionService
from app.services.auth import ROLE_ADMIN, ROLE_HR
from app.services.emerging_role_radar.prototype_radar import (
    PrototypeDiscoveryTasks,
    read_prototype_report,
    trend_keyword_suggestions,
)


router = APIRouter()


def _sync_definitions(report: dict[str, Any]) -> None:
    with SessionLocal() as session:
        PrototypeDefinitionService(session).synchronize(report)


prototype_tasks = PrototypeDiscoveryTasks(settings, report_callback=_sync_definitions)


class PrototypeDiscoveryRequest(BaseModel):
    evidence_task_id: str | None = Field(default=None, max_length=100)


DefinitionField = Literal["role_name", "summary", "core_responsibilities", "required_skills", "preferred_skills", "industry_scenarios"]


class PrototypeDefinitionUpdate(BaseModel):
    expected_version: int = Field(ge=0)
    role_name: str = Field(min_length=1, max_length=120)
    summary: str = Field(default="", max_length=2000)
    core_responsibilities: list[str] = Field(default_factory=list, max_length=50)
    required_skills: list[str] = Field(default_factory=list, max_length=50)
    preferred_skills: list[str] = Field(default_factory=list, max_length=50)
    industry_scenarios: list[str] = Field(default_factory=list, max_length=50)
    reset_fields: list[DefinitionField] = Field(default_factory=list)

    @field_validator("role_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("岗位名称不能为空")
        return value

    @field_validator("core_responsibilities", "required_skills", "preferred_skills", "industry_scenarios")
    @classmethod
    def clean_list(cls, values: list[str]) -> list[str]:
        result = []
        seen = set()
        for value in values:
            value = value.strip()
            if not value:
                continue
            if len(value) > 500:
                raise ValueError("每条内容不能超过 500 字")
            key = value.casefold()
            if key not in seen:
                result.append(value)
                seen.add(key)
        return result

    @model_validator(mode="after")
    def validate_skills(self):
        required = [] if "required_skills" in self.reset_fields else self.required_skills
        preferred = [] if "preferred_skills" in self.reset_fields else self.preferred_skills
        if {value.casefold() for value in required} & {value.casefold() for value in preferred}:
            raise ValueError("同一技能不能同时设为必备和加分")
        return self


@router.get("")
async def list_role_prototypes(
    _user: AuthUser = Depends(require_roles(ROLE_HR, ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    report = read_prototype_report(settings.role_prototype_output_path)
    return api_response(PrototypeDefinitionService(session).enrich(report))


@router.get("/keyword-suggestions")
async def get_role_prototype_keyword_suggestions(
    _user: AuthUser = Depends(require_roles(ROLE_HR, ROLE_ADMIN)),
) -> dict[str, Any]:
    return api_response(trend_keyword_suggestions(settings))


@router.post("/discovery-tasks", status_code=202)
async def create_role_prototype_discovery_task(
    payload: PrototypeDiscoveryRequest,
    _user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
) -> dict[str, Any]:
    return api_response(
        prototype_tasks.create(payload.evidence_task_id),
        message="岗位雏形发现任务已创建",
    )


@router.get("/discovery-tasks/{task_id}")
async def get_role_prototype_discovery_task(
    task_id: str,
    _user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> Any:
    try:
        task = prototype_tasks.get(task_id)
        if task.get("result") is not None:
            task["result"] = PrototypeDefinitionService(session).enrich(task["result"])
        return api_response(task)
    except KeyError:
        return JSONResponse(
            status_code=404,
            content=api_error_response("岗位雏形发现任务不存在", 404341),
        )


@router.get("/definitions/archive")
def list_archived_prototype_definitions(
    _user: AuthUser = Depends(require_roles(ROLE_HR, ROLE_ADMIN)), session: Session = Depends(get_db),
) -> dict[str, Any]:
    report = read_prototype_report(settings.role_prototype_output_path)
    return api_response(PrototypeDefinitionService(session).archived(report))


@router.put("/{prototype_id}/definition")
def update_prototype_definition(
    prototype_id: str, payload: PrototypeDefinitionUpdate,
    user: AuthUser = Depends(require_roles(ROLE_ADMIN)), session: Session = Depends(get_db),
) -> dict[str, Any]:
    report = read_prototype_report(settings.role_prototype_output_path)
    values = payload.model_dump(exclude={"expected_version", "reset_fields"})
    try:
        result = PrototypeDefinitionService(session).save(
            report, prototype_id, values, payload.expected_version, user, payload.reset_fields,
        )
    except IntegrityError as error:
        session.rollback()
        raise AuthError("岗位定义已被其他人修改，请刷新后重试", 409341, 409) from error
    return api_response(result, message="岗位定义已保存")


@router.get("/{prototype_id}/definition-history")
def get_prototype_definition_history(
    prototype_id: str, _user: AuthUser = Depends(require_roles(ROLE_HR, ROLE_ADMIN)),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    report = read_prototype_report(settings.role_prototype_output_path)
    item = next((entry for entry in report.get("items", []) if entry.get("id") == prototype_id), None)
    if item is None and prototype_id.startswith("prototype_def_"):
        from app.domain.emerging_role_radar.prototype_models import PrototypeDefinition
        record = session.get(PrototypeDefinition, prototype_id)
        if record is not None:
            item = {"id": record.id}
    if item is None:
        raise AuthError("岗位雏形已更新或不存在，请刷新列表", 404341, 404)
    return api_response(PrototypeDefinitionService(session).history(report, item))


@router.post("/discovery-tasks/{task_id}/cancel")
async def cancel_role_prototype_discovery_task(
    task_id: str,
    _user: AuthUser = Depends(require_roles(ROLE_ADMIN)),
) -> Any:
    try:
        return api_response(prototype_tasks.cancel(task_id))
    except KeyError:
        return JSONResponse(status_code=404, content=api_error_response("岗位雏形发现任务不存在", 404341))
