from fastapi import APIRouter

from app.api.v1.placeholders import api_response

router = APIRouter()


@router.get("/health")
async def health_check() -> dict:
    return api_response(
        {
            "status": "ok",
            "service": "jobgraph-kg-backend",
            "mode": "competition_demo",
        }
    )
