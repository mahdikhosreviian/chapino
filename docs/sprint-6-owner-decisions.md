# Sprint 6 (Production, Machines & Inventory) - Owner Decisions Baseline

- **Date:** 2026-12-21
- **Status:** Baseline recommendations implemented under the owner's continuous
  Sprint 4-9 authorization. Each item remains pending explicit owner
  confirmation or revision. Where policy is unresolved, behavior fails closed
  or is reported unavailable/deferred; no fake business rule is encoded.

## Binding requirements from the specification

1. Production cannot start without required approvals; production is bound to
   the exact approved file versions (Sprint 5 rule).
2. Each production stage has an independent status.
3. Completed production without required QC cannot become ready for delivery.
4. Material consumption must be linked to `StockMovement`; production
   consumption must be atomic and idempotent.
5. Negative inventory is forbidden by default.
6. Reservation is distinct from actual consumption.
7. Every inventory change goes through the movement ledger; recorded movements
   are never deleted, only reversed/adjusted with reasons.
8. Machine capacities/specifications, operational durations and real materials
   are owner-provided and not seeded.

## Decisions (implemented baseline pending owner confirmation)

### OD-S6-01 - Staff-only APIs and module boundary

- **Baseline:** Sprint 6 exposes staff-only APIs under
  `/api/v1/inventory/admin/`, `/api/v1/machines/admin/` and
  `/api/v1/production/admin/`. No customer/anonymous endpoint is added in
  Sprint 6; customer-facing order/production status remains represented by the
  existing order APIs and later frontend integration. Admin registrations are
  read-only/disabled for writes.
- **Required owner decision:** which production/ETA details may be exposed to
  customers and through which future endpoint.

### OD-S6-02 - Production start, readiness and order status

- **Baseline:** Creating or starting a `ProductionJob` calls
  `prepress.ensure_order_ready_for_production` and records an immutable snapshot
  of approved version ids/checksums and readiness hash. Start re-runs the guard
  and fails closed if the current approved versions/checksums differ. Sprint 6
  does not mutate `Order.status`; Sprint 4 active statuses/transitions remain
  unchanged/fail-closed. Orders blocked by the readiness guard (cancelled,
  rejected, completed, refunded, cancellation_requested, refund_pending,
  on_hold) cannot enter production.
- **Consequences:** An order in `awaiting_payment` with approved files can be
  planned/started because Sprint 4 does not model payment/confirmation statuses;
  payment gating must be revisited when Sprint 7 Finance is implemented.
- **Required owner decision:** exact order status/payment gate for production
  start and whether order status should aggregate production state.

### OD-S6-03 - Production and stage lifecycle

- **Baseline:** Job statuses: `planned`, `in_progress`, `paused`, `completed`.
  Stage statuses: `pending`, `in_progress`, `paused`, `completed`. Start
  requires readiness and planned stages; stage start requires job in progress;
  pause requires mandatory reason; resume restores state; completion requires
  all stages completed and latest required QC passed. No production
  cancellation/stop-cost workflow is implemented; fail closed and defer to
  owner policy.
- **Required owner decision:** post-start cancellation/stop-cost policy and
  whether stages can be skipped/reopened.

### OD-S6-04 - Machine assignment and scheduling baseline

- **Baseline:** Machine must be active/ready, have no active downtime or
  in-progress maintenance, support a production method of the order-item
  product when method data exists, and have active material compatibility when
  material is consumed on the assigned machine. A stage has at most one active
  machine assignment and at least one active authorized operator assignment
  before start. One in-progress stage per machine at a time (technical
  serialization baseline; no invented concurrent capacity). Completion
  estimation returns `available=false` when planned durations are missing; it
  never invents durations/speeds.
- **Required owner decision:** real machine capacities, concurrency, queue
  priority/ETA policy and whether multi-operator/multi-machine stages are
  needed.

### OD-S6-05 - Inventory ledger, negative stock and reservations

- **Baseline:** `StockMovement` is an append-only signed Decimal ledger with
  per-material/location sequence and `balance_after >= 0`. Service advisory lock
  plus PostgreSQL continuity trigger protect ledger writes. Negative stock is
  forbidden. Reservations reduce available quantity (physical balance minus
  remaining active reservations) but do not change physical balance. Release
  changes no physical stock; consumption creates outbound movement and updates
  reservation consumed quantity atomically. Movements cannot be updated/deleted;
  corrections use reversal/adjustment movements with mandatory reasons.
- **Required owner decision:** whether any approved exception to negative stock
  is allowed and whether reservations may expire automatically.

### OD-S6-06 - Quantity/unit policy and lot tracking

- **Baseline:** Quantities are finite positive Decimal values with at most three
  decimal places; units are free-text on `Material` with no unit conversion or
  valuation in Sprint 6. Material-linked usage/waste must match the material's
  unit. `Material.is_lot_tracked` requires a matching lot on movements/usages;
  lot expiry is recorded but no automatic expiry policy is invented.
- **Required owner decision:** approved units list, precision/rounding policy,
  unit conversions, valuation/costing and lot/expiry handling.

### OD-S6-07 - Machine setup, maintenance and downtime

- **Baseline:** Machines/capabilities/compatibility/specs are staff-configurable
  and unseeded. Statuses are `ready`, `broken`, `repair`. Starting breakdown
  downtime sets machine `broken`; maintenance downtime sets `repair`; ending
  downtime returns the machine to `ready` only when no other active downtime or
  in-progress maintenance exists. Maintenance is scheduled/started/completed by
  staff with no automatic periodic generation. Active downtime blocks stage
  assignment/start.
- **Required owner decision:** real machine inventory/specifications,
  maintenance intervals and whether downtime can overlap.

### OD-S6-08 - Outsourcing and actual cost

- **Baseline:** `OutsourcedProduction` supports full-job or single-stage
  outsourcing with free-text supplier name until Sprint 7 Supplier integration;
  statuses `planned`, `in_progress`, `completed`, `cancelled`; optional integer
  Toman cost recorded by staff, no supplier payment/procurement side effect.
  Production `actual_cost_toman` is staff-entered integer Toman with mandatory
  reason and audit; no cost calculation/valuation is invented.
- **Required owner decision:** supplier master integration, cost categories,
  whether outsourced completion auto-completes linked stage, and approval limits.

### OD-S6-09 - Permissions and admin

- **Baseline:** Exact custom codenames (no automatic role mapping):
  - Inventory: `inventory.view_inventory`, `inventory.manage_inventory_setup`,
    `inventory.move_stock`, `inventory.adjust_stock`, `inventory.reserve_stock`,
    `inventory.consume_stock`.
  - Machines: `machines.view_machine`, `machines.manage_machine`,
    `machines.log_downtime`.
  - Production: `production.view_productionjob`,
    `production.manage_productionjob`, `production.execute_production`,
    `production.record_materialusage`, `production.manage_qualitycheck`,
    `production.manage_outsourcing`, `production.manage_stagetemplate`,
    `production.record_cost`.
  - Recording production material usage/waste requires both the production
    permission and `inventory.consume_stock`; services repeat checks.
- **Required owner decision:** role-to-permission mapping and operational
  assignees.

### OD-S6-10 - Throttles

- **Baseline:** Cache-backed scoped throttles with env-configurable rates:
  `inventory_read` 120/min, `inventory_mutation` 60/min,
  `inventory_adjustment` 20/min, `inventory_reservation` 30/min,
  `machines_read` 120/min, `machines_mutation` 60/min, `machines_downtime`
  30/min, `production_read` 120/min, `production_mutation` 60/min,
  `production_execution` 60/min, `production_quality` 30/min,
  `production_cost` 20/min (`DRF_THROTTLE_INVENTORY_*`,
  `DRF_THROTTLE_MACHINES_*`, `DRF_THROTTLE_PRODUCTION_*`), documented in
  `.env.example`; structured 429 with `Retry-After`. Redis/shared cache remains
  unverified.
- **Required owner decision:** production cache topology and rate tuning.

### OD-S6-11 - Idempotency and strict inputs

- **Baseline:** All state-changing `POST`/`PATCH` Sprint 6 routes require
  `Idempotency-Key`. Replays with same actor/operation/key/payload (including
  `request_id`) return the original result; changed payload returns
  `409 idempotency_conflict`. Strict serializers reject unknown/read-only fields
  and client-supplied balances/statuses/actor fields. Inventory consumption from
  production is idempotent and linked atomically.
- **Required owner decision:** whether any future bulk/import operation needs a
  separate replay contract.

### OD-S6-12 - Background processing and unverified infrastructure

- **Baseline:** Sprint 6 writes are synchronous transactional services; no new
  Celery task is required by Sprint 6 rules. Sprint 5 processing/cleanup tasks
  remain eager-tested only. Live Redis/Celery/Docker/Linux/Nginx/TLS/CI/load/
  backup/restore/E2E remain unverified debt.
- **Required owner decision:** production topology, monitoring/alerting and
  whether ETA recalculation/reporting should become scheduled tasks.

## Unresolved technical debt introduced or carried by Sprint 6

- No real machine inventory/capacities/speeds, materials, units, thresholds or
  maintenance intervals seeded; all are owner-provided.
- No production stop/cancel/cost workflow after start; no post-production
  cancellation integration.
- No purchasing receipt integration, supplier master or supplier payment yet;
  outsourcing uses free-text supplier name and inventory receipt is internal
  service-ready only (not exposed as purchase receipt API).
- No inventory valuation/costing or automatic reorder/low-stock notification.
- No automatic reservation expiry/cleanup task.
- No production ETA/queue optimizer; estimate fails closed when durations are
  missing.
- Shared-cache/Redis, live Celery worker/beat, Docker/Linux/Nginx/TLS, CI, load,
  backup/restore, browser E2E and authenticated production HTTP flows remain
  unverified.
- Development database migrations for Sprint 6 are not applied automatically;
  deployment/migrate requires owner approval.
