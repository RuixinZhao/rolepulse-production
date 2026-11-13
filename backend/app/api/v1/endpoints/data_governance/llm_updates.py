from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.api.v1.placeholders import api_response
from app.schemas.data_governance.models import LlmUpdateTaskCreateRequest
from app.services.data_governance.data_collection.service import llm_update_service

router = APIRouter()


@router.post("/tasks")
async def create_llm_update_task(payload: LlmUpdateTaskCreateRequest) -> dict[str, Any]:
    try:
        data = llm_update_service.create_task(payload.dict())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=api_response(data={"error": str(exc)}, message=str(exc), code=400201),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=api_response(
                data={"error": str(exc)},
                message=f"Failed to create LLM update task: {exc}",
                code=500201,
            ),
        ) from exc
    return api_response(data)


@router.get("/tasks/{task_id}")
async def get_llm_update_task(task_id: str) -> dict[str, Any]:
    try:
        data = llm_update_service.get_task(task_id)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=api_response(data={"error": str(exc)}, message=str(exc), code=404201),
        ) from exc
    return api_response(data)
