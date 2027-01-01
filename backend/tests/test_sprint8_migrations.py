"""PostgreSQL migration, seed, trigger and constraint integrity tests for Sprint 8.

Verifies apply/rollback/reapply for CRM organizations, notifications, support,
reports and audit additions, seed recreation, all append-only trigger functions
and trigger enforcement, and database backstops for model invariants.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import IntegrityError, ProgrammingError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from apps.audit import services as audit_services
from apps.audit.models import AuditLog, DataAccessLog, SecurityEvent
from apps.customers import services as customer_services
from apps.customers.models import (
    CustomerActivity,
    CustomerContact,
    CustomerCreditAccount,
    CustomerDiscount,
    CustomerGroup,
    CustomerNote,
    CustomerTag,
    Organization,
    OrganizationMember,
    OrganizationRole,
)
from apps.notifications.models import (
    Notification,
    NotificationDelivery,
    NotificationPreference,
    NotificationProvider,
    NotificationTemplate,
)
from apps.reports.models import ReportExportJob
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
    make_customer,
    make_org_role,
    make_staff_user,
)

CUSTOMERS_LEAF = ("customers", "0005_customer_triggers")
NOTIFICATIONS_LEAF = ("notifications", "0002_seed_notifications")
SUPPORT_LEAF = ("support", "0002_support_triggers")
REPORTS_LEAF = ("reports", "0001_initial")
AUDIT_LEAF = ("audit", "0004_audit_triggers")

CUSTOMERS_SPRINT8_TABLES = (
    "customers_organization",
    "customers_organizationrole",
    "customers_organizationmember",
    "customers_customeractivity",
    "customers_customercontact",
    "customers_customercreditaccount",
    "customers_customerdiscount",
    "customers_customernote",
    "customers_customertag",
)

NOTIFICATIONS_TABLES = (
    "notifications_notificationprovider",
    "notifications_notificationtemplate",
    "notifications_notificationpreference",
    "notifications_notification",
    "notifications_notificationdelivery",
)

SUPPORT_TABLES = (
    "support_conversation",
    "support_conversationmessage",
    "support_conversationparticipant",
    "support_moderationevent",
    "support_supportticket",
    "support_ticketmessage",
    "support_ticketattachment",
)

REPORTS_TABLES = ("reports_reportexportjob",)

AUDIT_SPRINT8_TABLES = (
    "audit_securityevent",
    "audit_dataaccesslog",
)

SPRINT8_TRIGGERS = (
    "customers_customeractivity_append_only_trg",
    "support_moderationevent_append_only_trg",
    "audit_securityevent_append_only_trg",
    "audit_dataaccesslog_append_only_trg",
)

BASELINE_AUDIT_TRIGGER = "audit_auditlog_append_only_trg"

SPRINT8_FUNCTIONS = (
    "customers_activity_append_only",
    "support_moderation_append_only",
    "audit_append_only_guard",
)

BASELINE_AUDIT_FUNCTION = "audit_auditlog_append_only"


@contextmanager
def _blocked():
    with pytest.raises((IntegrityError, ProgrammingError)):
        with transaction.atomic():
            yield


def _trigger_names() -> set[str]:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tgname
              FROM pg_trigger
             WHERE NOT tgisinternal
            """
        )
        return {row[0] for row in cursor.fetchall()}


def _function_names() -> set[str]:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT p.proname
              FROM pg_proc p
              JOIN pg_namespace n ON n.oid = p.pronamespace
             WHERE n.nspname = current_schema()
            """
        )
        return {row[0] for row in cursor.fetchall()}


def _exercise_append_only_triggers() -> None:
    staff = all_customer_staff()
    audit = audit_services.record_audit(
        system_actor="s8-migration-probe",
        action="sprint8.migration_probe",
        entity_type="MigrationProbe",
        entity_id="1",
    )
    security_event = audit_services.record_security_event(
        event_type="sprint8.migration_probe",
        outcome="success",
        identifier="s8-migration-probe",
    )
    data_access = audit_services.record_data_access(
        system_actor="s8-migration-probe",
        access_type="file_opened",
        entity_type="MigrationProbe",
        entity_id="1",
    )

    customer = make_customer()
    organization = customer_services.create_organization(
        actor=staff, data={"name": "Synthetic Migration Trigger Org"}
    )
    owner_role = OrganizationRole.objects.get(code="owner")
    customer_services.add_organization_member(
        actor=staff,
        organization_id=organization.id,
        data={"customer": customer.id, "role": owner_role.id},
    )
    activity = CustomerActivity.objects.get(
        customer=customer, activity_type="organization_membership_added"
    )
    moderation = ModerationEvent.objects.create(
        target_type="ticket_message",
        target_id=uuid4(),
        action="reported",
        reporter=staff,
        reason="Synthetic moderation trigger probe",
    )

    probes = (
        (AuditLog, audit.pk, {"action": "tampered.action"}),
        (SecurityEvent, security_event.pk, {"outcome": "failure"}),
        (DataAccessLog, data_access.pk, {"access_type": "file_grant_used"}),
        (CustomerActivity, activity.pk, {"summary": "Tampered summary"}),
        (ModerationEvent, moderation.pk, {"reason": "Tampered reason"}),
    )
    for model, pk, changes in probes:
        with _blocked():
            model.objects.filter(pk=pk).update(**changes)
        with _blocked():
            model.objects.filter(pk=pk).delete()
        assert model.objects.filter(pk=pk).exists(), model.__name__


@pytest.mark.django_db(transaction=True)
def test_sprint8_migrations_apply_rollback_reapply_seeds_and_triggers_on_postgres():
    executor = MigrationExecutor(connection)
    applied_before = set(executor.loader.applied_migrations)
    executor.migrate(
        [
            ("customers", "0001_initial"),
            ("notifications", None),
            ("support", None),
            ("reports", None),
            ("audit", "0002_audit_triggers"),
        ]
    )
    executor.loader.build_graph()

    tables = set(connection.introspection.table_names())
    removed_tables = (
        CUSTOMERS_SPRINT8_TABLES
        + NOTIFICATIONS_TABLES
        + SUPPORT_TABLES
        + REPORTS_TABLES
        + AUDIT_SPRINT8_TABLES
    )
    for table in removed_tables:
        assert table not in tables, table
    for table in (
        "customers_customer",
        "customers_customergroup",
        "audit_auditlog",
    ):
        assert table in tables, table

    triggers = _trigger_names()
    for trigger in SPRINT8_TRIGGERS:
        assert trigger not in triggers, trigger
    assert BASELINE_AUDIT_TRIGGER in triggers

    functions = _function_names()
    for function_name in SPRINT8_FUNCTIONS:
        assert function_name not in functions, function_name
    assert BASELINE_AUDIT_FUNCTION in functions

    executor = MigrationExecutor(connection)
    executor.migrate(
        [
            CUSTOMERS_LEAF,
            NOTIFICATIONS_LEAF,
            SUPPORT_LEAF,
            REPORTS_LEAF,
            AUDIT_LEAF,
        ]
    )
    executor.loader.build_graph()

    executor = MigrationExecutor(connection)
    applied_after = set(executor.loader.applied_migrations)
    missing_leaves = [
        leaf
        for leaf in executor.loader.graph.leaf_nodes()
        if leaf in applied_before and leaf not in applied_after
    ]
    if missing_leaves:
        executor.migrate(missing_leaves)
        executor.loader.build_graph()

    tables = set(connection.introspection.table_names())
    for table in removed_tables + ("orders_order",):
        assert table in tables, table

    triggers = _trigger_names()
    for trigger in SPRINT8_TRIGGERS + (BASELINE_AUDIT_TRIGGER,):
        assert trigger in triggers, trigger
    functions = _function_names()
    for function_name in SPRINT8_FUNCTIONS + (BASELINE_AUDIT_FUNCTION,):
        assert function_name in functions, function_name

    groups = dict(CustomerGroup.objects.values_list("code", "name"))
    assert groups == {
        "normal": "Normal",
        "permanent": "Permanent",
        "partner": "Partner",
        "wholesale": "Wholesale",
        "organizational": "Organizational",
    }

    roles = {
        role.code: role
        for role in OrganizationRole.objects.filter(
            code__in=["owner", "orderer", "approver"]
        )
    }
    assert OrganizationRole.objects.count() == 3
    assert set(roles) == {"owner", "orderer", "approver"}
    for role in roles.values():
        assert role.is_active is True
        assert role.name.strip()
        assert role.description.strip()

    providers = {
        provider.code: provider for provider in NotificationProvider.objects.all()
    }
    assert NotificationProvider.objects.count() == 3
    assert set(providers) == {"internal", "email_default", "sms_default"}
    assert providers["internal"].channel == "in_app"
    assert providers["internal"].provider_kind == "in_app_internal"
    assert providers["internal"].is_active is True
    assert providers["internal"].is_default is True
    assert providers["email_default"].channel == "email"
    assert providers["email_default"].provider_kind == "disabled"
    assert providers["email_default"].is_active is False
    assert providers["email_default"].is_default is True
    assert providers["sms_default"].channel == "sms"
    assert providers["sms_default"].provider_kind == "disabled"
    assert providers["sms_default"].is_active is False
    assert providers["sms_default"].is_default is True

    _exercise_append_only_triggers()


@pytest.mark.django_db
def test_notifications_sprint8_database_constraints_reject_invalid_rows():
    recipient = make_customer().user

    default_provider = NotificationProvider.objects.filter(
        channel="in_app", is_default=True
    ).first()
    if default_provider is None:
        default_provider = NotificationProvider.objects.create(
            channel="in_app",
            code="probe_inapp_default",
            name="Probe In-app Default",
            provider_kind="in_app_internal",
            is_active=True,
            is_default=True,
        )
    provider = NotificationProvider.objects.create(
        channel="in_app",
        code="probe_inapp_active",
        name="Probe In-app",
        provider_kind="in_app_internal",
        is_active=True,
        is_default=False,
    )
    with _blocked():
        NotificationProvider.objects.create(
            channel="push",
            code="probe_bad_channel",
            name="Probe",
            provider_kind="in_app_internal",
        )
    with _blocked():
        NotificationProvider.objects.create(
            channel="in_app",
            code="probe_bad_kind",
            name="Probe",
            provider_kind="bogus",
        )
    with _blocked():
        NotificationProvider.objects.create(
            channel="in_app",
            code="Bad Code",
            name="Probe",
            provider_kind="in_app_internal",
        )
    with _blocked():
        NotificationProvider.objects.create(
            channel="in_app",
            code="probe_blank_name",
            name="   ",
            provider_kind="in_app_internal",
        )
    with _blocked():
        NotificationProvider.objects.create(
            channel="in_app",
            code="probe_mismatch",
            name="Probe",
            provider_kind="django_email",
        )
    with _blocked():
        NotificationProvider.objects.create(
            channel="in_app",
            code="probe_second_default",
            name="Probe",
            provider_kind="in_app_internal",
            is_default=True,
        )
    assert default_provider.is_default is True
    assert provider.is_default is False

    NotificationTemplate.objects.create(
        code="probe_template",
        event_type="order_registered",
        channel="in_app",
        name="Probe Template",
        subject_template="Synthetic subject",
        body_template="Synthetic body",
    )
    for invalid in (
        {
            "code": "probe_template_event",
            "event_type": "bogus",
            "channel": "in_app",
            "name": "Probe",
            "subject_template": "",
            "body_template": "Body",
        },
        {
            "code": "probe_template_channel",
            "event_type": "quote_sent",
            "channel": "push",
            "name": "Probe",
            "subject_template": "",
            "body_template": "Body",
        },
        {
            "code": "Bad Code",
            "event_type": "quote_sent",
            "channel": "in_app",
            "name": "Probe",
            "subject_template": "",
            "body_template": "Body",
        },
        {
            "code": "probe_template_name",
            "event_type": "quote_sent",
            "channel": "in_app",
            "name": "   ",
            "subject_template": "",
            "body_template": "Body",
        },
        {
            "code": "probe_template_body",
            "event_type": "quote_sent",
            "channel": "in_app",
            "name": "Probe",
            "subject_template": "",
            "body_template": "   ",
        },
        {
            "code": "probe_template_duplicate",
            "event_type": "order_registered",
            "channel": "in_app",
            "name": "Probe",
            "subject_template": "",
            "body_template": "Body",
        },
    ):
        with _blocked(), transaction.atomic():
            NotificationTemplate.objects.create(**invalid)

    NotificationPreference.objects.create(
        user=recipient,
        channel="in_app",
        event_type="order_registered",
        is_enabled=True,
    )
    for invalid in (
        {"user": recipient, "channel": "push", "event_type": ""},
        {"user": recipient, "channel": "in_app", "event_type": "bogus"},
        {"user": recipient, "channel": "in_app", "event_type": "order_registered"},
    ):
        with _blocked(), transaction.atomic():
            NotificationPreference.objects.create(**invalid)

    notification = Notification.objects.create(
        recipient=recipient,
        event_type="order_registered",
        title="Probe notification",
        body="Probe notification body",
        idempotency_key="probe-notification-key",
        request_hash="a" * 64,
    )
    for invalid in (
        {
            "event_type": "bogus",
            "idempotency_key": "probe-notification-event",
        },
        {"idempotency_key": "short"},
        {"idempotency_key": "bad key with spaces"},
        {"request_hash": "z" * 64},
        {"title": "   "},
        {"body": "   "},
        {"idempotency_key": "probe-notification-key"},
    ):
        data = {
            "recipient": recipient,
            "event_type": "order_registered",
            "title": "Probe notification",
            "body": "Probe notification body",
            "idempotency_key": "probe-notification-other",
            "request_hash": "a" * 64,
        }
        data.update(invalid)
        with _blocked(), transaction.atomic():
            Notification.objects.create(**data)

    NotificationDelivery.objects.create(
        notification=notification,
        channel="in_app",
        status="pending",
        attempt_count=0,
        max_attempts=3,
    )
    for invalid in (
        {"channel": "push"},
        {"status": "bogus"},
        {"max_attempts": 0, "attempt_count": 0},
        {"attempt_count": -1},
        {"attempt_count": 4},
        {"channel": "in_app"},
    ):
        data = {
            "notification": notification,
            "channel": "email",
            "status": "pending",
            "attempt_count": 0,
            "max_attempts": 3,
        }
        data.update(invalid)
        with _blocked(), transaction.atomic():
            NotificationDelivery.objects.create(**data)


@pytest.mark.django_db
def test_support_sprint8_database_constraints_reject_invalid_rows():
    customer = make_customer()
    staff = make_staff_user()

    ticket = SupportTicket.objects.create(
        ticket_number=f"TKT-{uuid4().hex.upper()}",
        customer=customer,
        created_by=staff,
        subject="Synthetic migration ticket",
        description="Synthetic migration ticket description",
        category="general",
        priority="normal",
        status="open",
    )
    for changes in (
        {"status": "closed", "closed_at": None},
        {"status": "open", "closed_at": timezone.now()},
        {"category": "bogus"},
        {"priority": "bogus"},
        {"status": "bogus"},
        {"subject": "   "},
        {"description": "   "},
        {"ticket_number": "TKT-BAD"},
    ):
        with _blocked(), transaction.atomic():
            SupportTicket.objects.filter(pk=ticket.pk).update(**changes)

    message = TicketMessage.objects.create(
        ticket=ticket,
        author=staff,
        body="Synthetic migration ticket message",
        moderation_status="visible",
    )
    with _blocked(), transaction.atomic():
        TicketMessage.objects.filter(pk=message.pk).update(body="   ")
    with _blocked(), transaction.atomic():
        TicketMessage.objects.filter(pk=message.pk).update(
            moderation_status="bogus"
        )

    attachment = TicketAttachment.objects.create(
        message=message,
        uploaded_by=staff,
        original_filename="synthetic.pdf",
        storage_key="support/attachments/probe/valid.pdf",
        detected_format="pdf",
        size_bytes=10,
        checksum_sha256="a" * 64,
    )
    for invalid in (
        {"original_filename": "   "},
        {"storage_key": "Bad Key"},
        {"detected_format": "exe"},
        {"size_bytes": 0},
        {"checksum_sha256": "z" * 64},
        {"storage_key": attachment.storage_key},
    ):
        data = {
            "message": message,
            "uploaded_by": staff,
            "original_filename": "synthetic.pdf",
            "storage_key": f"support/attachments/{uuid4().hex}.pdf",
            "detected_format": "pdf",
            "size_bytes": 10,
            "checksum_sha256": "a" * 64,
        }
        data.update(invalid)
        with _blocked(), transaction.atomic():
            TicketAttachment.objects.create(**data)

    conversation = Conversation.objects.create(
        conversation_number=f"CNV-{uuid4().hex.upper()}",
        customer=customer,
        created_by=staff,
        subject="Synthetic migration conversation",
        status="open",
    )
    for changes in (
        {"status": "closed", "closed_at": None},
        {"status": "open", "closed_at": timezone.now()},
        {"status": "bogus"},
        {"subject": "   "},
        {"conversation_number": "CNV-BAD"},
    ):
        with _blocked(), transaction.atomic():
            Conversation.objects.filter(pk=conversation.pk).update(**changes)

    conversation_message = ConversationMessage.objects.create(
        conversation=conversation,
        sender=staff,
        body="Synthetic migration conversation message",
        moderation_status="visible",
    )
    with _blocked(), transaction.atomic():
        ConversationMessage.objects.filter(pk=conversation_message.pk).update(
            body="   "
        )
    with _blocked(), transaction.atomic():
        ConversationMessage.objects.filter(pk=conversation_message.pk).update(
            moderation_status="bogus"
        )

    participant = ConversationParticipant.objects.create(
        conversation=conversation,
        user=customer.user,
        participant_type="customer",
        is_active=True,
    )
    for invalid in (
        {
            "conversation": conversation,
            "user": customer.user,
            "participant_type": "staff",
            "is_active": True,
        },
        {
            "conversation": conversation,
            "user": staff,
            "participant_type": "bogus",
            "is_active": True,
        },
        {
            "conversation": conversation,
            "user": staff,
            "participant_type": "staff",
            "is_active": False,
            "left_at": None,
        },
        {
            "conversation": conversation,
            "user": staff,
            "participant_type": "staff",
            "is_active": True,
            "left_at": timezone.now(),
        },
    ):
        with _blocked(), transaction.atomic():
            ConversationParticipant.objects.create(**invalid)
    with _blocked(), transaction.atomic():
        ConversationParticipant.objects.filter(pk=participant.pk).update(
            is_active=False, left_at=None
        )
    with _blocked(), transaction.atomic():
        ConversationParticipant.objects.filter(pk=participant.pk).update(
            is_active=True, left_at=timezone.now()
        )

    for invalid in (
        {
            "target_type": "bogus",
            "action": "reported",
            "reason": "Synthetic moderation probe",
        },
        {
            "target_type": "ticket_message",
            "action": "bogus",
            "reason": "Synthetic moderation probe",
        },
        {
            "target_type": "ticket_message",
            "action": "reported",
            "reason": "   ",
        },
    ):
        with _blocked(), transaction.atomic():
            ModerationEvent.objects.create(
                target_id=uuid4(), reporter=staff, **invalid
            )


@pytest.mark.django_db
def test_reports_sprint8_database_constraints_reject_invalid_rows():
    actor = make_staff_user()
    ReportExportJob.objects.create(
        requested_by=actor,
        report_code="orders_overview",
        export_format="csv",
        status="pending",
        idempotency_key="probe-export-key",
        request_hash="a" * 64,
    )
    for invalid in (
        {"report_code": "Bad Code"},
        {"export_format": "xml"},
        {"status": "bogus"},
        {"idempotency_key": "short"},
        {"idempotency_key": "bad key with spaces"},
        {"request_hash": "z" * 64},
        {"size_bytes": 0},
        {"size_bytes": -1},
        {"status": "completed", "completed_at": None},
        {"status": "pending", "checksum_sha256": "b" * 64},
        {
            "status": "completed",
            "completed_at": timezone.now(),
            "checksum_sha256": "bad",
        },
        {"storage_key": "Bad Key"},
        {"error_code": "Bad-Code"},
        {"idempotency_key": "probe-export-key"},
    ):
        data = {
            "requested_by": actor,
            "report_code": "orders_overview",
            "export_format": "csv",
            "status": "pending",
            "idempotency_key": "probe-export-other",
            "request_hash": "a" * 64,
        }
        data.update(invalid)
        with _blocked(), transaction.atomic():
            ReportExportJob.objects.create(**data)


@pytest.mark.django_db
def test_customers_sprint8_database_constraints_reject_invalid_rows():
    staff = make_staff_user("constraint-staff")
    customer = make_customer()

    with _blocked(), transaction.atomic():
        Organization.objects.create(name="   ")

    organization = Organization.objects.create(name="Synthetic Constraint Org")
    role = make_org_role("constraint_owner")
    with _blocked(), transaction.atomic():
        OrganizationRole.objects.create(code="Bad Code", name="Bad")
    with _blocked(), transaction.atomic():
        OrganizationRole.objects.create(code="constraint_blank", name="   ")
    with _blocked(), transaction.atomic():
        OrganizationRole.objects.create(code=role.code, name="Duplicate")

    member = OrganizationMember.objects.create(
        organization=organization, customer=customer, role=role
    )
    for invalid in (
        {
            "organization": organization,
            "customer": customer,
            "role": role,
            "is_active": True,
        },
        {
            "organization": organization,
            "customer": make_customer(),
            "role": role,
            "is_active": False,
            "deactivated_at": None,
        },
        {
            "organization": organization,
            "customer": make_customer(),
            "role": role,
            "is_active": True,
            "deactivated_at": timezone.now(),
        },
    ):
        with _blocked(), transaction.atomic():
            OrganizationMember.objects.create(**invalid)
    with _blocked(), transaction.atomic():
        OrganizationMember.objects.filter(pk=member.pk).update(
            is_active=False, deactivated_at=None
        )
    with _blocked(), transaction.atomic():
        OrganizationMember.objects.filter(pk=member.pk).update(
            is_active=True, deactivated_at=timezone.now()
        )

    CustomerContact.objects.create(
        customer=customer, full_name="Primary Probe Contact", is_primary=True
    )
    with _blocked(), transaction.atomic():
        CustomerContact.objects.create(
            customer=customer, full_name="   ", is_primary=False
        )
    with _blocked(), transaction.atomic():
        CustomerContact.objects.create(
            customer=customer, full_name="Second Primary Probe", is_primary=True
        )

    CustomerTag.objects.create(customer=customer, label="probe-tag")
    with _blocked(), transaction.atomic():
        CustomerTag.objects.create(customer=customer, label="   ")
    with _blocked(), transaction.atomic():
        CustomerTag.objects.create(customer=customer, label="probe-tag")

    CustomerNote.objects.create(
        customer=customer, author=staff, body="Synthetic customer note"
    )
    with _blocked(), transaction.atomic():
        CustomerNote.objects.create(customer=customer, author=staff, body="   ")

    now = timezone.now()
    valid_discount = {
        "customer": customer,
        "code": "probe_discount",
        "name": "Probe Discount",
        "discount_type": "percentage",
        "percentage": Decimal("10"),
        "amount_toman": None,
        "valid_from": now,
        "valid_until": now + timedelta(days=1),
        "created_by": staff,
        "updated_by": staff,
    }
    CustomerDiscount.objects.create(**valid_discount)
    for invalid in (
        {"code": "probe_discount"},
        {"code": "probe_discount_type", "discount_type": "bogus"},
        {"code": "bad code!"},
        {"code": "probe_discount_name", "name": "   "},
        {"code": "probe_discount_window", "valid_until": now},
        {"code": "probe_discount_missing", "percentage": None},
        {"code": "probe_discount_zero", "percentage": Decimal("0")},
        {"code": "probe_discount_over", "percentage": Decimal("100.0001")},
        {"code": "probe_discount_extra", "amount_toman": 1000},
        {
            "code": "probe_discount_fixed_missing",
            "discount_type": "fixed_amount",
            "percentage": None,
            "amount_toman": None,
        },
        {
            "code": "probe_discount_fixed_zero",
            "discount_type": "fixed_amount",
            "percentage": None,
            "amount_toman": 0,
        },
        {
            "code": "probe_discount_fixed_percentage",
            "discount_type": "fixed_amount",
            "percentage": Decimal("5"),
            "amount_toman": 1000,
        },
    ):
        data = dict(valid_discount)
        data.update(invalid)
        with _blocked(), transaction.atomic():
            CustomerDiscount.objects.create(**data)

    activity = CustomerActivity.objects.create(
        customer=customer,
        activity_type="probe_activity",
        summary="Synthetic probe activity",
        system_actor="probe-system",
    )
    for invalid in (
        {"activity_type": "   ", "summary": "Summary", "system_actor": "probe"},
        {"activity_type": "probe", "summary": "   ", "system_actor": "probe"},
        {"activity_type": "probe", "summary": "Summary"},
    ):
        data = {"customer": customer}
        data.update(invalid)
        with _blocked(), transaction.atomic():
            CustomerActivity.objects.create(**data)
    with _blocked(), transaction.atomic():
        CustomerActivity.objects.filter(pk=activity.pk).update(
            summary="Tampered activity"
        )
    with _blocked(), transaction.atomic():
        CustomerActivity.objects.filter(pk=activity.pk).delete()

    CustomerCreditAccount.objects.create(
        customer=customer, credit_limit_toman=100_000
    )
    with _blocked(), transaction.atomic():
        CustomerCreditAccount.objects.create(
            customer=customer, credit_limit_toman=200_000
        )
    for invalid in (
        {"currency": "USD", "credit_limit_toman": 1000},
        {"currency": "TOM", "credit_limit_toman": 0},
        {"currency": "TOM", "credit_limit_toman": -1},
        {"currency": "TOM", "credit_limit_toman": 1000, "outstanding_balance_toman": -1},
        {"currency": "TOM", "credit_limit_toman": 1000, "outstanding_balance_toman": 1001},
    ):
        with _blocked(), transaction.atomic():
            CustomerCreditAccount.objects.create(
                customer=make_customer(), **invalid
            )


@pytest.mark.django_db
def test_audit_sprint8_database_constraints_and_append_only_triggers():
    staff = make_staff_user("constraint-staff")
    audit = audit_services.record_audit(
        system_actor="probe-system",
        action="sprint8.constraint_probe",
        entity_type="ConstraintProbe",
        entity_id="1",
    )
    security_event = audit_services.record_security_event(
        event_type="sprint8.constraint_probe",
        outcome="denied",
        identifier="probe-identifier",
    )
    data_access = audit_services.record_data_access(
        system_actor="probe-system",
        access_type="report_export_downloaded",
        entity_type="ReportExportJob",
        entity_id="1",
    )

    for invalid in (
        {"system_actor": "probe", "action": "", "entity_type": "Probe", "entity_id": "1"},
        {"system_actor": "probe", "action": "probe", "entity_type": "", "entity_id": "1"},
        {"system_actor": "probe", "action": "probe", "entity_type": "Probe", "entity_id": ""},
        {"action": "probe", "entity_type": "Probe", "entity_id": "1"},
    ):
        with _blocked(), transaction.atomic():
            AuditLog.objects.create(**invalid)

    for invalid in (
        {"event_type": "", "outcome": "success", "actor": staff},
        {"event_type": "probe", "outcome": "bogus", "actor": staff},
        {"event_type": "probe", "outcome": "success"},
    ):
        with _blocked(), transaction.atomic():
            SecurityEvent.objects.create(**invalid)

    for invalid in (
        {"system_actor": "probe", "access_type": "", "entity_type": "Probe", "entity_id": "1"},
        {"system_actor": "probe", "access_type": "file_opened", "entity_type": "", "entity_id": "1"},
        {"system_actor": "probe", "access_type": "file_opened", "entity_type": "Probe", "entity_id": ""},
        {"access_type": "file_opened", "entity_type": "Probe", "entity_id": "1"},
    ):
        with _blocked(), transaction.atomic():
            DataAccessLog.objects.create(**invalid)

    for model, pk, changes in (
        (AuditLog, audit.pk, {"action": "tampered.action"}),
        (SecurityEvent, security_event.pk, {"outcome": "success"}),
        (DataAccessLog, data_access.pk, {"access_type": "file_opened"}),
    ):
        with _blocked(), transaction.atomic():
            model.objects.filter(pk=pk).update(**changes)
        with _blocked(), transaction.atomic():
            model.objects.filter(pk=pk).delete()
        assert model.objects.filter(pk=pk).exists()
