"""Sprint 6 Production domain service and API tests on PostgreSQL.

Covers stage templates, readiness-bound job creation, job/stage lifecycles,
estimates, actual cost, machine/operator assignments, machine exclusivity,
material usage/waste stock consumption, issues, quality checks, outsourcing,
permissions, idempotency, API error mapping and selectors.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.models import AuditLog
from apps.catalog.models import ProductProductionMethod
from apps.files.models import DesignFile
from apps.inventory import services as inventory_services
from apps.inventory.constants import ReservationStatus
from apps.machines import services as machine_services
from apps.orders.models import Order
from apps.prepress import services as prepress_services
from apps.pricing.calculation import QuoteItemInput
from apps.pricing.services import accept_quote, issue_quote
from apps.production import selectors
from apps.production import services
from apps.production.constants import (
    JobStatus,
    OutsourcingStatus,
    QualityCheckStatus,
    StageStatus,
)
from apps.production.errors import (
    IdempotencyConflict,
    InvalidIdempotencyKey,
    InvalidProductionInput,
    InvalidProductionState,
    ProductionConflict,
    ProductionNotFound,
    ProductionNotReady,
    ProductionPermissionDenied,
    ProductionReadinessChanged,
    ProductionStageBlocked,
    QualityCheckRequired,
)
from apps.production.models import (
    OperatorAssignment,
    OutsourcedProduction,
    ProductionAssignment,
    ProductionIdempotencyRecord,
    ProductionIssue,
    ProductionJob,
    ProductionMaterialUsage,
    ProductionQualityCheck,
    ProductionStage,
    ProductionStageTemplate,
    ProductionWaste,
)
from tests.catalog_helpers import make_method, make_product, unique_suffix
from tests.files_helpers import (
    make_customer,
    make_raw_order,
    png_bytes,
    upload_file,
    upload_new_version,
)
from tests.orders_helpers import (
    create_order_from_quote,
    make_customer_address,
    make_published_rule,
)
from tests.pricing_helpers import make_actor
from tests.sprint6_helpers import (
    all_inventory_staff,
    all_machine_staff,
    all_production_staff,
    api_client_for,
    assign_and_start_stage,
    grant_inventory_permissions,
    key,
    make_inventory_setup,
    make_machine,
    make_production_setup,
    make_production_staff,
    make_ready_order,
    start_ready_job,
)

pytestmark = pytest.mark.django_db

BASE = "/api/v1/production/admin"


def _ready_order_with_item(*, selected_method=None):
    customer = make_customer()
    version = make_published_rule()
    product = version._order_test_product
    if selected_method is not None:
        ProductProductionMethod.objects.create(
            product=product,
            production_method=selected_method,
            is_available=True,
        )
    quote = issue_quote(
        actor=make_actor(),
        customer=customer,
        items=[
            QuoteItemInput(
                product=product,
                quantity="1",
                selected_production_method=selected_method,
            )
        ],
        idempotency_key=key("quote"),
        valid_for=timedelta(days=1),
        request_id=key("quote-req"),
    )
    quote = accept_quote(
        quote.id,
        actor=customer.user,
        idempotency_key=key("accept"),
        request_id=key("accept-req"),
    )
    address = make_customer_address(customer)
    order = create_order_from_quote(quote, address_id=address.id)
    item = order.items.select_related("product").first()
    _session, file_version = upload_file(order)
    from apps.prepress.services import approve_file_version

    approval = approve_file_version(
        actor=customer.user,
        customer=customer,
        order_id=order.id,
        version_id=file_version.id,
        approval_text="Synthetic customer approval for production.",
        idempotency_key=key("approve"),
    )
    return {
        "customer": customer,
        "order": order,
        "item": item,
        "product": product,
        "version": file_version,
        "approval": approval,
    }


# --- Stage templates ---------------------------------------------------------


def test_production_stage_templates_crud_validation_permissions_and_idempotency():
    actor = make_production_staff("manage_stagetemplate")
    viewer = make_production_staff("view_productionjob")
    customer = make_customer()

    with pytest.raises(ProductionPermissionDenied):
        services.create_stage_template(
            actor=None,
            code=f"stage_{unique_suffix()}",
            name="No actor",
            sequence=1,
            idempotency_key=key(),
        )
    with pytest.raises(ProductionPermissionDenied):
        services.create_stage_template(
            actor=viewer,
            code=f"stage_{unique_suffix()}",
            name="Viewer",
            sequence=1,
            idempotency_key=key(),
        )
    with pytest.raises(ProductionPermissionDenied):
        services.create_stage_template(
            actor=customer.user,
            code=f"stage_{unique_suffix()}",
            name="Customer",
            sequence=1,
            idempotency_key=key(),
        )

    for bad_code in ("", "Bad Code", "UPPER", "-bad", "x" * 65):
        with pytest.raises(InvalidProductionInput) as exc:
            services.create_stage_template(
                actor=actor,
                code=bad_code,
                name="Bad code",
                sequence=1,
                idempotency_key=key(),
            )
        assert exc.value.field == "code"
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_stage_template(
            actor=actor,
            code=f"stage_{unique_suffix()}",
            name="   ",
            sequence=1,
            idempotency_key=key(),
        )
    assert exc.value.field == "name"
    for bad_sequence in (0, -1, True, "abc", 1.5):
        with pytest.raises(InvalidProductionInput) as exc:
            services.create_stage_template(
                actor=actor,
                code=f"stage_{unique_suffix()}",
                name="Bad sequence",
                sequence=bad_sequence,
                idempotency_key=key(),
            )
        assert exc.value.field == "sequence"
    for bad_duration in (0, -2, True, "abc"):
        with pytest.raises(InvalidProductionInput) as exc:
            services.create_stage_template(
                actor=actor,
                code=f"stage_{unique_suffix()}",
                name="Bad duration",
                sequence=1,
                planned_duration_minutes=bad_duration,
                idempotency_key=key(),
            )
        assert exc.value.field == "planned_duration_minutes"
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_stage_template(
            actor=actor,
            code=f"stage_{unique_suffix()}",
            name="Bad bool",
            sequence=1,
            requires_quality_check="yes",
            idempotency_key=key(),
        )
    assert exc.value.field == "requires_quality_check"
    with pytest.raises(InvalidIdempotencyKey):
        services.create_stage_template(
            actor=actor,
            code=f"stage_{unique_suffix()}",
            name="Bad key",
            sequence=1,
            idempotency_key="short",
        )
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_stage_template(
            actor=actor,
            code=f"stage_{unique_suffix()}",
            name="Long request",
            sequence=1,
            request_id="r" * 65,
            idempotency_key=key(),
        )
    assert exc.value.field == "request_id"
    with pytest.raises(ProductionNotFound):
        services.create_stage_template(
            actor=actor,
            product_id=uuid.uuid4(),
            code=f"stage_{unique_suffix()}",
            name="Missing product",
            sequence=1,
            idempotency_key=key(),
        )

    create_key = key("tmpl")
    code = f"stage_{unique_suffix()}"
    template = services.create_stage_template(
        actor=actor,
        code=code,
        name="Synthetic Stage",
        description="Synthetic description",
        sequence=1,
        requires_quality_check=True,
        planned_duration_minutes=45,
        idempotency_key=create_key,
        request_id="req-template-1",
    )
    assert template.is_active is True
    assert template.description == "Synthetic description"
    replay = services.create_stage_template(
        actor=actor,
        code=code,
        name="Synthetic Stage",
        description="Synthetic description",
        sequence=1,
        requires_quality_check=True,
        planned_duration_minutes=45,
        idempotency_key=create_key,
        request_id="req-template-1",
    )
    assert replay.pk == template.pk
    assert (
        ProductionIdempotencyRecord.objects.filter(
            operation="production.stage_template.create", idempotency_key=create_key
        ).count()
        == 1
    )
    with pytest.raises(IdempotencyConflict):
        services.create_stage_template(
            actor=actor,
            code=code,
            name="Changed payload",
            sequence=1,
            requires_quality_check=True,
            planned_duration_minutes=45,
            idempotency_key=create_key,
            request_id="req-template-1",
        )
    with pytest.raises(ProductionConflict):
        services.create_stage_template(
            actor=actor,
            code=code,
            name="Duplicate code",
            sequence=2,
            idempotency_key=key(),
        )
    with pytest.raises(ProductionConflict):
        services.create_stage_template(
            actor=actor,
            code=f"stage_{unique_suffix()}",
            name="Duplicate sequence",
            sequence=1,
            idempotency_key=key(),
        )

    updated = services.update_stage_template(
        actor=actor,
        template_id=template.id,
        updates={
            "name": "Updated Stage",
            "description": "",
            "requires_quality_check": False,
            "planned_duration_minutes": None,
            "is_active": False,
        },
        idempotency_key=key("tmpl-up"),
    )
    assert updated.name == "Updated Stage"
    assert updated.requires_quality_check is False
    assert updated.planned_duration_minutes is None
    assert updated.is_active is False
    with pytest.raises(InvalidProductionInput):
        services.update_stage_template(
            actor=actor,
            template_id=template.id,
            updates={},
            idempotency_key=key(),
        )
    with pytest.raises(InvalidProductionInput) as exc:
        services.update_stage_template(
            actor=actor,
            template_id=template.id,
            updates={"code": "changed"},
            idempotency_key=key(),
        )
    assert exc.value.field == "updates"
    with pytest.raises(ProductionNotFound):
        services.update_stage_template(
            actor=actor,
            template_id=uuid.uuid4(),
            updates={"name": "Missing"},
            idempotency_key=key(),
        )

    product = make_product()
    product_template = services.create_stage_template(
        actor=actor,
        product_id=product.id,
        code=code,
        name="Product Stage",
        sequence=1,
        idempotency_key=key("tmpl-prod"),
    )
    duplicate_product = services.create_stage_template(
        actor=actor,
        product_id=product.id,
        code=f"stage_{unique_suffix()}",
        name="Product Stage 2",
        sequence=2,
        idempotency_key=key("tmpl-prod2"),
    )
    assert duplicate_product.product_id == product.id
    with pytest.raises(ProductionConflict):
        services.create_stage_template(
            actor=actor,
            product_id=product.id,
            code=code,
            name="Duplicate product code",
            sequence=3,
            idempotency_key=key(),
        )
    with pytest.raises(ProductionConflict):
        services.create_stage_template(
            actor=actor,
            product_id=product.id,
            code=f"stage_{unique_suffix()}",
            name="Duplicate product sequence",
            sequence=1,
            idempotency_key=key(),
        )
    assert list(
        selectors.template_queryset({"product": str(product.id)})
    ) == [product_template, duplicate_product]
    assert selectors.template_queryset({"global": "true"}).count() == 1
    assert AuditLog.objects.filter(action="production.stage_template.created").exists()
    assert AuditLog.objects.filter(action="production.stage_template.updated").exists()


# --- Production jobs ---------------------------------------------------------


def test_production_job_creation_snapshot_templates_duplicates_and_readiness_blockers():
    actor = all_production_staff()
    execute_only = make_production_staff("execute_production")
    customer = make_customer()

    with pytest.raises(ProductionPermissionDenied):
        services.create_production_job(
            actor=execute_only,
            order_id=uuid.uuid4(),
            idempotency_key=key(),
        )
    with pytest.raises(ProductionPermissionDenied):
        services.create_production_job(
            actor=customer.user,
            order_id=uuid.uuid4(),
            idempotency_key=key(),
        )

    raw_order = make_raw_order()
    with pytest.raises(ProductionNotReady) as exc:
        services.create_production_job(
            actor=actor,
            order_id=raw_order.id,
            idempotency_key=key(),
        )
    assert exc.value.blockers
    assert "no_design_files" in {
        blocker["code"] for blocker in exc.value.blockers
    }

    ready = make_ready_order()
    inactive_template = services.create_stage_template(
        actor=actor,
        code=f"inactive_{unique_suffix()}",
        name="Inactive Stage",
        sequence=3,
        is_active=False,
        idempotency_key=key(),
    )
    first_template = services.create_stage_template(
        actor=actor,
        code=f"cut_{unique_suffix()}",
        name="Cutting",
        sequence=1,
        requires_quality_check=True,
        planned_duration_minutes=20,
        idempotency_key=key(),
    )
    second_template = services.create_stage_template(
        actor=actor,
        code=f"finish_{unique_suffix()}",
        name="Finishing",
        sequence=2,
        planned_duration_minutes=30,
        idempotency_key=key(),
    )

    with pytest.raises(InvalidIdempotencyKey):
        services.create_production_job(
            actor=actor,
            order_id=ready["order"].id,
            idempotency_key="bad",
        )
    with pytest.raises(ProductionNotFound):
        services.create_production_job(
            actor=actor,
            order_id=uuid.uuid4(),
            idempotency_key=key(),
        )
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_production_job(
            actor=actor,
            order_id=ready["order"].id,
            planned_start_at=datetime(2030, 1, 1, 10, 0, 0),
            idempotency_key=key(),
        )
    assert exc.value.field == "planned_start_at"

    future_start = timezone.now() + timedelta(hours=2)
    create_key = key("job")
    job = services.create_production_job(
        actor=actor,
        order_id=ready["order"].id,
        planned_start_at=future_start,
        idempotency_key=create_key,
        request_id="req-job-1",
    )
    assert job.status == JobStatus.PLANNED
    assert job.job_number.startswith("PRD-")
    assert len(job.job_number) == 36
    assert job.planned_start_at == future_start
    assert len(job.readiness_snapshot_hash) == 64
    expected_snapshot = [
        {
            "design_file_id": str(ready["version"].design_file_id),
            "version_id": str(ready["version"].id),
            "version_number": ready["version"].version_number,
            "checksum_sha256": ready["version"].checksum_sha256,
            "size_bytes": ready["version"].size_bytes,
        }
    ]
    assert job.approved_versions == expected_snapshot
    stages = list(job.stages.order_by("sequence"))
    assert [stage.code for stage in stages] == [
        first_template.code,
        second_template.code,
    ]
    assert [stage.template_id for stage in stages] == [
        first_template.id,
        second_template.id,
    ]
    assert stages[0].requires_quality_check is True
    assert stages[0].planned_duration_minutes == 20
    assert stages[1].requires_quality_check is False
    assert stages[1].planned_duration_minutes == 30
    assert inactive_template.code not in {stage.code for stage in stages}

    replay = services.create_production_job(
        actor=actor,
        order_id=ready["order"].id,
        planned_start_at=future_start,
        idempotency_key=create_key,
        request_id="req-job-1",
    )
    assert replay.pk == job.pk
    assert ProductionJob.objects.filter(order=ready["order"]).count() == 1
    with pytest.raises(IdempotencyConflict):
        services.create_production_job(
            actor=actor,
            order_id=make_ready_order()["order"].id,
            planned_start_at=future_start,
            idempotency_key=create_key,
            request_id="req-job-1",
        )
    with pytest.raises(ProductionConflict):
        services.create_production_job(
            actor=actor,
            order_id=ready["order"].id,
            idempotency_key=key(),
        )

    item_order = _ready_order_with_item()
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_production_job(
            actor=actor,
            order_id=ready["order"].id,
            order_item_id=item_order["item"].id,
            idempotency_key=key(),
        )
    assert exc.value.field == "order_item_id"

    product_cut = services.create_stage_template(
        actor=actor,
        product_id=item_order["product"].id,
        code=f"p_cut_{unique_suffix()}",
        name="Product Cut",
        sequence=10,
        planned_duration_minutes=15,
        idempotency_key=key(),
    )
    product_finish = services.create_stage_template(
        actor=actor,
        product_id=item_order["product"].id,
        code=f"p_fin_{unique_suffix()}",
        name="Product Finish",
        sequence=11,
        planned_duration_minutes=25,
        idempotency_key=key(),
    )
    item_job = services.create_production_job(
        actor=actor,
        order_id=item_order["order"].id,
        order_item_id=item_order["item"].id,
        idempotency_key=key(),
    )
    item_stage_codes = list(
        item_job.stages.order_by("sequence").values_list("code", flat=True)
    )
    assert item_stage_codes == [product_cut.code, product_finish.code]
    with pytest.raises(ProductionConflict):
        services.create_production_job(
            actor=actor,
            order_id=item_order["order"].id,
            order_item_id=item_order["item"].id,
            idempotency_key=key(),
        )
    assert AuditLog.objects.filter(action="production.job.created").exists()


def test_production_job_lifecycle_start_pause_resume_complete_and_readiness_reverification():
    setup = make_production_setup(planned_duration_minutes=30)
    actor = all_production_staff()
    viewer = make_production_staff("view_productionjob")
    customer = make_customer()
    job = setup["job"]

    with pytest.raises(ProductionPermissionDenied):
        services.start_production_job(
            actor=viewer, job_id=job.id, idempotency_key=key()
        )
    with pytest.raises(ProductionPermissionDenied):
        services.start_production_job(
            actor=customer.user, job_id=job.id, idempotency_key=key()
        )
    with pytest.raises(InvalidIdempotencyKey):
        services.start_production_job(
            actor=actor, job_id=job.id, idempotency_key="bad"
        )
    with pytest.raises(ProductionNotFound):
        services.start_production_job(
            actor=actor, job_id=uuid.uuid4(), idempotency_key=key()
        )

    start_key = key("job-start")
    started = services.start_production_job(
        actor=actor,
        job_id=job.id,
        idempotency_key=start_key,
        request_id="req-start-1",
    )
    assert started.status == JobStatus.IN_PROGRESS
    assert started.actual_start_at is not None
    assert started.pause_reason == ""
    replay = services.start_production_job(
        actor=actor,
        job_id=job.id,
        idempotency_key=start_key,
        request_id="req-start-1",
    )
    assert replay.pk == started.pk
    assert replay.status == JobStatus.IN_PROGRESS
    with pytest.raises(InvalidProductionState):
        services.start_production_job(
            actor=actor, job_id=job.id, idempotency_key=key()
        )

    with pytest.raises(InvalidProductionInput) as exc:
        services.pause_production_job(
            actor=actor,
            job_id=job.id,
            reason="   ",
            idempotency_key=key(),
        )
    assert exc.value.field == "reason"
    paused = services.pause_production_job(
        actor=actor,
        job_id=job.id,
        reason="Synthetic pause",
        idempotency_key=key("pause"),
        request_id="req-pause-1",
    )
    assert paused.status == JobStatus.PAUSED
    assert paused.pause_reason == "Synthetic pause"
    stage = job.stages.first()
    stage.refresh_from_db()
    assert stage.status == StageStatus.PENDING
    with pytest.raises(InvalidProductionState):
        services.pause_production_job(
            actor=actor,
            job_id=job.id,
            reason="Already paused",
            idempotency_key=key(),
        )
    resumed = services.resume_production_job(
        actor=actor,
        job_id=job.id,
        idempotency_key=key("resume"),
    )
    assert resumed.status == JobStatus.IN_PROGRESS
    assert resumed.pause_reason == ""
    with pytest.raises(InvalidProductionState):
        services.resume_production_job(
            actor=actor, job_id=job.id, idempotency_key=key()
        )
    with pytest.raises(InvalidProductionState):
        services.complete_production_job(
            actor=actor, job_id=job.id, idempotency_key=key()
        )

    # Readiness snapshot re-verification fails if the approved version changes.
    ready2 = make_ready_order()
    job2 = services.create_production_job(
        actor=actor,
        order_id=ready2["order"].id,
        idempotency_key=key("job2"),
    )
    design_file = DesignFile.objects.get(pk=ready2["version"].design_file_id)
    _session, new_version = upload_new_version(
        design_file,
        data=png_bytes(width=800, height=600),
        actor=ready2["customer"].user,
        customer=ready2["customer"],
    )
    prepress_services.approve_file_version(
        actor=ready2["customer"].user,
        customer=ready2["customer"],
        order_id=ready2["order"].id,
        version_id=new_version.id,
        approval_text="Synthetic revision approval.",
        idempotency_key=key("approve2"),
    )
    with pytest.raises(ProductionReadinessChanged):
        services.start_production_job(
            actor=actor, job_id=job2.id, idempotency_key=key("job2-start")
        )
    job2.refresh_from_db()
    assert job2.status == JobStatus.PLANNED
    assert AuditLog.objects.filter(action="production.job.started").exists()
    assert AuditLog.objects.filter(action="production.job.paused").exists()
    assert AuditLog.objects.filter(action="production.job.resumed").exists()


def test_production_job_estimate_states(monkeypatch):
    actor = all_production_staff()
    machine_actor = all_machine_staff()

    ready_a = make_ready_order()
    job_no_stages = services.create_production_job(
        actor=actor, order_id=ready_a["order"].id, idempotency_key=key()
    )
    assert job_no_stages.stages.count() == 0
    estimate = services.estimate_production_job(
        actor=actor, job_id=job_no_stages.id
    )
    assert estimate["available"] is False
    assert estimate["reason"] == "no_stages"
    assert estimate["stage_estimates"] == []
    with pytest.raises(ProductionConflict):
        services.start_production_job(
            actor=actor, job_id=job_no_stages.id, idempotency_key=key()
        )

    template = services.create_stage_template(
        actor=actor,
        code=f"estimate_{unique_suffix()}",
        name="Estimate Stage",
        sequence=1,
        planned_duration_minutes=None,
        idempotency_key=key(),
    )
    ready_b = make_ready_order()
    job_missing = services.create_production_job(
        actor=actor, order_id=ready_b["order"].id, idempotency_key=key()
    )
    estimate = services.estimate_production_job(
        actor=actor, job_id=job_missing.id
    )
    assert estimate["available"] is False
    assert estimate["reason"] == "planned_durations_missing"
    assert estimate["missing_durations"] == [template.code]
    assert estimate["stage_estimates"][0]["estimated_minutes"] is None

    services.update_stage_template(
        actor=actor,
        template_id=template.id,
        updates={"planned_duration_minutes": 90},
        idempotency_key=key(),
    )
    ready_c = make_ready_order()
    job_full = services.create_production_job(
        actor=actor, order_id=ready_c["order"].id, idempotency_key=key()
    )
    before = timezone.now()
    estimate = services.estimate_production_job(actor=actor, job_id=job_full.id)
    assert estimate["available"] is True
    assert estimate["reason"] is None
    assert estimate["estimated_remaining_minutes"] == 90
    assert estimate["stage_estimates"][0]["estimated_minutes"] == 90
    completion = parse_datetime(estimate["estimated_completion_at"])
    assert completion is not None
    assert 88 <= (completion - before).total_seconds() / 60 <= 92

    planned_start = timezone.now() + timedelta(hours=2)
    ready_d = make_ready_order()
    job_future = services.create_production_job(
        actor=actor,
        order_id=ready_d["order"].id,
        planned_start_at=planned_start,
        idempotency_key=key(),
    )
    estimate = services.estimate_production_job(
        actor=actor, job_id=job_future.id
    )
    completion = parse_datetime(estimate["estimated_completion_at"])
    assert completion is not None
    assert abs((completion - (planned_start + timedelta(minutes=90))).total_seconds()) < 5

    method = make_method()
    machine = make_machine(machine_actor)
    machine_services.create_machine_capability(
        actor=machine_actor,
        machine_id=machine.id,
        production_method_id=method.id,
        idempotency_key=key(),
    )
    operator = all_machine_staff()
    machine_services.assign_machine_operator(
        actor=machine_actor,
        machine_id=machine.id,
        operator_id=operator.id,
        idempotency_key=key(),
    )
    start_ready_job(job_full, actor)
    stage = assign_and_start_stage(job_full, actor, machine, operator)
    assert stage.actual_start_at is not None
    original_start = stage.actual_start_at
    future_now = original_start + timedelta(minutes=40)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(services, "database_now", lambda: future_now)
        estimate = services.estimate_production_job(
            actor=actor, job_id=job_full.id
        )
    assert estimate["available"] is True
    assert estimate["reason"] is None
    assert 49 <= estimate["estimated_remaining_minutes"] <= 50
    assert (
        estimate["stage_estimates"][0]["estimated_minutes"]
        == estimate["estimated_remaining_minutes"]
    )
    services.complete_stage(
        actor=actor,
        stage_id=stage.id,
        good_quantity=10,
        defective_quantity=0,
        idempotency_key=key(),
    )
    services.complete_production_job(
        actor=actor, job_id=job_full.id, idempotency_key=key()
    )
    completed = services.estimate_production_job(
        actor=actor, job_id=job_full.id
    )
    job_full.refresh_from_db()
    assert completed["available"] is True
    assert completed["reason"] is None
    assert completed["estimated_remaining_minutes"] == 0
    assert completed["stage_estimates"][0]["estimated_minutes"] == 0
    assert parse_datetime(completed["estimated_completion_at"]) == job_full.actual_end_at


def test_production_actual_cost_validation_permissions_and_idempotency():
    setup = make_production_setup(planned_duration_minutes=30)
    actor = all_production_staff()
    cost_actor = make_production_staff("record_cost")
    viewer = make_production_staff("view_productionjob")
    job = setup["job"]

    with pytest.raises(ProductionPermissionDenied):
        services.record_actual_cost(
            actor=viewer,
            job_id=job.id,
            actual_cost_toman=1000,
            reason="No permission",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidProductionState):
        services.record_actual_cost(
            actor=cost_actor,
            job_id=job.id,
            actual_cost_toman=1000,
            reason="Not started",
            idempotency_key=key(),
        )
    start_ready_job(job, actor)
    for bad_cost in (-1, True, 1.5, "abc", None):
        with pytest.raises(InvalidProductionInput) as exc:
            services.record_actual_cost(
                actor=cost_actor,
                job_id=job.id,
                actual_cost_toman=bad_cost,
                reason="Bad cost",
                idempotency_key=key(),
            )
        assert exc.value.field == "actual_cost_toman"
    with pytest.raises(InvalidProductionInput) as exc:
        services.record_actual_cost(
            actor=cost_actor,
            job_id=job.id,
            actual_cost_toman=1200,
            reason=" ",
            idempotency_key=key(),
        )
    assert exc.value.field == "reason"
    with pytest.raises(ProductionNotFound):
        services.record_actual_cost(
            actor=cost_actor,
            job_id=uuid.uuid4(),
            actual_cost_toman=1200,
            reason="Missing",
            idempotency_key=key(),
        )

    cost_key = key("cost")
    updated = services.record_actual_cost(
        actor=cost_actor,
        job_id=job.id,
        actual_cost_toman=15000,
        reason="Synthetic actual cost",
        idempotency_key=cost_key,
        request_id="req-cost-1",
    )
    assert updated.actual_cost_toman == 15000
    assert updated.cost_reason == "Synthetic actual cost"
    replay = services.record_actual_cost(
        actor=cost_actor,
        job_id=job.id,
        actual_cost_toman=15000,
        reason="Synthetic actual cost",
        idempotency_key=cost_key,
        request_id="req-cost-1",
    )
    assert replay.pk == updated.pk
    with pytest.raises(IdempotencyConflict):
        services.record_actual_cost(
            actor=cost_actor,
            job_id=job.id,
            actual_cost_toman=16000,
            reason="Synthetic actual cost",
            idempotency_key=cost_key,
            request_id="req-cost-1",
        )
    updated2 = services.record_actual_cost(
        actor=cost_actor,
        job_id=job.id,
        actual_cost_toman=0,
        reason="Corrected to zero",
        idempotency_key=key(),
    )
    assert updated2.actual_cost_toman == 0
    assert AuditLog.objects.filter(
        action="production.job.actual_cost_recorded"
    ).exists()


# --- Stage assignments and execution ----------------------------------------


def test_production_machine_and_operator_assignment_validation_conflicts_and_authorization():
    setup = make_production_setup(stage_count=2)
    actor = all_production_staff()
    viewer = make_production_staff("view_productionjob")
    machine_actor = all_machine_staff()
    job = setup["job"]
    stages = list(job.stages.order_by("sequence"))
    stage1, stage2 = stages
    machine = setup["machine"]
    operator = setup["operator"]

    with pytest.raises(ProductionPermissionDenied):
        services.assign_machine(
            actor=viewer,
            job_id=job.id,
            stage_id=stage1.id,
            machine_id=machine.id,
            idempotency_key=key(),
        )
    with pytest.raises(ProductionNotFound):
        services.assign_machine(
            actor=actor,
            job_id=uuid.uuid4(),
            stage_id=stage1.id,
            machine_id=machine.id,
            idempotency_key=key(),
        )
    with pytest.raises(ProductionNotFound):
        services.assign_machine(
            actor=actor,
            job_id=job.id,
            stage_id=uuid.uuid4(),
            machine_id=machine.id,
            idempotency_key=key(),
        )
    with pytest.raises(ProductionNotFound):
        services.assign_machine(
            actor=actor,
            job_id=job.id,
            stage_id=stage1.id,
            machine_id=uuid.uuid4(),
            idempotency_key=key(),
        )

    ready2 = make_ready_order()
    job2 = services.create_production_job(
        actor=actor, order_id=ready2["order"].id, idempotency_key=key("job2")
    )
    other_stage = job2.stages.first()
    with pytest.raises(InvalidProductionInput) as exc:
        services.assign_machine(
            actor=actor,
            job_id=job.id,
            stage_id=other_stage.id,
            machine_id=machine.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "stage_id"

    downtime_machine = make_machine(machine_actor)
    machine_services.start_downtime(
        actor=machine_actor,
        machine_id=downtime_machine.id,
        downtime_type="breakdown",
        reason="Synthetic downtime",
        idempotency_key=key(),
    )
    with pytest.raises(ProductionStageBlocked):
        services.assign_machine(
            actor=actor,
            job_id=job.id,
            stage_id=stage1.id,
            machine_id=downtime_machine.id,
            idempotency_key=key(),
        )

    assign_key = key("assign-machine")
    assignment = services.assign_machine(
        actor=actor,
        job_id=job.id,
        stage_id=stage1.id,
        machine_id=machine.id,
        notes="Synthetic assignment",
        idempotency_key=assign_key,
        request_id="req-assign-machine",
    )
    assert assignment.is_active is True
    assert assignment.machine_id == machine.id
    assert assignment.assigned_by_id == actor.id
    replay = services.assign_machine(
        actor=actor,
        job_id=job.id,
        stage_id=stage1.id,
        machine_id=machine.id,
        notes="Synthetic assignment",
        idempotency_key=assign_key,
        request_id="req-assign-machine",
    )
    assert replay.pk == assignment.pk
    with pytest.raises(ProductionConflict):
        services.assign_machine(
            actor=actor,
            job_id=job.id,
            stage_id=stage1.id,
            machine_id=machine.id,
            idempotency_key=key(),
        )

    customer = make_customer()
    with pytest.raises(ProductionNotFound):
        services.assign_operator(
            actor=actor,
            job_id=job.id,
            stage_id=stage1.id,
            operator_id=uuid.uuid4(),
            idempotency_key=key(),
        )
    with pytest.raises(InvalidProductionInput) as exc:
        services.assign_operator(
            actor=actor,
            job_id=job.id,
            stage_id=stage1.id,
            operator_id=customer.user.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "operator_id"
    unauthorized = all_machine_staff()
    with pytest.raises(ProductionStageBlocked):
        services.assign_operator(
            actor=actor,
            job_id=job.id,
            stage_id=stage1.id,
            operator_id=unauthorized.id,
            idempotency_key=key(),
        )
    operator_key = key("assign-operator")
    op_assignment = services.assign_operator(
        actor=actor,
        job_id=job.id,
        stage_id=stage1.id,
        operator_id=operator.id,
        idempotency_key=operator_key,
        request_id="req-assign-operator",
    )
    assert op_assignment.is_active is True
    assert op_assignment.machine_id == machine.id
    assert op_assignment.operator_id == operator.id
    replay = services.assign_operator(
        actor=actor,
        job_id=job.id,
        stage_id=stage1.id,
        operator_id=operator.id,
        idempotency_key=operator_key,
        request_id="req-assign-operator",
    )
    assert replay.pk == op_assignment.pk
    with pytest.raises(ProductionConflict):
        services.assign_operator(
            actor=actor,
            job_id=job.id,
            stage_id=stage1.id,
            operator_id=operator.id,
            idempotency_key=key(),
        )

    operator2 = all_machine_staff()
    with pytest.raises(ProductionStageBlocked):
        services.assign_operator(
            actor=actor,
            job_id=job.id,
            stage_id=stage2.id,
            operator_id=operator2.id,
            idempotency_key=key(),
        )
    machine_services.assign_machine_operator(
        actor=machine_actor,
        machine_id=machine.id,
        operator_id=operator2.id,
        idempotency_key=key(),
    )
    op_assignment2 = services.assign_operator(
        actor=actor,
        job_id=job.id,
        stage_id=stage2.id,
        operator_id=operator2.id,
        idempotency_key=key(),
    )
    assert op_assignment2.machine_id is None
    assert op_assignment2.operator_id == operator2.id
    assert selectors.machine_assignment_queryset(
        {"stage": str(stage1.id)}
    ).count() == 1
    assert selectors.operator_assignment_queryset(
        {"operator": str(operator2.id)}
    ).count() == 1

    # Selected production method capability is enforced on machine assignment.
    method2 = make_method()
    item_order = _ready_order_with_item(selected_method=method2)
    job3 = services.create_production_job(
        actor=actor,
        order_id=item_order["order"].id,
        order_item_id=item_order["item"].id,
        idempotency_key=key(),
    )
    stage3 = job3.stages.first()
    machine2 = make_machine(machine_actor)
    with pytest.raises(ProductionStageBlocked):
        services.assign_machine(
            actor=actor,
            job_id=job3.id,
            stage_id=stage3.id,
            machine_id=machine2.id,
            idempotency_key=key(),
        )
    machine_services.create_machine_capability(
        actor=machine_actor,
        machine_id=machine2.id,
        production_method_id=method2.id,
        idempotency_key=key(),
    )
    assignment3 = services.assign_machine(
        actor=actor,
        job_id=job3.id,
        stage_id=stage3.id,
        machine_id=machine2.id,
        idempotency_key=key(),
    )
    assert assignment3.machine_id == machine2.id
    assert AuditLog.objects.filter(
        action="production.stage.machine_assigned"
    ).exists()
    assert AuditLog.objects.filter(
        action="production.stage.operator_assigned"
    ).exists()


def test_production_stage_lifecycle_readiness_machine_exclusivity_and_logs():
    setup = make_production_setup(stage_count=2, planned_duration_minutes=30)
    actor = all_production_staff()
    viewer = make_production_staff("view_productionjob")
    machine_actor = all_machine_staff()
    job = setup["job"]
    machine = setup["machine"]
    operator = setup["operator"]
    stage1, stage2 = list(job.stages.order_by("sequence"))
    start_ready_job(job, actor)

    with pytest.raises(ProductionPermissionDenied):
        services.start_stage(
            actor=viewer, stage_id=stage1.id, idempotency_key=key()
        )
    with pytest.raises(ProductionStageBlocked):
        services.start_stage(
            actor=actor, stage_id=stage1.id, idempotency_key=key()
        )
    services.assign_machine(
        actor=actor,
        job_id=job.id,
        stage_id=stage1.id,
        machine_id=machine.id,
        idempotency_key=key(),
    )
    services.assign_operator(
        actor=actor,
        job_id=job.id,
        stage_id=stage1.id,
        operator_id=operator.id,
        idempotency_key=key(),
    )
    with pytest.raises(InvalidProductionInput):
        services.complete_stage(
            actor=actor,
            stage_id=stage1.id,
            good_quantity=-1,
            defective_quantity=0,
            idempotency_key=key(),
        )

    start_key = key("stage-start")
    started_stage = services.start_stage(
        actor=actor,
        stage_id=stage1.id,
        idempotency_key=start_key,
        request_id="req-stage-start",
    )
    assert started_stage.status == StageStatus.IN_PROGRESS
    assert started_stage.actual_start_at is not None
    assert started_stage.pause_reason == ""
    log = machine_services.active_log_for_stage(stage1.id)
    assert log is not None
    assert log.machine_id == machine.id
    assert log.operator_id == operator.id
    assert log.production_job_id == job.id
    with pytest.raises(InvalidProductionState):
        services.start_stage(
            actor=actor, stage_id=stage1.id, idempotency_key=key()
        )

    # Pausing the job closes active stage logs and pauses the stage.
    services.pause_production_job(
        actor=actor,
        job_id=job.id,
        reason="Synthetic job pause",
        idempotency_key=key(),
    )
    stage1.refresh_from_db()
    assert stage1.status == StageStatus.PAUSED
    assert stage1.pause_reason == "Synthetic job pause"
    assert machine_services.active_log_for_stage(stage1.id) is None
    services.resume_production_job(
        actor=actor, job_id=job.id, idempotency_key=key()
    )
    stage1.refresh_from_db()
    assert stage1.status == StageStatus.PAUSED

    resumed_stage = services.resume_stage(
        actor=actor, stage_id=stage1.id, idempotency_key=key("resume-stage")
    )
    assert resumed_stage.status == StageStatus.IN_PROGRESS
    assert resumed_stage.pause_reason == ""
    assert resumed_stage.actual_start_at == started_stage.actual_start_at
    assert machine_services.active_log_for_stage(stage1.id) is not None

    with pytest.raises(InvalidProductionInput) as exc:
        services.pause_stage(
            actor=actor,
            stage_id=stage1.id,
            reason="  ",
            idempotency_key=key(),
        )
    assert exc.value.field == "reason"
    paused_stage = services.pause_stage(
        actor=actor,
        stage_id=stage1.id,
        reason="Synthetic stage pause",
        idempotency_key=key("pause-stage"),
    )
    assert paused_stage.status == StageStatus.PAUSED
    assert paused_stage.pause_reason == "Synthetic stage pause"
    assert machine_services.active_log_for_stage(stage1.id) is None
    with pytest.raises(InvalidProductionState):
        services.pause_stage(
            actor=actor,
            stage_id=stage1.id,
            reason="Again",
            idempotency_key=key(),
        )

    downtime = machine_services.start_downtime(
        actor=machine_actor,
        machine_id=machine.id,
        downtime_type="breakdown",
        reason="Synthetic breakdown",
        idempotency_key=key(),
    )
    with pytest.raises(ProductionStageBlocked):
        services.resume_stage(
            actor=actor, stage_id=stage1.id, idempotency_key=key()
        )
    machine_services.end_downtime(
        actor=machine_actor, downtime_id=downtime.id, idempotency_key=key()
    )
    resumed_again = services.resume_stage(
        actor=actor, stage_id=stage1.id, idempotency_key=key("resume-again")
    )
    assert resumed_again.status == StageStatus.IN_PROGRESS
    assert machine_services.active_log_for_stage(stage1.id) is not None

    # A second job cannot start on a machine busy with another in-progress stage.
    ready2 = make_ready_order()
    job2 = services.create_production_job(
        actor=actor, order_id=ready2["order"].id, idempotency_key=key()
    )
    stage_b = job2.stages.first()
    services.start_production_job(
        actor=actor, job_id=job2.id, idempotency_key=key()
    )
    services.assign_machine(
        actor=actor,
        job_id=job2.id,
        stage_id=stage_b.id,
        machine_id=machine.id,
        idempotency_key=key(),
    )
    services.assign_operator(
        actor=actor,
        job_id=job2.id,
        stage_id=stage_b.id,
        operator_id=operator.id,
        idempotency_key=key(),
    )
    with pytest.raises(ProductionStageBlocked):
        services.start_stage(
            actor=actor, stage_id=stage_b.id, idempotency_key=key()
        )

    completed = services.complete_stage(
        actor=actor,
        stage_id=stage1.id,
        good_quantity=10,
        defective_quantity=2,
        notes="Synthetic completion",
        idempotency_key=key("complete-stage"),
        request_id="req-complete-stage",
    )
    assert completed.status == StageStatus.COMPLETED
    assert completed.good_quantity == 10
    assert completed.defective_quantity == 2
    assert completed.notes == "Synthetic completion"
    assert completed.actual_end_at is not None
    assert machine_services.active_log_for_stage(stage1.id) is None
    with pytest.raises(InvalidProductionState):
        services.complete_stage(
            actor=actor,
            stage_id=stage1.id,
            good_quantity=1,
            defective_quantity=0,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidProductionState):
        services.complete_production_job(
            actor=actor, job_id=job.id, idempotency_key=key()
        )

    services.assign_machine(
        actor=actor,
        job_id=job.id,
        stage_id=stage2.id,
        machine_id=machine.id,
        idempotency_key=key(),
    )
    services.assign_operator(
        actor=actor,
        job_id=job.id,
        stage_id=stage2.id,
        operator_id=operator.id,
        idempotency_key=key(),
    )
    services.start_stage(
        actor=actor, stage_id=stage2.id, idempotency_key=key()
    )
    services.complete_stage(
        actor=actor,
        stage_id=stage2.id,
        good_quantity=5,
        defective_quantity=0,
        idempotency_key=key(),
    )
    completed_job = services.complete_production_job(
        actor=actor, job_id=job.id, idempotency_key=key("complete-job")
    )
    assert completed_job.status == JobStatus.COMPLETED
    assert completed_job.actual_end_at is not None
    with pytest.raises(InvalidProductionState):
        services.complete_production_job(
            actor=actor, job_id=job.id, idempotency_key=key()
        )
    with pytest.raises(InvalidProductionState):
        services.assign_machine(
            actor=actor,
            job_id=job.id,
            stage_id=stage2.id,
            machine_id=machine.id,
            idempotency_key=key(),
        )
    assert AuditLog.objects.filter(action="production.stage.started").exists()
    assert AuditLog.objects.filter(action="production.stage.paused").exists()
    assert AuditLog.objects.filter(action="production.stage.resumed").exists()
    assert AuditLog.objects.filter(action="production.stage.completed").exists()
    assert AuditLog.objects.filter(action="production.job.completed").exists()


# --- Material usage and waste ------------------------------------------------


def test_production_material_usage_and_waste_stock_consumption_permissions_and_links():
    inv_actor = all_inventory_staff()
    prod_actor = all_production_staff()
    grant_inventory_permissions(prod_actor, "consume_stock")
    material_setup = make_inventory_setup(
        inv_actor, receipt="100.000", lot_tracked=True
    )
    setup = make_production_setup(
        production_actor=prod_actor,
        material_setup=material_setup,
        planned_duration_minutes=30,
    )
    job = setup["job"]
    material = setup["material"]
    location = setup["location"]
    lot = setup["lot"]
    stage = job.stages.first()

    with pytest.raises(InvalidProductionState):
        services.record_material_usage(
            actor=prod_actor,
            stage_id=stage.id,
            material_id=material.id,
            location_id=location.id,
            quantity="1.000",
            reason="Before start",
            idempotency_key=key(),
        )

    start_ready_job(job, prod_actor)
    stage = assign_and_start_stage(
        job, prod_actor, setup["machine"], setup["operator"]
    )
    reservation = inventory_services.reserve_stock(
        actor=inv_actor,
        material_id=material.id,
        location_id=location.id,
        order_id=setup["order"].id,
        quantity="10.000",
        lot_id=lot.id,
        idempotency_key=key(),
    )
    assert reservation.status == ReservationStatus.ACTIVE

    prod_only = make_production_staff("record_materialusage")
    inv_only = all_inventory_staff()
    with pytest.raises(ProductionPermissionDenied):
        services.record_material_usage(
            actor=prod_only,
            stage_id=stage.id,
            material_id=material.id,
            location_id=location.id,
            quantity="1.000",
            reason="Missing inventory permission",
            idempotency_key=key(),
        )
    with pytest.raises(ProductionPermissionDenied):
        services.record_material_usage(
            actor=inv_only,
            stage_id=stage.id,
            material_id=material.id,
            location_id=location.id,
            quantity="1.000",
            reason="Missing production permission",
            idempotency_key=key(),
        )
    for bad_quantity in ("0", "-1", "0.0001", "abc", None):
        with pytest.raises(InvalidProductionInput) as exc:
            services.record_material_usage(
                actor=prod_actor,
                stage_id=stage.id,
                material_id=material.id,
                location_id=location.id,
                quantity=bad_quantity,
                reason="Bad quantity",
                idempotency_key=key(),
            )
        assert exc.value.field == "quantity"

    usage_key = key("usage")
    usage = services.record_material_usage(
        actor=prod_actor,
        stage_id=stage.id,
        material_id=material.id,
        location_id=location.id,
        quantity="2.500",
        reason="Synthetic usage",
        lot_id=lot.id,
        reservation_id=reservation.id,
        idempotency_key=usage_key,
        request_id="req-usage-1",
    )
    assert usage.job_id == job.id
    assert usage.stage_id == stage.id
    assert usage.material_id == material.id
    assert usage.location_id == location.id
    assert usage.lot_id == lot.id
    assert usage.reservation_id == reservation.id
    assert usage.quantity == Decimal("2.500")
    assert usage.unit == "sheet"
    assert usage.inventory_usage.reference_type == "production_job"
    assert usage.inventory_usage.reference_id == job.id
    reservation.refresh_from_db()
    assert reservation.status == ReservationStatus.PARTIALLY_CONSUMED
    assert inventory_services.get_physical_stock(
        actor=inv_actor, material_id=material.id, location_id=location.id
    ) == Decimal("97.500")
    assert inventory_services.get_available_stock(
        actor=inv_actor, material_id=material.id, location_id=location.id
    ) == Decimal("90.000")
    replay = services.record_material_usage(
        actor=prod_actor,
        stage_id=stage.id,
        material_id=material.id,
        location_id=location.id,
        quantity="2.500",
        reason="Synthetic usage",
        lot_id=lot.id,
        reservation_id=reservation.id,
        idempotency_key=usage_key,
        request_id="req-usage-1",
    )
    assert replay.pk == usage.pk
    assert ProductionMaterialUsage.objects.count() == 1
    with pytest.raises(IdempotencyConflict):
        services.record_material_usage(
            actor=prod_actor,
            stage_id=stage.id,
            material_id=material.id,
            location_id=location.id,
            quantity="3.000",
            reason="Synthetic usage",
            lot_id=lot.id,
            reservation_id=reservation.id,
            idempotency_key=usage_key,
            request_id="req-usage-1",
        )

    waste = services.record_production_waste(
        actor=prod_actor,
        stage_id=stage.id,
        quantity="1.250",
        reason="Synthetic material waste",
        material_id=material.id,
        location_id=location.id,
        lot_id=lot.id,
        idempotency_key=key("waste-material"),
        request_id="req-waste-1",
    )
    assert waste.material_id == material.id
    assert waste.location_id == location.id
    assert waste.lot_id == lot.id
    assert waste.unit == "sheet"
    assert waste.inventory_usage is not None
    assert waste.inventory_usage.reference_type == "production_waste"
    assert waste.inventory_usage.reference_id == waste.id
    assert inventory_services.get_physical_stock(
        actor=inv_actor, material_id=material.id, location_id=location.id
    ) == Decimal("96.250")
    with pytest.raises(InvalidProductionInput) as exc:
        services.record_production_waste(
            actor=prod_actor,
            stage_id=stage.id,
            quantity="1.000",
            reason="Unit mismatch",
            unit="box",
            material_id=material.id,
            location_id=location.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "unit"
    with pytest.raises(InvalidProductionInput) as exc:
        services.record_production_waste(
            actor=prod_actor,
            stage_id=stage.id,
            quantity="1.000",
            reason="Missing location",
            material_id=material.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "material_id"
    with pytest.raises(InvalidProductionInput) as exc:
        services.record_production_waste(
            actor=prod_actor,
            stage_id=stage.id,
            quantity="1.000",
            reason="Reservation without material",
            reservation_id=reservation.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "reservation_id"
    with pytest.raises(InvalidProductionInput) as exc:
        services.record_production_waste(
            actor=prod_actor,
            stage_id=stage.id,
            quantity="1.000",
            reason="Lot without material",
            lot_id=lot.id,
            idempotency_key=key(),
        )
    assert exc.value.field == "lot_id"

    non_material = services.record_production_waste(
        actor=prod_actor,
        stage_id=stage.id,
        quantity="1.000",
        reason="Synthetic non-material waste",
        unit="sheet",
        idempotency_key=key("waste-free"),
    )
    assert non_material.material_id is None
    assert non_material.location_id is None
    assert non_material.inventory_usage is None
    assert non_material.unit == "sheet"
    assert non_material.quantity == 1
    with pytest.raises(InvalidProductionInput) as exc:
        services.record_production_waste(
            actor=prod_actor,
            stage_id=stage.id,
            quantity="1.000",
            reason="Missing unit",
            idempotency_key=key(),
        )
    assert exc.value.field == "unit"
    assert selectors.material_usage_queryset({"stage": str(stage.id)}).count() == 1
    assert selectors.waste_queryset({"stage": str(stage.id)}).count() == 2
    assert AuditLog.objects.filter(
        action="production.material_usage.recorded"
    ).exists()
    assert AuditLog.objects.filter(action="production.waste.recorded").exists()


# --- Issues ------------------------------------------------------------------


def test_production_issues_blocking_and_resolution():
    setup = make_production_setup(planned_duration_minutes=30)
    actor = all_production_staff()
    viewer = make_production_staff("view_productionjob")
    job = setup["job"]
    stage = job.stages.first()

    with pytest.raises(ProductionPermissionDenied):
        services.create_production_issue(
            actor=viewer,
            job_id=job.id,
            issue_type="quality",
            title="No permission",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_production_issue(
            actor=actor,
            job_id=job.id,
            issue_type="bad issue!",
            title="Bad type",
            idempotency_key=key(),
        )
    assert exc.value.field == "issue_type"
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_production_issue(
            actor=actor,
            job_id=job.id,
            issue_type="quality",
            title=" ",
            idempotency_key=key(),
        )
    assert exc.value.field == "title"
    with pytest.raises(ProductionNotFound):
        services.create_production_issue(
            actor=actor,
            job_id=job.id,
            stage_id=uuid.uuid4(),
            issue_type="quality",
            title="Missing stage",
            idempotency_key=key(),
        )

    non_blocking = services.create_production_issue(
        actor=actor,
        job_id=job.id,
        issue_type="note",
        title="Non-blocking note",
        description="Informational",
        is_blocking=False,
        idempotency_key=key(),
    )
    assert non_blocking.status == "open"
    assert non_blocking.is_blocking is False
    # Replay explicit key through a fresh issue.
    issue_key = key("issue")
    first_issue = services.create_production_issue(
        actor=actor,
        job_id=job.id,
        issue_type="quality",
        title="Replay issue",
        idempotency_key=issue_key,
    )
    replay_issue = services.create_production_issue(
        actor=actor,
        job_id=job.id,
        issue_type="quality",
        title="Replay issue",
        idempotency_key=issue_key,
    )
    assert replay_issue.pk == first_issue.pk
    services.resolve_production_issue(
        actor=actor,
        issue_id=first_issue.id,
        resolution_note="Resolved replay issue",
        idempotency_key=key(),
    )

    start_ready_job(job, actor)
    blocking = services.create_production_issue(
        actor=actor,
        job_id=job.id,
        stage_id=stage.id,
        issue_type="machine",
        title="Blocking issue",
        is_blocking=True,
        idempotency_key=key(),
    )
    with pytest.raises(ProductionStageBlocked):
        services.start_stage(
            actor=actor, stage_id=stage.id, idempotency_key=key()
        )
    with pytest.raises(InvalidProductionInput) as exc:
        services.resolve_production_issue(
            actor=actor,
            issue_id=blocking.id,
            resolution_note="   ",
            idempotency_key=key(),
        )
    assert exc.value.field == "resolution_note"
    resolved = services.resolve_production_issue(
        actor=actor,
        issue_id=blocking.id,
        resolution_note="Resolved synthetic blocking issue",
        idempotency_key=key("resolve"),
    )
    assert resolved.status == "resolved"
    assert resolved.resolved_by_id == actor.id
    assert resolved.resolved_at is not None
    assert resolved.resolution_note == "Resolved synthetic blocking issue"
    with pytest.raises(InvalidProductionState):
        services.resolve_production_issue(
            actor=actor,
            issue_id=blocking.id,
            resolution_note="Again",
            idempotency_key=key(),
        )
    services.assign_machine(
        actor=actor,
        job_id=job.id,
        stage_id=stage.id,
        machine_id=setup["machine"].id,
        idempotency_key=key(),
    )
    services.assign_operator(
        actor=actor,
        job_id=job.id,
        stage_id=stage.id,
        operator_id=setup["operator"].id,
        idempotency_key=key(),
    )
    services.start_stage(
        actor=actor, stage_id=stage.id, idempotency_key=key()
    )

    blocking2 = services.create_production_issue(
        actor=actor,
        job_id=job.id,
        stage_id=stage.id,
        issue_type="quality",
        title="Second blocking issue",
        is_blocking=True,
        idempotency_key=key(),
    )
    with pytest.raises(ProductionStageBlocked):
        services.complete_stage(
            actor=actor,
            stage_id=stage.id,
            good_quantity=1,
            defective_quantity=0,
            idempotency_key=key(),
        )
    services.resolve_production_issue(
        actor=actor,
        issue_id=blocking2.id,
        resolution_note="Resolved second issue",
        idempotency_key=key(),
    )
    services.complete_stage(
        actor=actor,
        stage_id=stage.id,
        good_quantity=1,
        defective_quantity=0,
        idempotency_key=key(),
    )
    assert selectors.issue_queryset(
        {"job": str(job.id), "status": "resolved"}
    ).count() == 3
    assert selectors.issue_queryset({}).count() == 4
    assert AuditLog.objects.filter(action="production.issue.created").exists()
    assert AuditLog.objects.filter(action="production.issue.resolved").exists()


# --- Quality checks ----------------------------------------------------------


def test_production_quality_checks_and_completion_gate():
    setup = make_production_setup(
        requires_quality_check=True, planned_duration_minutes=30
    )
    actor = all_production_staff()
    qc_actor = make_production_staff("manage_qualitycheck")
    viewer = make_production_staff("view_productionjob")
    job = setup["job"]
    stage = job.stages.first()
    assert stage.requires_quality_check is True

    with pytest.raises(ProductionPermissionDenied):
        services.create_quality_check(
            actor=viewer,
            job_id=job.id,
            stage_id=stage.id,
            idempotency_key=key(),
        )
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_quality_check(
            actor=qc_actor,
            job_id=job.id,
            stage_id=stage.id,
            checklist={"not": "a list"},
            idempotency_key=key(),
        )
    assert exc.value.field == "checklist"
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_quality_check(
            actor=qc_actor,
            job_id=job.id,
            stage_id=stage.id,
            checklist=[{"i": index} for index in range(201)],
            idempotency_key=key(),
        )
    assert exc.value.field == "checklist"
    with pytest.raises(ProductionNotFound):
        services.create_quality_check(
            actor=qc_actor,
            job_id=job.id,
            stage_id=uuid.uuid4(),
            idempotency_key=key(),
        )

    create_key = key("qc")
    check1 = services.create_quality_check(
        actor=qc_actor,
        job_id=job.id,
        stage_id=stage.id,
        checklist=[{"code": "visual", "ok": True}],
        notes="Initial quality check",
        idempotency_key=create_key,
        request_id="req-qc-1",
    )
    assert check1.status == QualityCheckStatus.PENDING
    assert check1.checklist == [{"code": "visual", "ok": True}]
    replay = services.create_quality_check(
        actor=qc_actor,
        job_id=job.id,
        stage_id=stage.id,
        checklist=[{"code": "visual", "ok": True}],
        notes="Initial quality check",
        idempotency_key=create_key,
        request_id="req-qc-1",
    )
    assert replay.pk == check1.pk
    with pytest.raises(InvalidProductionInput) as exc:
        services.decide_quality_check(
            actor=qc_actor,
            check_id=check1.id,
            status="pending",
            idempotency_key=key(),
        )
    assert exc.value.field == "status"
    failed = services.decide_quality_check(
        actor=qc_actor,
        check_id=check1.id,
        status=QualityCheckStatus.FAILED,
        notes="Synthetic failure",
        idempotency_key=key("decide"),
        request_id="req-decide-1",
    )
    assert failed.status == QualityCheckStatus.FAILED
    assert failed.checked_by_id == qc_actor.id
    assert failed.checked_at is not None
    assert failed.notes == "Synthetic failure"
    with pytest.raises(InvalidProductionState):
        services.decide_quality_check(
            actor=qc_actor,
            check_id=check1.id,
            status=QualityCheckStatus.PASSED,
            idempotency_key=key(),
        )

    start_ready_job(job, actor)
    assign_and_start_stage(
        job, actor, setup["machine"], setup["operator"]
    )
    services.complete_stage(
        actor=actor,
        stage_id=stage.id,
        good_quantity=10,
        defective_quantity=0,
        idempotency_key=key(),
    )
    with pytest.raises(QualityCheckRequired):
        services.complete_production_job(
            actor=actor, job_id=job.id, idempotency_key=key()
        )

    passed_check = services.create_quality_check(
        actor=qc_actor,
        job_id=job.id,
        stage_id=stage.id,
        checklist=[{"code": "visual", "ok": True}],
        idempotency_key=key(),
    )
    services.decide_quality_check(
        actor=qc_actor,
        check_id=passed_check.id,
        status=QualityCheckStatus.PASSED,
        idempotency_key=key(),
    )
    failed_after = services.create_quality_check(
        actor=qc_actor,
        job_id=job.id,
        stage_id=stage.id,
        idempotency_key=key(),
    )
    services.decide_quality_check(
        actor=qc_actor,
        check_id=failed_after.id,
        status=QualityCheckStatus.FAILED,
        idempotency_key=key(),
    )
    with pytest.raises(QualityCheckRequired):
        services.complete_production_job(
            actor=actor, job_id=job.id, idempotency_key=key()
        )

    final_check = services.create_quality_check(
        actor=qc_actor,
        job_id=job.id,
        stage_id=stage.id,
        checklist=[],
        idempotency_key=key(),
    )
    decided = services.decide_quality_check(
        actor=qc_actor,
        check_id=final_check.id,
        status=QualityCheckStatus.PASSED,
        notes="Synthetic pass",
        idempotency_key=key(),
    )
    assert decided.status == QualityCheckStatus.PASSED
    assert decided.checked_by_id == qc_actor.id
    completed = services.complete_production_job(
        actor=actor, job_id=job.id, idempotency_key=key()
    )
    assert completed.status == JobStatus.COMPLETED
    assert selectors.quality_check_queryset({"job": str(job.id)}).count() == 4
    assert selectors.quality_check_queryset(
        {"job": str(job.id), "status": "passed"}
    ).count() == 2
    assert AuditLog.objects.filter(
        action="production.quality_check.created"
    ).exists()
    assert AuditLog.objects.filter(
        action="production.quality_check.decided"
    ).exists()


# --- Outsourcing -------------------------------------------------------------


def test_production_outsourcing_lifecycle_and_validation():
    setup = make_production_setup(planned_duration_minutes=30)
    actor = all_production_staff()
    outsourcing_actor = make_production_staff("manage_outsourcing")
    viewer = make_production_staff("view_productionjob")
    job = setup["job"]
    stage = job.stages.first()

    with pytest.raises(ProductionPermissionDenied):
        services.create_outsourced_production(
            actor=viewer,
            job_id=job.id,
            supplier_name="No permission",
            idempotency_key=key(),
        )
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_outsourced_production(
            actor=outsourcing_actor,
            job_id=job.id,
            supplier_name="   ",
            idempotency_key=key(),
        )
    assert exc.value.field == "supplier_name"
    with pytest.raises(InvalidProductionInput) as exc:
        services.create_outsourced_production(
            actor=outsourcing_actor,
            job_id=job.id,
            supplier_name="Synthetic Supplier",
            cost_toman=-1,
            idempotency_key=key(),
        )
    assert exc.value.field == "cost_toman"
    with pytest.raises(ProductionNotFound):
        services.create_outsourced_production(
            actor=outsourcing_actor,
            job_id=job.id,
            stage_id=uuid.uuid4(),
            supplier_name="Synthetic Supplier",
            idempotency_key=key(),
        )
    with pytest.raises(ProductionNotFound):
        services.create_outsourced_production(
            actor=outsourcing_actor,
            job_id=uuid.uuid4(),
            supplier_name="Missing job",
            idempotency_key=key(),
        )

    create_key = key("outsource")
    record = services.create_outsourced_production(
        actor=outsourcing_actor,
        job_id=job.id,
        stage_id=stage.id,
        supplier_name="Synthetic Supplier",
        description="Synthetic outsourcing",
        cost_toman=50000,
        external_reference="EXT-CREATE",
        idempotency_key=create_key,
        request_id="req-outsource-1",
    )
    assert record.status == OutsourcingStatus.PLANNED
    assert record.cost_toman == 50000
    assert record.external_reference == "EXT-CREATE"
    assert record.actual_start_at is None
    replay = services.create_outsourced_production(
        actor=outsourcing_actor,
        job_id=job.id,
        stage_id=stage.id,
        supplier_name="Synthetic Supplier",
        description="Synthetic outsourcing",
        cost_toman=50000,
        external_reference="EXT-CREATE",
        idempotency_key=create_key,
        request_id="req-outsource-1",
    )
    assert replay.pk == record.pk
    with pytest.raises(InvalidProductionState):
        services.complete_outsourced_production(
            actor=outsourcing_actor,
            outsourcing_id=record.id,
            idempotency_key=key(),
        )
    started = services.start_outsourced_production(
        actor=outsourcing_actor,
        outsourcing_id=record.id,
        idempotency_key=key("start-outsource"),
    )
    assert started.status == OutsourcingStatus.IN_PROGRESS
    assert started.actual_start_at is not None
    with pytest.raises(InvalidProductionState):
        services.start_outsourced_production(
            actor=outsourcing_actor,
            outsourcing_id=record.id,
            idempotency_key=key(),
        )
    completed = services.complete_outsourced_production(
        actor=outsourcing_actor,
        outsourcing_id=record.id,
        cost_toman=60000,
        external_reference="EXT-COMPLETE",
        idempotency_key=key("complete-outsource"),
    )
    assert completed.status == OutsourcingStatus.COMPLETED
    assert completed.cost_toman == 60000
    assert completed.external_reference == "EXT-COMPLETE"
    assert completed.actual_end_at is not None
    with pytest.raises(InvalidProductionState):
        services.complete_outsourced_production(
            actor=outsourcing_actor,
            outsourcing_id=record.id,
            idempotency_key=key(),
        )

    second = services.create_outsourced_production(
        actor=outsourcing_actor,
        job_id=job.id,
        supplier_name="Synthetic Supplier 2",
        idempotency_key=key(),
    )
    services.start_outsourced_production(
        actor=outsourcing_actor,
        outsourcing_id=second.id,
        idempotency_key=key(),
    )
    completed_second = services.complete_outsourced_production(
        actor=outsourcing_actor,
        outsourcing_id=second.id,
        idempotency_key=key(),
    )
    assert completed_second.cost_toman is None
    assert completed_second.external_reference == ""
    assert selectors.outsourcing_queryset({"job": str(job.id)}).count() == 2
    assert selectors.outsourcing_queryset({"status": "completed"}).count() == 2
    assert AuditLog.objects.filter(
        action="production.outsourcing.created"
    ).exists()
    assert AuditLog.objects.filter(
        action="production.outsourcing.started"
    ).exists()
    assert AuditLog.objects.filter(
        action="production.outsourcing.completed"
    ).exists()


# --- API ---------------------------------------------------------------------


def test_production_api_templates_jobs_permissions_and_readiness_error():
    staff = all_production_staff()
    viewer = make_production_staff("view_productionjob")
    no_perms = make_production_staff()
    customer = make_customer()
    setup = make_production_setup(production_actor=staff)
    client = api_client_for(staff)
    viewer_client = api_client_for(viewer)
    no_perms_client = api_client_for(no_perms)
    customer_client = api_client_for(customer.user)
    from rest_framework.test import APIClient

    anonymous = APIClient()

    assert anonymous.get(f"{BASE}/jobs/").status_code == 401
    assert customer_client.get(f"{BASE}/jobs/").status_code == 403
    denied = no_perms_client.get(f"{BASE}/jobs/")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"
    assert viewer_client.get(f"{BASE}/jobs/").status_code == 200
    viewer_create = viewer_client.post(
        f"{BASE}/stage-templates/",
        {
            "code": f"viewer_{unique_suffix()}",
            "name": "Viewer template",
            "sequence": 99,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert viewer_create.status_code == 403
    assert viewer_create.json()["error"]["code"] == "permission_denied"

    # Stage templates API.
    missing_key = client.post(
        f"{BASE}/stage-templates/",
        {
            "code": f"api_{unique_suffix()}",
            "name": "API Template",
            "sequence": 50,
        },
        format="json",
    )
    assert missing_key.status_code == 400
    assert missing_key.json()["error"]["code"] == "invalid_idempotency_key"
    unknown = client.post(
        f"{BASE}/stage-templates/",
        {
            "code": f"api_{unique_suffix()}",
            "name": "API Template",
            "sequence": 50,
            "bogus": "x",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert unknown.status_code == 400
    assert unknown.json()["error"]["code"] == "invalid"
    assert "bogus" in unknown.json()["error"]["details"]

    template_key = key("api-template")
    template_payload = {
        "code": f"api_{unique_suffix()}",
        "name": "API Template",
        "sequence": 50,
        "requires_quality_check": True,
        "planned_duration_minutes": 40,
        "request_id": "req-api-template",
    }
    created_template = client.post(
        f"{BASE}/stage-templates/",
        template_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=template_key,
    )
    assert created_template.status_code == 201, created_template.content
    template_id = created_template.json()["id"]
    assert created_template.json()["code"] == template_payload["code"]
    replay_template = client.post(
        f"{BASE}/stage-templates/",
        template_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=template_key,
    )
    assert replay_template.status_code == 201
    assert replay_template.json()["id"] == template_id
    conflict_template = client.post(
        f"{BASE}/stage-templates/",
        {**template_payload, "name": "Changed"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=template_key,
    )
    assert conflict_template.status_code == 409
    assert conflict_template.json()["error"]["code"] == "idempotency_conflict"
    duplicate_template = client.post(
        f"{BASE}/stage-templates/",
        {**template_payload, "sequence": 51},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert duplicate_template.status_code == 409
    assert duplicate_template.json()["error"]["code"] == "production_conflict"

    listed_templates = viewer_client.get(f"{BASE}/stage-templates/")
    assert listed_templates.status_code == 200
    assert listed_templates.json()["count"] >= 2
    assert any(
        row["id"] == template_id for row in listed_templates.json()["results"]
    )
    detail_template = viewer_client.get(f"{BASE}/stage-templates/{template_id}/")
    assert detail_template.status_code == 200
    assert detail_template.json()["name"] == "API Template"
    missing_detail = viewer_client.get(f"{BASE}/stage-templates/{uuid.uuid4()}/")
    assert missing_detail.status_code == 404
    assert missing_detail.json()["error"]["code"] == "not_found"
    missing_patch = client.patch(
        f"{BASE}/stage-templates/{uuid.uuid4()}/",
        {"name": "Missing"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert missing_patch.status_code == 404
    assert missing_patch.json()["error"]["code"] == "production_not_found"
    empty_patch = client.patch(
        f"{BASE}/stage-templates/{template_id}/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert empty_patch.status_code == 400
    assert empty_patch.json()["error"]["code"] == "invalid"
    unknown_patch = client.patch(
        f"{BASE}/stage-templates/{template_id}/",
        {"code": "changed"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert unknown_patch.status_code == 400
    assert "code" in unknown_patch.json()["error"]["details"]
    patched = client.patch(
        f"{BASE}/stage-templates/{template_id}/",
        {"name": "API Template Updated", "is_active": False},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert patched.status_code == 200, patched.content
    assert patched.json()["name"] == "API Template Updated"
    assert patched.json()["is_active"] is False

    # Job creation API: readiness failure envelope and success.
    raw_order = make_raw_order()
    not_ready = client.post(
        f"{BASE}/jobs/",
        {"order": str(raw_order.id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert not_ready.status_code == 409
    error = not_ready.json()["error"]
    assert error["code"] == "production_not_ready"
    assert isinstance(error["details"]["blockers"], list)
    assert any(
        blocker["code"] == "no_design_files"
        for blocker in error["details"]["blockers"]
    )
    ready = make_ready_order()
    missing_job_key = client.post(
        f"{BASE}/jobs/",
        {"order": str(ready["order"].id)},
        format="json",
    )
    assert missing_job_key.status_code == 400
    assert missing_job_key.json()["error"]["code"] == "invalid_idempotency_key"
    unknown_job = client.post(
        f"{BASE}/jobs/",
        {"order": str(ready["order"].id), "bogus": 1},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert unknown_job.status_code == 400
    assert "bogus" in unknown_job.json()["error"]["details"]
    naive_job = client.post(
        f"{BASE}/jobs/",
        {
            "order": str(ready["order"].id),
            "planned_start_at": "2030-01-01T10:00:00",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert naive_job.status_code == 400
    assert "planned_start_at" in naive_job.json()["error"]["details"]
    created_job = client.post(
        f"{BASE}/jobs/",
        {
            "order": str(ready["order"].id),
            "planned_start_at": "2030-01-01T10:00:00+00:00",
            "request_id": "req-api-job",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-job"),
    )
    assert created_job.status_code == 201, created_job.content
    job_body = created_job.json()
    assert job_body["status"] == "planned"
    assert job_body["order_id"] == str(ready["order"].id)
    assert len(job_body["stages"]) == len(setup["templates"])
    assert job_body["approved_versions"][0]["version_id"] == str(
        ready["version"].id
    )
    duplicate_job = client.post(
        f"{BASE}/jobs/",
        {"order": str(ready["order"].id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert duplicate_job.status_code == 409
    assert duplicate_job.json()["error"]["code"] == "production_conflict"

    listed_jobs = viewer_client.get(
        f"{BASE}/jobs/",
        {"status": "planned", "order": str(ready["order"].id)},
    )
    assert listed_jobs.status_code == 200
    assert listed_jobs.json()["count"] == 1
    assert listed_jobs.json()["results"][0]["id"] == job_body["id"]
    job_detail = viewer_client.get(f"{BASE}/jobs/{job_body['id']}/")
    assert job_detail.status_code == 200
    assert job_detail.json()["job_number"] == job_body["job_number"]
    missing_job_detail = viewer_client.get(f"{BASE}/jobs/{uuid.uuid4()}/")
    assert missing_job_detail.status_code == 404
    assert missing_job_detail.json()["error"]["code"] == "not_found"
    estimate = viewer_client.get(f"{BASE}/jobs/{job_body['id']}/estimate/")
    assert estimate.status_code == 200
    assert estimate.json()["available"] is True


def test_production_api_workflow_actions_usage_quality_outsourcing_and_cost():
    staff = all_production_staff()
    grant_inventory_permissions(staff, "consume_stock")
    viewer = make_production_staff("view_productionjob")
    no_consume = make_production_staff(
        "view_productionjob", "record_materialusage"
    )
    setup = make_production_setup(
        production_actor=staff,
        requires_quality_check=True,
        planned_duration_minutes=30,
    )
    client = api_client_for(staff)
    viewer_client = api_client_for(viewer)
    no_consume_client = api_client_for(no_consume)
    job = setup["job"]
    stage = job.stages.first()

    start_url = f"{BASE}/jobs/{job.id}/start/"
    started = client.post(
        start_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-start"),
    )
    assert started.status_code == 200, started.content
    assert started.json()["status"] == "in_progress"
    missing_key = client.post(start_url, {}, format="json")
    assert missing_key.status_code == 400
    assert missing_key.json()["error"]["code"] == "invalid_idempotency_key"
    forbidden_start = viewer_client.post(
        start_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert forbidden_start.status_code == 403
    assert forbidden_start.json()["error"]["code"] == "permission_denied"

    assign_machine_url = (
        f"{BASE}/jobs/{job.id}/stages/{stage.id}/assign-machine/"
    )
    unknown_assign = client.post(
        assign_machine_url,
        {"machine": str(setup["machine"].id), "bogus": 1},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert unknown_assign.status_code == 400
    assert "bogus" in unknown_assign.json()["error"]["details"]
    assigned_machine = client.post(
        assign_machine_url,
        {"machine": str(setup["machine"].id), "notes": "API assignment"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-assign-machine"),
    )
    assert assigned_machine.status_code == 201, assigned_machine.content
    assert assigned_machine.json()["is_active"] is True
    assert assigned_machine.json()["machine_id"] == str(setup["machine"].id)
    assert assigned_machine.json()["assigned_by_id"] == str(staff.id)
    duplicate_machine = client.post(
        assign_machine_url,
        {"machine": str(setup["machine"].id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert duplicate_machine.status_code == 409
    assert duplicate_machine.json()["error"]["code"] == "production_conflict"

    assign_operator_url = (
        f"{BASE}/jobs/{job.id}/stages/{stage.id}/assign-operator/"
    )
    assigned_operator = client.post(
        assign_operator_url,
        {"operator": str(setup["operator"].id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-assign-operator"),
    )
    assert assigned_operator.status_code == 201, assigned_operator.content
    assert assigned_operator.json()["operator_id"] == str(setup["operator"].id)
    assert assigned_operator.json()["machine_id"] == str(setup["machine"].id)
    duplicate_operator = client.post(
        assign_operator_url,
        {"operator": str(setup["operator"].id)},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert duplicate_operator.status_code == 409
    assert duplicate_operator.json()["error"]["code"] == "production_conflict"

    stage_start_url = f"{BASE}/stages/{stage.id}/start/"
    started_stage = client.post(
        stage_start_url,
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-stage-start"),
    )
    assert started_stage.status_code == 200, started_stage.content
    assert started_stage.json()["status"] == "in_progress"

    usage_url = f"{BASE}/stages/{stage.id}/material-usages/"
    denied_usage = no_consume_client.post(
        usage_url,
        {
            "material": str(setup["material"].id),
            "location": str(setup["location"].id),
            "quantity": "1.000",
            "reason": "Denied usage",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert denied_usage.status_code == 403
    assert denied_usage.json()["error"]["code"] == "permission_denied"
    usage_key = key("api-usage")
    usage_payload = {
        "material": str(setup["material"].id),
        "location": str(setup["location"].id),
        "quantity": "1.500",
        "reason": "API usage",
        "request_id": "req-api-usage",
    }
    created_usage = client.post(
        usage_url,
        usage_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=usage_key,
    )
    assert created_usage.status_code == 201, created_usage.content
    usage_body = created_usage.json()
    assert usage_body["quantity"] == "1.500"
    assert usage_body["unit"] == "sheet"
    assert usage_body["job_id"] == str(job.id)
    assert usage_body["stage_id"] == str(stage.id)
    assert usage_body["inventory_usage_id"]
    replay_usage = client.post(
        usage_url,
        usage_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY=usage_key,
    )
    assert replay_usage.status_code == 201
    assert replay_usage.json()["id"] == usage_body["id"]
    listed_usage = viewer_client.get(usage_url)
    assert listed_usage.status_code == 200
    assert listed_usage.json()["count"] == 1
    assert listed_usage.json()["results"][0]["id"] == usage_body["id"]

    waste_url = f"{BASE}/stages/{stage.id}/waste/"
    created_waste = client.post(
        waste_url,
        {
            "quantity": "0.500",
            "reason": "API material waste",
            "material": str(setup["material"].id),
            "location": str(setup["location"].id),
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-waste"),
    )
    assert created_waste.status_code == 201, created_waste.content
    assert created_waste.json()["material_id"] == str(setup["material"].id)
    assert created_waste.json()["inventory_usage_id"]
    bad_waste = client.post(
        waste_url,
        {"quantity": "1.000", "reason": "Missing unit"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert bad_waste.status_code == 400
    assert bad_waste.json()["error"]["code"] == "invalid_production_input"
    assert "unit" in bad_waste.json()["error"]["details"]
    listed_waste = viewer_client.get(waste_url)
    assert listed_waste.status_code == 200
    assert listed_waste.json()["count"] == 1

    issues_url = f"{BASE}/jobs/{job.id}/issues/"
    created_issue = client.post(
        issues_url,
        {
            "stage": str(stage.id),
            "issue_type": "quality",
            "title": "API issue",
            "description": "Synthetic API issue",
            "is_blocking": False,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-issue"),
    )
    assert created_issue.status_code == 201, created_issue.content
    issue_id = created_issue.json()["id"]
    resolved_issue = client.post(
        f"{BASE}/issues/{issue_id}/resolve/",
        {"resolution_note": "Synthetic resolution"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-resolve"),
    )
    assert resolved_issue.status_code == 200, resolved_issue.content
    assert resolved_issue.json()["status"] == "resolved"
    assert viewer_client.get(issues_url).json()["count"] == 1

    complete_stage_url = f"{BASE}/stages/{stage.id}/complete/"
    completed_stage = client.post(
        complete_stage_url,
        {
            "good_quantity": 10,
            "defective_quantity": 1,
            "notes": "API stage completion",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-complete-stage"),
    )
    assert completed_stage.status_code == 200, completed_stage.content
    assert completed_stage.json()["status"] == "completed"
    assert completed_stage.json()["good_quantity"] == 10

    qc_url = f"{BASE}/jobs/{job.id}/quality-checks/"
    created_qc = client.post(
        qc_url,
        {
            "stage": str(stage.id),
            "checklist": [{"code": "visual", "ok": True}],
            "notes": "API quality check",
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-qc"),
    )
    assert created_qc.status_code == 201, created_qc.content
    qc_id = created_qc.json()["id"]
    assert created_qc.json()["status"] == "pending"
    decided_qc = client.post(
        f"{BASE}/quality-checks/{qc_id}/decide/",
        {"status": "passed", "notes": "API pass"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-qc-decide"),
    )
    assert decided_qc.status_code == 200, decided_qc.content
    assert decided_qc.json()["status"] == "passed"
    assert decided_qc.json()["checked_by_id"] == str(staff.id)
    decide_again = client.post(
        f"{BASE}/quality-checks/{qc_id}/decide/",
        {"status": "failed"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert decide_again.status_code == 409
    assert decide_again.json()["error"]["code"] == "invalid_production_state"
    assert viewer_client.get(qc_url).json()["count"] == 1

    outsourcing_url = f"{BASE}/jobs/{job.id}/outsourcing/"
    created_outsourcing = client.post(
        outsourcing_url,
        {
            "stage": str(stage.id),
            "supplier_name": "Synthetic API Supplier",
            "description": "API outsourcing",
            "cost_toman": 12000,
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-outsource"),
    )
    assert created_outsourcing.status_code == 201, created_outsourcing.content
    outsourcing_id = created_outsourcing.json()["id"]
    assert created_outsourcing.json()["status"] == "planned"
    started_outsourcing = client.post(
        f"{BASE}/outsourcing/{outsourcing_id}/start/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert started_outsourcing.status_code == 200, started_outsourcing.content
    assert started_outsourcing.json()["status"] == "in_progress"
    completed_outsourcing = client.post(
        f"{BASE}/outsourcing/{outsourcing_id}/complete/",
        {"cost_toman": 13000, "external_reference": "EXT-API"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert completed_outsourcing.status_code == 200, completed_outsourcing.content
    assert completed_outsourcing.json()["status"] == "completed"
    assert completed_outsourcing.json()["cost_toman"] == 13000
    assert completed_outsourcing.json()["external_reference"] == "EXT-API"
    assert viewer_client.get(outsourcing_url).json()["count"] == 1

    cost_url = f"{BASE}/jobs/{job.id}/actual-cost/"
    bad_cost = client.post(
        cost_url,
        {"actual_cost_toman": -5, "reason": "Negative"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key(),
    )
    assert bad_cost.status_code == 400
    assert "actual_cost_toman" in bad_cost.json()["error"]["details"]
    actual_cost = client.post(
        cost_url,
        {"actual_cost_toman": 15000, "reason": "API actual cost"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-cost"),
    )
    assert actual_cost.status_code == 200, actual_cost.content
    assert actual_cost.json()["actual_cost_toman"] == 15000
    assert actual_cost.json()["cost_reason"] == "API actual cost"

    completed_job = client.post(
        f"{BASE}/jobs/{job.id}/complete/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key("api-complete-job"),
    )
    assert completed_job.status_code == 200, completed_job.content
    assert completed_job.json()["status"] == "completed"
    assert viewer_client.get(f"{BASE}/jobs/{job.id}/").status_code == 200
