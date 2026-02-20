import json

import redis

from app.config import settings


def publish_progress(run_id: str, payload: dict) -> None:
    r = redis.Redis.from_url(settings.redis_url)
    r.publish(f"run:{run_id}", json.dumps(payload, ensure_ascii=False))
