"""Celery tasks for asynchronous report export generation."""

from __future__ import annotations

from celery import shared_task

from . import services


@shared_task(bind=True, max_retries=0)
def generate_report_export(self, job_id: str):
    job = services.process_report_export(job_id)
    return job.status if job is not None else "failed"
