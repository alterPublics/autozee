from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator


class Credentials(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)

    model_config = {"extra": "allow"}


class ScrapeRequest(BaseModel):
    platform: str = Field(..., pattern="^(tiktok|instagram|twitter|linkedin|gab)$")
    query: str = Field(..., min_length=1)
    start_datetime: datetime | None = None
    end_datetime: datetime | None = None
    credentials: Credentials = Field(..., description="Login credentials (must include username and password)")
    language: str | None = Field(default=None, description="ISO 639-1 language code to filter results (e.g. 'da' for Danish). Currently supported on Twitter only.")
    max_items: int = Field(default=500, ge=1, le=10000)
    max_posts: int | None = Field(default=None, ge=1, le=10000, description="Max posts to collect. Overrides max_items for posts when set.")
    max_comments: int | None = Field(default=None, ge=1, le=10000, description="Max comments to collect. Overrides max_items for comments when set.")
    collect_mode: str = Field(default="posts", pattern="^(posts|comments|both)$")


class ScrapeJobResponse(BaseModel):
    id: str
    platform: str
    query: str
    start_datetime: datetime | None
    end_datetime: datetime | None
    status: str
    max_posts: int | None = None
    max_comments: int | None = None
    collect_mode: str
    celery_task_id: str | None = None
    items_collected: int
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class ScrapeItemResponse(BaseModel):
    id: int
    item_id: str
    platform: str
    data: dict[str, Any]
    source_url: str | None
    item_type: str
    collected_at: datetime
    is_partial: bool

    model_config = {"from_attributes": True}


class PaginatedItems(BaseModel):
    items: list[ScrapeItemResponse]
    total: int
    offset: int
    limit: int
