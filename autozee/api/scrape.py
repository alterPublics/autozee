import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autozee.auth import require_api_key
from autozee.crypto import encrypt_credentials
from autozee.database import get_db
from autozee.models.scrape import ScrapeItem, ScrapeJob
from autozee.schemas.scrape import (
    PaginatedItems,
    ScrapeItemResponse,
    ScrapeJobResponse,
    ScrapeRequest,
)

router = APIRouter(
    prefix="/api/scrape",
    tags=["scrape"],
    dependencies=[Depends(require_api_key)],
)


@router.post("", response_model=ScrapeJobResponse, status_code=201)
async def create_scrape_job(
    request: ScrapeRequest, db: AsyncSession = Depends(get_db)
):
    job = ScrapeJob(
        platform=request.platform,
        query=request.query,
        start_datetime=request.start_datetime,
        end_datetime=request.end_datetime,
        max_items=request.max_items,
        max_posts=request.max_posts,
        max_comments=request.max_comments,
        collect_mode=request.collect_mode,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    from autozee.tasks.scrape_task import run_scrape

    # Encrypt credentials so they are not stored as plaintext in Redis
    encrypted = encrypt_credentials(request.credentials.model_dump())

    task = run_scrape.delay(
        job_id=job.id,
        platform=request.platform,
        query=request.query,
        encrypted_credentials=encrypted,
        start_datetime=request.start_datetime.isoformat()
        if request.start_datetime
        else None,
        end_datetime=request.end_datetime.isoformat()
        if request.end_datetime
        else None,
        max_items=request.max_items,
        max_posts=request.max_posts,
        max_comments=request.max_comments,
        language=request.language,
        collect_mode=request.collect_mode,
    )

    job.celery_task_id = task.id
    await db.commit()
    await db.refresh(job)

    return job


@router.get("/{job_id}", response_model=ScrapeJobResponse)
async def get_scrape_job(job_id: str, db: AsyncSession = Depends(get_db)):
    job = await db.get(ScrapeJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/{job_id}/results", response_model=PaginatedItems)
async def get_scrape_results(
    job_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    job = await db.get(ScrapeJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    total_q = select(func.count()).where(ScrapeItem.job_id == job_id)
    total = (await db.execute(total_q)).scalar_one()

    items_q = (
        select(ScrapeItem)
        .where(ScrapeItem.job_id == job_id)
        .order_by(ScrapeItem.id)
        .offset(offset)
        .limit(limit)
    )
    result = await db.execute(items_q)
    items = result.scalars().all()

    return PaginatedItems(
        items=[ScrapeItemResponse.model_validate(i) for i in items],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/{job_id}/results/export")
async def export_scrape_results(job_id: str, db: AsyncSession = Depends(get_db)):
    job = await db.get(ScrapeJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    async def generate():
        batch_size = 500
        offset = 0
        while True:
            q = (
                select(ScrapeItem)
                .where(ScrapeItem.job_id == job_id)
                .order_by(ScrapeItem.id)
                .offset(offset)
                .limit(batch_size)
            )
            result = await db.execute(q)
            items = result.scalars().all()
            if not items:
                break
            for item in items:
                yield json.dumps(item.data, default=str) + "\n"
            offset += batch_size

    return StreamingResponse(
        generate(),
        media_type="application/x-ndjson",
        headers={
            "Content-Disposition": f'attachment; filename="{job_id}.ndjson"'
        },
    )


@router.post("/{job_id}/cancel", response_model=ScrapeJobResponse)
async def cancel_scrape_job(job_id: str, db: AsyncSession = Depends(get_db)):
    job = await db.get(ScrapeJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if job.status not in ("pending", "running"):
        raise HTTPException(
            status_code=400, detail=f"Cannot cancel job with status '{job.status}'"
        )

    if job.celery_task_id:
        from autozee.celery_app import celery

        celery.control.revoke(job.celery_task_id, terminate=True)

    job.status = "cancelled"
    await db.commit()
    await db.refresh(job)

    return job
