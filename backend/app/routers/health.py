from __future__ import annotations
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from app.database import check_db_connection

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check():
    db_ok = await check_db_connection()
    if db_ok:
        return JSONResponse(
            status_code=200,
            content={"status": "ok", "database": "reachable"},
        )
    return JSONResponse(
        status_code=503,
        content={"status": "degraded", "database": "unreachable"},
    )
