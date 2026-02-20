import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CategoryTemplate, User, WorkflowNodeConfig
from app.security import hash_password


DEFAULT_TEMPLATES: list[dict] = [
    {
        "category": "宠物用品",
        "prompt_template": "电商高清写实风格，宠物用品场景，情绪：{emotion_tag}，旁白：{narration}",
        "negative_prompt": "低清晰度，噪点，文字水印，畸形，过曝",
        "style_lora": "ecom-realistic",
        "color_palette": "warm",
        "aspect_ratio": "16:9",
    },
    {
        "category": "运动户外",
        "prompt_template": "电商高清写实风格，户外运动场景，情绪：{emotion_tag}，旁白：{narration}",
        "negative_prompt": "低清晰度，噪点，文字水印，畸形，过曝",
        "style_lora": "ecom-realistic",
        "color_palette": "cool",
        "aspect_ratio": "16:9",
    },
    {
        "category": "健身器材",
        "prompt_template": "电商高清写实风格，健身器材展示场景，情绪：{emotion_tag}，旁白：{narration}",
        "negative_prompt": "低清晰度，噪点，文字水印，畸形，过曝",
        "style_lora": "ecom-realistic",
        "color_palette": "neutral",
        "aspect_ratio": "16:9",
    },
    {
        "category": "家居日用",
        "prompt_template": "电商高清写实风格，家居日用场景，情绪：{emotion_tag}，旁白：{narration}",
        "negative_prompt": "低清晰度，噪点，文字水印，畸形，过曝",
        "style_lora": "ecom-realistic",
        "color_palette": "soft",
        "aspect_ratio": "16:9",
    },
    {
        "category": "庭院用品",
        "prompt_template": "电商高清写实风格，庭院用品场景，情绪：{emotion_tag}，旁白：{narration}",
        "negative_prompt": "低清晰度，噪点，文字水印，畸形，过曝",
        "style_lora": "ecom-realistic",
        "color_palette": "green",
        "aspect_ratio": "16:9",
    },
    {
        "category": "五金工具",
        "prompt_template": "电商高清写实风格，五金工具展示场景，情绪：{emotion_tag}，旁白：{narration}",
        "negative_prompt": "低清晰度，噪点，文字水印，畸形，过曝",
        "style_lora": "ecom-realistic",
        "color_palette": "industrial",
        "aspect_ratio": "16:9",
    },
]


async def seed_category_templates(session: AsyncSession) -> None:
    result = await session.execute(select(CategoryTemplate.id).limit(1))
    if result.first() is not None:
        return

    for t in DEFAULT_TEMPLATES:
        session.add(CategoryTemplate(**t))
    await session.commit()


async def seed_admin_user(session: AsyncSession, email: str, password: str) -> None:
    result = await session.execute(select(User).where(User.email == email))
    if result.scalar_one_or_none() is not None:
        return

    session.add(
        User(
            id=uuid.uuid4(),
            email=email,
            password_hash=hash_password(password),
            role="admin",
            merchant_id=None,
            status="active",
        )
    )
    await session.commit()


async def seed_node_configs(session: AsyncSession) -> None:
    result = await session.execute(select(WorkflowNodeConfig.id).limit(1))
    if result.first() is not None:
        return
    defaults = [
        {"node_key": "REVERSE", "provider": "gemini", "api_base": "https://api.example.com", "model_params": {"endpoint": "/reverse"}},
        {"node_key": "IMAGE", "provider": "doubao", "api_base": "https://api.example.com", "model_params": {"endpoint": "/generate"}},
        {"node_key": "VIDEO", "provider": "sora2", "api_base": "https://api.example.com", "model_params": {"endpoint": "/generate"}},
    ]
    for item in defaults:
        session.add(WorkflowNodeConfig(**item))
    await session.commit()
