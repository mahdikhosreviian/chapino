"""OpenAPI coverage for Sprint 6 Inventory, Machines and Production routes."""

from __future__ import annotations

import pytest
import yaml

pytestmark = pytest.mark.django_db

INVENTORY_PREFIX = "/api/v1/inventory/"
MACHINES_PREFIX = "/api/v1/machines/"
PRODUCTION_PREFIX = "/api/v1/production/"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}

INVENTORY = "/api/v1/inventory/admin"
MACHINES = "/api/v1/machines/admin"
PRODUCTION = "/api/v1/production/admin"

INVENTORY_PATHS = {
    f"{INVENTORY}/material-categories/": {"get", "post"},
    f"{INVENTORY}/material-categories/{{id}}/": {"get", "patch"},
    f"{INVENTORY}/warehouses/": {"get", "post"},
    f"{INVENTORY}/warehouses/{{id}}/": {"get", "patch"},
    f"{INVENTORY}/locations/": {"get", "post"},
    f"{INVENTORY}/locations/{{id}}/": {"get", "patch"},
    f"{INVENTORY}/materials/": {"get", "post"},
    f"{INVENTORY}/materials/{{id}}/": {"get", "patch"},
    f"{INVENTORY}/lots/": {"get", "post"},
    f"{INVENTORY}/lots/{{id}}/": {"get", "patch"},
    f"{INVENTORY}/balances/": {"get"},
    f"{INVENTORY}/movements/": {"get"},
    f"{INVENTORY}/movements/receipt/": {"post"},
    f"{INVENTORY}/movements/transfer/": {"post"},
    f"{INVENTORY}/movements/{{id}}/": {"get"},
    f"{INVENTORY}/adjustments/": {"get", "post"},
    f"{INVENTORY}/adjustments/{{id}}/": {"get"},
    f"{INVENTORY}/reservations/": {"get", "post"},
    f"{INVENTORY}/reservations/{{id}}/": {"get"},
    f"{INVENTORY}/reservations/{{id}}/release/": {"post"},
    f"{INVENTORY}/stock-counts/": {"get", "post"},
    f"{INVENTORY}/stock-counts/{{id}}/": {"get"},
    f"{INVENTORY}/stock-counts/{{id}}/confirm/": {"post"},
    f"{INVENTORY}/usages/": {"get"},
    f"{INVENTORY}/usages/{{id}}/": {"get"},
}

MACHINES_PATHS = {
    f"{MACHINES}/machines/": {"get", "post"},
    f"{MACHINES}/machines/{{id}}/": {"get", "patch"},
    f"{MACHINES}/capabilities/": {"get", "post"},
    f"{MACHINES}/capabilities/{{id}}/": {"get"},
    f"{MACHINES}/compatibilities/": {"get", "post"},
    f"{MACHINES}/compatibilities/{{id}}/": {"get"},
    f"{MACHINES}/operator-assignments/": {"get", "post"},
    f"{MACHINES}/operator-assignments/{{id}}/": {"get"},
    f"{MACHINES}/operator-assignments/{{id}}/deactivate/": {"post"},
    f"{MACHINES}/maintenances/": {"get", "post"},
    f"{MACHINES}/maintenances/{{id}}/": {"get"},
    f"{MACHINES}/maintenances/{{id}}/start/": {"post"},
    f"{MACHINES}/maintenances/{{id}}/complete/": {"post"},
    f"{MACHINES}/downtimes/": {"get", "post"},
    f"{MACHINES}/downtimes/{{id}}/": {"get"},
    f"{MACHINES}/downtimes/{{id}}/end/": {"post"},
    f"{MACHINES}/production-logs/": {"get"},
    f"{MACHINES}/production-logs/{{id}}/": {"get"},
}

PRODUCTION_PATHS = {
    f"{PRODUCTION}/stage-templates/": {"get", "post"},
    f"{PRODUCTION}/stage-templates/{{id}}/": {"get", "patch"},
    f"{PRODUCTION}/jobs/": {"get", "post"},
    f"{PRODUCTION}/jobs/{{id}}/": {"get"},
    f"{PRODUCTION}/jobs/{{id}}/start/": {"post"},
    f"{PRODUCTION}/jobs/{{id}}/pause/": {"post"},
    f"{PRODUCTION}/jobs/{{id}}/resume/": {"post"},
    f"{PRODUCTION}/jobs/{{id}}/complete/": {"post"},
    f"{PRODUCTION}/jobs/{{id}}/estimate/": {"get"},
    f"{PRODUCTION}/jobs/{{id}}/actual-cost/": {"post"},
    f"{PRODUCTION}/jobs/{{job_id}}/stages/{{stage_id}}/assign-machine/": {"post"},
    f"{PRODUCTION}/jobs/{{job_id}}/stages/{{stage_id}}/assign-operator/": {"post"},
    f"{PRODUCTION}/stages/{{id}}/start/": {"post"},
    f"{PRODUCTION}/stages/{{id}}/pause/": {"post"},
    f"{PRODUCTION}/stages/{{id}}/resume/": {"post"},
    f"{PRODUCTION}/stages/{{id}}/complete/": {"post"},
    f"{PRODUCTION}/stages/{{id}}/material-usages/": {"get", "post"},
    f"{PRODUCTION}/stages/{{id}}/waste/": {"get", "post"},
    f"{PRODUCTION}/jobs/{{id}}/issues/": {"get", "post"},
    f"{PRODUCTION}/issues/{{id}}/resolve/": {"post"},
    f"{PRODUCTION}/jobs/{{id}}/quality-checks/": {"get", "post"},
    f"{PRODUCTION}/quality-checks/{{id}}/decide/": {"post"},
    f"{PRODUCTION}/jobs/{{id}}/outsourcing/": {"get", "post"},
    f"{PRODUCTION}/outsourcing/{{id}}/start/": {"post"},
    f"{PRODUCTION}/outsourcing/{{id}}/complete/": {"post"},
}

REQUEST_FIELDS = {
    "MaterialCategoryCreateRequest": (
        {"request_id", "code", "name", "description", "is_active"},
        {"code", "name"},
    ),
    "PatchedMaterialCategoryUpdateRequest": (
        {"request_id", "name", "description", "is_active"},
        set(),
    ),
    "WarehouseCreateRequest": (
        {"request_id", "code", "name", "address", "is_active"},
        {"code", "name"},
    ),
    "PatchedWarehouseUpdateRequest": (
        {"request_id", "name", "address", "is_active"},
        set(),
    ),
    "LocationCreateRequest": (
        {"request_id", "warehouse", "code", "name", "is_active"},
        {"warehouse", "code", "name"},
    ),
    "PatchedLocationUpdateRequest": (
        {"request_id", "name", "is_active"},
        set(),
    ),
    "MaterialCreateRequest": (
        {
            "request_id",
            "category",
            "code",
            "name",
            "unit",
            "minimum_stock_quantity",
            "is_lot_tracked",
            "description",
            "is_active",
        },
        {"category", "code", "name", "unit"},
    ),
    "PatchedMaterialUpdateRequest": (
        {
            "request_id",
            "name",
            "unit",
            "minimum_stock_quantity",
            "is_lot_tracked",
            "description",
            "is_active",
        },
        set(),
    ),
    "LotCreateRequest": (
        {"request_id", "material", "code", "expires_on", "notes", "is_active"},
        {"material", "code"},
    ),
    "PatchedLotUpdateRequest": (
        {"request_id", "expires_on", "notes", "is_active"},
        set(),
    ),
    "StockReceiptCreateRequest": (
        {
            "request_id",
            "material",
            "location",
            "quantity",
            "reason",
            "lot",
            "reference_type",
            "reference_id",
        },
        {"material", "location", "quantity", "reason"},
    ),
    "StockTransferCreateRequest": (
        {
            "request_id",
            "material",
            "from_location",
            "to_location",
            "quantity",
            "reason",
            "lot",
        },
        {"material", "from_location", "to_location", "quantity", "reason"},
    ),
    "StockAdjustmentCreateRequest": (
        {"request_id", "material", "location", "quantity_delta", "reason", "lot"},
        {"material", "location", "quantity_delta", "reason"},
    ),
    "StockReservationCreateRequest": (
        {
            "request_id",
            "material",
            "location",
            "order",
            "quantity",
            "production_job_id",
            "lot",
        },
        {"material", "location", "order", "quantity"},
    ),
    "StockReservationReleaseRequest": (
        {"request_id", "release_reason"},
        set(),
    ),
    "StockCountCreateRequest": (
        {
            "request_id",
            "material",
            "location",
            "counted_quantity",
            "lot",
            "reason",
        },
        {"material", "location", "counted_quantity"},
    ),
    "StockCountConfirmRequest": ({"request_id", "reason"}, set()),
    "MachineCreateRequest": (
        {
            "request_id",
            "code",
            "name",
            "description",
            "max_width_mm",
            "max_height_mm",
            "max_units_per_hour",
            "notes",
            "is_active",
        },
        {"code", "name"},
    ),
    "PatchedMachineUpdateRequest": (
        {
            "request_id",
            "name",
            "description",
            "max_width_mm",
            "max_height_mm",
            "max_units_per_hour",
            "notes",
            "is_active",
        },
        set(),
    ),
    "CapabilityCreateRequest": (
        {
            "request_id",
            "machine",
            "production_method",
            "min_width_mm",
            "max_width_mm",
            "min_height_mm",
            "max_height_mm",
            "notes",
        },
        {"machine", "production_method"},
    ),
    "CompatibilityCreateRequest": (
        {"request_id", "machine", "material", "notes"},
        {"machine", "material"},
    ),
    "OperatorAssignmentCreateRequest": (
        {"request_id", "machine", "operator", "notes"},
        {"machine", "operator"},
    ),
    "MaintenanceCreateRequest": (
        {
            "request_id",
            "machine",
            "title",
            "description",
            "maintenance_type",
            "scheduled_start_at",
            "scheduled_end_at",
            "notes",
        },
        {
            "machine",
            "title",
            "maintenance_type",
            "scheduled_start_at",
            "scheduled_end_at",
        },
    ),
    "MaintenanceCompleteRequest": ({"request_id", "notes"}, set()),
    "DowntimeCreateRequest": (
        {"request_id", "machine", "downtime_type", "reason", "notes"},
        {"machine", "downtime_type", "reason"},
    ),
    "DowntimeEndRequest": ({"request_id", "notes"}, set()),
    "MachineActionRequest": ({"request_id"}, set()),
    "StageTemplateCreateRequest": (
        {
            "request_id",
            "product",
            "code",
            "name",
            "description",
            "sequence",
            "requires_quality_check",
            "planned_duration_minutes",
            "is_active",
        },
        {"code", "name", "sequence"},
    ),
    "PatchedStageTemplateUpdateRequest": (
        {
            "request_id",
            "name",
            "description",
            "requires_quality_check",
            "planned_duration_minutes",
            "is_active",
        },
        set(),
    ),
    "ProductionJobCreateRequest": (
        {"request_id", "order", "order_item", "planned_start_at"},
        {"order"},
    ),
    "ProductionActionRequest": ({"request_id"}, set()),
    "JobPauseRequest": ({"request_id", "reason"}, {"reason"}),
    "StagePauseRequest": ({"request_id", "reason"}, {"reason"}),
    "AssignMachineRequest": (
        {"request_id", "machine", "notes"},
        {"machine"},
    ),
    "AssignOperatorRequest": (
        {"request_id", "operator", "notes"},
        {"operator"},
    ),
    "StageCompleteRequest": (
        {"request_id", "good_quantity", "defective_quantity", "notes"},
        {"good_quantity", "defective_quantity"},
    ),
    "MaterialUsageCreateRequest": (
        {
            "request_id",
            "material",
            "location",
            "quantity",
            "reason",
            "lot",
            "reservation",
        },
        {"material", "location", "quantity", "reason"},
    ),
    "WasteCreateRequest": (
        {
            "request_id",
            "quantity",
            "reason",
            "unit",
            "material",
            "location",
            "lot",
            "reservation",
        },
        {"quantity", "reason"},
    ),
    "ProductionIssueCreateRequest": (
        {
            "request_id",
            "stage",
            "issue_type",
            "title",
            "description",
            "is_blocking",
        },
        {"issue_type", "title"},
    ),
    "ProductionIssueResolveRequest": (
        {"request_id", "resolution_note"},
        {"resolution_note"},
    ),
    "QualityCheckCreateRequest": (
        {"request_id", "stage", "checklist", "notes"},
        set(),
    ),
    "QualityCheckDecideRequest": (
        {"request_id", "status", "notes"},
        {"status"},
    ),
    "OutsourcingCreateRequest": (
        {
            "request_id",
            "stage",
            "supplier_name",
            "description",
            "cost_toman",
            "external_reference",
        },
        {"supplier_name"},
    ),
    "OutsourcingCompleteRequest": (
        {"request_id", "cost_toman", "external_reference"},
        set(),
    ),
    "ActualCostRequest": (
        {"request_id", "actual_cost_toman", "reason"},
        {"actual_cost_toman", "reason"},
    ),
}

RESPONSE_FIELDS = {
    "MaterialCategory": {
        "id",
        "code",
        "name",
        "description",
        "is_active",
        "created_at",
        "updated_at",
    },
    "Warehouse": {
        "id",
        "code",
        "name",
        "address",
        "is_active",
        "created_at",
        "updated_at",
    },
    "StockLocation": {
        "id",
        "warehouse_id",
        "code",
        "name",
        "is_active",
        "created_at",
        "updated_at",
    },
    "Material": {
        "id",
        "category_id",
        "code",
        "name",
        "unit",
        "minimum_stock_quantity",
        "is_lot_tracked",
        "description",
        "is_active",
        "created_at",
        "updated_at",
    },
    "MaterialLot": {
        "id",
        "material_id",
        "code",
        "expires_on",
        "notes",
        "is_active",
        "created_at",
        "updated_at",
    },
    "StockBalance": {
        "material_id",
        "material_code",
        "material_name",
        "unit",
        "location_id",
        "location_code",
        "warehouse_id",
        "warehouse_code",
        "physical_quantity",
        "reserved_quantity",
        "available_quantity",
        "minimum_stock_quantity",
        "low_stock",
        "last_sequence_number",
    },
    "StockMovement": {
        "id",
        "material_id",
        "location_id",
        "lot_id",
        "movement_type",
        "quantity_delta",
        "balance_after",
        "sequence_number",
        "reason",
        "reference_type",
        "reference_id",
        "created_by_id",
        "request_id",
        "created_at",
    },
    "StockAdjustment": {
        "id",
        "material_id",
        "location_id",
        "lot_id",
        "quantity_delta",
        "reason",
        "stock_movement_id",
        "stock_count_id",
        "adjusted_by_id",
        "request_id",
        "created_at",
    },
    "StockReservation": {
        "id",
        "material_id",
        "location_id",
        "order_id",
        "production_job_id",
        "lot_id",
        "quantity",
        "quantity_consumed",
        "quantity_released",
        "status",
        "reserved_by_id",
        "released_by_id",
        "released_at",
        "release_reason",
        "request_id",
        "created_at",
        "updated_at",
    },
    "StockCount": {
        "id",
        "material_id",
        "location_id",
        "lot_id",
        "system_quantity",
        "counted_quantity",
        "difference_quantity",
        "status",
        "reason",
        "counted_by_id",
        "confirmed_by_id",
        "confirmed_at",
        "request_id",
        "created_at",
        "updated_at",
    },
    "MaterialUsage": {
        "id",
        "material_id",
        "location_id",
        "lot_id",
        "reservation_id",
        "quantity",
        "unit",
        "stock_movement_id",
        "reference_type",
        "reference_id",
        "recorded_by_id",
        "request_id",
        "created_at",
    },
    "Machine": {
        "id",
        "code",
        "name",
        "description",
        "status",
        "is_active",
        "max_width_mm",
        "max_height_mm",
        "max_units_per_hour",
        "notes",
        "created_at",
        "updated_at",
    },
    "MachineCapability": {
        "id",
        "machine_id",
        "production_method_id",
        "min_width_mm",
        "max_width_mm",
        "min_height_mm",
        "max_height_mm",
        "notes",
        "created_at",
        "updated_at",
    },
    "MachineMaterialCompatibility": {
        "id",
        "machine_id",
        "material_id",
        "notes",
        "created_at",
        "updated_at",
    },
    "MachineOperatorAssignment": {
        "id",
        "machine_id",
        "operator_id",
        "is_active",
        "assigned_by_id",
        "assigned_at",
        "ended_at",
        "notes",
        "request_id",
        "created_at",
        "updated_at",
    },
    "MachineMaintenance": {
        "id",
        "machine_id",
        "title",
        "description",
        "maintenance_type",
        "status",
        "scheduled_start_at",
        "scheduled_end_at",
        "actual_start_at",
        "actual_end_at",
        "notes",
        "created_by_id",
        "request_id",
        "created_at",
        "updated_at",
    },
    "MachineDowntime": {
        "id",
        "machine_id",
        "downtime_type",
        "reason",
        "started_at",
        "ended_at",
        "resolved_by_id",
        "notes",
        "created_by_id",
        "request_id",
        "created_at",
        "updated_at",
    },
    "MachineProductionLog": {
        "id",
        "machine_id",
        "production_job_id",
        "production_stage_id",
        "operator_id",
        "started_at",
        "ended_at",
        "good_quantity",
        "defective_quantity",
        "notes",
        "created_by_id",
        "request_id",
        "created_at",
    },
    "ProductionStageTemplate": {
        "id",
        "product_id",
        "code",
        "name",
        "description",
        "sequence",
        "requires_quality_check",
        "planned_duration_minutes",
        "is_active",
        "created_at",
        "updated_at",
    },
    "ProductionStage": {
        "id",
        "job_id",
        "template_id",
        "code",
        "name",
        "sequence",
        "status",
        "requires_quality_check",
        "planned_duration_minutes",
        "pause_reason",
        "actual_start_at",
        "actual_end_at",
        "good_quantity",
        "defective_quantity",
        "notes",
        "request_id",
        "created_at",
        "updated_at",
    },
    "ProductionJobList": {
        "id",
        "order_id",
        "order_item_id",
        "job_number",
        "status",
        "approved_versions",
        "readiness_snapshot_hash",
        "pause_reason",
        "planned_start_at",
        "actual_start_at",
        "actual_end_at",
        "actual_cost_toman",
        "cost_reason",
        "created_by_id",
        "updated_by_id",
        "request_id",
        "created_at",
        "updated_at",
    },
    "ProductionMaterialUsage": {
        "id",
        "job_id",
        "stage_id",
        "material_id",
        "location_id",
        "lot_id",
        "reservation_id",
        "quantity",
        "unit",
        "inventory_usage_id",
        "recorded_by_id",
        "request_id",
        "created_at",
    },
    "ProductionWaste": {
        "id",
        "job_id",
        "stage_id",
        "material_id",
        "location_id",
        "lot_id",
        "inventory_usage_id",
        "quantity",
        "unit",
        "reason",
        "recorded_by_id",
        "request_id",
        "created_at",
    },
    "ProductionIssue": {
        "id",
        "job_id",
        "stage_id",
        "issue_type",
        "title",
        "description",
        "is_blocking",
        "status",
        "resolution_note",
        "resolved_by_id",
        "resolved_at",
        "created_by_id",
        "request_id",
        "created_at",
        "updated_at",
    },
    "ProductionQualityCheck": {
        "id",
        "job_id",
        "stage_id",
        "status",
        "checklist",
        "notes",
        "checked_by_id",
        "checked_at",
        "created_by_id",
        "request_id",
        "created_at",
        "updated_at",
    },
    "OutsourcedProduction": {
        "id",
        "job_id",
        "stage_id",
        "supplier_name",
        "description",
        "status",
        "cost_toman",
        "actual_start_at",
        "actual_end_at",
        "external_reference",
        "created_by_id",
        "request_id",
        "created_at",
        "updated_at",
    },
    "ProductionEstimate": {
        "job_id",
        "available",
        "reason",
        "estimated_completion_at",
        "estimated_remaining_minutes",
        "missing_durations",
        "stage_estimates",
    },
    "ProductionEstimateStage": {
        "stage_id",
        "code",
        "status",
        "planned_duration_minutes",
        "estimated_minutes",
    },
    "ProductionAssignment": {
        "id",
        "stage_id",
        "machine_id",
        "is_active",
        "assigned_by_id",
        "assigned_at",
        "ended_at",
        "notes",
        "request_id",
        "created_at",
    },
    "OperatorAssignment": {
        "id",
        "stage_id",
        "operator_id",
        "machine_id",
        "is_active",
        "assigned_by_id",
        "assigned_at",
        "ended_at",
        "notes",
        "request_id",
        "created_at",
    },
}

ENUMS = {
    "MovementTypeEnum": {
        "receipt",
        "issue",
        "transfer_in",
        "transfer_out",
        "adjustment_in",
        "adjustment_out",
        "reversal",
    },
    "ReservationStatusEnum": {
        "active",
        "partially_consumed",
        "consumed",
        "released",
    },
    "StockCountStatusEnum": {"draft", "confirmed", "cancelled"},
    "MachineStatusEnum": {"ready", "broken", "repair"},
    "MaintenanceTypeEnum": {"preventive", "corrective"},
    "MaintenanceStatusEnum": {
        "scheduled",
        "in_progress",
        "completed",
        "cancelled",
    },
    "DowntimeTypeEnum": {"breakdown", "maintenance", "other"},
    "JobStatusEnum": {"planned", "in_progress", "paused", "completed"},
    "StageStatusEnum": {"pending", "in_progress", "paused", "completed"},
    "IssueStatusEnum": {"open", "resolved"},
    "QualityCheckStatusEnum": {"pending", "passed", "failed"},
    "OutsourcingStatusEnum": {
        "planned",
        "in_progress",
        "completed",
        "cancelled",
    },
}


def test_sprint6_openapi_paths_methods_tags_headers_and_schemas(api_client):
    response = api_client.get("/api/v1/schema/")
    assert response.status_code == 200
    schema = yaml.safe_load(response.content)
    assert schema["openapi"].startswith("3.0")
    paths = schema["paths"]

    inventory_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(INVENTORY_PREFIX)
    }
    machines_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(MACHINES_PREFIX)
    }
    production_paths = {
        path: operations
        for path, operations in paths.items()
        if path.startswith(PRODUCTION_PREFIX)
    }
    assert set(inventory_paths) == set(INVENTORY_PATHS)
    assert set(machines_paths) == set(MACHINES_PATHS)
    assert set(production_paths) == set(PRODUCTION_PATHS)
    assert len(inventory_paths) == 25
    assert len(machines_paths) == 18
    assert len(production_paths) == 25
    assert not any(
        token in path
        for path in (
            list(inventory_paths) + list(machines_paths) + list(production_paths)
        )
        for token in (
            "public",
            "guest",
            "customer",
            "signed-url",
            "storage-key",
            "download",
        )
    )

    operation_count = 0
    for expected, actual, tag in (
        (INVENTORY_PATHS, inventory_paths, "Inventory"),
        (MACHINES_PATHS, machines_paths, "Machines"),
        (PRODUCTION_PATHS, production_paths, "Production"),
    ):
        for path, expected_methods in expected.items():
            operations = actual[path]
            actual_methods = {
                method for method in operations if method in HTTP_METHODS
            }
            assert actual_methods == expected_methods, path
            for method in actual_methods:
                assert operations[method].get("tags") == [tag], (path, method)
                operation_count += 1

                parameters = operations[method].get("parameters", [])
                idempotency = [
                    parameter
                    for parameter in parameters
                    if parameter.get("in") == "header"
                    and parameter.get("name") == "Idempotency-Key"
                ]
                if method in {"post", "patch"}:
                    assert len(idempotency) == 1, (path, method)
                    assert idempotency[0]["required"] is True
                    assert idempotency[0]["schema"]["type"] == "string"
                else:
                    assert idempotency == [], (path, method)
    assert operation_count == 51 + 45  # 51 mutations, 45 reads, total 96

    # Exact response schema mappings for representative endpoints.
    def _ref(path, method, status="200"):
        return inventory_paths.get(path, {}).get(
            method, machines_paths.get(path, {}).get(
                method, production_paths.get(path, {}).get(method, {})
            )
        ).get("responses", {}).get(status, {}).get("content", {}).get(
            "application/json", {}
        ).get("schema")

    assert _ref(f"{INVENTORY}/balances/", "get") == {
        "type": "array",
        "items": {"$ref": "#/components/schemas/StockBalance"},
    }
    assert _ref(f"{INVENTORY}/movements/transfer/", "post", "201") == {
        "type": "array",
        "items": {"$ref": "#/components/schemas/StockMovement"},
    }
    assert _ref(f"{INVENTORY}/reservations/", "post", "201") == {
        "$ref": "#/components/schemas/StockReservation"
    }
    assert _ref(f"{MACHINES}/downtimes/", "post", "201") == {
        "$ref": "#/components/schemas/MachineDowntime"
    }
    assert _ref(f"{MACHINES}/operator-assignments/{{id}}/deactivate/", "post") == {
        "$ref": "#/components/schemas/MachineOperatorAssignment"
    }
    assert _ref(f"{PRODUCTION}/jobs/", "get") == {
        "$ref": "#/components/schemas/PaginatedProductionJobListList"
    }
    assert _ref(f"{PRODUCTION}/jobs/{{id}}/", "get") == {
        "$ref": "#/components/schemas/ProductionJob"
    }
    assert _ref(
        f"{PRODUCTION}/jobs/{{job_id}}/stages/{{stage_id}}/assign-machine/",
        "post",
        "201",
    ) == {"$ref": "#/components/schemas/ProductionAssignment"}
    assert _ref(
        f"{PRODUCTION}/jobs/{{job_id}}/stages/{{stage_id}}/assign-operator/",
        "post",
        "201",
    ) == {"$ref": "#/components/schemas/OperatorAssignment"}
    assert _ref(f"{PRODUCTION}/jobs/{{id}}/estimate/", "get") == {
        "$ref": "#/components/schemas/ProductionEstimate"
    }

    schemas = schema["components"]["schemas"]
    for name, (expected_fields, required_fields) in REQUEST_FIELDS.items():
        properties = set(schemas[name]["properties"])
        assert properties == expected_fields, name
        assert set(schemas[name].get("required", [])) == required_fields, name
        forbidden_input_fields = {
            "id",
            "created_by",
            "created_by_id",
            "updated_by",
            "updated_by_id",
            "storage_key",
        }
        if name != "QualityCheckDecideRequest":
            forbidden_input_fields.add("status")
        assert not (forbidden_input_fields & properties), name

    for name, expected_fields in RESPONSE_FIELDS.items():
        properties = set(schemas[name]["properties"])
        assert properties == expected_fields, name
        assert not (
            {
                "storage_key",
                "token_hash",
                "password",
                "password_hash",
                "secret",
                "internal_notes",
            }
            & properties
        ), name

    assert set(schemas["ProductionJob"]["properties"]) == (
        RESPONSE_FIELDS["ProductionJobList"] | {"stages"}
    )
    assert schemas["ProductionJob"]["properties"]["stages"]["items"] == {
        "$ref": "#/components/schemas/ProductionStage"
    }
    for name in ENUMS:
        assert set(schemas[name]["enum"]) == ENUMS[name], name

    # No private storage, secrets or server internals appear in the schema.
    serialized = yaml.safe_dump(schema)
    for forbidden in (
        "storage_key",
        "token_hash",
        "PRIVATE_MEDIA_ROOT",
        "HMAC_SECRET",
        "password_hash",
    ):
        assert forbidden not in serialized, forbidden
