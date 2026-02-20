import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import require_admin
from app.models import WorkflowNodeConfig, WorkflowNodeLog, PipelineRun
from app.schemas import NodeConfigResponse, NodeConfigUpdateRequest, NodeLogResponse


router = APIRouter(tags=["workflow"], prefix="/workflow")


@router.get("/nodes", response_model=list[NodeConfigResponse])
async def list_node_configs(
    session: AsyncSession = Depends(get_session),
    user=Depends(require_admin),
):
    configs = (
        await session.execute(
            select(WorkflowNodeConfig).order_by(WorkflowNodeConfig.node_key.asc(), WorkflowNodeConfig.updated_at.desc())
        )
    ).scalars().all()
    return [
        NodeConfigResponse(
            id=str(c.id),
            node_key=c.node_key,
            provider=c.provider,
            api_base=c.api_base,
            model_params=c.model_params,
            queue_name=c.queue_name,
            enabled=c.enabled,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c in configs
    ]


@router.put("/nodes/{node_key}", response_model=NodeConfigResponse)
async def upsert_node_config(
    node_key: str,
    body: NodeConfigUpdateRequest,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_admin),
):
    existing = (
        await session.execute(
            select(WorkflowNodeConfig)
            .where(WorkflowNodeConfig.node_key == node_key)
            .order_by(WorkflowNodeConfig.updated_at.desc())
        )
    ).scalars().first()
    if existing:
        existing.provider = body.provider
        existing.api_base = body.api_base
        existing.api_key = body.api_key
        existing.model_params = body.model_params
        existing.queue_name = body.queue_name
        existing.enabled = body.enabled
        existing.updated_at = datetime.utcnow()
        config = existing
    else:
        config = WorkflowNodeConfig(
            node_key=node_key,
            provider=body.provider,
            api_base=body.api_base,
            api_key=body.api_key,
            model_params=body.model_params,
            queue_name=body.queue_name,
            enabled=body.enabled,
        )
        session.add(config)
    await session.commit()
    await session.refresh(config)
    return NodeConfigResponse(
        id=str(config.id),
        node_key=config.node_key,
        provider=config.provider,
        api_base=config.api_base,
        model_params=config.model_params,
        queue_name=config.queue_name,
        enabled=config.enabled,
        created_at=config.created_at,
        updated_at=config.updated_at,
    )


@router.get("/logs", response_model=list[NodeLogResponse])
async def list_node_logs(
    run_id: str,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_admin),
):
    rid = uuid.UUID(run_id)
    run = (await session.execute(select(PipelineRun).where(PipelineRun.id == rid))).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="run_not_found")
    logs = (
        await session.execute(
            select(WorkflowNodeLog).where(WorkflowNodeLog.run_id == rid).order_by(WorkflowNodeLog.created_at.desc())
        )
    ).scalars().all()
    return [
        NodeLogResponse(
            id=str(l.id),
            run_id=str(l.run_id),
            node_key=l.node_key,
            status=l.status,
            provider=l.provider,
            input_snapshot=l.input_snapshot,
            output_snapshot=l.output_snapshot,
            error_message=l.error_message,
            started_at=l.started_at,
            finished_at=l.finished_at,
            created_at=l.created_at,
        )
        for l in logs
    ]
