from fastapi import APIRouter

from app.api.v1.placeholders import not_implemented

router = APIRouter()


@router.get("/agents")
async def get_agents() -> None:
    not_implemented("system", "agents")


@router.get("/services")
async def get_services() -> None:
    not_implemented("system", "services")


@router.get("/metrics")
async def get_metrics() -> None:
    not_implemented("system", "metrics")


@router.get("/logs")
async def get_logs() -> None:
    not_implemented("system", "logs")
