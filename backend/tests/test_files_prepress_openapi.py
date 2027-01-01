"""OpenAPI coverage for Sprint 5 Files and Prepress routes and schemas."""

from __future__ import annotations

import pytest
import yaml

pytestmark = pytest.mark.django_db

FILES_PREFIX = "/api/v1/files/"
PREPRESS_PREFIX = "/api/v1/prepress/"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}

FILES_PATHS = {
    "/api/v1/files/": {"get"},
    "/api/v1/files/{id}/": {"get"},
    "/api/v1/files/{id}/versions/compare/": {"get"},
    "/api/v1/files/upload-sessions/": {"post"},
    "/api/v1/files/upload-sessions/{id}/": {"get"},
    "/api/v1/files/upload-sessions/{id}/chunks/{index}/": {"put"},
    "/api/v1/files/upload-sessions/{id}/complete/": {"post"},
    "/api/v1/files/versions/{id}/download-grants/": {"post"},
    "/api/v1/files/download-grants/{id}/": {"get"},
    "/api/v1/files/admin/files/": {"get"},
    "/api/v1/files/admin/files/{id}/": {"get"},
    "/api/v1/files/admin/upload-sessions/": {"post"},
    "/api/v1/files/admin/upload-sessions/{id}/": {"get"},
    "/api/v1/files/admin/upload-sessions/{id}/chunks/{index}/": {"put"},
    "/api/v1/files/admin/upload-sessions/{id}/complete/": {"post"},
    "/api/v1/files/admin/versions/{id}/download-grants/": {"post"},
}

PREPRESS_PATHS = {
    "/api/v1/prepress/admin/profiles/": {"get", "post"},
    "/api/v1/prepress/admin/profiles/{id}/": {"get", "patch"},
    "/api/v1/prepress/admin/orders/{order_id}/inspections/": {
        "get",
        "post",
    },
    "/api/v1/prepress/admin/orders/{order_id}/request-revision/": {"post"},
    "/api/v1/prepress/admin/orders/{order_id}/production-readiness/": {
        "get"
    },
    "/api/v1/prepress/admin/inspections/{id}/": {"get"},
    "/api/v1/prepress/admin/inspections/{id}/issues/": {"post"},
    "/api/v1/prepress/admin/issues/{id}/resolve/": {"post"},
    "/api/v1/prepress/orders/{order_id}/inspections/": {"get"},
    "/api/v1/prepress/orders/{order_id}/inspections/{id}/": {"get"},
    "/api/v1/prepress/orders/{order_id}/file-approvals/": {"get", "post"},
}

IDEMPOTENT_OPERATIONS = {
    ("/api/v1/files/upload-sessions/", "post"),
    ("/api/v1/files/upload-sessions/{id}/complete/", "post"),
    ("/api/v1/files/versions/{id}/download-grants/", "post"),
    ("/api/v1/files/admin/upload-sessions/", "post"),
    ("/api/v1/files/admin/upload-sessions/{id}/complete/", "post"),
    ("/api/v1/files/admin/versions/{id}/download-grants/", "post"),
    ("/api/v1/prepress/admin/profiles/", "post"),
    ("/api/v1/prepress/admin/profiles/{id}/", "patch"),
    ("/api/v1/prepress/admin/orders/{order_id}/inspections/", "post"),
    ("/api/v1/prepress/admin/orders/{order_id}/request-revision/", "post"),
    ("/api/v1/prepress/admin/inspections/{id}/issues/", "post"),
    ("/api/v1/prepress/admin/issues/{id}/resolve/", "post"),
    ("/api/v1/prepress/orders/{order_id}/file-approvals/", "post"),
}


def test_files_prepress_openapi_paths_headers_tags_and_safe_schemas(api_client):
    response = api_client.get("/api/v1/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    assert schema["openapi"].startswith("3.0")
    paths = schema["paths"]

    files_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(FILES_PREFIX)
    }
    prepress_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(PREPRESS_PREFIX)
    }
    assert set(files_paths) == set(FILES_PATHS)
    assert set(prepress_paths) == set(PREPRESS_PATHS)
    assert len(files_paths) == 16
    assert len(prepress_paths) == 11
    assert not any(
        token in path
        for path in list(files_paths) + list(prepress_paths)
        for token in ("public", "guest", "signed-url", "storage-key")
    )

    for expected, actual, tag in (
        (FILES_PATHS, files_paths, "Files"),
        (PREPRESS_PATHS, prepress_paths, "Prepress"),
    ):
        for path, expected_methods in expected.items():
            operations = actual[path]
            actual_methods = {
                method for method in operations if method in HTTP_METHODS
            }
            assert actual_methods == expected_methods, path
            for method in actual_methods:
                assert operations[method].get("tags") == [tag], (path, method)

    found_idempotent = set()
    for all_paths in (files_paths, prepress_paths):
        for path, operations in all_paths.items():
            for method in HTTP_METHODS & set(operations):
                parameters = operations[method].get("parameters", [])
                idempotency = [
                    parameter
                    for parameter in parameters
                    if parameter.get("in") == "header"
                    and parameter.get("name") == "Idempotency-Key"
                ]
                if (path, method) in IDEMPOTENT_OPERATIONS:
                    assert len(idempotency) == 1, (path, method)
                    assert idempotency[0]["required"] is True
                    assert idempotency[0]["schema"]["type"] == "string"
                    found_idempotent.add((path, method))
                else:
                    assert idempotency == [], (path, method)
    assert found_idempotent == IDEMPOTENT_OPERATIONS

    schemas = schema["components"]["schemas"]

    upload_create = schemas["UploadSessionCreateRequest"]
    assert set(upload_create["properties"]) == {
        "order",
        "order_item",
        "design_file",
        "filename",
        "total_size_bytes",
        "expected_checksum_sha256",
        "request_id",
    }
    assert set(upload_create["required"]) == {
        "order",
        "filename",
        "total_size_bytes",
    }
    assert not (
        {
            "storage_key",
            "status",
            "chunk_size_bytes",
            "total_chunks",
            "expires_at",
            "completed_version",
        }
        & set(upload_create["properties"])
    )
    assert set(schemas["UploadSessionCompleteRequest"]["properties"]) == {
        "request_id"
    }
    assert set(schemas["DownloadGrantCreateRequest"]["properties"]) == {
        "request_id"
    }
    assert set(schemas["DownloadGrantResponse"]["properties"]) == {
        "id",
        "file_version_id",
        "download_url",
        "expires_at",
    }
    assert "token" not in schemas["DownloadGrantResponse"]["properties"]

    for name in (
        "CustomerDesignFile",
        "StaffDesignFile",
        "CustomerFileVersion",
        "StaffFileVersion",
        "CustomerUploadSession",
        "StaffUploadSession",
        "FileVersionComparison",
        "FileChecksum",
    ):
        assert not (
            {"storage_key", "token_hash", "token"}
            & set(schemas[name]["properties"])
        ), name
    assert not (
        {"owner_id", "created_by_id", "request_id", "order_number"}
        & set(schemas["CustomerDesignFile"]["properties"])
    )
    assert not (
        {"uploaded_by_id", "request_id"}
        & set(schemas["CustomerFileVersion"]["properties"])
    )
    assert not (
        {"created_by_id", "request_id"}
        & set(schemas["CustomerUploadSession"]["properties"])
    )
    assert {
        "owner_id",
        "created_by_id",
        "request_id",
        "order_number",
    } <= set(schemas["StaffDesignFile"]["properties"])
    assert {"uploaded_by_id", "request_id"} <= set(
        schemas["StaffFileVersion"]["properties"]
    )
    assert {"created_by_id", "request_id"} <= set(
        schemas["StaffUploadSession"]["properties"]
    )

    profile_create = schemas["ProfileCreateRequest"]
    assert set(profile_create["properties"]) == {
        "name",
        "description",
        "checklist_items",
        "request_id",
    }
    assert set(profile_create["required"]) == {"name"}
    profile_update = schemas["PatchedProfileUpdateRequest"]
    assert set(profile_update["properties"]) == {
        "name",
        "description",
        "is_active",
        "request_id",
    }
    checklist_item = schemas["PrepressChecklistItemInputRequest"]
    assert set(checklist_item["properties"]) == {
        "code",
        "label",
        "check_type",
        "severity_on_fail",
        "is_required",
        "sequence",
        "config",
    }
    assert set(checklist_item["required"]) == {
        "code",
        "label",
        "check_type",
        "sequence",
    }
    manual = schemas["ManualInspectionCreateRequest"]
    assert set(manual["properties"]) == {
        "file_version",
        "status",
        "summary",
        "checks",
        "profile",
        "request_id",
    }
    assert set(manual["required"]) == {"file_version", "status", "summary"}
    issue_create = schemas["IssueCreateRequest"]
    assert set(issue_create["properties"]) == {
        "code",
        "severity",
        "title",
        "description",
        "request_id",
    }
    assert set(issue_create["required"]) == {"code", "severity", "title"}
    issue_resolve = schemas["IssueResolveRequest"]
    assert set(issue_resolve["properties"]) == {
        "status",
        "resolution_note",
        "request_id",
    }
    assert set(issue_resolve["required"]) == {"status", "resolution_note"}
    revision = schemas["RequestRevisionRequest"]
    assert set(revision["properties"]) == {
        "file_version",
        "reason",
        "request_id",
    }
    assert set(revision["required"]) == {"file_version", "reason"}
    approval = schemas["ApprovalCreateRequest"]
    assert set(approval["properties"]) == {
        "file_version",
        "approval_text",
        "request_id",
    }
    assert set(approval["required"]) == {"file_version", "approval_text"}

    for name in (
        "ProfileCreateRequest",
        "PatchedProfileUpdateRequest",
        "PrepressChecklistItemInputRequest",
        "ManualInspectionCreateRequest",
        "IssueCreateRequest",
        "IssueResolveRequest",
        "RequestRevisionRequest",
        "ApprovalCreateRequest",
    ):
        assert not (
            {
                "id",
                "created_by",
                "created_by_id",
                "inspector",
                "inspector_id",
                "resolved_by",
                "resolved_by_id",
                "approving_user",
                "approving_user_id",
                "status_code",
                "storage_key",
            }
            & set(schemas[name]["properties"])
        ), name

    for name in (
        "CustomerPrepressInspection",
        "CustomerPrepressIssue",
        "CustomerFileApproval",
        "CustomerApprovalEvent",
    ):
        assert not (
            {
                "profile_id",
                "inspector_id",
                "request_id",
                "resolved_by_id",
                "approving_user_id",
                "revoked_by_id",
                "actor_id",
                "system_actor",
                "storage_key",
            }
            & set(schemas[name]["properties"])
        ), name
    assert {
        "profile_id",
        "inspector_id",
        "request_id",
        "updated_at",
    } <= set(schemas["StaffPrepressInspection"]["properties"])
    assert {"resolved_by_id", "updated_at"} <= set(
        schemas["StaffPrepressIssue"]["properties"]
    )
    assert set(schemas["ProductionReadiness"]["properties"]) == {
        "order_id",
        "ready",
        "blockers",
        "approved_version_ids",
    }
    assert set(schemas["ReadinessBlocker"]["properties"]) == {
        "code",
        "message",
        "design_file_id",
        "version_id",
    }
    assert set(schemas["PrepressProfile"]["properties"]) == {
        "id",
        "name",
        "description",
        "is_active",
        "checklist_items",
        "created_by_id",
        "created_at",
        "updated_at",
    }
    assert set(schemas["PrepressChecklist"]["properties"]) == {
        "code",
        "label",
        "check_type",
        "severity_on_fail",
        "is_required",
        "sequence",
        "config",
    }

    # No private storage, token hashes or server internals appear in the schema.
    serialized = yaml.safe_dump(schema)
    for forbidden in (
        "storage_key",
        "token_hash",
        "PRIVATE_MEDIA_ROOT",
        "HMAC_SECRET",
    ):
        assert forbidden not in serialized, forbidden
