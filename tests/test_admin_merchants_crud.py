import uuid

import pytest


@pytest.mark.asyncio
async def test_admin_merchants_crud(client):
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    created = await client.post("/api/admin/merchants", json={"name": "m-crud"}, headers=headers)
    assert created.status_code == 200
    mid = created.json()["id"]

    ls = await client.get("/api/admin/merchants", headers=headers)
    assert ls.status_code == 200
    assert any(x["id"] == mid for x in ls.json())

    updated = await client.put(
        f"/api/admin/merchants/{mid}",
        json={"name": "m-crud-2", "status": "inactive"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "m-crud-2"
    assert updated.json()["status"] == "inactive"

    deleted = await client.delete(f"/api/admin/merchants/{mid}", headers=headers)
    assert deleted.status_code == 200

    missing = await client.get(f"/api/admin/merchants/{mid}", headers=headers)
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_admin_merchant_users_crud(client):
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    created = await client.post("/api/admin/merchants", json={"name": "m-user"}, headers=headers)
    mid = created.json()["id"]

    user = await client.post(
        f"/api/admin/merchants/{mid}/users",
        json={"email": "crud-user@test.com", "password": "merchant123456"},
        headers=headers,
    )
    assert user.status_code == 200
    uid = user.json()["id"]

    ls = await client.get(f"/api/admin/merchants/{mid}/users", headers=headers)
    assert ls.status_code == 200
    assert any(x["id"] == uid for x in ls.json())

    updated = await client.put(
        f"/api/admin/merchants/{mid}/users/{uid}",
        json={"email": "crud-user2@test.com", "status": "inactive"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["email"] == "crud-user2@test.com"
    assert updated.json()["status"] == "inactive"

    deleted = await client.delete(f"/api/admin/merchants/{mid}/users/{uid}", headers=headers)
    assert deleted.status_code == 200

    missing = await client.delete(f"/api/admin/merchants/{mid}/users/{uid}", headers=headers)
    assert missing.status_code == 404
