import pytest


@pytest.mark.asyncio
async def test_admin_login_and_me(client):
    res = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    assert res.status_code == 200
    token = res.json()["access_token"]

    res2 = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res2.status_code == 200
    me = res2.json()
    assert me["role"] == "admin"


@pytest.mark.asyncio
async def test_admin_create_merchant_and_merchant_user(client):
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    m = await client.post("/api/admin/merchants", json={"name": "m1"}, headers=headers)
    assert m.status_code == 200
    merchant_id = m.json()["id"]

    u = await client.post(
        f"/api/admin/merchants/{merchant_id}/users",
        json={"email": "merchant1@test.com", "password": "merchant123456"},
        headers=headers,
    )
    assert u.status_code == 200

    login2 = await client.post(
        "/api/auth/login",
        json={"email": "merchant1@test.com", "password": "merchant123456"},
    )
    assert login2.status_code == 200


@pytest.mark.asyncio
async def test_inactive_user_cannot_login(client):
    from app.db import SessionLocal
    from app.models import User
    from app.security import hash_password

    async with SessionLocal() as session:
        session.add(
            User(
                email="inactive@test.com",
                password_hash=hash_password("pass123456"),
                role="merchant",
                merchant_id=None,
                status="inactive",
            )
        )
        await session.commit()

    res = await client.post(
        "/api/auth/login",
        json={"email": "inactive@test.com", "password": "pass123456"},
    )
    assert res.status_code == 401
