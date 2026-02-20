import importlib
import os
import sys
import tempfile

import pytest_asyncio
from httpx import ASGITransport, AsyncClient


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _reload_app_modules():
    for name in list(sys.modules.keys()):
        if name == "app" or name.startswith("app."):
            del sys.modules[name]


@pytest_asyncio.fixture
async def client():
    with tempfile.TemporaryDirectory() as td:
        db_path = os.path.join(td, "test.db")
        os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
        os.environ["REDIS_URL"] = "redis://localhost:6379/15"
        os.environ["DISABLE_ASYNC_TASKS"] = "true"
        os.environ["DISABLE_MINIO"] = "true"
        os.environ["ENABLE_CLAMAV"] = "false"
        os.environ["JWT_SECRET"] = "test-secret"
        os.environ["RUN_RATE_LIMIT"] = "100/second"
        os.environ["BOOTSTRAP_ADMIN_EMAIL"] = "admin@test.com"
        os.environ["BOOTSTRAP_ADMIN_PASSWORD"] = "admin123456"

        _reload_app_modules()
        app_main = importlib.import_module("app.main")
        app = app_main.app

        await app.router.startup()
        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as ac:
                yield ac
        finally:
            await app.router.shutdown()
