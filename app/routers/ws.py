import asyncio
import json
import uuid

import redis.asyncio as redis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal
from app.models import Pipeline, PipelineRun
from app.security import decode_token


router = APIRouter(tags=["ws"])


@router.websocket("/ws/runs/{run_id}")
async def ws_run_progress(ws: WebSocket, run_id: str):
    token = ws.query_params.get("token")
    if not token:
        await ws.close(code=4401)
        return

    try:
        payload = decode_token(token)
        role = payload.get("role")
        merchant_id = payload.get("merchant_id")
        if role != "merchant" or not merchant_id:
            await ws.close(code=4403)
            return
    except Exception:
        await ws.close(code=4401)
        return

    rid = uuid.UUID(run_id)
    async with SessionLocal() as session:
        run = (
            await session.execute(select(PipelineRun).where(PipelineRun.id == rid))
        ).scalar_one_or_none()
        if run is None:
            await ws.close(code=4404)
            return
        pipeline = (
            await session.execute(select(Pipeline).where(Pipeline.id == run.pipeline_id))
        ).scalar_one()
        if str(pipeline.merchant_id) != merchant_id:
            await ws.close(code=4404)
            return

    await ws.accept()

    r = redis.from_url(settings.redis_url)
    pubsub = r.pubsub()
    channel = f"run:{run_id}"
    await pubsub.subscribe(channel)
    try:
        while True:
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if msg and msg.get("data"):
                data = msg["data"]
                if isinstance(data, (bytes, bytearray)):
                    data = data.decode("utf-8", errors="ignore")
                await ws.send_text(str(data))
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        await pubsub.unsubscribe(channel)
        await pubsub.close()
        await r.close()
    except Exception:
        await pubsub.unsubscribe(channel)
        await pubsub.close()
        await r.close()
        await ws.close(code=1011)
