import asyncio
import hashlib
import json
import uuid
from datetime import datetime
from typing import Any, Optional

import httpx
from celery import group, chord
from sqlalchemy import select, update

from app.celery_app import celery_app
from app.config import settings
from app.db import SessionLocal
from app.models import (
    Asset,
    Output,
    PipelineRun,
    PipelineStepRun,
    WorkflowNodeCache,
    WorkflowNodeConfig,
    WorkflowNodeLog,
)
from app.services.progress import publish_progress


NODE_DEFS: list[tuple[str, int]] = [
    ("REVERSE", 1),
    ("IMAGE", 2),
    ("VIDEO", 3),
]


def _hash_payload(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def _get_run(run_id: uuid.UUID) -> PipelineRun:
    async with SessionLocal() as session:
        return (await session.execute(select(PipelineRun).where(PipelineRun.id == run_id))).scalar_one()


async def _get_step(run_id: uuid.UUID, node_key: str) -> PipelineStepRun:
    async with SessionLocal() as session:
        return (
            await session.execute(
                select(PipelineStepRun).where(PipelineStepRun.run_id == run_id).where(PipelineStepRun.step_key == node_key)
            )
        ).scalar_one()


async def _set_step_status(step_id: uuid.UUID, status: str, error_message: Optional[str] = None):
    values: dict[str, Any] = {"status": status, "error_message": error_message}
    if status == "running":
        values["started_at"] = datetime.utcnow()
    if status in ("succeeded", "failed"):
        values["finished_at"] = datetime.utcnow()

    async with SessionLocal() as session:
        await session.execute(update(PipelineStepRun).where(PipelineStepRun.id == step_id).values(**values))
        await session.commit()


async def _set_run_status(run_id: uuid.UUID, status: str, progress_pct: int, error_message: Optional[str]):
    async with SessionLocal() as session:
        await session.execute(
            update(PipelineRun)
            .where(PipelineRun.id == run_id)
            .values(status=status, progress_pct=progress_pct, error_message=error_message, updated_at=datetime.utcnow())
        )
        await session.commit()


async def _update_step_output(step_id: uuid.UUID, output_refs: list):
    async with SessionLocal() as session:
        await session.execute(update(PipelineStepRun).where(PipelineStepRun.id == step_id).values(output_refs=output_refs))
        await session.commit()


async def _create_log(
    run_id: uuid.UUID,
    node_key: str,
    status: str,
    provider: Optional[str],
    input_snapshot: dict,
    output_snapshot: dict,
    error_message: Optional[str],
    started_at: Optional[datetime],
    finished_at: Optional[datetime],
):
    async with SessionLocal() as session:
        log = WorkflowNodeLog(
            run_id=run_id,
            node_key=node_key,
            status=status,
            provider=provider,
            input_snapshot=input_snapshot,
            output_snapshot=output_snapshot,
            error_message=error_message,
            started_at=started_at,
            finished_at=finished_at,
        )
        session.add(log)
        await session.commit()


async def _get_node_config(node_key: str) -> WorkflowNodeConfig:
    async with SessionLocal() as session:
        config = (
            await session.execute(
                select(WorkflowNodeConfig)
                .where(WorkflowNodeConfig.node_key == node_key)
                .order_by(WorkflowNodeConfig.updated_at.desc())
            )
        ).scalars().first()
        if config is None:
            raise ValueError("node_config_missing")
        return config


async def _get_queue_name(node_key: str) -> Optional[str]:
    config = await _get_node_config(node_key)
    return config.queue_name


async def _get_cached_output(node_key: str, input_hash: str) -> Optional[list]:
    async with SessionLocal() as session:
        cached = (
            await session.execute(
                select(WorkflowNodeCache)
                .where(WorkflowNodeCache.node_key == node_key)
                .where(WorkflowNodeCache.input_hash == input_hash)
            )
        ).scalars().first()
        if cached is None:
            return None
        return cached.output_refs


async def _set_cached_output(node_key: str, input_hash: str, output_refs: list):
    async with SessionLocal() as session:
        cached = WorkflowNodeCache(node_key=node_key, input_hash=input_hash, output_refs=output_refs)
        session.add(cached)
        await session.commit()


async def _calc_progress(run_id: uuid.UUID) -> int:
    async with SessionLocal() as session:
        steps = (
            await session.execute(
                select(PipelineStepRun).where(PipelineStepRun.run_id == run_id)
            )
        ).scalars().all()
    total = len(steps)
    if total == 0:
        return 0
    done = len([s for s in steps if s.status in ("succeeded", "skipped")])
    return int(done / total * 100)


async def _resolve_asset_url(asset_id: str, merchant_id: uuid.UUID) -> str:
    aid = uuid.UUID(asset_id)
    async with SessionLocal() as session:
        asset = (
            await session.execute(
                select(Asset).where(Asset.id == aid).where(Asset.merchant_id == merchant_id)
            )
        ).scalar_one()
    from app.services.minio_service import get_minio_client, presigned_get_url

    mc = get_minio_client()
    return presigned_get_url(mc, asset.storage_path)


async def _call_provider(config: WorkflowNodeConfig, payload: dict) -> dict:
    if not config.enabled:
        raise ValueError("node_disabled")
    timeout = float(config.model_params.get("timeout_seconds", 180))
    endpoint = config.model_params.get("endpoint", "/generate")
    url = f"{config.api_base.rstrip('/')}{endpoint}"
    headers = {"Content-Type": "application/json"}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, json=payload, headers=headers)
        if resp.status_code >= 400:
            raise ValueError(f"provider_error:{resp.status_code}")
        data = resp.json()
        return data


async def _build_payload(run: PipelineRun, node_key: str) -> dict:
    data = dict(run.input_snapshot or {})
    data["node_key"] = node_key
    merchant_id = data.get("merchant_id")
    reverse = data.get("reverse") or {}
    image = data.get("image") or {}
    video = data.get("video") or {}
    if node_key == "REVERSE":
        payload = {"model_type": "reverse", **reverse}
        if reverse.get("asset_id"):
            payload["asset_url"] = await _resolve_asset_url(reverse["asset_id"], uuid.UUID(merchant_id))
        return payload
    if node_key == "IMAGE":
        payload = {"model_type": "image", **image}
        if image.get("asset_id"):
            payload["image_url"] = await _resolve_asset_url(image["asset_id"], uuid.UUID(merchant_id))
        return payload
    payload = {"model_type": "video", **video}
    if video.get("asset_id"):
        payload["video_url"] = await _resolve_asset_url(video["asset_id"], uuid.UUID(merchant_id))
    return payload


async def _set_output_for_final(run_id: uuid.UUID, output_url: str):
    async with SessionLocal() as session:
        output = Output(run_id=run_id, kind="FINAL_VIDEO", storage_path=output_url)
        session.add(output)
        await session.commit()


def _run_node_sync(run_id: str, node_key: str):
    asyncio.run(_run_node_async(uuid.UUID(run_id), node_key))


async def _run_node_async(run_id: uuid.UUID, node_key: str):
    run = await _get_run(run_id)
    step = await _get_step(run_id, node_key)
    await _set_step_status(step.id, "running")
    await _set_run_status(run_id, "running", run.progress_pct, None)
    publish_progress(str(run_id), {"event": "step_running", "step": node_key})

    config = await _get_node_config(node_key)
    input_snapshot = await _build_payload(run, node_key)
    input_hash = _hash_payload({"node_key": node_key, "input": input_snapshot, "config": config.model_params})
    cached = await _get_cached_output(node_key, input_hash)
    started_at = datetime.utcnow()
    if cached is not None:
        await _update_step_output(step.id, cached)
        await _set_step_status(step.id, "succeeded")
        progress = await _calc_progress(run_id)
        status = "succeeded" if progress == 100 else "running"
        await _set_run_status(run_id, status, progress, None)
        publish_progress(str(run_id), {"event": "step_cached", "step": node_key, "progress_pct": progress})
        await _create_log(
            run_id,
            node_key,
            "cached",
            config.provider,
            input_snapshot,
            {"output_refs": cached},
            None,
            started_at,
            datetime.utcnow(),
        )
        return

    try:
        response = await _call_provider(config, input_snapshot)
        output_refs = response.get("output_refs") or []
        if node_key == "REVERSE":
            prompt = response.get("prompt") or response.get("text") or ""
            output_refs = [{"kind": "REVERSE_PROMPT", "text": prompt, "data": response}]
        if node_key == "IMAGE":
            if "images" in response:
                output_refs = [{"kind": "IMAGE", "url": u} for u in response["images"]]
            elif response.get("image_url"):
                output_refs = [{"kind": "IMAGE", "url": response["image_url"]}]
        if node_key == "VIDEO":
            output_url = response.get("video_url")
            if output_url:
                output_refs = [{"kind": "VIDEO", "url": output_url}]
                await _set_output_for_final(run_id, output_url)
            elif response.get("videos"):
                output_refs = [{"kind": "VIDEO", "url": u} for u in response["videos"]]

        await _update_step_output(step.id, output_refs)
        await _set_step_status(step.id, "succeeded")
        await _set_cached_output(node_key, input_hash, output_refs)
        progress = await _calc_progress(run_id)
        status = "succeeded" if progress == 100 else "running"
        await _set_run_status(run_id, status, progress, None)
        publish_progress(str(run_id), {"event": "step_succeeded", "step": node_key, "progress_pct": progress})
        await _create_log(
            run_id,
            node_key,
            "succeeded",
            config.provider,
            input_snapshot,
            {"output_refs": output_refs},
            None,
            started_at,
            datetime.utcnow(),
        )
    except Exception as exc:
        await _set_step_status(step.id, "failed", str(exc))
        await _set_run_status(run_id, "failed", run.progress_pct, str(exc))
        publish_progress(str(run_id), {"event": "step_failed", "step": node_key, "error": str(exc), "progress_pct": run.progress_pct})
        await _create_log(
            run_id,
            node_key,
            "failed",
            config.provider if "config" in locals() else None,
            input_snapshot,
            {},
            str(exc),
            started_at,
            datetime.utcnow(),
        )
        raise


@celery_app.task(bind=True, max_retries=3)
def run_node(self, run_id: str, node_key: str):
    try:
        _run_node_sync(run_id, node_key)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=5)


@celery_app.task
def run_workflow(run_id: str):
    run = asyncio.run(_get_run(uuid.UUID(run_id)))
    enabled_nodes = list((run.input_snapshot or {}).get("enabled_nodes") or [])
    if not enabled_nodes:
        enabled_nodes = ["REVERSE", "IMAGE", "VIDEO"]
    if settings.disable_async_tasks or settings.celery_task_always_eager:
        for node in enabled_nodes:
            run_node(run_id, node)
        return
    queue_r = asyncio.run(_get_queue_name("REVERSE"))
    queue_i = asyncio.run(_get_queue_name("IMAGE"))
    queue_v = asyncio.run(_get_queue_name("VIDEO"))
    tasks = []
    if "REVERSE" in enabled_nodes:
        tasks.append(run_node.s(run_id, "REVERSE").set(queue=queue_r) if queue_r else run_node.s(run_id, "REVERSE"))
    if "IMAGE" in enabled_nodes:
        tasks.append(run_node.s(run_id, "IMAGE").set(queue=queue_i) if queue_i else run_node.s(run_id, "IMAGE"))
    if "VIDEO" in enabled_nodes:
        tasks.append(run_node.s(run_id, "VIDEO").set(queue=queue_v) if queue_v else run_node.s(run_id, "VIDEO"))
    if tasks:
        group(*tasks).apply_async()
