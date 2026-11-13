from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status


def api_response(data: Any, message: str = "success", code: int = 0) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "data": data,
        "request_id": f"req_{uuid4().hex[:12]}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def api_error_response(
    message: str, code: int, details: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "details": details or {},
        "request_id": f"req_{uuid4().hex[:12]}",
    }


def not_implemented(module: str, endpoint: str) -> None:
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=api_response(
            data={"module": module, "endpoint": endpoint},
            message=f"{module}.{endpoint} is reserved but not implemented yet",
            code=501000,
        ),
    )
