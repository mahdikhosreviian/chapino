"""Celery tasks for notification delivery and due retries."""

from __future__ import annotations

from celery import shared_task

from . import services


@shared_task(bind=True, max_retries=0)
def process_notification_delivery(self, delivery_id: str):
    delivery = services.process_delivery(delivery_id)
    return delivery.status if delivery is not None else None


@shared_task
def retry_due_notification_deliveries(limit: int | None = None) -> int:
    ids = services.retry_due_deliveries(limit=limit)
    return len(ids)
