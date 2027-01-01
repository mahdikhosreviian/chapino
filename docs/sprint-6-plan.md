# Chapino Backend - Sprint 6 (Production, Machines & Inventory) Implementation Plan

- **Date:** 2026-12-21
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt` Section 24
  Sprint 6, Section 11 (Production), Section 12 (Machines), Section 13
  (Inventory), Section 20 (security/audit), Section 21 (API), Section 22
  (background processing) and Section 23 (tests).
- **Status:** Implementation authorized by the owner's continuous Sprint 4-9
  instruction. Baseline recommendations in
  `docs/sprint-6-owner-decisions.md` are pending explicit owner confirmation or
  revision; unresolved policy fails closed.
- **Scope:** `apps.inventory` (materials/categories, warehouses/locations,
  immutable stock ledger, reservations, lots, stock counts/adjustments,
  material usage), `apps.machines` (machines, capabilities, material
  compatibility, maintenance, downtime, authorized operators, production logs)
  and `apps.production` (stage templates, production jobs/stages, assignments,
  start/pause/resume/complete, material usage/waste, issues, quality checks,
  outsourcing, actual cost and completion estimate). No purchasing/finance/
  delivery, real machine capacities/prices, supplier payment, refund or
  production-stop/cost workflow is invented.

## 1. Requirements mapped from the specification

| Requirement | Implementation |
| --- | --- |
| Convert confirmed order to production job | Staff service creates `ProductionJob` only after `prepress.ensure_order_ready_for_production` passes and snapshots exact approved version ids/checksums; re-verifies at start |
| Product-specific production workflow | Configurable `ProductionStageTemplate` per optional product with ordered stages, required-QC flag and optional planned duration; no seeded templates |
| Assign machine and operator | `ProductionAssignment` and `OperatorAssignment` with machine readiness/capability/downtime and authorized-operator checks |
| Queue scheduling | Ordered stages, machine busy guard, queue position and completion estimate that fails closed/unavailable when planned durations are not configured |
| Start, pause, resume, end | Independent production job and stage status machines; pause requires mandatory reason; start requires readiness/assignments; completion requires all stages completed and required QC passed |
| Stop reason | Mandatory pause reason stored on stage; `ProductionIssue` records production issues with severity/blocking flag and resolution |
| Material consumption and waste | `ProductionMaterialUsage`/`ProductionWaste` call inventory consumption service atomically; linked to `StockMovement`; production consumption idempotent |
| Good/defective counts | Stage completion records non-negative integer `good_quantity` and `defective_quantity` |
| Stage quality control | `ProductionQualityCheck` pending/passed/failed; required stage QC must pass before job completion |
| Full/partial outsourcing | `OutsourcedProduction` linked to job and optional stage with status lifecycle, free-text supplier name (Sprint 7 Supplier later), optional integer Toman cost and actual times |
| Actual cost and time | Job actual start/end timestamps, stage actual times, `MachineProductionLog`, staff-entered integer Toman `actual_cost_toman` with reason/audit |
| Machine specs/capabilities/compatibility | Configurable `Machine`, `MachineCapability` (production method and optional dimension limits), `MachineMaterialCompatibility`; no real capacities/speeds seeded |
| Machine status and downtime | `ready`/`broken`/`repair`; active downtime blocks assignment/start; breakdown/repair downtime transitions machine status; maintenance schedule/start/complete |
| Authorized machine operators | `MachineOperatorAssignment` active authorization checked when assigning/starting production stage operator |
| Inventory setup | Material categories/materials with free-text unit, warehouses, locations, optional lot tracking/lots; no unit conversion or valuation in Sprint 6 |
| Immutable stock ledger | `StockMovement` append-only signed Decimal delta with per-material/location sequence and nonnegative `balance_after`; PostgreSQL trigger verifies continuity/no update/no delete |
| No negative stock | Service lock + ledger trigger + `balance_after >= 0`; reservations subtract from available but not physical balance |
| Reservation vs consumption | `StockReservation` active/partial/consumed/released; reserve/release/consume operations separate; consumption creates outbound movement atomically |
| Transfers, counts, adjustments | Idempotent transfer service; stock count snapshots system quantity and confirm creates adjustment + movement; direct adjustments require reason and permission |
| Minimum stock alert | `Material.minimum_stock_quantity` nullable; balance/list filter reports `low_stock` when physical balance <= configured minimum |
| Lot/batch traceability | Optional `Material.is_lot_tracked`; lot stored on movements/usages/reservations and validated for tracked materials |
| Production changes audited | All sensitive writes call append-only `record_audit` in the same transaction |

## 2. Domain models

### 2.1 `apps.inventory`

- `MaterialCategory`: unique code, name, description, active flag.
- `Material`: category, unique code, name, free-text unit, optional
  `minimum_stock_quantity` (Decimal >= 0), `is_lot_tracked`, description,
  active flag.
- `Warehouse`: unique code, name, optional address, active flag.
- `StockLocation`: warehouse, unique code per warehouse, name, active flag.
- `MaterialLot`: material, unique lot code per material, optional expiry date,
  notes, active flag.
- `StockMovement`: append-only ledger row: material, location, optional lot,
  `movement_type` (`receipt`, `issue`, `transfer_in`, `transfer_out`,
  `adjustment_in`, `adjustment_out`, `reversal`), signed nonzero
  `quantity_delta`, `balance_after` >= 0, per-material/location
  `sequence_number`, reason, reference type/id, actor, request id. No
  update/delete.
- `StockReservation`: material, location, order, optional production job id,
  optional lot, positive quantity, `quantity_consumed`, `quantity_released`,
  status (`active`, `partially_consumed`, `consumed`, `released`), actor,
  release reason/timestamps, request id. Immutable except controlled
  consumption/release updates.
- `StockCount`: material, location, optional lot, `system_quantity`,
  `counted_quantity`, `difference_quantity`, status (`draft`, `confirmed`,
  `cancelled`), reason, actor, optional adjustment link, request id.
- `StockAdjustment`: material, location, optional lot, signed nonzero
  `quantity_delta`, mandatory reason, `stock_movement` one-to-one, actor,
  request id. Append-only/no delete.
- `MaterialUsage`: material, location, optional lot, optional reservation,
  positive quantity, unit, `stock_movement` one-to-one, source reference
  (`production_job`/`production_waste` UUID fields without cross-app FK to
  avoid migration cycles), actor, request id. Append-only.
- `InventoryIdempotencyRecord`: append-only actor/operation/key request/result
  hashes for idempotent inventory operations.

### 2.2 `apps.machines`

- `Machine`: unique code, name, description, status (`ready`, `broken`,
  `repair`), active flag, optional `max_width_mm`/`max_height_mm` Decimal,
  optional `max_units_per_hour` Decimal, notes.
- `MachineCapability`: machine, production method (catalog FK), optional
  min/max width/height Decimal, notes; unique per machine/method.
- `MachineMaterialCompatibility`: machine, material, notes; unique pair.
- `MachineMaintenance`: machine, title, description, maintenance type
  (`preventive`, `corrective`), scheduled start/end, actual start/end, status
  (`scheduled`, `in_progress`, `completed`, `cancelled`), notes, actor.
- `MachineDowntime`: machine, downtime type (`breakdown`, `maintenance`,
  `other`), mandatory reason, started_at, ended_at, actor, resolver, notes;
  only active rows (ended_at null) block availability; at most one active
  downtime per machine (partial unique constraint).
- `MachineOperatorAssignment`: machine, operator staff user, active flag,
  assigned_by, notes; unique machine/operator.
- `MachineProductionLog`: machine, UUID references to production job/stage,
  operator optional, started_at, ended_at, good/defective quantities, notes;
  created/closed by production services, read-only API.
- `MachineIdempotencyRecord`: append-only idempotency record.

### 2.3 `apps.production`

- `ProductionStageTemplate`: optional product FK, unique code per product,
  name, sequence, `requires_quality_check`, optional planned duration minutes,
  active flag.
- `ProductionJob`: order FK, optional order-item FK, server-generated
  `PRD-<32 uppercase UUID hex>` number, status (`planned`, `in_progress`,
  `paused`, `completed`), approved-version snapshot JSON (ids/checksums),
  readiness snapshot hash, pause reason, planned/actual timestamps, optional
  integer Toman `actual_cost_toman`, cost reason, actor, request id.
- `ProductionStage`: job, optional template, code, name, sequence, status
  (`pending`, `in_progress`, `paused`, `completed`), `requires_quality_check`,
  optional planned duration, actual times, pause reason, good/defective integer
  counts, notes, request id.
- `ProductionAssignment`: stage, machine, active flag, assigned_by/at,
  ended_at, notes; at most one active assignment per stage.
- `OperatorAssignment`: stage, operator user, optional machine, active flag,
  assigned_by/at, ended_at, notes.
- `ProductionMaterialUsage`: job, optional stage, material, location, optional
  lot/reservation, positive quantity, unit, one-to-one `inventory.MaterialUsage`,
  actor, request id. Append-only.
- `ProductionWaste`: job, optional stage, optional material/location/lot,
  optional `inventory.MaterialUsage`, positive quantity, unit, mandatory
  reason, actor, request id. Append-only.
- `ProductionIssue`: job, optional stage, issue type, severity/blocking flag,
  title, description, status (`open`, `resolved`), resolver/resolution
  note/time, actor, request id.
- `ProductionQualityCheck`: job, optional stage, status (`pending`, `passed`,
  `failed`), checklist/notes, checked_by, checked_at, request id.
- `OutsourcedProduction`: job, optional stage, supplier name, description,
  status (`planned`, `in_progress`, `completed`, `cancelled`), optional
  integer Toman cost, actual start/end times, external reference, actor,
  request id.
- `ProductionIdempotencyRecord`: append-only idempotency record.

## 3. Services and invariants

- All writes are transactional service calls with deterministic PostgreSQL
  advisory/row locks, idempotency, audit and database backstops.
- Inventory movement service locks the material/location advisory scope,
  computes next sequence and balance, rejects non-finite/non-positive/too-many
  decimal places, rejects negative resulting balance, writes `StockMovement`
  with `balance_after`, and audits in the same transaction. PostgreSQL trigger
  verifies sequence/balance continuity and blocks update/delete.
- Reservation service locks the same stock scope, checks available quantity
  (physical balance minus active reservation remaining), creates/updates
  reservations; consumption from reservation consumes remaining quantity and
  creates outbound movement; release never changes physical balance.
- Stock count captures current physical balance at creation, compares counted
  quantity, and confirm creates a `StockAdjustment` + movement for the
  difference (if nonzero) with mandatory reason and permission.
- Production job creation calls the prepress readiness guard and snapshots exact
  approved versions/checksums; starting re-runs the guard and requires the
  current approved version set/checksums to match the snapshot. No order status
  mutation occurs; production lifecycle is independent.
- Stage assignment requires active machine/operator; stage start requires job
  in progress, ready machine without active downtime/maintenance, active
  assignment, at least one active operator authorized for the machine, no other
  in-progress stage on the same machine, compatible production method for the
  product if configured, and no open blocking production issue. Machine
  production log is opened atomically; stage completion closes it.
- Stage pause requires a nonblank reason; job pause requires reason and blocks
  stage execution; resume restores state. Job completion requires all stages
  completed, no open blocking issues, and every stage with
  `requires_quality_check` to have a passed latest quality check.
- Material usage/waste calls inventory consumption atomically with both
  production and inventory permissions checked; linked to `StockMovement` and
  reservation; idempotent.
- Outsourced production supports full job or one stage; completion records
  optional integer Toman cost and actual end time; no supplier payment or
  procurement side effect.
- Completion estimate computes queue/planned completion only when all relevant
  planned durations are configured; otherwise returns `available=false` with a
  structured reason instead of inventing durations/capacity.
- PostgreSQL triggers enforce immutable/append-only ledger, usages, waste,
  quality checks, approved snapshots, status transitions, stage sequence,
  reservation bounds and cross-table membership/consistency.

## 4. API routes and permissions

All Sprint 6 APIs are staff-only under `/api/v1/inventory/admin/`,
`/api/v1/machines/admin/` and `/api/v1/production/admin/`; no customer or
anonymous access is exposed. Admin registrations are read-only/disabled for
writes. Every state-changing `POST`/`PATCH` requires `Idempotency-Key`.

### 4.1 Inventory routes (`/api/v1/inventory/admin/`)

Setup: `material-categories/` (+`{id}/`), `warehouses/` (+`{id}/`),
`locations/` (+`{id}/`), `materials/` (+`{id}/`), `lots/` (+`{id}/`).

Operations: `balances/` (filterable low-stock/warehouse/material),
`movements/` (+`{id}/` read-only), `movements/transfer/`,
`reservations/` (+`{id}/`, `{id}/release/`), `stock-counts/` (+`{id}/`,
`{id}/confirm/`), `adjustments/` (+`{id}/`), `usages/` (+`{id}/` read-only).

### 4.2 Machines routes (`/api/v1/machines/admin/`)

`machines/` (+`{id}/`), `capabilities/` (+`{id}/`),
`compatibilities/` (+`{id}/`), `operator-assignments/` (+`{id}/`),
`maintenances/` (+`{id}/`, `{id}/start/`, `{id}/complete/`),
`downtimes/` (+`{id}/`, `{id}/end/`), `production-logs/` (read-only).

### 4.3 Production routes (`/api/v1/production/admin/`)

`stage-templates/` (+`{id}/`), `jobs/` (+`{id}/`, `{id}/start/`,
`{id}/pause/`, `{id}/resume/`, `{id}/complete/`, `{id}/estimate/`),
`jobs/{id}/stages/{stage_id}/assign-machine/`,
`jobs/{id}/stages/{stage_id}/assign-operator/`,
`stages/{id}/start/`, `stages/{id}/pause/`, `stages/{id}/resume/`,
`stages/{id}/complete/`, `stages/{id}/material-usages/`,
`stages/{id}/waste/`, `jobs/{id}/issues/`, `issues/{id}/resolve/`,
`jobs/{id}/quality-checks/`, `jobs/{id}/outsourcing/`,
`outsourcing/{id}/start/`, `outsourcing/{id}/complete/`,
`jobs/{id}/actual-cost/`.

### 4.4 Permissions, throttles and OpenAPI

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
- No automatic permission grants; exact codenames checked at view and service
  layers.
- Throttles (env-configurable defaults documented in `.env.example`, test
  settings 10000/min): `inventory_read` 120/min, `inventory_mutation` 60/min,
  `inventory_adjustment` 20/min, `inventory_reservation` 30/min,
  `machines_read` 120/min, `machines_mutation` 60/min, `machines_downtime`
  30/min, `production_read` 120/min, `production_mutation` 60/min,
  `production_execution` 60/min, `production_quality` 30/min,
  `production_cost` 20/min.
- OpenAPI: validate cleanly; tests assert paths/methods/tags, required
  `Idempotency-Key` on mutations and safe redacted schemas.

## 5. Verification plan (PostgreSQL only)

- Unit: quantity/Decimal validation, state constants, error mapping, serializer
  strictness, permission codenames.
- DB/migration: migrations apply/rollback/reapply; ledger continuity/no
  update/no delete triggers; reservation bounds; immutability/status triggers;
  production snapshot/QC constraints.
- Services: setup, movements/balance/transfer/adjustment/stock count, no
  negative stock, reservations/release/consumption, lot tracking; machine
  setup/status/maintenance/downtime/operator authorization; production job
  creation/readiness snapshot, stage assignment/start/pause/resume/complete,
  QC, issues, material usage/waste linked to stock movement, outsourcing,
  actual cost, estimate unavailable/available.
- API: authentication, exact permissions, strict inputs, idempotency replay/
  conflict, throttles 429/Retry-After, redaction, OpenAPI.
- Concurrency: simultaneous reservations cannot exceed available stock;
  simultaneous consumption cannot drive stock negative; duplicate idempotent
  requests replay; concurrent stage start on same machine only one succeeds.
- Full PostgreSQL regression with coverage, static checks, OpenAPI validation,
  deploy check and live smoke; exact results and debt in report.

## 6. Deliverables

Production apps `apps.inventory`, `apps.machines`, `apps.production`,
migrations/triggers, APIs, settings/throttles/`.env.example`, tests, updated
`README.md`, `docs/architecture.md`, `docs/sprint-6-owner-decisions.md` and
`docs/sprint-6-report.md`.
