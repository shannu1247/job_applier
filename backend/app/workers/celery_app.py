"""Celery application. Real tasks (parsing, LLM, Gmail, Excel) arrive in later phases."""

from celery import Celery

from app.core.config import get_settings
from app.core.logging import setup_logging

settings = get_settings()

celery_app = Celery("job_applier", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    # A task is acknowledged only after it finishes, so a crash re-queues it.
    # Tasks that must never run twice (Gmail send) will add their own guards.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_hijack_root_logger=False,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
)


@celery_app.on_after_configure.connect
def _configure_logging(**_: object) -> None:
    setup_logging(settings.log_level)


@celery_app.task(name="system.ping")
def ping() -> str:
    """Round-trip check used by the integration test."""
    return "pong"
