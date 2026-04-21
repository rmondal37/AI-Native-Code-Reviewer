"""Celery application factory."""

from __future__ import annotations

from celery import Celery

from code_reviewer.config import settings

celery = Celery(
    "code_reviewer",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

celery.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,  # re-deliver if worker crashes before ack
    worker_prefetch_multiplier=1,  # one job at a time per worker
    task_reject_on_worker_lost=True,
    task_soft_time_limit=600,  # 10-minute soft limit
    task_time_limit=660,  # 11-minute hard kill
    result_expires=86400,  # 24h
    task_default_queue="celery",  # ensure server and worker use same queue
)

celery.autodiscover_tasks(["code_reviewer.tasks"])

# Explicit import to ensure task registration
from code_reviewer.tasks import worker  # noqa: E402, F401
