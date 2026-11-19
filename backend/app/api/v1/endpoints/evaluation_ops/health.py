from fastapi import APIRouter

from app.api.v1.placeholders import api_response
from app.core.config import settings
from app.integrations.llm.providers import configured_generation_provider, configured_resume_provider

router = APIRouter()


@router.get("/health")
async def health_check() -> dict:
    return api_response(
        {
            "status": "ok",
            "service": "jobgraph-kg-backend",
            "mode": "competition_demo",
            "active_model_provider": configured_generation_provider(settings),
            "resume_model_provider": configured_resume_provider(settings),
        }
    )
