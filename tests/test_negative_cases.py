import uuid

import pytest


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
    u = await client.post(
        f"/api/admin/merchants/{mid}/users",
        json={"email": email, "password": "merchant123456"},
        headers=headers,
    )
    assert u.status_code == 200
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "merchant123456"},
    )
    assert login.status_code == 200
    return mid, login.json()["access_token"]


@pytest.mark.asyncio
async def test_login_rejects_wrong_password(client):
    res = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "wrong"},
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_admin_create_user_requires_merchant(client):
    token = await _admin_token(client)
    res = await client.post(
        f"/api/admin/merchants/{uuid.uuid4()}/users",
        json={"email": "x@test.com", "password": "abcdefgh"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_pipeline_not_found_and_delete_not_found(client):
    _, merchant_token = await _create_merchant_user(client, "merchant6@test.com")
    headers = {"Authorization": f"Bearer {merchant_token}"}

    res = await client.get(f"/api/pipelines/{uuid.uuid4()}", headers=headers)
    assert res.status_code == 404
    res2 = await client.delete(f"/api/pipelines/{uuid.uuid4()}", headers=headers)
    assert res2.status_code == 404


@pytest.mark.asyncio
async def test_run_create_validations(client):
    mid, merchant_token = await _create_merchant_user(client, "merchant7@test.com")
    headers = {"Authorization": f"Bearer {merchant_token}"}

    p = await client.post(
        "/api/pipelines",
        json={"name": "p7", "category": "宠物用品"},
        headers=headers,
    )
    pid = p.json()["id"]

    missing_input = await client.post(
        f"/api/pipelines/{pid}/runs",
        json={},
        headers=headers,
    )
    assert missing_input.status_code == 400

    from app.db import SessionLocal
    from app.models import Asset

    other_asset_id = uuid.uuid4()
    async with SessionLocal() as session:
        session.add(
            Asset(
                id=other_asset_id,
                merchant_id=uuid.uuid4(),
                pipeline_id=None,
                run_id=None,
                kind="UPLOAD_VIDEO",
                storage_path="x",
                meta={"filename": "v.mp4", "content_type": "video/mp4", "size": 1, "step_order": 0},
            )
        )
        await session.commit()

    not_owned = await client.post(
        f"/api/pipelines/{pid}/runs",
        json={"reverse_asset_id": str(other_asset_id)},
        headers=headers,
    )
    assert not_owned.status_code == 400

    reverse_asset_id = uuid.uuid4()
    image_asset_id = uuid.uuid4()
    video_asset_id = uuid.uuid4()
    bad_video_id = uuid.uuid4()
    bad_image_id = uuid.uuid4()
    async with SessionLocal() as session:
        session.add(
            Asset(
                id=reverse_asset_id,
                merchant_id=uuid.UUID(mid),
                pipeline_id=None,
                run_id=None,
                kind="UPLOAD_REFERENCE",
                storage_path="ok",
                meta={"filename": "p.png", "content_type": "image/png", "size": 1, "step_order": 0},
            )
        )
        session.add(
            Asset(
                id=image_asset_id,
                merchant_id=uuid.UUID(mid),
                pipeline_id=None,
                run_id=None,
                kind="UPLOAD_REFERENCE",
                storage_path="v",
                meta={"filename": "r.png", "content_type": "image/png", "size": 1, "step_order": 0},
            )
        )
        session.add(
            Asset(
                id=video_asset_id,
                merchant_id=uuid.UUID(mid),
                pipeline_id=None,
                run_id=None,
                kind="UPLOAD_VIDEO",
                storage_path="bad2",
                meta={"filename": "x.mp4", "content_type": "video/mp4", "size": 1, "step_order": 0},
            )
        )
        session.add(
            Asset(
                id=bad_video_id,
                merchant_id=uuid.UUID(mid),
                pipeline_id=None,
                run_id=None,
                kind="UPLOAD_REFERENCE",
                storage_path="bad",
                meta={"filename": "x.png", "content_type": "image/png", "size": 1, "step_order": 0},
            )
        )
        session.add(
            Asset(
                id=bad_image_id,
                merchant_id=uuid.UUID(mid),
                pipeline_id=None,
                run_id=None,
                kind="UPLOAD_VIDEO",
                storage_path="bad3",
                meta={"filename": "x.mp4", "content_type": "video/mp4", "size": 1, "step_order": 0},
            )
        )
        await session.commit()

    invalid_video = await client.post(
        f"/api/pipelines/{pid}/runs",
        json={
            "video_prompt": "a",
            "video_asset_id": str(bad_video_id),
        },
        headers=headers,
    )
    assert invalid_video.status_code == 400

    invalid_image = await client.post(
        f"/api/pipelines/{pid}/runs",
        json={
            "image_prompt": "a",
            "image_asset_id": str(bad_image_id),
        },
        headers=headers,
    )
    assert invalid_image.status_code == 400

    ok = await client.post(
        f"/api/pipelines/{pid}/runs",
        json={
            "enabled_nodes": ["REVERSE", "IMAGE", "VIDEO"],
            "reverse_text": "a",
            "reverse_asset_id": str(reverse_asset_id),
            "image_prompt": "a",
            "image_asset_id": str(image_asset_id),
            "video_prompt": "a",
            "video_asset_id": str(video_asset_id),
            "duration_seconds": 60,
            "resolution": "1080p",
            "fps": 30,
        },
        headers=headers,
    )
    assert ok.status_code == 200


@pytest.mark.asyncio
async def test_run_access_isolated_by_merchant(client):
    mid1, tok1 = await _create_merchant_user(client, "merchant8@test.com")
    mid2, tok2 = await _create_merchant_user(client, "merchant9@test.com")
    h1 = {"Authorization": f"Bearer {tok1}"}
    h2 = {"Authorization": f"Bearer {tok2}"}

    p = await client.post(
        "/api/pipelines",
        json={"name": "p8", "category": "宠物用品"},
        headers=h1,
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
        headers=h1,
    )
    rid = r.json()["run_id"]

    other = await client.get(f"/api/runs/{rid}", headers=h2)
    assert other.status_code == 404

    other2 = await client.get(f"/api/pipelines/{pid}/runs", headers=h2)
    assert other2.status_code == 404
