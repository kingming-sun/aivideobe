import pytest


@pytest.mark.asyncio
async def test_admin_can_list_and_update_node_configs(client):
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ls = await client.get("/api/workflow/nodes", headers=headers)
    assert ls.status_code == 200
    assert any(x["node_key"] == "REVERSE" for x in ls.json())

    updated = await client.put(
        "/api/workflow/nodes/REVERSE",
        json={
            "provider": "gemini",
            "api_base": "https://api.example.com",
            "api_key": "k",
            "model_params": {"endpoint": "/generate"},
            "queue_name": "node-a",
            "enabled": True,
        },
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["node_key"] == "REVERSE"


@pytest.mark.asyncio
async def test_admin_logs_not_found(client):
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    res = await client.get("/api/workflow/logs?run_id=00000000-0000-0000-0000-000000000000", headers=headers)
    assert res.status_code == 404
