from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    app_name: str = "ai-video-pipeline-platform"
    env: str = "dev"

    database_url: str = "postgresql+asyncpg://app:app@postgres:5432/app"
    redis_url: str = "redis://redis:6379/0"

    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_exp_minutes: int = 60 * 24

    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_secure: bool = False
    minio_bucket: str = "assets"

    disable_minio: bool = False

    clamav_host: str = "clamav"
    clamav_port: int = 3310
    enable_clamav: bool = True

    login_rate_limit: str = "10/second"
    upload_rate_limit: str = "5/second"
    run_rate_limit: str = "2/second"

    sensitive_words: str = "" 

    celery_task_always_eager: bool = False
    disable_async_tasks: bool = False
    upload_tmp_dir: str = "/tmp/ai-video-uploads"
    max_video_size_mb: int = 500

    bootstrap_admin_email: str = "admin@example.com"
    bootstrap_admin_password: str = "admin123456"

    cors_origins: str = "http://localhost:5173,http://localhost:4173"

    class Config:
        env_file = ".env"


settings = Settings()
