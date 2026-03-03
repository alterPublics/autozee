import secrets

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite+aiosqlite:///./data/autozee.db"
    redis_url: str = "redis://redis:6379/0"
    celery_broker_url: str = "redis://redis:6379/0"
    celery_result_backend: str = "redis://redis:6379/0"
    playwright_headless: bool = True
    proxy_url: str | None = None

    # API authentication — set a strong key in .env for production
    api_key: str = secrets.token_urlsafe(32)

    # Fernet key for encrypting credentials in transit via Redis.
    # Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # If not set, a random key is generated (works for single-instance only).
    credential_encryption_key: str = ""

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
