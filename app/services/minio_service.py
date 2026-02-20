import io

from minio import Minio

from app.config import settings


def get_minio_client() -> Minio:
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )


def ensure_bucket(client: Minio) -> None:
    if not client.bucket_exists(settings.minio_bucket):
        client.make_bucket(settings.minio_bucket)


def put_bytes(client: Minio, object_name: str, data: bytes, content_type: str) -> None:
    ensure_bucket(client)
    client.put_object(
        settings.minio_bucket,
        object_name,
        io.BytesIO(data),
        length=len(data),
        content_type=content_type,
    )


def get_bytes(client: Minio, object_name: str) -> bytes:
    ensure_bucket(client)
    response = client.get_object(settings.minio_bucket, object_name)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def presigned_get_url(client: Minio, object_name: str, expires_seconds: int = 3600) -> str:
    ensure_bucket(client)
    return client.presigned_get_object(settings.minio_bucket, object_name, expires=expires_seconds)


def remove_object(client: Minio, object_name: str) -> None:
    try:
        client.remove_object(settings.minio_bucket, object_name)
    except Exception:
        return
