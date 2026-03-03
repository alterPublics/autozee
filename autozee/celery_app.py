from celery import Celery

from autozee.config import settings

celery = Celery(
    "autozee",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery.conf.update(
    worker_concurrency=1,
    worker_max_tasks_per_child=5,
    task_soft_time_limit=1800,  # 30 min
    task_time_limit=3600,  # 60 min
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
)

celery.autodiscover_tasks(["autozee.tasks"])
