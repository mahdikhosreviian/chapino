"""Real PostgreSQL concurrency tests for Sprint 8.

Each worker opens an independent connection, waits on a barrier so operations
genuinely overlap and commits independently. Advisory locks, row locks, unique
constraints and triggers arbitrate conflicts.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog, DataAccessLog
from apps.customers import constants as customer_constants
from apps.customers import errors as customer_errors
from apps.customers import services as customer_services
from apps.customers.models import (
    CustomerActivity,
    CustomerCreditAccount,
    OrganizationMember,
    OrganizationRole,
)
from apps.files.storage import remove_storage_key, storage_key_exists
from apps.notifications import constants as notification_constants
from apps.notifications import errors as notification_errors
from apps.notifications import services as notification_services
from apps.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
    NotificationProvider,
)
from apps.reports import constants as report_constants
from apps.reports import errors as report_errors
from apps.reports import services as report_services
from apps.reports.models import ReportExportJob
from apps.support import constants as support_constants
from apps.support import errors as support_errors
from apps.support import services as support_services
from apps.support.models import (
    Conversation,
    ConversationMessage,
    ConversationParticipant,
    ModerationEvent,
    SupportTicket,
    TicketAttachment,
    TicketMessage,
)
from tests.sprint8_helpers import (
    all_customer_staff,
    all_notification_staff,
    all_report_staff,
    all_support_staff,
    key,
    make_conversation,
    make_customer,
    make_delivery,
    make_export_job,
    make_notification,
    make_org_role,
    make_provider,
    make_template,
    make_ticket,
)

pytestmark = pytest.mark.django_db(transaction=True)

BARRIER_TIMEOUT = 20


def _run_in_thread(barrier, callable_):
    def runner():
        try:
            barrier.wait(timeout=BARRIER_TIMEOUT)
            return callable_()
        except Exception as exc:  # returned to main thread for assertions
            return exc
        finally:
            connections.close_all()

    return runner


def _execute_pair(first, second):
    barrier = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_run_in_thread(barrier, first)),
            executor.submit(_run_in_thread(barrier, second)),
        ]
        return [future.result(timeout=90) for future in futures]


def _split_results(results):
    successes = [
        result for result in results if not isinstance(result, Exception)
    ]
    failures = [result for result in results if isinstance(result, Exception)]
    return successes, failures


# --- Notifications -----------------------------------------------------------


def test_concurrent_dispatch_idempotency_and_conflicting_payload(monkeypatch):
    monkeypatch.setattr(
        notification_services, "_enqueue_deliveries", lambda ids: None
    )
    actor = all_notification_staff()
    make_template(
        actor=actor,
        code="race_dispatch_inapp",
        event_type="order_registered",
        channel="in_app",
    )
    recipient = make_customer().user
    recipient_id = recipient.pk
    customer_id = recipient.customer_profile.pk
    context = {
        "order_number": "ORD-RACE-1",
        "customer_name": "Synthetic Racing",
    }
    replay_key = key("race-dispatch")

    def dispatch(context_snapshot, key_value):
        return notification_services.dispatch_event(
            recipient=User.objects.get(pk=recipient_id),
            customer=None,
            event_type="order_registered",
            context=context_snapshot,
            idempotency_key=key_value,
            source_type="order",
            source_id="ORD-RACE-1",
            request_id="req-race-dispatch",
        )

    results = _execute_pair(
        lambda: dispatch(context, replay_key),
        lambda: dispatch(dict(context), replay_key),
    )
    successes, failures = _split_results(results)
    assert not failures, failures
    assert len(successes) == 2
    created_flags = sorted(created for _notification, created in successes)
    assert created_flags == [False, True]
    assert successes[0][0].pk == successes[1][0].pk

    notifications = Notification.objects.filter(
        recipient_id=recipient_id, idempotency_key=replay_key
    )
    assert notifications.count() == 1
    notification = notifications.get()
    assert notification.customer_id in (None, customer_id)
    assert notification.payload == context
    deliveries = NotificationDelivery.objects.filter(notification=notification)
    assert deliveries.count() == 1
    delivery = deliveries.get()
    assert delivery.channel == notification_constants.Channel.IN_APP
    assert delivery.status == notification_constants.DeliveryStatus.PENDING
    assert delivery.attempt_count == 0

    # Reusing the same key with a different payload conflicts under the lock.
    conflict_key = key("race-dispatch-conflict")
    context_a = {
        "order_number": "ORD-RACE-A",
        "customer_name": "Synthetic Racing A",
    }
    context_b = {
        "order_number": "ORD-RACE-B",
        "customer_name": "Synthetic Racing B",
    }
    conflict_results = _execute_pair(
        lambda: dispatch(context_a, conflict_key),
        lambda: dispatch(context_b, conflict_key),
    )
    conflict_successes, conflict_failures = _split_results(conflict_results)
    assert len(conflict_successes) == 1, conflict_results
    assert conflict_successes[0][1] is True
    assert len(conflict_failures) == 1, conflict_results
    assert isinstance(
        conflict_failures[0], notification_errors.NotificationConflict
    )
    conflict_rows = Notification.objects.filter(
        recipient_id=recipient_id, idempotency_key=conflict_key
    )
    assert conflict_rows.count() == 1
    winner = conflict_rows.get()
    assert winner.payload in (context_a, context_b)
    assert NotificationDelivery.objects.filter(
        notification=winner
    ).count() == 1


def test_concurrent_provider_default_and_creation_keep_single_default(monkeypatch):
    actor_one = all_notification_staff()
    actor_two = all_notification_staff()
    first = make_provider(actor=actor_one, channel="in_app", is_default=False)
    second = make_provider(actor=actor_one, channel="in_app", is_default=False)
    notification_services.update_provider(
        actor=actor_one,
        provider_id=second.id,
        data={"is_default": True},
        request_id="race-provider-prime",
    )

    original_lock = notification_services._lock_provider_catalog
    gate = threading.Barrier(2)

    def synchronized_lock():
        gate.wait(timeout=BARRIER_TIMEOUT)
        return original_lock()

    monkeypatch.setattr(
        notification_services, "_lock_provider_catalog", synchronized_lock
    )

    # The current default row is updated while another provider becomes the
    # default on the same channel. Both must serialize without deadlock.
    results = _execute_pair(
        lambda: notification_services.update_provider(
            actor=User.objects.get(pk=actor_one.pk),
            provider_id=first.id,
            data={"is_default": True},
            request_id="race-provider-first",
        ),
        lambda: notification_services.update_provider(
            actor=User.objects.get(pk=actor_two.pk),
            provider_id=second.id,
            data={
                "is_default": True,
                "notes": "Synthetic concurrent provider note",
            },
            request_id="race-provider-second",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 2, results
    assert not failures, failures
    defaults = NotificationProvider.objects.filter(
        channel="in_app", is_default=True
    )
    assert defaults.count() == 1
    assert defaults.get().pk in (first.pk, second.pk)
    assert AuditLog.objects.filter(
        action=notification_constants.OPERATION_PROVIDER_UPDATE,
        entity_id__in=[str(first.pk), str(second.pk)],
        request_id__in=["race-provider-first", "race-provider-second"],
    ).count() == 2

    # Concurrent default-preserving creations also leave one default.
    code_one = f"race_provider_{uuid4().hex[:10]}"
    code_two = f"race_provider_{uuid4().hex[:10]}"
    creation_results = _execute_pair(
        lambda: notification_services.create_provider(
            actor=User.objects.get(pk=actor_one.pk),
            data={
                "channel": "in_app",
                "code": code_one,
                "name": "Synthetic Race Provider One",
                "provider_kind": "in_app_internal",
                "is_active": True,
                "is_default": True,
            },
            request_id="race-provider-create-one",
        ),
        lambda: notification_services.create_provider(
            actor=User.objects.get(pk=actor_two.pk),
            data={
                "channel": "in_app",
                "code": code_two,
                "name": "Synthetic Race Provider Two",
                "provider_kind": "in_app_internal",
                "is_active": True,
                "is_default": True,
            },
            request_id="race-provider-create-two",
        ),
    )
    created_successes, created_failures = _split_results(creation_results)
    assert len(created_successes) == 2, creation_results
    assert not created_failures, created_failures
    assert NotificationProvider.objects.filter(code__in=[code_one, code_two]).count() == 2
    defaults = NotificationProvider.objects.filter(
        channel="in_app", is_default=True
    )
    assert defaults.count() == 1
    assert defaults.get().code in (code_one, code_two)


def test_concurrent_preference_updates_single_row_and_single_audit():
    recipient = make_customer().user
    user_id = recipient.pk

    def set_pref(enabled: bool, request_id: str):
        return notification_services.set_preference(
            actor=User.objects.get(pk=user_id),
            channel="in_app",
            event_type="order_registered",
            is_enabled=enabled,
            request_id=request_id,
        )

    results = _execute_pair(
        lambda: set_pref(False, "race-preference-disable-1"),
        lambda: set_pref(False, "race-preference-disable-2"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 2, results
    assert not failures, failures
    preferences = NotificationPreference.objects.filter(
        user_id=user_id, channel="in_app", event_type="order_registered"
    )
    assert preferences.count() == 1
    preference = preferences.get()
    assert preference.is_enabled is False
    audits = AuditLog.objects.filter(
        action="notifications.preference.updated",
        entity_type="NotificationPreference",
        entity_id=str(preference.id),
    )
    assert audits.count() == 1

    enable_results = _execute_pair(
        lambda: set_pref(True, "race-preference-enable-1"),
        lambda: set_pref(True, "race-preference-enable-2"),
    )
    enabled_successes, enabled_failures = _split_results(enable_results)
    assert len(enabled_successes) == 2, enable_results
    assert not enabled_failures, enabled_failures
    preference.refresh_from_db()
    assert preference.is_enabled is True
    audits = AuditLog.objects.filter(
        action="notifications.preference.updated",
        entity_type="NotificationPreference",
        entity_id=str(preference.id),
    )
    assert audits.count() == 2


def test_concurrent_delivery_processing_claims_once():
    staff = all_notification_staff()
    provider = notification_services.create_provider(
        actor=staff,
        data={
            "channel": "in_app",
            "code": f"race_delivery_{uuid4().hex[:10]}",
            "name": "Synthetic Race Delivery Provider",
            "provider_kind": "in_app_internal",
            "is_active": True,
            "is_default": True,
        },
        request_id="race-delivery-provider",
    )
    notification = make_notification()
    delivery = make_delivery(
        notification=notification,
        channel="in_app",
        provider=provider,
        status=notification_constants.DeliveryStatus.PENDING,
        attempt_count=0,
        max_attempts=3,
    )

    results = _execute_pair(
        lambda: notification_services.process_delivery(delivery.id),
        lambda: notification_services.process_delivery(delivery.id),
    )
    successes, failures = _split_results(results)
    assert not failures, failures
    processed = [result for result in successes if result is not None]
    assert len(processed) == 1, results
    assert processed[0].status == notification_constants.DeliveryStatus.SENT
    assert processed[0].attempt_count == 1
    delivery.refresh_from_db()
    assert delivery.status == notification_constants.DeliveryStatus.SENT
    assert delivery.attempt_count == 1
    assert delivery.sent_at is not None
    assert delivery.provider_message_id == f"in_app:{notification.id}"


def test_concurrent_retry_delivery_serializes_row_lock(monkeypatch):
    monkeypatch.setattr(
        notification_services, "_enqueue_deliveries", lambda ids: None
    )
    actor_one = all_notification_staff()
    actor_two = all_notification_staff()
    delivery = make_delivery(
        status=notification_constants.DeliveryStatus.FAILED,
        attempt_count=3,
        max_attempts=3,
        next_retry_at=timezone.now() - timedelta(seconds=1),
        last_error_code="provider_error",
        last_error_message="Synthetic failure",
    )

    results = _execute_pair(
        lambda: notification_services.retry_delivery(
            actor=User.objects.get(pk=actor_one.pk),
            delivery_id=delivery.id,
            request_id="race-retry-delivery-1",
        ),
        lambda: notification_services.retry_delivery(
            actor=User.objects.get(pk=actor_two.pk),
            delivery_id=delivery.id,
            request_id="race-retry-delivery-2",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], notification_errors.NotificationConflict)
    delivery.refresh_from_db()
    assert delivery.status == notification_constants.DeliveryStatus.PENDING
    assert delivery.attempt_count == 0
    assert delivery.next_retry_at is None
    assert delivery.sent_at is None
    assert delivery.last_error_code == ""
    assert delivery.last_error_message == ""
    assert AuditLog.objects.filter(
        action=notification_constants.OPERATION_DELIVERY_RETRY,
        entity_type="NotificationDelivery",
        entity_id=str(delivery.id),
    ).count() == 1


# --- Reports ------------------------------------------------------------------


def test_concurrent_export_creation_idempotency_and_conflict(monkeypatch):
    monkeypatch.setattr(report_services, "_enqueue_export", lambda job_id: None)
    actor = all_report_staff()
    actor_id = actor.pk
    params = {"start_date": "2026-01-01", "end_date": "2026-01-31"}
    replay_key = key("race-export")

    def create(params_snapshot, key_value, report_code="orders_overview"):
        return report_services.create_export_job(
            actor=User.objects.get(pk=actor_id),
            report_code=report_code,
            export_format=report_constants.EXPORT_FORMAT_CSV,
            params=params_snapshot,
            idempotency_key=key_value,
            request_id="req-race-export",
        )

    results = _execute_pair(
        lambda: create(params, replay_key),
        lambda: create(dict(params), replay_key),
    )
    successes, failures = _split_results(results)
    assert not failures, failures
    assert len(successes) == 2
    created_flags = sorted(created for _job, created in successes)
    assert created_flags == [False, True]
    assert successes[0][0].pk == successes[1][0].pk
    jobs = ReportExportJob.objects.filter(
        requested_by_id=actor_id, idempotency_key=replay_key
    )
    assert jobs.count() == 1
    job = jobs.get()
    assert job.status == report_constants.ExportStatus.PENDING
    assert job.report_code == "orders_overview"
    assert AuditLog.objects.filter(
        action=report_constants.OPERATION_EXPORT_REQUESTED,
        entity_type="ReportExportJob",
        entity_id=str(job.id),
    ).count() == 1

    conflict_key = key("race-export-conflict")
    params_b = {"start_date": "2026-02-01", "end_date": "2026-02-28"}
    conflict_results = _execute_pair(
        lambda: create(params, conflict_key),
        lambda: create(params_b, conflict_key),
    )
    conflict_successes, conflict_failures = _split_results(conflict_results)
    assert len(conflict_successes) == 1, conflict_results
    assert conflict_successes[0][1] is True
    assert len(conflict_failures) == 1, conflict_results
    assert isinstance(conflict_failures[0], report_errors.ReportConflict)
    conflict_jobs = ReportExportJob.objects.filter(
        requested_by_id=actor_id, idempotency_key=conflict_key
    )
    assert conflict_jobs.count() == 1
    winning_job = conflict_jobs.get()
    assert winning_job.parameters in (params, params_b)
    assert AuditLog.objects.filter(
        action=report_constants.OPERATION_EXPORT_REQUESTED,
        entity_type="ReportExportJob",
    ).count() == 2


def test_concurrent_export_processing_claims_once(monkeypatch):
    monkeypatch.setattr(report_services, "_enqueue_export", lambda job_id: None)
    actor = all_report_staff()
    job, created = make_export_job(
        actor=actor,
        report_code="orders_overview",
        params={"start_date": "2026-01-01", "end_date": "2026-01-31"},
        idempotency_key=key("race-export-process"),
    )
    assert created is True
    job.refresh_from_db()
    assert job.status == report_constants.ExportStatus.PENDING

    results = _execute_pair(
        lambda: report_services.process_report_export(job.id),
        lambda: report_services.process_report_export(job.id),
    )
    successes, failures = _split_results(results)
    assert not failures, failures
    processed = [result for result in successes if result is not None]
    assert len(processed) == 1, results
    assert processed[0].status == report_constants.ExportStatus.COMPLETED
    job.refresh_from_db()
    assert job.status == report_constants.ExportStatus.COMPLETED
    assert job.completed_at is not None
    assert job.storage_key
    assert storage_key_exists(job.storage_key)
    assert AuditLog.objects.filter(
        action=report_constants.OPERATION_EXPORT_COMPLETED,
        entity_type="ReportExportJob",
        entity_id=str(job.id),
    ).count() == 1
    assert AuditLog.objects.filter(
        action=report_constants.OPERATION_EXPORT_FAILED,
        entity_type="ReportExportJob",
        entity_id=str(job.id),
    ).count() == 0


# --- Support ------------------------------------------------------------------


def test_concurrent_ticket_close_and_message_serialize():
    customer = make_customer()
    ticket = make_ticket(customer=customer)
    closer = all_support_staff()
    messenger = all_support_staff()

    results = _execute_pair(
        lambda: support_services.update_ticket(
            actor=User.objects.get(pk=closer.pk),
            ticket_id=ticket.id,
            updates={"status": support_constants.TicketStatus.CLOSED},
            request_id="race-ticket-close",
        ),
        lambda: support_services.add_ticket_message(
            actor=User.objects.get(pk=messenger.pk),
            ticket_id=ticket.id,
            body="Synthetic concurrent ticket reply",
            request_id="race-ticket-message",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) in (1, 2), results
    assert len(failures) in (0, 1), results
    for failure in failures:
        assert isinstance(failure, support_errors.SupportConflict)
    closer_successes = [
        item for item in successes if isinstance(item, SupportTicket)
    ]
    assert len(closer_successes) == 1
    message_successes = [
        item for item in successes if isinstance(item, TicketMessage)
    ]
    assert len(message_successes) == len(successes) - 1
    ticket.refresh_from_db()
    assert ticket.status == support_constants.TicketStatus.CLOSED
    assert ticket.closed_at is not None
    assert ticket.closed_by_id == closer.pk
    messages = TicketMessage.objects.filter(ticket=ticket)
    assert messages.count() == len(message_successes)
    assert AuditLog.objects.filter(
        action=support_constants.ACTION_TICKET_UPDATE,
        entity_type="SupportTicket",
        entity_id=str(ticket.id),
    ).count() == 1
    assert AuditLog.objects.filter(
        action=support_constants.ACTION_TICKET_MESSAGE_CREATE,
        entity_type="TicketMessage",
    ).count() == len(message_successes)


def test_concurrent_ticket_close_updates_one_winner():
    customer = make_customer()
    ticket = make_ticket(customer=customer)
    actor_one = all_support_staff()
    actor_two = all_support_staff()

    results = _execute_pair(
        lambda: support_services.update_ticket(
            actor=User.objects.get(pk=actor_one.pk),
            ticket_id=ticket.id,
            updates={"status": support_constants.TicketStatus.CLOSED},
            request_id="race-ticket-close-a",
        ),
        lambda: support_services.update_ticket(
            actor=User.objects.get(pk=actor_two.pk),
            ticket_id=ticket.id,
            updates={"status": support_constants.TicketStatus.CLOSED},
            request_id="race-ticket-close-b",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], support_errors.SupportConflict)
    ticket.refresh_from_db()
    assert ticket.status == support_constants.TicketStatus.CLOSED
    assert ticket.closed_by_id in (actor_one.pk, actor_two.pk)
    assert AuditLog.objects.filter(
        action=support_constants.ACTION_TICKET_UPDATE,
        entity_type="SupportTicket",
        entity_id=str(ticket.id),
    ).count() == 1


def test_concurrent_moderation_hides_message_once():
    customer = make_customer()
    ticket = make_ticket(customer=customer)
    author = all_support_staff()
    message = support_services.add_ticket_message(
        actor=author,
        ticket_id=ticket.id,
        body="Synthetic message to moderate concurrently",
    )
    actor_one = all_support_staff()
    actor_two = all_support_staff()

    results = _execute_pair(
        lambda: support_services.moderate_content(
            actor=User.objects.get(pk=actor_one.pk),
            target_type=support_constants.ModerationTargetType.TICKET_MESSAGE,
            target_id=message.id,
            action=support_constants.ModerationAction.HIDDEN,
            reason="Synthetic concurrent moderation one",
            request_id="race-moderation-one",
        ),
        lambda: support_services.moderate_content(
            actor=User.objects.get(pk=actor_two.pk),
            target_type=support_constants.ModerationTargetType.TICKET_MESSAGE,
            target_id=message.id,
            action=support_constants.ModerationAction.HIDDEN,
            reason="Synthetic concurrent moderation two",
            request_id="race-moderation-two",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], support_errors.SupportConflict)
    message.refresh_from_db()
    assert message.moderation_status == support_constants.ModerationStatus.HIDDEN
    events = ModerationEvent.objects.filter(
        target_type=support_constants.ModerationTargetType.TICKET_MESSAGE,
        target_id=message.id,
    )
    assert events.count() == 1
    assert events.get().action == support_constants.ModerationAction.HIDDEN
    assert AuditLog.objects.filter(
        action=support_constants.ACTION_MODERATION_ACTION,
        entity_type="ModerationEvent",
    ).count() == 1


def test_concurrent_ticket_attachments_same_message():
    customer = make_customer()
    ticket = make_ticket(customer=customer)
    actor_one = all_support_staff()
    actor_two = all_support_staff()
    message = support_services.add_ticket_message(
        actor=actor_one,
        ticket_id=ticket.id,
        body="Synthetic message with concurrent attachments",
    )

    def upload(actor_id, request_id):
        return support_services.add_ticket_attachment(
            actor=User.objects.get(pk=actor_id),
            message_id=message.id,
            uploaded_file=SimpleUploadedFile(
                "synthetic.pdf",
                b"%PDF-1.4 synthetic concurrent attachment",
                content_type="application/pdf",
            ),
            request_id=request_id,
        )

    results = _execute_pair(
        lambda: upload(actor_one.pk, "race-attachment-one"),
        lambda: upload(actor_two.pk, "race-attachment-two"),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 2, results
    assert not failures, failures
    attachments = list(TicketAttachment.objects.filter(message=message))
    assert len(attachments) == 2
    assert len({row.storage_key for row in attachments}) == 2
    try:
        for attachment in attachments:
            assert attachment.detected_format == "pdf"
            assert attachment.size_bytes > 0
            assert storage_key_exists(attachment.storage_key)
        assert AuditLog.objects.filter(
            action=support_constants.ACTION_ATTACHMENT_CREATE,
            entity_type="TicketAttachment",
        ).count() == 2
        assert DataAccessLog.objects.filter(
            access_type=support_constants.DATA_ACCESS_TICKET,
            entity_type="SupportTicket",
            entity_id=str(ticket.id),
            reason="staff_support_attachment_upload",
        ).count() == 2
    finally:
        for attachment in attachments:
            remove_storage_key(attachment.storage_key)


def test_concurrent_conversation_messages_and_close_are_locked():
    customer = make_customer()
    conversation = make_conversation(customer=customer)
    actor_one = all_support_staff()
    actor_two = all_support_staff()

    message_results = _execute_pair(
        lambda: support_services.add_conversation_message(
            actor=User.objects.get(pk=actor_one.pk),
            conversation_id=conversation.id,
            body="Synthetic staff conversation message one",
            request_id="race-conversation-message-one",
        ),
        lambda: support_services.add_conversation_message(
            actor=User.objects.get(pk=actor_two.pk),
            conversation_id=conversation.id,
            body="Synthetic staff conversation message two",
            request_id="race-conversation-message-two",
        ),
    )
    message_successes, message_failures = _split_results(message_results)
    assert len(message_successes) == 2, message_results
    assert not message_failures, message_failures
    assert ConversationMessage.objects.filter(conversation=conversation).count() == 2
    participants = ConversationParticipant.objects.filter(
        conversation=conversation
    )
    assert participants.count() == 3
    assert participants.filter(
        user_id__in=[actor_one.pk, actor_two.pk], is_active=True
    ).count() == 2
    assert AuditLog.objects.filter(
        action=support_constants.ACTION_CONVERSATION_MESSAGE_CREATE,
        entity_type="ConversationMessage",
    ).count() == 2
    assert DataAccessLog.objects.filter(
        access_type=support_constants.DATA_ACCESS_CONVERSATION,
        entity_type="Conversation",
        entity_id=str(conversation.id),
        reason="staff_private_conversation_reply",
    ).count() == 2

    close_results = _execute_pair(
        lambda: support_services.update_conversation(
            actor=User.objects.get(pk=actor_one.pk),
            conversation_id=conversation.id,
            updates={"status": support_constants.TicketStatus.CLOSED},
            request_id="race-conversation-close",
            ip_address="203.0.113.50",
        ),
        lambda: support_services.add_conversation_message(
            actor=User.objects.get(pk=actor_two.pk),
            conversation_id=conversation.id,
            body="Synthetic message racing conversation close",
            request_id="race-conversation-close-message",
        ),
    )
    close_successes, close_failures = _split_results(close_results)
    assert len(close_successes) in (1, 2), close_results
    assert len(close_failures) in (0, 1), close_results
    for failure in close_failures:
        assert isinstance(failure, support_errors.SupportConflict)
    assert any(
        isinstance(item, Conversation) for item in close_successes
    )
    conversation.refresh_from_db()
    assert conversation.status == support_constants.TicketStatus.CLOSED
    assert conversation.closed_at is not None
    assert conversation.closed_by_id == actor_one.pk
    final_messages = ConversationMessage.objects.filter(
        conversation=conversation
    )
    assert final_messages.count() in (2, 3)
    assert AuditLog.objects.filter(
        action=support_constants.ACTION_CONVERSATION_UPDATE,
        entity_type="Conversation",
        entity_id=str(conversation.id),
    ).count() == 1


# --- CRM organizations and credit --------------------------------------------


def test_concurrent_add_organization_member_creates_one_membership():
    actor_one = all_customer_staff()
    actor_two = all_customer_staff()
    org = customer_services.create_organization(
        actor=actor_one, data={"name": "Synthetic Race Organization"}
    )
    owner_role = make_org_role("owner")
    customer = make_customer()

    results = _execute_pair(
        lambda: customer_services.add_organization_member(
            actor=User.objects.get(pk=actor_one.pk),
            organization_id=org.id,
            data={"customer": customer.id, "role": owner_role.id},
            request_id="race-org-member-one",
        ),
        lambda: customer_services.add_organization_member(
            actor=User.objects.get(pk=actor_two.pk),
            organization_id=org.id,
            data={"customer": customer.id, "role": owner_role.id},
            request_id="race-org-member-two",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], customer_errors.CustomerConflict)
    members = OrganizationMember.objects.filter(
        organization=org, customer=customer
    )
    assert members.count() == 1
    assert members.get().is_active is True
    assert AuditLog.objects.filter(
        action=customer_constants.ACTION_MEMBER_CREATE,
        entity_type="OrganizationMember",
    ).count() == 1
    assert CustomerActivity.objects.filter(
        customer=customer,
        activity_type="organization_membership_added",
    ).count() == 1


def test_concurrent_demoting_both_owners_keeps_one_active_owner():
    actor_one = all_customer_staff()
    actor_two = all_customer_staff()
    org = customer_services.create_organization(
        actor=actor_one, data={"name": "Synthetic Race Owners Org"}
    )
    owner_role = make_org_role("owner")
    orderer_role = make_org_role("orderer")
    customer_a = make_customer()
    customer_b = make_customer()
    member_a = customer_services.add_organization_member(
        actor=actor_one,
        organization_id=org.id,
        data={"customer": customer_a.id, "role": owner_role.id},
    )
    member_b = customer_services.add_organization_member(
        actor=actor_one,
        organization_id=org.id,
        data={"customer": customer_b.id, "role": owner_role.id},
    )

    results = _execute_pair(
        lambda: customer_services.update_organization_member(
            actor=User.objects.get(pk=actor_one.pk),
            organization_id=org.id,
            member_id=member_a.id,
            data={"role": orderer_role.id},
            request_id="race-owner-demote-a",
        ),
        lambda: customer_services.update_organization_member(
            actor=User.objects.get(pk=actor_two.pk),
            organization_id=org.id,
            member_id=member_b.id,
            data={"role": orderer_role.id},
            request_id="race-owner-demote-b",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], customer_errors.CustomerConflict)
    active_owners = OrganizationMember.objects.filter(
        organization=org, is_active=True, role__code="owner"
    )
    assert active_owners.count() == 1
    assert active_owners.get().pk in (member_a.pk, member_b.pk)
    assert AuditLog.objects.filter(
        action=customer_constants.ACTION_MEMBER_UPDATE,
        entity_type="OrganizationMember",
    ).count() == 1
    assert CustomerActivity.objects.filter(
        customer__in=[customer_a, customer_b],
        activity_type="organization_membership_updated",
    ).count() == 1


def test_concurrent_credit_account_creation_single_row(settings):
    settings.CUSTOMER_CREDIT_ENABLED = True
    actor_one = all_customer_staff()
    actor_two = all_customer_staff()
    customer = make_customer()

    results = _execute_pair(
        lambda: customer_services.create_credit_account(
            actor=User.objects.get(pk=actor_one.pk),
            customer_id=customer.id,
            data={"credit_limit_toman": 500_000},
            request_id="race-credit-one",
        ),
        lambda: customer_services.create_credit_account(
            actor=User.objects.get(pk=actor_two.pk),
            customer_id=customer.id,
            data={"credit_limit_toman": 750_000},
            request_id="race-credit-two",
        ),
    )
    successes, failures = _split_results(results)
    assert len(successes) == 1, results
    assert len(failures) == 1, results
    assert isinstance(failures[0], customer_errors.CustomerConflict)
    accounts = CustomerCreditAccount.objects.filter(customer=customer)
    assert accounts.count() == 1
    account = accounts.get()
    assert account.credit_limit_toman in (500_000, 750_000)
    assert account.outstanding_balance_toman == 0
    assert account.currency == "TOM"
    assert AuditLog.objects.filter(
        action=customer_constants.ACTION_CREDIT_CREATE,
        entity_type="CustomerCreditAccount",
        entity_id=str(account.id),
    ).count() == 1
    assert CustomerActivity.objects.filter(
        customer=customer,
        activity_type="credit_account_created",
    ).count() == 1
