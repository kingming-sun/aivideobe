import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.deps import require_merchant
from app.models import Asset, User, WorkflowNodeConfig
from app.schemas import ReversePromptRequest, ReversePromptResponse
from app.services.minio_service import get_minio_client, presigned_get_url


router = APIRouter(tags=["prompts"], prefix="/prompts")


async def _resolve_asset_url(session: AsyncSession, asset_id: str, merchant_id: uuid.UUID) -> str:
    aid = uuid.UUID(asset_id)
    asset = (
        await session.execute(
            select(Asset).where(Asset.id == aid).where(Asset.merchant_id == merchant_id)
        )
    ).scalar_one_or_none()
    if asset is None:
        raise HTTPException(status_code=404, detail="asset_not_found")
    if settings.disable_minio:
        return f"minio-disabled://{asset_id}"
    mc = get_minio_client()
    return presigned_get_url(mc, asset.storage_path)


async def _get_config(session: AsyncSession, node_key: str) -> WorkflowNodeConfig:
    config = (
        await session.execute(
            select(WorkflowNodeConfig)
            .where(WorkflowNodeConfig.node_key == node_key)
            .order_by(WorkflowNodeConfig.updated_at.desc())
        )
    ).scalars().first()
    if config is None:
        raise HTTPException(status_code=400, detail="config_missing")
    return config


async def _call_provider(config: WorkflowNodeConfig, payload: dict) -> dict:
    if not config.enabled:
        raise HTTPException(status_code=400, detail="node_disabled")
    if config.api_base.startswith("mock://"):
        prompt = payload.get("text") or f"mock prompt for {payload.get('model_type')}"
        return {"prompt": prompt, "raw": {"mock": True, "input": payload}}
    timeout = float(config.model_params.get("timeout_seconds", 180))
    endpoint = config.model_params.get("endpoint", "/generate")
    url = f"{config.api_base.rstrip('/')}{endpoint}"
    headers = {"Content-Type": "application/json"}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, json=payload, headers=headers)
        if resp.status_code >= 400:
            raise HTTPException(status_code=400, detail=f"provider_error:{resp.status_code}")
        return resp.json()


@router.post("/reverse", response_model=ReversePromptResponse)
async def reverse_prompt(
    body: ReversePromptRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    node_key = "REVERSE"
    if body.model_type == "ai":
        if not body.text:
            raise HTTPException(status_code=400, detail="missing_text")
        payload = {"model_type": "ai", "text": body.text}
    elif body.model_type == "video":
        if not body.asset_id:
            raise HTTPException(status_code=400, detail="missing_asset_id")
        url = await _resolve_asset_url(session, body.asset_id, user.merchant_id)
        payload = {"model_type": "video", "video_url": url}
    else:
        if not body.asset_id:
            raise HTTPException(status_code=400, detail="missing_asset_id")
        url = await _resolve_asset_url(session, body.asset_id, user.merchant_id)
        payload = {"model_type": "image", "image_url": url}

    config = await _get_config(session, node_key)
    response = await _call_provider(config, payload)
    prompt = response.get("prompt") or response.get("text") or ""
    return ReversePromptResponse(model_type=body.model_type, prompt=prompt, raw=response)
