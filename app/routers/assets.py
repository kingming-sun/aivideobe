import mimetypes
import os
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.deps import require_merchant
from app.models import Asset, Output, Pipeline, PipelineRun, UploadPart, UploadSession, User
from app.ratelimit import limiter
from app.schemas import AssetResponse, UploadSessionCreateRequest, UploadSessionResponse
from app.services.clamav_service import scan_bytes
from app.services.minio_service import get_minio_client, presigned_get_url, put_bytes


router = APIRouter(tags=["assets"], prefix="/assets")


@router.post("/upload", response_model=AssetResponse)
@limiter.limit(settings.upload_rate_limit)
async def upload_asset(
    request: Request,
    file: UploadFile = File(...),
    kind: str = Form(...),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    allowed = {"VIDEO", "PRODUCT", "REFERENCE"}
    if kind not in allowed:
        raise HTTPException(status_code=400, detail="invalid_kind")

    raw = await file.read()
    if kind == "PRODUCT" and len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="file_too_large")
    if kind == "VIDEO" and len(raw) > settings.max_video_size_mb * 1024 * 1024:
        raise HTTPException(status_code=400, detail="file_too_large")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if kind in ("PRODUCT", "REFERENCE") and ext not in (".png", ".jpg", ".jpeg"):
        raise HTTPException(status_code=400, detail="invalid_image_format")
    if kind == "VIDEO" and ext not in (".mp4", ".mov", ".m4v"):
        raise HTTPException(status_code=400, detail="invalid_video_format")

    try:
        scan_bytes(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="virus_detected")

    ext = ext.lstrip(".")
    if not ext:
        ext = "bin"
    content_type = file.content_type or mimetypes.guess_type(file.filename or "")[0] or "application/octet-stream"

    object_name = f"merchant/{user.merchant_id}/uploads/{uuid.uuid4()}.{ext}"
    mc = get_minio_client()
    put_bytes(mc, object_name, raw, content_type)

    a = Asset(
        merchant_id=user.merchant_id,
        pipeline_id=None,
        run_id=None,
        kind=f"UPLOAD_{kind}",
        storage_path=object_name,
        meta={"filename": file.filename, "content_type": content_type, "size": len(raw)},
    )
    session.add(a)
    await session.commit()
    await session.refresh(a)
    return AssetResponse(
        id=str(a.id),
        kind=a.kind,
        storage_path=a.storage_path,
        metadata=a.meta,
        created_at=a.created_at,
    )


@router.post("/upload/sessions", response_model=UploadSessionResponse)
@limiter.limit(settings.upload_rate_limit)
async def create_upload_session(
    request: Request,
    body: UploadSessionCreateRequest,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    allowed = {"VIDEO", "PRODUCT", "REFERENCE"}
    if body.kind not in allowed:
        raise HTTPException(status_code=400, detail="invalid_kind")
    ext = os.path.splitext(body.filename or "")[1].lower()
    if body.kind in ("PRODUCT", "REFERENCE") and ext not in (".png", ".jpg", ".jpeg"):
        raise HTTPException(status_code=400, detail="invalid_image_format")
    if body.kind == "VIDEO" and ext not in (".mp4", ".mov", ".m4v"):
        raise HTTPException(status_code=400, detail="invalid_video_format")
    if body.kind == "VIDEO" and body.total_size > settings.max_video_size_mb * 1024 * 1024:
        raise HTTPException(status_code=400, detail="file_too_large")
    if body.kind == "PRODUCT" and body.total_size > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="file_too_large")
    session_row = UploadSession(
        merchant_id=user.merchant_id,
        kind=body.kind,
        filename=body.filename,
        content_type=body.content_type,
        total_size=body.total_size,
        received_size=0,
        status="uploading",
    )
    session.add(session_row)
    await session.commit()
    await session.refresh(session_row)
    return UploadSessionResponse(
        id=str(session_row.id),
        status=session_row.status,
        received_size=session_row.received_size,
        total_size=session_row.total_size,
        uploaded_parts=[],
    )


@router.post("/upload/parts", response_model=UploadSessionResponse)
@limiter.limit(settings.upload_rate_limit)
async def upload_part(
    request: Request,
    session_id: str = Form(...),
    part_number: int = Form(...),
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    sid = uuid.UUID(session_id)
    upload = (
        await session.execute(
            select(UploadSession).where(UploadSession.id == sid).where(UploadSession.merchant_id == user.merchant_id)
        )
    ).scalar_one_or_none()
    if upload is None or upload.status != "uploading":
        raise HTTPException(status_code=400, detail="invalid_session")
    raw = await file.read()
    os.makedirs(settings.upload_tmp_dir, exist_ok=True)
    dir_path = os.path.join(settings.upload_tmp_dir, str(upload.id))
    os.makedirs(dir_path, exist_ok=True)
    part_path = os.path.join(dir_path, f"{part_number}.part")
    with open(part_path, "wb") as f:
        f.write(raw)
    part = UploadPart(session_id=upload.id, part_number=part_number, size=len(raw), storage_path=part_path)
    session.add(part)
    upload.received_size += len(raw)
    await session.commit()
    return UploadSessionResponse(
        id=str(upload.id),
        status=upload.status,
        received_size=upload.received_size,
        total_size=upload.total_size,
        uploaded_parts=[part_number],
    )


@router.get("/upload/sessions/{session_id}", response_model=UploadSessionResponse)
async def get_upload_session(
    session_id: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    sid = uuid.UUID(session_id)
    upload = (
        await session.execute(
            select(UploadSession).where(UploadSession.id == sid).where(UploadSession.merchant_id == user.merchant_id)
        )
    ).scalar_one_or_none()
    if upload is None:
        raise HTTPException(status_code=404, detail="not_found")
    parts = (
        await session.execute(
            select(UploadPart.part_number).where(UploadPart.session_id == upload.id).order_by(UploadPart.part_number.asc())
        )
    ).scalars().all()
    return UploadSessionResponse(
        id=str(upload.id),
        status=upload.status,
        received_size=upload.received_size,
        total_size=upload.total_size,
        uploaded_parts=list(parts),
    )


@router.post("/upload/complete", response_model=AssetResponse)
@limiter.limit(settings.upload_rate_limit)
async def complete_upload(
    request: Request,
    session_id: str = Form(...),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    sid = uuid.UUID(session_id)
    upload = (
        await session.execute(
            select(UploadSession).where(UploadSession.id == sid).where(UploadSession.merchant_id == user.merchant_id)
        )
    ).scalar_one_or_none()
    if upload is None or upload.status != "uploading":
        raise HTTPException(status_code=400, detail="invalid_session")
    parts = (
        await session.execute(
            select(UploadPart).where(UploadPart.session_id == upload.id).order_by(UploadPart.part_number.asc())
        )
    ).scalars().all()
    if not parts:
        raise HTTPException(status_code=400, detail="missing_parts")
    data = bytearray()
    for part in parts:
        with open(part.storage_path, "rb") as f:
            data.extend(f.read())
    if upload.total_size != len(data):
        raise HTTPException(status_code=400, detail="size_mismatch")
    try:
        scan_bytes(bytes(data))
    except ValueError:
        raise HTTPException(status_code=400, detail="virus_detected")
    ext = os.path.splitext(upload.filename or "")[1].lower().lstrip(".") or "bin"
    object_name = f"merchant/{user.merchant_id}/uploads/{uuid.uuid4()}.{ext}"
    mc = get_minio_client()
    put_bytes(mc, object_name, bytes(data), upload.content_type)
    asset = Asset(
        merchant_id=user.merchant_id,
        pipeline_id=None,
        run_id=None,
        kind=f"UPLOAD_{upload.kind}",
        storage_path=object_name,
        meta={"filename": upload.filename, "content_type": upload.content_type, "size": len(data)},
    )
    session.add(asset)
    upload.status = "completed"
    for part in parts:
        await session.delete(part)
    await session.commit()
    await session.refresh(asset)
    for part in parts:
        try:
            os.remove(part.storage_path)
        except Exception:
            pass
    return AssetResponse(
        id=str(asset.id),
        kind=asset.kind,
        storage_path=asset.storage_path,
        metadata=asset.meta,
        created_at=asset.created_at,
    )


@router.get("/{asset_id}/download")
async def download_asset(
    asset_id: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    aid = uuid.UUID(asset_id)
    asset = (
        await session.execute(select(Asset).where(Asset.id == aid).where(Asset.merchant_id == user.merchant_id))
    ).scalar_one_or_none()
    if asset is None:
        raise HTTPException(status_code=404, detail="not_found")

    mc = get_minio_client()
    url = presigned_get_url(mc, asset.storage_path)
    return {"url": url}


@router.get("/outputs/{output_id}/download")
async def download_output(
    output_id: str,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(require_merchant),
):
    oid = uuid.UUID(output_id)
    output = (
        await session.execute(select(Output).where(Output.id == oid))
    ).scalar_one_or_none()
    if output is None:
        raise HTTPException(status_code=404, detail="not_found")

    run = (
        await session.execute(select(PipelineRun).where(PipelineRun.id == output.run_id))
    ).scalar_one_or_none()
    if run is None:
        raise HTTPException(status_code=404, detail="not_found")
    pipeline = (
        await session.execute(select(Pipeline).where(Pipeline.id == run.pipeline_id))
    ).scalar_one()
    if pipeline.merchant_id != user.merchant_id:
        raise HTTPException(status_code=404, detail="not_found")

    if output.storage_path.startswith("http://") or output.storage_path.startswith("https://"):
        return {"url": output.storage_path}
    mc = get_minio_client()
    url = presigned_get_url(mc, output.storage_path)
    return {"url": url}
