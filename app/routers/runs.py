import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.celery_app import celery_app
from app.config import settings
from app.db import get_session
from app.deps import require_merchant
from app.models import Asset, Output, Pipeline, PipelineRun, PipelineStepRun, User
from app.ratelimit import limiter
from app.schemas import CreateRunRequest, RunResponse, RunSummaryResponse, StepRunResponse


router = APIRouter(tags=["runs"])


STEP_DEFS: list[tuple[str, int]] = [
    ("REVERSE", 1),
    ("IMAGE", 2),
    ("VIDEO", 3),
]


@router.post("/pipelines/{pipeline_id}/runs")
@limiter.limit(settings.run_rate_limit)
async def create_run(
    request: Request,
    pipeline_id: str,
    body: CreateRunRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    pid = uuid.UUID(pipeline_id)
    pipeline = (
        await session.execute(select(Pipeline).where(Pipeline.id == pid).where(Pipeline.merchant_id == user.merchant_id))
    ).scalar_one_or_none()
    if pipeline is None:
        raise HTTPException(status_code=404, detail="pipeline_not_found")

    enabled_nodes = [n.upper() for n in body.enabled_nodes] if body.enabled_nodes else []
    reverse_enabled = bool(body.reverse_text or body.reverse_asset_id)
    image_enabled = bool(body.image_prompt)
    video_enabled = bool(body.video_prompt)
    if enabled_nodes:
        if "REVERSE" in enabled_nodes and not reverse_enabled:
            raise HTTPException(status_code=400, detail="reverse_missing_input")
        if "IMAGE" in enabled_nodes and not image_enabled:
            raise HTTPException(status_code=400, detail="image_missing_input")
        if "VIDEO" in enabled_nodes and not video_enabled:
            raise HTTPException(status_code=400, detail="video_missing_input")
    else:
        if reverse_enabled:
            enabled_nodes.append("REVERSE")
        if image_enabled:
            enabled_nodes.append("IMAGE")
        if video_enabled:
            enabled_nodes.append("VIDEO")
    if not enabled_nodes:
        raise HTTPException(status_code=400, detail="missing_nodes")

    asset_ids = []
    for aid in [body.reverse_asset_id, body.image_asset_id, body.video_asset_id]:
        if aid:
            asset_ids.append(uuid.UUID(aid))
    if asset_ids:
        assets = (
            await session.execute(
                select(Asset)
                .where(Asset.id.in_(asset_ids))
                .where(Asset.merchant_id == user.merchant_id)
            )
        ).scalars().all()
        if len(assets) != len(set(asset_ids)):
            raise HTTPException(status_code=400, detail="asset_not_owned")
        asset_map = {a.id: a for a in assets}
        if body.reverse_asset_id:
            ra = asset_map.get(uuid.UUID(body.reverse_asset_id))
            if not ra or not ra.kind.startswith("UPLOAD_REFERENCE"):
                raise HTTPException(status_code=400, detail="invalid_reverse_asset")
        if body.image_asset_id:
            ia = asset_map.get(uuid.UUID(body.image_asset_id))
            if not ia or not ia.kind.startswith("UPLOAD_REFERENCE"):
                raise HTTPException(status_code=400, detail="invalid_image_asset")
        if body.video_asset_id:
            va = asset_map.get(uuid.UUID(body.video_asset_id))
            if not va or not va.kind.startswith("UPLOAD_VIDEO"):
                raise HTTPException(status_code=400, detail="invalid_video_asset")

    run = PipelineRun(
        pipeline_id=pid,
        status="queued",
        progress_pct=0,
        input_snapshot={
            "merchant_id": str(user.merchant_id),
            "enabled_nodes": enabled_nodes,
            "reverse": {
                "text": body.reverse_text,
                "asset_id": body.reverse_asset_id,
                "model": body.reverse_model,
            },
            "image": {
                "prompt": body.image_prompt,
                "asset_id": body.image_asset_id,
                "model": body.image_model,
                "ratio": body.image_ratio,
            },
            "video": {
                "prompt": body.video_prompt,
                "asset_id": body.video_asset_id,
                "model": body.video_model,
                "duration_seconds": body.duration_seconds,
                "resolution": body.resolution,
                "fps": body.fps,
            },
        },
    )
    session.add(run)
    await session.flush()

    for (key, order) in STEP_DEFS:
        sr = PipelineStepRun(
            run_id=run.id,
            step_key=key,
            step_order=order,
            status="pending" if key in enabled_nodes else "skipped",
            input_snapshot=run.input_snapshot,
            output_refs=[],
        )
        session.add(sr)

    await session.commit()
    if not settings.disable_async_tasks:
        celery_app.send_task("workflow.run_workflow", args=[str(run.id)])
    return {"run_id": str(run.id), "status": "queued", "message": "素材已接收"}


@router.get("/runs/{run_id}", response_model=RunResponse)
async def get_run(
    run_id: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    rid = uuid.UUID(run_id)
    run = (
        await session.execute(select(PipelineRun).where(PipelineRun.id == rid))
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="not_found")

    pipeline = (
        await session.execute(select(Pipeline).where(Pipeline.id == run.pipeline_id))
    ).scalar_one()
    if pipeline.merchant_id != user.merchant_id:
        raise HTTPException(status_code=404, detail="not_found")

    steps = (
        await session.execute(
            select(PipelineStepRun)
            .where(PipelineStepRun.run_id == rid)
            .order_by(PipelineStepRun.step_order.asc())
        )
    ).scalars().all()
    outputs = (
        await session.execute(select(Output).where(Output.run_id == rid).order_by(Output.created_at.desc()))
    ).scalars().all()

    return RunResponse(
        id=str(run.id),
        status=run.status,
        progress_pct=run.progress_pct,
        error_message=run.error_message,
        created_at=run.created_at,
        updated_at=run.updated_at,
        steps=[
            StepRunResponse(
                id=str(s.id),
                step_key=s.step_key,
                step_order=s.step_order,
                status=s.status,
                input_snapshot=s.input_snapshot,
                output_refs=s.output_refs,
                error_message=s.error_message,
            )
            for s in steps
        ],
        outputs=[{"id": str(o.id), "kind": o.kind, "storage_path": o.storage_path} for o in outputs],
    )


@router.get("/pipelines/{pipeline_id}/runs", response_model=list[RunSummaryResponse])
async def list_runs(
    pipeline_id: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    pid = uuid.UUID(pipeline_id)
    pipeline = (
        await session.execute(select(Pipeline).where(Pipeline.id == pid).where(Pipeline.merchant_id == user.merchant_id))
    ).scalar_one_or_none()
    if pipeline is None:
        raise HTTPException(status_code=404, detail="pipeline_not_found")

    runs = (
        await session.execute(
            select(PipelineRun).where(PipelineRun.pipeline_id == pid).order_by(PipelineRun.created_at.desc()).limit(50)
        )
    ).scalars().all()
    return [
        RunSummaryResponse(
            id=str(r.id),
            status=r.status,
            progress_pct=r.progress_pct,
            error_message=r.error_message,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in runs
    ]


@router.post("/runs/{run_id}/steps/{step_key}/retry")
async def retry_step(
    run_id: str,
    step_key: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    rid = uuid.UUID(run_id)
    run = (
        await session.execute(select(PipelineRun).where(PipelineRun.id == rid))
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="not_found")
    pipeline = (
        await session.execute(select(Pipeline).where(Pipeline.id == run.pipeline_id))
    ).scalar_one()
    if pipeline.merchant_id != user.merchant_id:
        raise HTTPException(status_code=404, detail="not_found")

    step = (
        await session.execute(
            select(PipelineStepRun)
            .where(PipelineStepRun.run_id == rid)
            .where(PipelineStepRun.step_key == step_key)
        )
    ).scalar_one_or_none()
    if step is None:
        raise HTTPException(status_code=404, detail="step_not_found")
    if step.status != "failed":
        raise HTTPException(status_code=400, detail="step_not_failed")

    step.status = "pending"
    step.error_message = None
    step.output_refs = []
    step.started_at = None
    step.finished_at = None
    await session.commit()

    if not settings.disable_async_tasks:
        celery_app.send_task("workflow.run_node", args=[str(run.id), step_key])
    return {"queued": True}
