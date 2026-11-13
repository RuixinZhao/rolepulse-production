from fastapi import APIRouter

from app.api.v1.placeholders import not_implemented

router = APIRouter()


@router.get("/evidences/{evidence_id}")
async def get_evidence(evidence_id: str) -> None:
    not_implemented("evidences", "detail")


@router.get("/relations/{relation_id}/evidences")
async def get_relation_evidences(relation_id: str) -> None:
    not_implemented("evidences", "relations.evidences")


@router.post("/relations/{relation_id}/approve")
async def approve_relation(relation_id: str) -> None:
    not_implemented("evidences", "relations.approve")


@router.post("/relations/{relation_id}/reject")
async def reject_relation(relation_id: str) -> None:
    not_implemented("evidences", "relations.reject")


@router.post("/relations/{relation_id}/request-evidence")
async def request_relation_evidence(relation_id: str) -> None:
    not_implemented("evidences", "relations.request-evidence")
