from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy.ext.asyncio import AsyncConnection

from app.config import settings
from app.db import engine
from app.models import Base
from app.ratelimit import limiter
from app.routers import admin, assets, auth, pipelines, prompts, runs, ws, workflow, workflow_functions
from app.seed import seed_admin_user, seed_category_templates, seed_node_configs
from app.services.minio_service import ensure_bucket, get_minio_client

def _rate_limit_handler(request, exc):
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=429, content={"detail": "rate_limited"})


app = FastAPI(title=settings.app_name)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_handler)


app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(pipelines.router, prefix="/api")
app.include_router(runs.router, prefix="/api")
app.include_router(assets.router, prefix="/api")
app.include_router(prompts.router, prefix="/api")
app.include_router(workflow.router, prefix="/api")
app.include_router(workflow_functions.router, prefix="/api")
app.include_router(ws.router)


@app.on_event("startup")
async def startup() -> None:
    async with engine.begin() as conn:  # type: AsyncConnection
        await conn.run_sync(Base.metadata.create_all)

    if not settings.disable_minio:
        mc = get_minio_client()
        ensure_bucket(mc)

    from app.db import SessionLocal

    async with SessionLocal() as session:
        await seed_category_templates(session)
        await seed_admin_user(session, settings.bootstrap_admin_email, settings.bootstrap_admin_password)
        await seed_node_configs(session)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
