from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.api.v1.placeholders import api_response
from app.schemas.data_governance.models import ExternalEvidenceTaskCreateRequest
from app.services.evidence_audit.external_evidence import external_evidence_service


router = APIRouter()


@router.post("/tasks")
async def create_external_evidence_task(payload: ExternalEvidenceTaskCreateRequest) -> dict[str, Any]:
    try:
        return api_response(external_evidence_service.create_task(payload.model_dump()))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=api_response({"error": str(exc)}, message=str(exc), code=400301),
        ) from exc


@router.get("/tasks/{task_id}")
async def get_external_evidence_task(task_id: str) -> dict[str, Any]:
    try:
        return api_response(external_evidence_service.get_task(task_id))
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=api_response({"error": str(exc)}, message=str(exc), code=404301),
        ) from exc
