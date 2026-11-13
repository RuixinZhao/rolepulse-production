from fastapi import APIRouter

from app.api.v1.placeholders import not_implemented

router = APIRouter()


@router.post("")
async def create_evaluation(payload: dict) -> None:
    not_implemented("evaluations", "create")


@router.get("")
async def list_evaluations() -> None:
    not_implemented("evaluations", "list")


@router.get("/{evaluation_id}")
async def get_evaluation(evaluation_id: str) -> None:
    not_implemented("evaluations", "detail")


@router.get("/{evaluation_id}/metrics")
async def get_evaluation_metrics(evaluation_id: str) -> None:
    not_implemented("evaluations", "metrics")


@router.get("/{evaluation_id}/errors")
async def get_evaluation_errors(evaluation_id: str) -> None:
    not_implemented("evaluations", "errors")


@router.post("/{evaluation_id}/export")
async def export_evaluation(evaluation_id: str) -> None:
    not_implemented("evaluations", "export")
