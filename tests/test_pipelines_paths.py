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
async def test_pipeline_delete_flow(client):
    _, token = await _create_merchant_user(client, "merchant16@test.com")
    headers = {"Authorization": f"Bearer {token}"}
    p = await client.post(
        "/api/pipelines",
        json={"name": "p16", "category": "宠物用品"},
        headers=headers,
    )
    pid = p.json()["id"]

    res = await client.delete(f"/api/pipelines/{pid}", headers=headers)
    assert res.status_code == 200

    res2 = await client.get(f"/api/pipelines/{pid}", headers=headers)
    assert res2.status_code == 404
