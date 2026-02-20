import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Body
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import require_merchant
from app.models import User, WorkflowFunctionItem
from app.schemas import WorkflowFunctionRequest, WorkflowFunctionResponse, WorkflowFunctionListResponse


router = APIRouter(tags=["workflow_functions"], prefix="/workflow")


def _response(data, msg="ok", code=0):
    return {"code": code, "msg": msg, "data": data}


def _item_response(item: WorkflowFunctionItem) -> WorkflowFunctionResponse:
    return WorkflowFunctionResponse(
        id=str(item.id),
        function_key=item.function_key,
        name=item.name,
        model=item.model,
        mode=item.mode,
        count=item.count,
        enabled=item.enabled,
        status=item.status,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@router.get("/{function_key}")
async def list_items(
    function_key: str,
    page: int = 1,
    size: int = 20,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    fk = function_key.lower()
    offset = (page - 1) * size
    total = (
        await session.execute(
            select(func.count(WorkflowFunctionItem.id))
            .where(WorkflowFunctionItem.function_key == fk)
            .where(WorkflowFunctionItem.merchant_id == user.merchant_id)
        )
    ).scalar_one()
    items = (
        await session.execute(
            select(WorkflowFunctionItem)
            .where(WorkflowFunctionItem.function_key == fk)
            .where(WorkflowFunctionItem.merchant_id == user.merchant_id)
            .order_by(WorkflowFunctionItem.updated_at.desc())
            .offset(offset)
            .limit(size)
        )
    ).scalars().all()
    payload = WorkflowFunctionListResponse(items=[_item_response(i) for i in items], total=total)
    return _response(payload)


@router.post("/{function_key}")
async def create_item(
    function_key: str,
    body: dict = Body(...),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    fk = function_key.lower()
    try:
        payload = WorkflowFunctionRequest.model_validate(body)
    except ValidationError:
        return JSONResponse(status_code=400, content=_response(None, msg="invalid_payload", code=400))
    item = WorkflowFunctionItem(
        merchant_id=user.merchant_id,
        function_key=fk,
        name=payload.name,
        model=payload.model,
        mode=payload.mode,
        count=payload.count,
        enabled=payload.enabled,
        status="ready",
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return _response(_item_response(item))


@router.put("/{function_key}/{item_id}")
async def update_item(
    function_key: str,
    item_id: str,
    body: dict = Body(...),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    fk = function_key.lower()
    iid = uuid.UUID(item_id)
    try:
        payload = WorkflowFunctionRequest.model_validate(body)
    except ValidationError:
        return JSONResponse(status_code=400, content=_response(None, msg="invalid_payload", code=400))
    item = (
        await session.execute(
            select(WorkflowFunctionItem)
            .where(WorkflowFunctionItem.id == iid)
            .where(WorkflowFunctionItem.function_key == fk)
            .where(WorkflowFunctionItem.merchant_id == user.merchant_id)
        )
    ).scalar_one_or_none()
    if item is None:
        return JSONResponse(status_code=404, content=_response(None, msg="not_found", code=404))
    item.name = payload.name
    item.model = payload.model
    item.mode = payload.mode
    item.count = payload.count
    item.enabled = payload.enabled
    item.updated_at = datetime.utcnow()
    await session.commit()
    return _response(_item_response(item))


@router.delete("/{function_key}/{item_id}")
async def delete_item(
    function_key: str,
    item_id: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    fk = function_key.lower()
    iid = uuid.UUID(item_id)
    item = (
        await session.execute(
            select(WorkflowFunctionItem)
            .where(WorkflowFunctionItem.id == iid)
            .where(WorkflowFunctionItem.function_key == fk)
            .where(WorkflowFunctionItem.merchant_id == user.merchant_id)
        )
    ).scalar_one_or_none()
    if item is None:
        return JSONResponse(status_code=404, content=_response(None, msg="not_found", code=404))
    await session.delete(item)
    await session.commit()
    return _response({"deleted": True})
