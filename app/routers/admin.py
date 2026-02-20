import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import require_admin
from app.models import CategoryTemplate, Merchant, User
from app.schemas import (
    CategoryTemplateResponse,
    CategoryTemplateUpsertRequest,
    MerchantCreateRequest,
    MerchantUpdateRequest,
    MerchantResponse,
    MerchantUserCreateRequest,
    MerchantUserResponse,
    MerchantUserUpdateRequest,
)
from app.security import hash_password


router = APIRouter(tags=["admin"], prefix="/admin")


@router.post("/merchants", response_model=MerchantResponse)
async def create_merchant(
    body: MerchantCreateRequest,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    m = Merchant(name=body.name, status="active")
    session.add(m)
    await session.commit()
    await session.refresh(m)
    return MerchantResponse(id=str(m.id), name=m.name, status=m.status, created_at=m.created_at)


@router.get("/merchants", response_model=list[MerchantResponse])
async def list_merchants(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    merchants = (await session.execute(select(Merchant).order_by(Merchant.created_at.desc()))).scalars().all()
    return [
        MerchantResponse(id=str(m.id), name=m.name, status=m.status, created_at=m.created_at)
        for m in merchants
    ]


@router.get("/merchants/{merchant_id}", response_model=MerchantResponse)
async def get_merchant(
    merchant_id: str,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    mid = uuid.UUID(merchant_id)
    merchant = (await session.execute(select(Merchant).where(Merchant.id == mid))).scalar_one_or_none()
    if merchant is None:
        raise HTTPException(status_code=404, detail="merchant_not_found")
    return MerchantResponse(id=str(merchant.id), name=merchant.name, status=merchant.status, created_at=merchant.created_at)


@router.put("/merchants/{merchant_id}", response_model=MerchantResponse)
async def update_merchant(
    merchant_id: str,
    body: MerchantUpdateRequest,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    mid = uuid.UUID(merchant_id)
    merchant = (await session.execute(select(Merchant).where(Merchant.id == mid))).scalar_one_or_none()
    if merchant is None:
        raise HTTPException(status_code=404, detail="merchant_not_found")
    if body.name is not None:
        merchant.name = body.name
    if body.status is not None:
        merchant.status = body.status
    await session.commit()
    return MerchantResponse(id=str(merchant.id), name=merchant.name, status=merchant.status, created_at=merchant.created_at)


@router.delete("/merchants/{merchant_id}")
async def delete_merchant(
    merchant_id: str,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    mid = uuid.UUID(merchant_id)
    merchant = (await session.execute(select(Merchant).where(Merchant.id == mid))).scalar_one_or_none()
    if merchant is None:
        raise HTTPException(status_code=404, detail="merchant_not_found")
    users = (await session.execute(select(User).where(User.merchant_id == mid))).scalars().all()
    for u in users:
        await session.delete(u)
    await session.delete(merchant)
    await session.commit()
    return {"deleted": True}


@router.post("/merchants/{merchant_id}/users")
async def create_merchant_user(
    merchant_id: str,
    body: MerchantUserCreateRequest,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    mid = uuid.UUID(merchant_id)
    merchant = (
        await session.execute(select(Merchant).where(Merchant.id == mid).where(Merchant.status == "active"))
    ).scalar_one_or_none()
    if merchant is None:
        raise HTTPException(status_code=404, detail="merchant_not_found")

    existing = (await session.execute(select(User).where(User.email == body.email))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="email_exists")

    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        role="merchant",
        merchant_id=mid,
        status="active",
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return {"id": str(user.id), "email": user.email, "merchant_id": str(user.merchant_id)}


@router.get("/merchants/{merchant_id}/users", response_model=list[MerchantUserResponse])
async def list_merchant_users(
    merchant_id: str,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    mid = uuid.UUID(merchant_id)
    merchant = (await session.execute(select(Merchant).where(Merchant.id == mid))).scalar_one_or_none()
    if merchant is None:
        raise HTTPException(status_code=404, detail="merchant_not_found")
    users = (await session.execute(select(User).where(User.merchant_id == mid))).scalars().all()
    return [
        MerchantUserResponse(
            id=str(u.id),
            email=u.email,
            role=u.role,
            merchant_id=str(u.merchant_id) if u.merchant_id else None,
            status=u.status,
            created_at=u.created_at,
        )
        for u in users
    ]


@router.put("/merchants/{merchant_id}/users/{user_id}", response_model=MerchantUserResponse)
async def update_merchant_user(
    merchant_id: str,
    user_id: str,
    body: MerchantUserUpdateRequest,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    mid = uuid.UUID(merchant_id)
    uid = uuid.UUID(user_id)
    user = (
        await session.execute(
            select(User).where(User.id == uid).where(User.merchant_id == mid).where(User.role == "merchant")
        )
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    if body.email is not None:
        existing = (await session.execute(select(User).where(User.email == body.email).where(User.id != uid))).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=409, detail="email_exists")
        user.email = body.email
    if body.password is not None:
        user.password_hash = hash_password(body.password)
    if body.status is not None:
        user.status = body.status
    await session.commit()
    return MerchantUserResponse(
        id=str(user.id),
        email=user.email,
        role=user.role,
        merchant_id=str(user.merchant_id) if user.merchant_id else None,
        status=user.status,
        created_at=user.created_at,
    )


@router.delete("/merchants/{merchant_id}/users/{user_id}")
async def delete_merchant_user(
    merchant_id: str,
    user_id: str,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    mid = uuid.UUID(merchant_id)
    uid = uuid.UUID(user_id)
    user = (
        await session.execute(
            select(User).where(User.id == uid).where(User.merchant_id == mid).where(User.role == "merchant")
        )
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    await session.delete(user)
    await session.commit()
    return {"deleted": True}


@router.get("/category-templates", response_model=list[CategoryTemplateResponse])
async def list_category_templates(
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    templates = (await session.execute(select(CategoryTemplate).order_by(CategoryTemplate.category.asc()))).scalars().all()
    return [
        CategoryTemplateResponse(
            id=str(t.id),
            category=t.category,
            prompt_template=t.prompt_template,
            negative_prompt=t.negative_prompt,
            style_lora=t.style_lora,
            color_palette=t.color_palette,
            aspect_ratio=t.aspect_ratio,
        )
        for t in templates
    ]


@router.post("/category-templates", response_model=CategoryTemplateResponse)
async def upsert_category_template(
    body: CategoryTemplateUpsertRequest,
    session: AsyncSession = Depends(get_session),
    _: User = Depends(require_admin),
):
    existing = (
        await session.execute(select(CategoryTemplate).where(CategoryTemplate.category == body.category))
    ).scalar_one_or_none()
    if existing is None:
        t = CategoryTemplate(
            category=body.category,
            prompt_template=body.prompt_template,
            negative_prompt=body.negative_prompt,
            style_lora=body.style_lora,
            color_palette=body.color_palette,
            aspect_ratio=body.aspect_ratio,
        )
        session.add(t)
        await session.commit()
        await session.refresh(t)
        return CategoryTemplateResponse(
            id=str(t.id),
            category=t.category,
            prompt_template=t.prompt_template,
            negative_prompt=t.negative_prompt,
            style_lora=t.style_lora,
            color_palette=t.color_palette,
            aspect_ratio=t.aspect_ratio,
        )

    existing.prompt_template = body.prompt_template
    existing.negative_prompt = body.negative_prompt
    existing.style_lora = body.style_lora
    existing.color_palette = body.color_palette
    existing.aspect_ratio = body.aspect_ratio
    await session.commit()
    return CategoryTemplateResponse(
        id=str(existing.id),
        category=existing.category,
        prompt_template=existing.prompt_template,
        negative_prompt=existing.negative_prompt,
        style_lora=existing.style_lora,
        color_palette=existing.color_palette,
        aspect_ratio=existing.aspect_ratio,
    )
