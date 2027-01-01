from celery import shared_task


@shared_task(name="common.ping")
def ping() -> str:
    """Minimal task used to verify Celery wiring in Sprint 0."""
    return "pong"
