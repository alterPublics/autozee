import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Boolean, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from autozee.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return uuid.uuid4().hex


class ScrapeJob(Base):
    __tablename__ = "scrape_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_new_id)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    start_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_datetime: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending"
    )
    celery_task_id: Mapped[str | None] = mapped_column(String(255))
    items_collected: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    max_items: Mapped[int | None] = mapped_column(Integer)
    max_posts: Mapped[int | None] = mapped_column(Integer)
    max_comments: Mapped[int | None] = mapped_column(Integer)
    collect_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="posts")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    items: Mapped[list["ScrapeItem"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class ScrapeItem(Base):
    __tablename__ = "scrape_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("scrape_jobs.id"), nullable=False, index=True
    )
    item_id: Mapped[str] = mapped_column(String(255), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    data: Mapped[dict] = mapped_column(JSON, nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text)
    item_type: Mapped[str] = mapped_column(String(20), nullable=False, default="post")
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow
    )
    is_partial: Mapped[bool] = mapped_column(Boolean, default=False)

    job: Mapped["ScrapeJob"] = relationship(back_populates="items")
