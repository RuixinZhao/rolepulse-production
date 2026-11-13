import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from app.api.v1.placeholders import api_response
from app.services.data_governance.service import data_governance_service

router = APIRouter()


@router.get("")
async def list_tasks(
    type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    data = data_governance_service.list_tasks(
        task_type=type,
        status=status,
        page=page,
        page_size=page_size,
    )
    return api_response(data)


@router.get("/{task_id}")
async def get_task(task_id: str) -> dict[str, Any]:
    try:
        data = data_governance_service.get_task(task_id)
    except KeyError as exc:
        raise _not_found(exc)
    return api_response(data)


@router.get("/{task_id}/events")
async def get_task_events(task_id: str) -> StreamingResponse:
    try:
        events = data_governance_service.task_events(task_id)
    except KeyError as exc:
        raise _not_found(exc)

    async def event_stream():
        for item in events:
            yield f"event: {item['event']}\n"
            yield f"data: {json.dumps(item['data'], ensure_ascii=False)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/{task_id}/logs")
async def get_task_logs(
    task_id: str,
    level: str | None = Query(default=None),
) -> dict[str, Any]:
    try:
        data = data_governance_service.task_logs(task_id, level=level)
    except KeyError as exc:
        raise _not_found(exc)
    return api_response(data)


@router.post("/{task_id}/cancel")
async def cancel_task(task_id: str) -> dict[str, Any]:
    try:
        data = data_governance_service.cancel_task(task_id)
    except KeyError as exc:
        raise _not_found(exc)
    return api_response(data)


@router.post("/{task_id}/retry")
async def retry_task(task_id: str) -> dict[str, Any]:
    try:
        data = data_governance_service.retry_task(task_id)
    except KeyError as exc:
        raise _not_found(exc)
    return api_response(data)


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=api_response(data={"error": str(exc)}, message=str(exc), code=404001),
    )
