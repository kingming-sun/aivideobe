import uuid

import pytest


@pytest.mark.asyncio
async def test_me_requires_auth(client):
    res = await client.get("/api/auth/me")
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_admin_cannot_use_merchant_routes(client):
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    token = login.json()["access_token"]
    res = await client.get("/api/pipelines", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_merchant_forbidden_admin_routes(client):
    admin_login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    admin_token = admin_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    m = await client.post("/api/admin/merchants", json={"name": "m4"}, headers=admin_headers)
    merchant_id = m.json()["id"]
    await client.post(
        f"/api/admin/merchants/{merchant_id}/users",
        json={"email": "merchant4@test.com", "password": "merchant123456"},
        headers=admin_headers,
    )

    merchant_login = await client.post(
        "/api/auth/login",
        json={"email": "merchant4@test.com", "password": "merchant123456"},
    )
    token = merchant_login.json()["access_token"]
    res = await client.post("/api/admin/merchants", json={"name": "x"}, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_pipeline_crud_and_run_listing(client):
    admin_login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    admin_token = admin_login.json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    m = await client.post("/api/admin/merchants", json={"name": "m5"}, headers=admin_headers)
    merchant_id = m.json()["id"]
    await client.post(
        f"/api/admin/merchants/{merchant_id}/users",
        json={"email": "merchant5@test.com", "password": "merchant123456"},
        headers=admin_headers,
    )

    merchant_login = await client.post(
        "/api/auth/login",
        json={"email": "merchant5@test.com", "password": "merchant123456"},
    )
    token = merchant_login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    p = await client.post(
        "/api/pipelines",
        json={"name": "p3", "category": "宠物用品"},
        headers=headers,
    )
    pid = p.json()["id"]

    ls = await client.get("/api/pipelines", headers=headers)
    assert ls.status_code == 200
    assert any(x["id"] == pid for x in ls.json())

    one = await client.get(f"/api/pipelines/{pid}", headers=headers)
    assert one.status_code == 200

    r = await client.post(
        f"/api/pipelines/{pid}/runs",
        json={
            "enabled_nodes": ["REVERSE", "IMAGE"],
            "reverse_text": "清新明亮风格，突出商品卖点",
            "image_prompt": "商品主图",
            "duration_seconds": 60,
            "resolution": "1080p",
            "fps": 30,
        },
        headers=headers,
    )
    rid = r.json()["run_id"]

    runs = await client.get(f"/api/pipelines/{pid}/runs", headers=headers)
    assert runs.status_code == 200
    assert any(x["id"] == rid for x in runs.json())

    bad_run = await client.get(f"/api/runs/{uuid.uuid4()}", headers=headers)
    assert bad_run.status_code == 404

    bad_step = await client.post(f"/api/runs/{rid}/steps/nope/retry", headers=headers)
    assert bad_step.status_code in (404, 400)

    d = await client.delete(f"/api/pipelines/{pid}", headers=headers)
    assert d.status_code == 200

    gone = await client.get(f"/api/pipelines/{pid}", headers=headers)
    assert gone.status_code == 404
