import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import require_merchant
from app.models import Asset, Output, Pipeline, PipelineRun, PipelineStepRun, User
from app.schemas import PipelineCreateRequest, PipelineResponse
from app.services.minio_service import get_minio_client, remove_object


router = APIRouter(tags=["pipelines"], prefix="/pipelines")


@router.get("", response_model=list[PipelineResponse])
async def list_pipelines(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    pipelines = (
        await session.execute(
            select(Pipeline)
            .where(Pipeline.merchant_id == user.merchant_id)
            .order_by(Pipeline.created_at.desc())
        )
    ).scalars().all()
    return [
        PipelineResponse(id=str(p.id), name=p.name, category=p.category, created_at=p.created_at)
        for p in pipelines
    ]


@router.post("", response_model=PipelineResponse)
async def create_pipeline(
    body: PipelineCreateRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    p = Pipeline(merchant_id=user.merchant_id, name=body.name, category=body.category)
    session.add(p)
    await session.commit()
    await session.refresh(p)
    return PipelineResponse(id=str(p.id), name=p.name, category=p.category, created_at=p.created_at)


@router.get("/{pipeline_id}", response_model=PipelineResponse)
async def get_pipeline(
    pipeline_id: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    pid = uuid.UUID(pipeline_id)
    p = (
        await session.execute(select(Pipeline).where(Pipeline.id == pid).where(Pipeline.merchant_id == user.merchant_id))
    ).scalar_one_or_none()
    if p is None:
        raise HTTPException(status_code=404, detail="not_found")
    return PipelineResponse(id=str(p.id), name=p.name, category=p.category, created_at=p.created_at)


@router.delete("/{pipeline_id}")
async def delete_pipeline(
    pipeline_id: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    pid = uuid.UUID(pipeline_id)
    pipeline = (
        await session.execute(select(Pipeline).where(Pipeline.id == pid).where(Pipeline.merchant_id == user.merchant_id))
    ).scalar_one_or_none()
    if pipeline is None:
        raise HTTPException(status_code=404, detail="not_found")

    runs = (await session.execute(select(PipelineRun).where(PipelineRun.pipeline_id == pid))).scalars().all()
    run_ids = [r.id for r in runs]
    assets = (
        await session.execute(select(Asset).where(Asset.pipeline_id == pid).where(Asset.merchant_id == user.merchant_id))
    ).scalars().all()
    outputs = (await session.execute(select(Output).where(Output.run_id.in_(run_ids)))).scalars().all() if run_ids else []

    await session.execute(delete(PipelineStepRun).where(PipelineStepRun.run_id.in_(run_ids)))
    await session.execute(delete(PipelineRun).where(PipelineRun.id.in_(run_ids)))
    await session.execute(delete(Asset).where(Asset.id.in_([a.id for a in assets])))
    await session.execute(delete(Output).where(Output.id.in_([o.id for o in outputs])))
    await session.execute(delete(Pipeline).where(Pipeline.id == pid))
    await session.commit()

    mc = get_minio_client()
    for a in assets:
        remove_object(mc, a.storage_path)
    for o in outputs:
        remove_object(mc, o.storage_path)

    return {"deleted": True}
