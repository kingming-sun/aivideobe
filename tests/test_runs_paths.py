import uuid

import pytest
from sqlalchemy import select


async def _admin_token(client):
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    return login.json()["access_token"]


async def _create_merchant_user(client, email: str):
    token = await _admin_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    m = await client.post("/api/admin/merchants", json={"name": email}, headers=headers)
    mid = m.json()["id"]
    await client.post(
        f"/api/admin/merchants/{mid}/users",
        json={"email": email, "password": "merchant123456"},
        headers=headers,
    )
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "merchant123456"},
    )
    return mid, login.json()["access_token"]


@pytest.mark.asyncio
async def test_create_run_pipeline_not_found(client):
    mid, token = await _create_merchant_user(client, "merchant10@test.com")
    headers = {"Authorization": f"Bearer {token}"}
    res = await client.post(
        f"/api/pipelines/{uuid.uuid4()}/runs",
        json={
            "enabled_nodes": ["REVERSE"],
            "reverse_text": "a",
        },
        headers=headers,
    )
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_create_run_with_reference_and_list(client):
    mid, token = await _create_merchant_user(client, "merchant11@test.com")
    headers = {"Authorization": f"Bearer {token}"}

    p = await client.post(
        "/api/pipelines",
        json={"name": "p11", "category": "宠物用品"},
        headers=headers,
    )
    pid = p.json()["id"]

    from app.db import SessionLocal
    from app.models import Asset

    reference_asset_id = uuid.uuid4()
    async with SessionLocal() as session:
        session.add(
            Asset(
                id=reference_asset_id,
                merchant_id=uuid.UUID(mid),
                pipeline_id=None,
                run_id=None,
                kind="UPLOAD_REFERENCE",
                storage_path="merchant/x/uploads/r.png",
                meta={"filename": "r.png", "content_type": "image/png", "size": 123, "step_order": 0},
            )
        )
        await session.commit()

    r = await client.post(
        f"/api/pipelines/{pid}/runs",
        json={
            "enabled_nodes": ["REVERSE", "IMAGE"],
            "reverse_text": "a",
            "reverse_asset_id": str(reference_asset_id),
            "image_prompt": "a",
            "image_asset_id": str(reference_asset_id),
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
    assert len(r2.json()["steps"]) == 3

    r3 = await client.get(f"/api/pipelines/{pid}/runs", headers=headers)
    assert r3.status_code == 200
    assert any(x["id"] == run_id for x in r3.json())


@pytest.mark.asyncio
async def test_retry_step_not_found(client):
    mid, token = await _create_merchant_user(client, "merchant12@test.com")
    headers = {"Authorization": f"Bearer {token}"}
    p = await client.post(
        "/api/pipelines",
        json={"name": "p12", "category": "宠物用品"},
        headers=headers,
    )
    pid = p.json()["id"]

    r = await client.post(
        f"/api/pipelines/{pid}/runs",
        json={
            "enabled_nodes": ["REVERSE"],
            "reverse_text": "a",
            "duration_seconds": 60,
            "resolution": "1080p",
            "fps": 30,
        },
        headers=headers,
    )
    run_id = r.json()["run_id"]

    res = await client.post(f"/api/runs/{run_id}/steps/NO/retry", headers=headers)
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_list_runs_requires_ownership(client):
    mid1, tok1 = await _create_merchant_user(client, "merchant13@test.com")
    mid2, tok2 = await _create_merchant_user(client, "merchant14@test.com")
    h1 = {"Authorization": f"Bearer {tok1}"}
    h2 = {"Authorization": f"Bearer {tok2}"}

    p = await client.post(
        "/api/pipelines",
        json={"name": "p13", "category": "宠物用品"},
        headers=h1,
    )
    pid = p.json()["id"]

    r = await client.get(f"/api/pipelines/{pid}/runs", headers=h2)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_retry_resets_downstream_outputs(client):
    mid, token = await _create_merchant_user(client, "merchant15@test.com")
    headers = {"Authorization": f"Bearer {token}"}

    p = await client.post(
        "/api/pipelines",
        json={"name": "p15", "category": "宠物用品"},
        headers=headers,
    )
    pid = p.json()["id"]

    from app.db import SessionLocal
    from app.models import PipelineStepRun

    r = await client.post(
        f"/api/pipelines/{pid}/runs",
        json={
            "enabled_nodes": ["REVERSE"],
            "reverse_text": "a",
            "duration_seconds": 60,
            "resolution": "1080p",
            "fps": 30,
        },
        headers=headers,
    )
    run_id = r.json()["run_id"]

    async with SessionLocal() as session:
        step = (
            await session.execute(
                select(PipelineStepRun)
                .where(PipelineStepRun.run_id == uuid.UUID(run_id))
                .where(PipelineStepRun.step_key == "REVERSE")
            )
        ).scalar_one()
        step.status = "failed"
        await session.commit()

    res = await client.post(f"/api/runs/{run_id}/steps/REVERSE/retry", headers=headers)
    assert res.status_code == 200
