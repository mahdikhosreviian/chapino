"""Sprint 8 audit, security-event and data-access query API tests."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib import admin
from django.db import DatabaseError, IntegrityError, transaction
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit import services
from apps.audit.errors import InvalidAuditPayload
from apps.audit.models import AuditLog, DataAccessLog, SecurityEvent
from tests.sprint8_helpers import (
    all_audit_staff,
    api_client_for,
    assert_error,
    assert_list,
    make_audit_staff,
    make_customer,
    make_staff_user,
)

pytestmark = pytest.mark.django_db

BASE = "/api/v1/admin"
AUDIT_URL = f"{BASE}/audit-logs/"
SECURITY_URL = f"{BASE}/security-events/"
ACCESS_URL = f"{BASE}/data-access-logs/"

AUDIT_FIELDS = {
    "id",
    "actor_id",
    "system_actor",
    "action",
    "entity_type",
    "entity_id",
    "reason",
    "request_id",
    "before_state",
    "after_state",
    "created_at",
}
SECURITY_FIELDS = {
    "id",
    "event_type",
    "outcome",
    "actor_id",
    "identifier",
    "ip_address",
    "request_id",
    "path",
    "metadata",
    "created_at",
}
ACCESS_FIELDS = {
    "id",
    "actor_id",
    "system_actor",
    "access_type",
    "entity_type",
    "entity_id",
    "reason",
    "ip_address",
    "request_id",
    "metadata",
    "created_at",
}


def _token(prefix: str = "a8") -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def _assert_db_rejects(function):
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            function()


def _assert_invalid_field(response, field):
    error = assert_error(response, 400, "invalid")
    assert field in error["details"], error


def test_audit_query_apis_require_staff_and_explicit_permissions():
    audit = services.record_audit(
        system_actor="audit-probe",
        action="audit.probe.created",
        entity_type="AuditProbe",
        entity_id="1",
    )
    security = services.record_security_event(
        event_type="auth.probe",
        outcome="success",
        identifier="probe-user",
    )
    access = services.record_data_access(
        system_actor="audit-probe",
        access_type="file_opened",
        entity_type="AuditProbe",
        entity_id="1",
    )
    endpoints = [
        (AUDIT_URL, audit.id, "audit.view_auditlog"),
        (SECURITY_URL, security.id, "audit.view_securityevent"),
        (ACCESS_URL, access.id, "audit.view_dataaccesslog"),
    ]

    anonymous = APIClient()
    customer_client = api_client_for(make_customer().user)
    no_perms_client = api_client_for(make_audit_staff())
    inactive = make_audit_staff(
        "view_auditlog",
        "view_securityevent",
        "view_dataaccesslog",
        is_active=False,
    )
    inactive_client = api_client_for(inactive)
    viewer = make_audit_staff("view_auditlog")
    viewer_client = api_client_for(viewer)
    full_client = api_client_for(all_audit_staff())

    for list_url, pk, permission in endpoints:
        detail_url = f"{list_url}{pk}/"
        for url in (list_url, detail_url):
            assert_error(anonymous.get(url), 401)
            assert_error(customer_client.get(url), 403, "permission_denied")
            assert_error(no_perms_client.get(url), 403, "permission_denied")
            assert_error(inactive_client.get(url), 401)

        if permission == "audit.view_auditlog":
            assert viewer_client.get(list_url).status_code == 200
            assert viewer_client.get(detail_url).status_code == 200
        else:
            assert_error(
                viewer_client.get(list_url), 403, "permission_denied"
            )
            assert_error(
                viewer_client.get(detail_url), 403, "permission_denied"
            )
        assert full_client.get(list_url).status_code == 200
        assert full_client.get(detail_url).status_code == 200

        assert_error(
            full_client.post(list_url, {}, format="json"),
            405,
            "method_not_allowed",
        )
        for method in ("put", "patch", "delete"):
            response = getattr(full_client, method)(
                detail_url, {}, format="json"
            )
            assert_error(response, 405, "method_not_allowed")

    missing = f"{AUDIT_URL}{uuid4()}/"
    assert_error(full_client.get(missing), 404, "not_found")
    malformed = f"{AUDIT_URL}not-a-uuid/"
    assert_error(full_client.get(malformed), 404, "not_found")
    assert_error(
        full_client.get(f"{SECURITY_URL}{uuid4()}/"), 404, "not_found"
    )
    assert_error(
        full_client.get(f"{ACCESS_URL}{uuid4()}/"), 404, "not_found"
    )


def test_audit_log_api_serialization_filters_search_ordering_and_detail():
    actor = make_staff_user()
    token = _token()
    entity_type = f"AuditProbe{token}"
    log_second = services.record_audit(
        actor=actor,
        action=f"probe.{token}.b",
        entity_type=entity_type,
        entity_id=f"entity-1-{token}",
        request_id=f"req-{token}-1",
        reason="First synthetic audit",
        before={"status": "draft", "amount": Decimal("1.2500")},
        after={"status": "published"},
    )
    log_first = services.record_audit(
        system_actor="audit-worker",
        action=f"probe.{token}.a",
        entity_type=entity_type,
        entity_id=f"entity-2-{token}",
        request_id=f"req-{token}-2",
        reason="Second synthetic audit",
        after={"amount": Decimal("2.0")},
    )
    client = api_client_for(all_audit_staff())

    body = assert_list(client.get(AUDIT_URL, {"entity_type": entity_type}))
    assert body["count"] == 2
    assert len(body["results"]) == 2
    rows = {row["id"]: row for row in body["results"]}
    assert set(rows[str(log_second.id)]) == AUDIT_FIELDS
    row_second = rows[str(log_second.id)]
    assert row_second["actor_id"] == str(actor.id)
    assert row_second["system_actor"] == ""
    assert row_second["before_state"] == {"status": "draft", "amount": "1.25"}
    assert row_second["after_state"] == {"status": "published"}
    row_first = rows[str(log_first.id)]
    assert row_first["actor_id"] is None
    assert row_first["system_actor"] == "audit-worker"
    assert row_first["before_state"] == {}
    assert row_first["after_state"] == {"amount": "2"}

    for query, expected_id in (
        ({"action": f"probe.{token}.a"}, log_first.id),
        ({"entity_id": f"entity-1-{token}"}, log_second.id),
        ({"request_id": f"req-{token}-2"}, log_first.id),
        ({"actor": str(actor.id)}, log_second.id),
    ):
        filtered = assert_list(
            client.get(AUDIT_URL, {"entity_type": entity_type, **query})
        )
        assert filtered["count"] == 1, query
        assert filtered["results"][0]["id"] == str(expected_id)

    no_match = assert_list(
        client.get(
            AUDIT_URL,
            {"entity_type": entity_type, "actor": str(uuid4())},
        )
    )
    assert no_match["count"] == 0

    searched = assert_list(
        client.get(AUDIT_URL, {"entity_type": entity_type, "search": token})
    )
    assert searched["count"] == 2
    searched_one = assert_list(
        client.get(
            AUDIT_URL,
            {
                "entity_type": entity_type,
                "search": f"entity-2-{token}",
            },
        )
    )
    assert searched_one["count"] == 1
    assert searched_one["results"][0]["id"] == str(log_first.id)

    ascending = assert_list(
        client.get(
            AUDIT_URL,
            {"entity_type": entity_type, "ordering": "action"},
        )
    )
    assert [row["id"] for row in ascending["results"]] == [
        str(log_first.id),
        str(log_second.id),
    ]
    descending = assert_list(
        client.get(
            AUDIT_URL,
            {"entity_type": entity_type, "ordering": "-action"},
        )
    )
    assert [row["id"] for row in descending["results"]] == [
        str(log_second.id),
        str(log_first.id),
    ]

    today = timezone.localdate()
    assert (
        assert_list(
            client.get(
                AUDIT_URL,
                {
                    "entity_type": entity_type,
                    "created_from": today.isoformat(),
                    "created_to": today.isoformat(),
                },
            )
        )["count"]
        == 2
    )
    assert (
        assert_list(
            client.get(
                AUDIT_URL,
                {
                    "entity_type": entity_type,
                    "created_from": (today + timedelta(days=1)).isoformat(),
                },
            )
        )["count"]
        == 0
    )
    assert (
        assert_list(
            client.get(
                AUDIT_URL,
                {
                    "entity_type": entity_type,
                    "created_to": (today - timedelta(days=1)).isoformat(),
                },
            )
        )["count"]
        == 0
    )

    now = timezone.now()
    recent = (now - timedelta(minutes=1)).isoformat()
    future = (now + timedelta(minutes=1)).isoformat()
    assert (
        assert_list(
            client.get(
                AUDIT_URL,
                {"entity_type": entity_type, "created_from": recent},
            )
        )["count"]
        == 2
    )
    assert (
        assert_list(
            client.get(
                AUDIT_URL,
                {"entity_type": entity_type, "created_from": future},
            )
        )["count"]
        == 0
    )
    assert (
        assert_list(
            client.get(
                AUDIT_URL,
                {"entity_type": entity_type, "created_to": future},
            )
        )["count"]
        == 2
    )
    assert (
        assert_list(
            client.get(
                AUDIT_URL,
                {"entity_type": entity_type, "created_to": recent},
            )
        )["count"]
        == 0
    )
    naive_recent = (
        timezone.localtime(now - timedelta(minutes=1))
        .replace(tzinfo=None)
        .isoformat(timespec="seconds")
    )
    assert (
        assert_list(
            client.get(
                AUDIT_URL,
                {"entity_type": entity_type, "created_from": naive_recent},
            )
        )["count"]
        == 2
    )

    _assert_invalid_field(
        client.get(AUDIT_URL, {"created_from": "not-a-date"}), "created_from"
    )
    _assert_invalid_field(
        client.get(AUDIT_URL, {"created_to": "not-a-date"}), "created_to"
    )
    _assert_invalid_field(client.get(AUDIT_URL, {"actor": "not-a-uuid"}), "actor")

    detail = client.get(f"{AUDIT_URL}{log_second.id}/")
    assert detail.status_code == 200, detail.content
    detail_body = detail.json()
    assert set(detail_body) == AUDIT_FIELDS
    assert detail_body["id"] == str(log_second.id)
    assert detail_body["action"] == f"probe.{token}.b"
    assert detail_body["actor_id"] == str(actor.id)
    assert detail_body["before_state"] == {
        "status": "draft",
        "amount": "1.25",
    }


def test_audit_log_pagination_envelope_and_page_errors():
    token = _token("page")
    entity_type = f"Pager{token}"
    page_size = api_settings.PAGE_SIZE
    for index in range(page_size + 1):
        services.record_audit(
            system_actor="pagination-probe",
            action="audit.pagination.created",
            entity_type=entity_type,
            entity_id=f"item-{index}",
        )
    client = api_client_for(all_audit_staff())

    first = assert_list(client.get(AUDIT_URL, {"entity_type": entity_type}))
    assert first["count"] == page_size + 1
    assert len(first["results"]) == page_size
    assert first["next"] is not None
    assert first["previous"] is None
    second = assert_list(
        client.get(AUDIT_URL, {"entity_type": entity_type, "page": 2})
    )
    assert len(second["results"]) == 1
    assert second["next"] is None
    assert_error(
        client.get(AUDIT_URL, {"entity_type": entity_type, "page": 99}),
        404,
        "not_found",
    )
    assert_error(
        client.get(AUDIT_URL, {"entity_type": entity_type, "page": "abc"}),
        404,
        "not_found",
    )


def test_security_event_api_serialization_filters_search_ordering_and_detail():
    actor = make_staff_user()
    token = _token("sec")
    event_type = f"auth.{token}.verify"
    success = services.record_security_event(
        event_type=event_type,
        outcome="success",
        actor=actor,
        identifier=f"user-{token}",
        ip_address="127.0.0.1",
        request_id=f"req-{token}-1",
        path="/api/v1/auth/otp/verify/",
        metadata={"step": "verify", "ok": True},
    )
    failure = services.record_security_event(
        event_type=event_type,
        outcome="failure",
        identifier=f"missing-{token}",
        ip_address="2001:0db8::1",
        request_id=f"req-{token}-2",
        path=f"/api/v1/auth/{token}/",
        metadata={"reason": "invalid"},
    )
    client = api_client_for(all_audit_staff())

    body = assert_list(client.get(SECURITY_URL, {"event_type": event_type}))
    assert body["count"] == 2
    rows = {row["id"]: row for row in body["results"]}
    assert set(rows[str(success.id)]) == SECURITY_FIELDS
    assert rows[str(success.id)]["actor_id"] == str(actor.id)
    assert rows[str(success.id)]["metadata"] == {"step": "verify", "ok": True}
    assert rows[str(failure.id)]["actor_id"] is None
    assert rows[str(failure.id)]["ip_address"] == "2001:db8::1"

    for query, expected_id in (
        ({"outcome": "success"}, success.id),
        ({"request_id": f"req-{token}-2"}, failure.id),
        ({"actor": str(actor.id)}, success.id),
    ):
        filtered = assert_list(
            client.get(SECURITY_URL, {"event_type": event_type, **query})
        )
        assert filtered["count"] == 1, query
        assert filtered["results"][0]["id"] == str(expected_id)

    searched_identifier = assert_list(
        client.get(
            SECURITY_URL,
            {"event_type": event_type, "search": f"missing-{token}"},
        )
    )
    assert searched_identifier["count"] == 1
    assert searched_identifier["results"][0]["id"] == str(failure.id)

    searched_path = assert_list(
        client.get(
            SECURITY_URL,
            {"event_type": event_type, "search": "/api/v1/auth/otp/verify/"},
        )
    )
    assert searched_path["count"] == 1
    assert searched_path["results"][0]["id"] == str(success.id)

    ordered = assert_list(
        client.get(
            SECURITY_URL,
            {"event_type": event_type, "ordering": "outcome"},
        )
    )
    assert [row["outcome"] for row in ordered["results"]] == [
        "failure",
        "success",
    ]
    default_ordered = assert_list(
        client.get(SECURITY_URL, {"event_type": event_type})
    )
    timestamps = [row["created_at"] for row in default_ordered["results"]]
    assert timestamps == sorted(timestamps, reverse=True)

    today = timezone.localdate()
    assert (
        assert_list(
            client.get(
                SECURITY_URL,
                {
                    "event_type": event_type,
                    "created_from": today.isoformat(),
                    "created_to": today.isoformat(),
                },
            )
        )["count"]
        == 2
    )
    assert (
        assert_list(
            client.get(
                SECURITY_URL,
                {
                    "event_type": event_type,
                    "created_from": (today + timedelta(days=1)).isoformat(),
                },
            )
        )["count"]
        == 0
    )
    _assert_invalid_field(
        client.get(SECURITY_URL, {"created_from": "bad-date"}), "created_from"
    )
    _assert_invalid_field(client.get(SECURITY_URL, {"actor": "bad"}), "actor")

    detail = client.get(f"{SECURITY_URL}{success.id}/")
    assert detail.status_code == 200, detail.content
    detail_body = detail.json()
    assert set(detail_body) == SECURITY_FIELDS
    assert detail_body["id"] == str(success.id)
    assert detail_body["outcome"] == "success"
    assert detail_body["actor_id"] == str(actor.id)


def test_data_access_api_serialization_filters_search_ordering_and_detail():
    actor = make_staff_user()
    token = _token("access")
    entity_type = f"AccessProbe{token}"
    opened = services.record_data_access(
        actor=actor,
        access_type="file_opened",
        entity_type=entity_type,
        entity_id=f"file-{token}",
        reason="Synthetic preview",
        ip_address="10.0.0.1",
        request_id=f"req-{token}-1",
        metadata={"size_bytes": 128, "format": "png"},
    )
    downloaded = services.record_data_access(
        system_actor="report-worker",
        access_type="report_export_downloaded",
        entity_type=entity_type,
        entity_id=f"export-{token}",
        ip_address="10.0.0.2",
        request_id=f"req-{token}-2",
        metadata={"format": "csv"},
    )
    client = api_client_for(all_audit_staff())

    body = assert_list(client.get(ACCESS_URL, {"entity_type": entity_type}))
    assert body["count"] == 2
    rows = {row["id"]: row for row in body["results"]}
    assert set(rows[str(opened.id)]) == ACCESS_FIELDS
    assert rows[str(opened.id)]["actor_id"] == str(actor.id)
    assert rows[str(opened.id)]["metadata"] == {
        "size_bytes": 128,
        "format": "png",
    }
    assert rows[str(downloaded.id)]["actor_id"] is None
    assert rows[str(downloaded.id)]["system_actor"] == "report-worker"

    for query, expected_id in (
        ({"access_type": "file_opened"}, opened.id),
        ({"entity_id": f"export-{token}"}, downloaded.id),
        ({"request_id": f"req-{token}-1"}, opened.id),
        ({"actor": str(actor.id)}, opened.id),
    ):
        filtered = assert_list(
            client.get(ACCESS_URL, {"entity_type": entity_type, **query})
        )
        assert filtered["count"] == 1, query
        assert filtered["results"][0]["id"] == str(expected_id)

    searched = assert_list(
        client.get(
            ACCESS_URL,
            {"entity_type": entity_type, "search": f"export-{token}"},
        )
    )
    assert searched["count"] == 1
    assert searched["results"][0]["id"] == str(downloaded.id)

    ordered = assert_list(
        client.get(
            ACCESS_URL,
            {"entity_type": entity_type, "ordering": "access_type"},
        )
    )
    assert [row["access_type"] for row in ordered["results"]] == [
        "file_opened",
        "report_export_downloaded",
    ]

    today = timezone.localdate()
    assert (
        assert_list(
            client.get(
                ACCESS_URL,
                {
                    "entity_type": entity_type,
                    "created_from": today.isoformat(),
                    "created_to": today.isoformat(),
                },
            )
        )["count"]
        == 2
    )
    assert (
        assert_list(
            client.get(
                ACCESS_URL,
                {
                    "entity_type": entity_type,
                    "created_to": (today - timedelta(days=1)).isoformat(),
                },
            )
        )["count"]
        == 0
    )
    _assert_invalid_field(
        client.get(ACCESS_URL, {"created_to": "bad-date"}), "created_to"
    )
    _assert_invalid_field(client.get(ACCESS_URL, {"actor": "bad"}), "actor")

    detail = client.get(f"{ACCESS_URL}{opened.id}/")
    assert detail.status_code == 200, detail.content
    detail_body = detail.json()
    assert set(detail_body) == ACCESS_FIELDS
    assert detail_body["id"] == str(opened.id)
    assert detail_body["access_type"] == "file_opened"
    assert detail_body["metadata"] == {"size_bytes": 128, "format": "png"}


def test_audit_records_are_append_only_for_security_and_data_access():
    audit = services.record_audit(
        system_actor="append-only-probe",
        action="audit.append_only",
        entity_type="Probe",
        entity_id="1",
    )
    event = services.record_security_event(
        event_type="auth.append_only",
        outcome="failure",
        identifier="append-only-user",
    )
    access = services.record_data_access(
        system_actor="append-only-probe",
        access_type="file_opened",
        entity_type="Probe",
        entity_id="1",
    )

    _assert_db_rejects(
        lambda: AuditLog.objects.filter(pk=audit.pk).update(action="changed")
    )
    _assert_db_rejects(audit.delete)
    _assert_db_rejects(
        lambda: SecurityEvent.objects.filter(pk=event.pk).update(
            outcome="success"
        )
    )
    _assert_db_rejects(event.delete)
    _assert_db_rejects(
        lambda: DataAccessLog.objects.filter(pk=access.pk).update(
            access_type="file_grant_used"
        )
    )
    _assert_db_rejects(access.delete)
    assert AuditLog.objects.filter(pk=audit.pk).exists()
    assert SecurityEvent.objects.filter(pk=event.pk, outcome="failure").exists()
    assert DataAccessLog.objects.filter(
        pk=access.pk, access_type="file_opened"
    ).exists()

    # The connection remains usable for appends after blocked mutations.
    later = services.record_audit(
        system_actor="append-only-probe",
        action="audit.append_only.after",
        entity_type="Probe",
        entity_id="2",
    )
    assert AuditLog.objects.filter(pk=later.pk).exists()


def test_audit_database_check_constraints_reject_invalid_direct_rows():
    actor = make_staff_user()
    _assert_db_rejects(
        lambda: AuditLog.objects.create(
            system_actor="probe",
            action="",
            entity_type="Probe",
            entity_id="1",
        )
    )
    _assert_db_rejects(
        lambda: AuditLog.objects.create(
            system_actor="probe",
            action="audit.probe",
            entity_type="",
            entity_id="1",
        )
    )
    _assert_db_rejects(
        lambda: AuditLog.objects.create(
            system_actor="probe",
            action="audit.probe",
            entity_type="Probe",
            entity_id="",
        )
    )
    _assert_db_rejects(
        lambda: AuditLog.objects.create(
            action="audit.probe",
            entity_type="Probe",
            entity_id="1",
        )
    )
    _assert_db_rejects(
        lambda: SecurityEvent.objects.create(
            event_type="",
            outcome="success",
            actor=actor,
        )
    )
    _assert_db_rejects(
        lambda: SecurityEvent.objects.create(
            event_type="auth.probe",
            outcome="bogus",
            actor=actor,
        )
    )
    _assert_db_rejects(
        lambda: SecurityEvent.objects.create(
            event_type="auth.probe",
            outcome="success",
        )
    )
    _assert_db_rejects(
        lambda: DataAccessLog.objects.create(
            system_actor="probe",
            access_type="",
            entity_type="Probe",
            entity_id="1",
        )
    )
    _assert_db_rejects(
        lambda: DataAccessLog.objects.create(
            system_actor="probe",
            access_type="file_opened",
            entity_type="",
            entity_id="1",
        )
    )
    _assert_db_rejects(
        lambda: DataAccessLog.objects.create(
            system_actor="probe",
            access_type="file_opened",
            entity_type="Probe",
            entity_id="",
        )
    )
    _assert_db_rejects(
        lambda: DataAccessLog.objects.create(
            access_type="file_opened",
            entity_type="Probe",
            entity_id="1",
        )
    )


def test_audit_admin_models_are_read_only_and_have_no_actions():
    request = RequestFactory().get("/admin/")
    for model in (AuditLog, SecurityEvent, DataAccessLog):
        model_admin = admin.site._registry[model]
        assert model_admin.actions is None
        assert not model_admin.has_add_permission(request), model
        assert not model_admin.has_change_permission(request), model
        assert not model_admin.has_delete_permission(request), model


@pytest.mark.parametrize(
    "payload",
    [
        {"rate": 1.5},
        {"nested": {"rate": 1.5}},
        {"password": "value"},
        {"new_password": "value"},
        {"access_token": "value"},
        {"API_KEY": "value"},
        {"Authorization": "Bearer value"},
        {"card_number": "4111"},
        {"cvv": "123"},
        {"otp_code": "123456"},
        {"x" * 129: "value"},
        {1: "value"},
        {"value": {1, 2, 3}},
        {"value": b"bytes"},
        {"value": "x" * 4097},
        {"value": Decimal("NaN")},
        {"value": Decimal("Infinity")},
        {"value": [0] * 501},
        {"a": {"a": {"a": {"a": {"a": {"a": {"a": {"a": {"a": 1}}}}}}}}},
    ],
)
def test_sanitize_payload_rejects_unsafe_or_unbounded_values(payload):
    with pytest.raises(InvalidAuditPayload):
        services.sanitize_payload(payload)


def test_sanitize_payload_canonicalizes_supported_values():
    sanitized = services.sanitize_payload(
        {
            "none": None,
            "true": True,
            "false": False,
            "count": 3,
            "decimal": Decimal("1.2500"),
            "whole": Decimal("2.0"),
            "zero": Decimal("-0.0"),
            "items": (Decimal("0.10"), "text", [1, 2]),
        }
    )
    assert sanitized == {
        "none": None,
        "true": True,
        "false": False,
        "count": 3,
        "decimal": "1.25",
        "whole": "2",
        "zero": "0",
        "items": ["0.1", "text", [1, 2]],
    }


def test_record_audit_validates_required_fields_and_payloads():
    actor = make_staff_user()
    saved = services.record_audit(
        actor=actor,
        action="  audit.trimmed  ",
        entity_type="  Probe  ",
        entity_id="  entity-1  ",
        request_id="req-1",
    )
    assert saved.action == "audit.trimmed"
    assert saved.entity_type == "Probe"
    assert saved.entity_id == "entity-1"

    invalid_calls = [
        {"action": "   ", "entity_type": "Probe", "entity_id": "1"},
        {"action": "x" * 101, "entity_type": "Probe", "entity_id": "1"},
        {"action": 1, "entity_type": "Probe", "entity_id": "1"},
        {"action": "a", "entity_type": "", "entity_id": "1"},
        {"action": "a", "entity_type": "Probe", "entity_id": ""},
        {"action": "a", "entity_type": "Probe", "entity_id": "y" * 129},
        {
            "action": "a",
            "entity_type": "Probe",
            "entity_id": "1",
            "system_actor": "s" * 101,
        },
        {
            "action": "a",
            "entity_type": "Probe",
            "entity_id": "1",
            "request_id": "r" * 65,
        },
        {
            "action": "a",
            "entity_type": "Probe",
            "entity_id": "1",
            "reason": 123,
        },
        {
            "action": "a",
            "entity_type": "Probe",
            "entity_id": "1",
            "reason": "r" * 4097,
        },
        {
            "action": "a",
            "entity_type": "Probe",
            "entity_id": "1",
            "before": ["not", "an", "object"],
        },
        {
            "action": "a",
            "entity_type": "Probe",
            "entity_id": "1",
            "after": "not-an-object",
        },
        {
            "action": "a",
            "entity_type": "Probe",
            "entity_id": "1",
            "before": {
                f"k{index}": "v" * 4000 for index in range(10)
            },
        },
    ]
    for call in invalid_calls:
        with pytest.raises(InvalidAuditPayload):
            services.record_audit(actor=actor, **call)

    with pytest.raises(InvalidAuditPayload):
        services.record_audit(
            action="audit.missing_actor",
            entity_type="Probe",
            entity_id="1",
        )
    unsaved = User(username="unsaved-audit-actor")
    with pytest.raises(InvalidAuditPayload):
        services.record_audit(
            actor=unsaved,
            action="audit.unsaved_actor",
            entity_type="Probe",
            entity_id="1",
        )


def test_record_security_event_and_data_access_validation():
    actor = make_staff_user()
    event = services.record_security_event(
        event_type="  auth.otp.verify  ",
        outcome="success",
        actor=actor,
        identifier="  user-1  ",
        ip_address="2001:0db8:0:0::1",
        request_id="req-otp-1",
        path="/api/v1/auth/otp/verify/",
        metadata={"attempt": 1, "ok": True},
    )
    assert event.event_type == "auth.otp.verify"
    assert event.identifier == "  user-1  "
    assert str(event.ip_address) == "2001:db8::1"
    assert event.metadata == {"attempt": 1, "ok": True}

    invalid_events = [
        {"event_type": "auth.test", "outcome": "unknown", "identifier": "u"},
        {"event_type": "   ", "outcome": "success", "identifier": "u"},
        {"event_type": "e" * 101, "outcome": "success", "identifier": "u"},
        {"event_type": "auth.test", "outcome": "success"},
        {"event_type": "auth.test", "outcome": "success", "identifier": "   "},
        {
            "event_type": "auth.test",
            "outcome": "success",
            "identifier": "i" * 129,
        },
        {
            "event_type": "auth.test",
            "outcome": "success",
            "identifier": "u",
            "request_id": "r" * 65,
        },
        {
            "event_type": "auth.test",
            "outcome": "success",
            "identifier": "u",
            "path": "/" + "p" * 255,
        },
        {
            "event_type": "auth.test",
            "outcome": "success",
            "identifier": "u",
            "ip_address": "not-an-ip",
        },
        {
            "event_type": "auth.test",
            "outcome": "success",
            "identifier": "u",
            "metadata": ["not", "an", "object"],
        },
        {
            "event_type": "auth.test",
            "outcome": "success",
            "identifier": "u",
            "metadata": {"password": "value"},
        },
    ]
    for call in invalid_events:
        with pytest.raises(InvalidAuditPayload):
            services.record_security_event(**call)
    with pytest.raises(InvalidAuditPayload):
        services.record_security_event(
            event_type="auth.test",
            outcome="success",
            actor=User(username="unsaved-security-actor"),
        )

    access = services.record_data_access(
        actor=actor,
        access_type="file_opened",
        entity_type="DesignFile",
        entity_id=12345,
        reason="Synthetic preview",
        ip_address="127.0.0.1",
        request_id="req-file-1",
        metadata={"size": 10, "ok": True},
    )
    assert access.entity_id == "12345"
    assert access.metadata == {"size": 10, "ok": True}

    invalid_access = [
        {
            "access_type": "",
            "entity_type": "DesignFile",
            "entity_id": "1",
        },
        {
            "access_type": "file_opened",
            "entity_type": "",
            "entity_id": "1",
        },
        {
            "access_type": "file_opened",
            "entity_type": "DesignFile",
            "entity_id": "",
        },
        {
            "access_type": "file_opened",
            "entity_type": "DesignFile",
            "entity_id": None,
        },
        {
            "access_type": "file_opened",
            "entity_type": "DesignFile",
            "entity_id": "1",
            "system_actor": "   ",
        },
        {
            "access_type": "file_opened",
            "entity_type": "DesignFile",
            "entity_id": "1",
            "ip_address": "bad-ip",
        },
        {
            "access_type": "file_opened",
            "entity_type": "DesignFile",
            "entity_id": "1",
            "metadata": {"access_token": "value"},
        },
        {
            "access_type": "file_opened",
            "entity_type": "DesignFile",
            "entity_id": "1",
            "reason": "r" * 4097,
        },
    ]
    for call in invalid_access:
        kwargs = {"system_actor": "audit-test", **call}
        with pytest.raises(InvalidAuditPayload):
            services.record_data_access(**kwargs)
    with pytest.raises(InvalidAuditPayload):
        services.record_data_access(
            actor=User(username="unsaved-access-actor"),
            access_type="file_opened",
            entity_type="DesignFile",
            entity_id="1",
        )


def test_safe_audit_wrappers_swallow_write_failures(monkeypatch, caplog):
    caplog.set_level("WARNING", logger="chapino.audit")

    success_event = services.safe_record_security_event(
        event_type="auth.safe_success",
        outcome="success",
        identifier="safe-user",
    )
    assert success_event is not None
    success_access = services.safe_record_data_access(
        system_actor="safe-worker",
        access_type="file_opened",
        entity_type="DesignFile",
        entity_id="1",
    )
    assert success_access is not None

    def fail(**_kwargs):
        raise RuntimeError("synthetic write failure")

    monkeypatch.setattr(services, "record_security_event", fail)
    monkeypatch.setattr(services, "record_data_access", fail)
    assert (
        services.safe_record_security_event(
            event_type="auth.safe_failure",
            outcome="failure",
            identifier="safe-user",
        )
        is None
    )
    assert (
        services.safe_record_data_access(
            system_actor="safe-worker",
            access_type="file_opened",
            entity_type="DesignFile",
            entity_id="2",
        )
        is None
    )
    messages = [record.getMessage() for record in caplog.records]
    assert "security_event.write_failed" in messages
    assert "data_access.write_failed" in messages
