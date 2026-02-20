import uuid

import pytest
from sqlalchemy import update


@pytest.mark.asyncio
async def test_invalid_token_and_inactive_user(client):
    bad = await client.get("/api/auth/me", headers={"Authorization": "Bearer nope"})
    assert bad.status_code == 401

    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    token = login.json()["access_token"]

    from app.db import SessionLocal
    from app.models import User

    async with SessionLocal() as session:
        await session.execute(update(User).where(User.email == "admin@test.com").values(status="inactive"))
        await session.commit()

    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 401


@pytest.mark.asyncio
async def test_merchant_missing_is_forbidden(client):
    from app.db import SessionLocal
    from app.models import User
    from app.security import hash_password

    async with SessionLocal() as session:
        session.add(
            User(
                email="orphan@test.com",
                password_hash=hash_password("password123"),
                role="merchant",
                merchant_id=None,
                status="active",
            )
        )
        await session.commit()

    login = await client.post(
        "/api/auth/login",
        json={"email": "orphan@test.com", "password": "password123"},
    )
    token = login.json()["access_token"]

    res = await client.get("/api/pipelines", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
