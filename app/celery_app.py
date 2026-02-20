from celery import Celery

from app.config import settings


celery_app = Celery(
    "pipeline",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery_app.conf.update(
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=True,
)

from app.tasks import workflow as _workflow
