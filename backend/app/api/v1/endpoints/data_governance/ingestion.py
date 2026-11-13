from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.api.v1.placeholders import api_response
from app.schemas.data_governance.models import IngestionTaskCreateRequest
from app.services.data_governance.service import data_governance_service

router = APIRouter()


@router.post("/datasets/upload")
async def upload_dataset(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await file.read()
    try:
        data = await data_governance_service.upload_dataset(
            filename=file.filename or "dataset.txt",
            content=content,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=api_response(data={"error": str(exc)}, message=str(exc), code=400102),
        ) from exc
    return api_response(data)


@router.post("/ingestion/tasks")
async def create_ingestion_task(payload: IngestionTaskCreateRequest) -> dict[str, Any]:
    try:
        data = data_governance_service.create_ingestion_task(
            dataset_id=payload.dataset_id,
            options=payload.options.dict(),
        )
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=api_response(data={"error": str(exc)}, message=str(exc), code=400101),
        ) from exc
    return api_response(data)
