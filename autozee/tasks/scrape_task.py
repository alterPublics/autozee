"""Celery task that orchestrates a scraping job."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from autozee.celery_app import celery
from autozee.config import settings
from autozee.models.scrape import ScrapeItem, ScrapeJob

logger = logging.getLogger(__name__)

# Synchronous engine for use inside the Celery worker
_sync_db_url = settings.database_url.replace("+aiosqlite", "")
_sync_engine = create_engine(_sync_db_url)


@event.listens_for(_sync_engine, "connect")
def _set_sqlite_pragma(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()

# Patterns to strip from error messages before exposing via API
_SENSITIVE_PATTERNS = re.compile(
    r"(/[\w/.-]+\.py|redis://\S+|sqlite:///\S+|password=\S+)", re.IGNORECASE
)


def _sanitize_error(exc: Exception) -> str:
    """Return a user-safe error message without file paths or connection strings."""
    msg = f"{type(exc).__name__}: {exc}"
    msg = _SENSITIVE_PATTERNS.sub("[redacted]", msg)
    return msg[:500]


def _get_scraper(platform: str):
    """Return the appropriate platform scraper instance."""
    from autozee.scraper.platforms.gab import GabScraper
    from autozee.scraper.platforms.instagram import InstagramScraper
    from autozee.scraper.platforms.linkedin import LinkedInScraper
    from autozee.scraper.platforms.tiktok import TikTokScraper
    from autozee.scraper.platforms.twitter import TwitterScraper

    scrapers = {
        "gab": GabScraper,
        "tiktok": TikTokScraper,
        "twitter": TwitterScraper,
        "linkedin": LinkedInScraper,
        "instagram": InstagramScraper,
    }
    cls = scrapers.get(platform)
    if not cls:
        raise ValueError(f"Unknown platform: {platform}")
    return cls()


def _update_job(job_id: str, **kwargs) -> None:
    """Update a job's fields synchronously."""
    with Session(_sync_engine) as session:
        job = session.get(ScrapeJob, job_id)
        if job:
            for k, v in kwargs.items():
                setattr(job, k, v)
            session.commit()


def _save_items(
    job_id: str,
    platform: str,
    items: dict[str, dict],
    start_dt: datetime | None,
    end_dt: datetime | None,
) -> int:
    """Persist collected items to the database, applying date filtering."""
    saved = 0
    skipped_date = 0
    logger.info("_save_items: %d items to process", len(items))
    with Session(_sync_engine) as session:
        for item_id, item_data in items.items():
            # Post-hoc date filtering
            if start_dt or end_dt:
                item_ts = _extract_timestamp(item_data, platform)
                if item_ts:
                    if start_dt and item_ts < start_dt:
                        skipped_date += 1
                        continue
                    if end_dt and item_ts > end_dt:
                        skipped_date += 1
                        continue

            # Use .get() instead of .pop() to avoid mutating the shared dict
            source_url = item_data.get("_autozee_source_url")

            # Copy data without internal keys before persisting
            clean_data = {
                k: v for k, v in item_data.items() if not k.startswith("_autozee_")
            }

            item_type = item_data.get("_autozee_item_type", "post")

            scrape_item = ScrapeItem(
                job_id=job_id,
                item_id=str(item_id),
                platform=platform,
                data=clean_data,
                source_url=source_url,
                item_type=item_type,
                is_partial=bool(item_data.get("_zs_partial", False)),
            )
            session.add(scrape_item)
            saved += 1

        session.commit()
    logger.info("_save_items: saved=%d, skipped_date=%d", saved, skipped_date)
    return saved


def _extract_timestamp(item: dict, platform: str) -> datetime | None:
    """Try to extract a creation timestamp from an item."""
    # TikTok
    create_time = item.get("createTime")
    if create_time:
        try:
            return datetime.fromtimestamp(int(create_time), tz=timezone.utc)
        except (ValueError, TypeError, OSError):
            pass

    # Twitter — legacy.created_at
    legacy = item.get("legacy", {})
    if isinstance(legacy, dict):
        created_at = legacy.get("created_at")
        if created_at:
            try:
                # "Wed Oct 10 20:19:24 +0000 2018"
                return datetime.strptime(
                    created_at, "%a %b %d %H:%M:%S %z %Y"
                )
            except (ValueError, TypeError):
                pass

    # Instagram — taken_at
    taken_at = item.get("taken_at")
    if taken_at:
        try:
            return datetime.fromtimestamp(int(taken_at), tz=timezone.utc)
        except (ValueError, TypeError, OSError):
            pass

    # Gab — created_at (ISO format)
    gab_created = item.get("created_at")
    if isinstance(gab_created, str):
        try:
            return datetime.fromisoformat(gab_created.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            pass

    # LinkedIn — actor timestamp or publishedAt (milliseconds)
    published_at = item.get("publishedAt")
    if published_at:
        try:
            return datetime.fromtimestamp(int(published_at) / 1000, tz=timezone.utc)
        except (ValueError, TypeError, OSError):
            pass

    # LinkedIn comments — createdAt (epoch milliseconds)
    created_at_ms = item.get("createdAt")
    if isinstance(created_at_ms, (int, float)):
        try:
            return datetime.fromtimestamp(int(created_at_ms) / 1000, tz=timezone.utc)
        except (ValueError, TypeError, OSError):
            pass

    return None


async def _run_scrape_async(
    job_id: str,
    platform: str,
    query: str,
    credentials: dict[str, str],
    start_datetime: str | None,
    end_datetime: str | None,
    max_items: int,
    max_posts: int | None = None,
    max_comments: int | None = None,
    language: str | None = None,
    collect_mode: str = "posts",
) -> None:
    from autozee.scraper.browser import close_browser, launch_browser
    from autozee.scraper.interceptor import ResponseInterceptor

    scraper = _get_scraper(platform)
    interceptor = ResponseInterceptor(scraper)

    # Resolve effective limits: max_posts/max_comments override max_items
    effective_max_posts = max_posts if max_posts is not None else max_items
    effective_max_comments = max_comments if max_comments is not None else max_items

    start_dt = (
        datetime.fromisoformat(start_datetime) if start_datetime else None
    )
    end_dt = (
        datetime.fromisoformat(end_datetime) if end_datetime else None
    )

    _update_job(job_id, status="running", started_at=datetime.now(timezone.utc))

    pw = browser = context = page = None
    try:
        pw, browser, context, page = await launch_browser()
        interceptor.attach(page)

        # Login
        login_ok = await scraper.login(page, credentials)
        if not login_ok:
            # Capture diagnostics
            current_url = page.url
            page_title = await page.title()
            logger.error(
                "Login failed for job %s: url=%s title=%s",
                job_id, current_url, page_title,
            )
            # Try to capture page text and screenshot for clues
            try:
                body_text = await page.inner_text("body")
                logger.error("Page body (truncated): %s", body_text[:1000])
            except Exception:
                pass
            try:
                await page.screenshot(path=f"/app/data/login_fail_{job_id}.png")
                logger.error("Screenshot saved to /app/data/login_fail_%s.png", job_id)
            except Exception:
                pass
            _update_job(
                job_id,
                status="failed",
                error_message=f"Login failed (landed on: {current_url})",
                completed_at=datetime.now(timezone.utc),
            )
            return

        # Search and scroll — interceptor collects items in background
        await scraper.search(
            page, query, start_dt, end_dt, max_items, interceptor.items,
            language=language,
            collect_mode=collect_mode,
            max_posts=effective_max_posts,
            max_comments=effective_max_comments,
        )

        # Persist items
        saved = _save_items(job_id, platform, interceptor.items, start_dt, end_dt)

        _update_job(
            job_id,
            status="completed",
            items_collected=saved,
            completed_at=datetime.now(timezone.utc),
        )

    except Exception as exc:
        logger.exception("Scrape task failed for job %s", job_id)
        _update_job(
            job_id,
            status="failed",
            error_message=_sanitize_error(exc),
            completed_at=datetime.now(timezone.utc),
        )
    finally:
        # Close whatever was successfully created, even on partial failure
        if context:
            try:
                await context.close()
            except Exception:
                pass
        if browser:
            try:
                await browser.close()
            except Exception:
                pass
        if pw:
            try:
                await pw.stop()
            except Exception:
                pass


@celery.task(name="autozee.tasks.scrape_task.run_scrape", bind=True)
def run_scrape(
    self,
    job_id: str,
    platform: str,
    query: str,
    encrypted_credentials: str,
    start_datetime: str | None = None,
    end_datetime: str | None = None,
    max_items: int = 500,
    max_posts: int | None = None,
    max_comments: int | None = None,
    language: str | None = None,
    collect_mode: str = "posts",
) -> None:
    """Entry point called by Celery.  Runs the async scrape in a new event loop."""
    from autozee.crypto import decrypt_credentials

    credentials = decrypt_credentials(encrypted_credentials)

    asyncio.run(
        _run_scrape_async(
            job_id=job_id,
            platform=platform,
            query=query,
            credentials=credentials,
            start_datetime=start_datetime,
            end_datetime=end_datetime,
            max_items=max_items,
            max_posts=max_posts,
            max_comments=max_comments,
            language=language,
            collect_mode=collect_mode,
        )
    )
