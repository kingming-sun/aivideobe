import uuid

import pytest
from sqlalchemy import select


@pytest.mark.asyncio
async def test_reverse_prompt_ai_and_image(client):
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    token = login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {token}"}

    m = await client.post("/api/admin/merchants", json={"name": "m-rp"}, headers=admin_headers)
    merchant_id = m.json()["id"]
    await client.post(
        f"/api/admin/merchants/{merchant_id}/users",
        json={"email": "merchant-rp@test.com", "password": "merchant123456"},
        headers=admin_headers,
    )

    merchant_login = await client.post(
        "/api/auth/login",
        json={"email": "merchant-rp@test.com", "password": "merchant123456"},
    )
    headers = {"Authorization": f"Bearer {merchant_login.json()['access_token']}"}

    from app.db import SessionLocal
    from app.models import WorkflowNodeConfig

    async with SessionLocal() as session:
        cfg = (
            await session.execute(
                select(WorkflowNodeConfig).where(WorkflowNodeConfig.node_key == "REVERSE")
            )
        ).scalars().first()
        if cfg:
            cfg.api_base = "mock://reverse"
            cfg.model_params = {"endpoint": "/reverse"}
            await session.commit()

    res = await client.post(
        "/api/prompts/reverse",
        json={"model_type": "ai", "text": "modern product shot"},
        headers=headers,
    )
    assert res.status_code == 200
    assert "prompt" in res.json()

    from app.db import SessionLocal
    from app.models import Asset

    image_asset_id = uuid.uuid4()
    async with SessionLocal() as session:
        session.add(
            Asset(
                id=image_asset_id,
                merchant_id=uuid.UUID(merchant_id),
                pipeline_id=None,
                run_id=None,
                kind="UPLOAD_REFERENCE",
                storage_path="merchant/x/uploads/i.png",
                meta={"filename": "i.png", "content_type": "image/png", "size": 123, "step_order": 0},
            )
        )
        await session.commit()

    res2 = await client.post(
        "/api/prompts/reverse",
        json={"model_type": "image", "asset_id": str(image_asset_id)},
        headers=headers,
    )
    assert res2.status_code == 200
