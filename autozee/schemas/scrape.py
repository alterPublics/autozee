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
    max_items: int = Field(default=500, ge=1, le=10000)


class ScrapeJobResponse(BaseModel):
    id: str
    platform: str
    query: str
    start_datetime: datetime | None
    end_datetime: datetime | None
    status: str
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
    collected_at: datetime
    is_partial: bool

    model_config = {"from_attributes": True}


class PaginatedItems(BaseModel):
    items: list[ScrapeItemResponse]
    total: int
    offset: int
    limit: int
