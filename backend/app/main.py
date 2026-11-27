from __future__ import annotations
import logging
import traceback
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.config import settings
from app.routers import auth, health, pos

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("mcaffeine_po")

app = FastAPI(
    title="PEP Brands PO Automation API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url=None,
)


@app.middleware("http")
async def catch_exceptions_middleware(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as exc:
        logger.error(
            "Unhandled exception on %s %s: %s\n%s",
            request.method,
            request.url.path,
            str(exc),
            traceback.format_exc(),
        )
        return JSONResponse(
            status_code=500,
            content={"detail": f"Server error ({type(exc).__name__}): {str(exc)}"},
        )


clean_frontend = settings.FRONTEND_URL.strip().rstrip("/")
allowed_origins = list({clean_frontend, "http://localhost:3000"})

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"^https://22-je-0918-m-caffeine-fde.*\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {"service": "PEP Brands PO Automation API", "status": "running"}


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(pos.router)
