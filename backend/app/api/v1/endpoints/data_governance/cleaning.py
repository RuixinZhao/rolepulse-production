from typing import Any

from fastapi import APIRouter, HTTPException, Query, status

from app.api.v1.placeholders import api_response
from app.schemas.data_governance.models import RecordActionRequest
from app.services.data_governance.service import data_governance_service
from app.services.llm_insights.cleaning_report_analyzer import (
    CleaningReportInsightService,
)

router = APIRouter()


# Module-level singleton; cached insights are stored in-memory for the lifetime
# of the FastAPI process so repeated lookups within 10 minutes don't re-bill
# the LLM endpoint.
_insight_service = CleaningReportInsightService()


@router.get("/reports/{report_id}")
async def get_cleaning_report(report_id: str) -> dict[str, Any]:
    try:
        data = data_governance_service.get_report(report_id)
    except KeyError as exc:
        raise _not_found(exc)
    return api_response(data)


@router.get("/reports/{report_id}/insight")
async def get_cleaning_report_insight(
    report_id: str,
    refresh: bool = Query(default=False, description="force a fresh LLM call"),
) -> dict[str, Any]:
    try:
        report = data_governance_service.get_report(report_id)
    except KeyError as exc:
        raise _not_found(exc)
    insight = await _insight_service.generate(report, force_refresh=refresh)
    return api_response(insight)


@router.get("/duplicates")
async def list_duplicates(
    report_id: str | None = Query(default=None),
    dataset_id: str | None = Query(default=None),
    duplicate_type: str | None = Query(default=None),
    min_similarity: float | None = Query(default=None, ge=0, le=1),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    data = data_governance_service.list_duplicates(
        report_id=report_id,
        dataset_id=dataset_id,
        duplicate_type=duplicate_type,
        min_similarity=min_similarity,
        page=page,
        page_size=page_size,
    )
    return api_response(data)


@router.get("/duplicate-detection/stages")
async def get_duplicate_detection_stages() -> dict[str, Any]:
    return api_response(data_governance_service.duplicate_detection_stages())


@router.get("/global-duplicate-governance/plan")
async def get_global_duplicate_governance_plan() -> dict[str, Any]:
    return api_response(data_governance_service.global_duplicate_governance_plan())


@router.get("/duplicates/{group_id}")
async def get_duplicate_group(group_id: str) -> dict[str, Any]:
    try:
        data = data_governance_service.get_duplicate_group(group_id)
    except KeyError as exc:
        raise _not_found(exc)
    return api_response(data)


@router.post("/records/{record_id}/restore")
async def restore_record(record_id: str) -> dict[str, Any]:
    try:
        data = data_governance_service.restore_record(record_id)
    except KeyError as exc:
        raise _not_found(exc)
    return api_response(data)


@router.post("/records/{record_id}/discard")
async def discard_record(
    record_id: str,
    payload: RecordActionRequest | None = None,
) -> dict[str, Any]:
    try:
        data = data_governance_service.discard_record(
            record_id,
            reason=payload.reason if payload else None,
        )
    except KeyError as exc:
        raise _not_found(exc)
    return api_response(data)


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=api_response(data={"error": str(exc)}, message=str(exc), code=404001),
    )
