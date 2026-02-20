import pytest


@pytest.mark.asyncio
async def test_admin_category_templates_list_and_upsert(client):
    login = await client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "admin123456"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ls = await client.get("/api/admin/category-templates", headers=headers)
    assert ls.status_code == 200
    assert len(ls.json()) >= 6

    body = {
        "category": "测试品类",
        "prompt_template": "a {narration} {emotion_tag}",
        "negative_prompt": "bad",
        "style_lora": "s",
        "color_palette": "c",
        "aspect_ratio": "16:9",
    }
    created = await client.post("/api/admin/category-templates", json=body, headers=headers)
    assert created.status_code == 200

    body2 = {**body, "prompt_template": "b {narration} {emotion_tag}"}
    updated = await client.post("/api/admin/category-templates", json=body2, headers=headers)
    assert updated.status_code == 200
    assert updated.json()["prompt_template"].startswith("b ")
