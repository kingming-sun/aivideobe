import uuid

import pytest
from sqlalchemy import update


@pytest.mark.asyncio
async def test_merchant_pipeline_and_run_flow(client):
    admin_login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    admin_token = admin_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    m = await client.post("/api/admin/merchants", json={"name": "m2"}, headers=admin_headers)
    merchant_id = m.json()["id"]
    await client.post(
        f"/api/admin/merchants/{merchant_id}/users",
        json={"email": "merchant2@test.com", "password": "merchant123456"},
        headers=admin_headers,
    )

    merchant_login = await client.post(
        "/api/auth/login",
        json={"email": "merchant2@test.com", "password": "merchant123456"},
    )
    merchant_token = merchant_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {merchant_token}"}

    p = await client.post(
        "/api/pipelines",
        json={"name": "p1", "category": "宠物用品"},
        headers=headers,
    )
    assert p.status_code == 200
    pipeline_id = p.json()["id"]

    r = await client.post(
        f"/api/pipelines/{pipeline_id}/runs",
        json={
            "enabled_nodes": ["REVERSE", "IMAGE", "VIDEO"],
            "reverse_text": "清新明亮风格，突出商品卖点",
            "reverse_model": "reverse-v1",
            "image_prompt": "商品主图，白底高清",
            "image_model": "image-v1",
            "video_prompt": "清新明亮风格视频",
            "video_model": "video-v1",
            "duration_seconds": 60,
            "resolution": "1080p",
            "fps": 30,
        },
        headers=headers,
    )
    assert r.status_code == 200
    run_id = r.json()["run_id"]

    r2 = await client.get(f"/api/runs/{run_id}", headers=headers)
    assert r2.status_code == 200
    data = r2.json()
    assert data["status"] in ("queued", "running", "succeeded", "failed")
    assert len(data["steps"]) == 3


@pytest.mark.asyncio
async def test_retry_requires_failed_step(client):
    admin_login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    admin_token = admin_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    m = await client.post("/api/admin/merchants", json={"name": "m3"}, headers=admin_headers)
    merchant_id = m.json()["id"]
    await client.post(
        f"/api/admin/merchants/{merchant_id}/users",
        json={"email": "merchant3@test.com", "password": "merchant123456"},
        headers=admin_headers,
    )

    merchant_login = await client.post(
        "/api/auth/login",
        json={"email": "merchant3@test.com", "password": "merchant123456"},
    )
    merchant_token = merchant_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {merchant_token}"}

    p = await client.post(
        "/api/pipelines",
        json={"name": "p2", "category": "宠物用品"},
        headers=headers,
    )
    pipeline_id = p.json()["id"]

    from app.db import SessionLocal
    from app.models import PipelineStepRun

    r = await client.post(
        f"/api/pipelines/{pipeline_id}/runs",
        json={
            "enabled_nodes": ["REVERSE"],
            "reverse_text": "清新明亮风格，突出商品卖点",
            "reverse_model": "reverse-v1",
            "duration_seconds": 60,
            "resolution": "1080p",
            "fps": 30,
        },
        headers=headers,
    )
    run_id = r.json()["run_id"]

    res = await client.post(f"/api/runs/{run_id}/steps/REVERSE/retry", headers=headers)
    assert res.status_code == 400

    async with SessionLocal() as session:
        await session.execute(
            update(PipelineStepRun)
            .where(PipelineStepRun.run_id == uuid.UUID(run_id))
            .where(PipelineStepRun.step_key == "REVERSE")
            .values(status="failed")
        )
        await session.commit()

    res2 = await client.post(f"/api/runs/{run_id}/steps/REVERSE/retry", headers=headers)
    assert res2.status_code == 200
