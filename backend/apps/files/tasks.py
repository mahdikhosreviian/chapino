"""Celery tasks for private file processing and upload cleanup."""

from __future__ import annotations

from celery import shared_task

from . import services
from .constants import ProcessingJobStatus


@shared_task(bind=True, max_retries=3)
def process_file_version_task(self, version_id: str):
    """Verify stored bytes and trigger the automatic prepress baseline."""

    from apps.prepress.services import run_automatic_inspection

    try:
        job = services.run_file_processing(version_id)
        if job.status == ProcessingJobStatus.SUCCEEDED:
            run_automatic_inspection(version_id)
        return job.status
    except Exception as exc:  # pragma: no cover - retry path tested via mock
        if self.request.retries < self.max_retries:
            raise self.retry(
                exc=exc, countdown=min(60, 5 * (self.request.retries + 1))
            )
        services.record_processing_failure(
            version_id,
            "processing_error",
            "File processing failed after bounded retries.",
        )
        return ProcessingJobStatus.FAILED


@shared_task
def cleanup_expired_upload_sessions_task(limit: int = 100) -> int:
    return services.cleanup_expired_upload_sessions(limit=limit)
