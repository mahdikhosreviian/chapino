# Chapino Backend - Sprint 6 (Production, Machines & Inventory) Final Report

- **Date:** 2026-12-22
- **Status:** Implemented, tested and locally verified. Awaiting explicit
  project-owner acceptance. No commit, push, tag, branch, deployment or
  production change was performed.
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt`
  Section 24 (Sprint 6 - Production, Machines & Inventory), Section 11
  (Production), Section 12 (Machines), Section 13 (Inventory), Section 20
  (security/audit), Section 21 (API), Section 22 (background processing) and
  Section 23 (tests), read with `docs/sprint-6-plan.md` and
  `docs/sprint-6-owner-decisions.md`.
- **Scope:** Sprint 6 Production, Machines & Inventory only: inventory setup and
  immutable stock ledger, reservations, lots, stock counts/adjustments,
  receipt/transfer/consumption; machine setup, capabilities, material
  compatibility, maintenance, downtime, authorized operators and production
  logs; production stage templates, production jobs/stages, assignments,
  start/pause/resume/complete, material usage/waste, issues, quality checks,
  outsourcing, actual cost and completion estimate; staff-only APIs, exact
  permissions, idempotency, throttling, audit, PostgreSQL integrity triggers,
  comprehensive PostgreSQL tests and documentation. Purchasing/finance/delivery,
  real machine capacities/speeds, supplier payment, refunds, production
  stop/cancel/cost workflow, inventory valuation and real master data remain out
  of scope or fail closed.
- **Process:** Synthetic fixtures only. No real business data, secrets,
  credentials, new third-party dependency, PostgreSQL extension or production
  access was introduced. No existing test was deleted, skipped, xfailed or
  weakened. SQLite was not used for acceptance.

## 1. Scope delivered

| Area | Deliverable | Status |
| --- | --- | --- |
| Planning | Requirements mapping, domain/API/security design, OD-S6-01..12 baseline and unresolved owner decisions | Implemented |
| Configuration | `apps.inventory`, `apps.machines` and `apps.production` registration, 12 scoped throttles, `.env.example`, OpenAPI enum overrides | Implemented |
| Inventory domain | 11 models, material/category/warehouse/location/lot setup, append-only Decimal stock ledger, receipt/transfer/adjustment/consumption, reservations, stock counts, material usage | Implemented |
| Machines domain | 8 models, machine setup/status, capabilities, material compatibility, maintenance, downtime, authorized operators, production logs | Implemented |
| Production domain | 11 models, stage templates, production jobs/stages with prepress readiness snapshot, assignments, execution, material usage/waste, issues, quality checks, outsourcing, actual cost, completion estimate | Implemented |
| Integrity | Reversible migrations, PostgreSQL ledger continuity/no-update/no-delete, reservation bounds, immutability, status-transition and cross-table triggers, read-only admin | Implemented |
| API | 68 paths (25 Inventory, 18 Machines, 25 Production) / 96 operations (51 mutations, 45 reads), strict serializers, exact permissions, throttles, OpenAPI | Implemented |
| Verification | 52 new PostgreSQL tests including services, DB/migration, API, throttle, OpenAPI, migration rollback/reapply, true-concurrency and cross-domain integration; full regression, deploy check and live smoke | Implemented |
| Documentation | `README.md`, `docs/architecture.md`, `docs/sprint-6-plan.md`, `docs/sprint-6-owner-decisions.md`, this report | Implemented |

The OD-S6-01..OD-S6-12 recommendations in
`docs/sprint-6-owner-decisions.md` were treated as the implementation baseline
pending explicit owner confirmation or revision, preserving fail-closed
behavior wherever policy is unresolved (see Section 9).

## 2. Files created or changed

### 2.1 Production code

New app `backend/apps/inventory/`:

- `constants.py`, `errors.py`, `locking.py`, `selectors.py`, `services.py`,
  `models.py`, `admin.py`, `apps.py`
- `api/common.py`, `api/exceptions.py`, `api/permissions.py`,
  `api/throttling.py`, `api/serializers.py`, `api/views.py`, `api/urls.py`
- Migrations `0001_initial.py`, `0002_inventory_triggers.py`

New app `backend/apps/machines/`:

- `constants.py`, `errors.py`, `locking.py`, `selectors.py`, `services.py`,
  `models.py`, `admin.py`, `apps.py`
- `api/common.py`, `api/exceptions.py`, `api/permissions.py`,
  `api/throttling.py`, `api/serializers.py`, `api/views.py`, `api/urls.py`
- Migrations `0001_initial.py`, `0002_machines_triggers.py`

New app `backend/apps/production/`:

- `constants.py`, `errors.py`, `locking.py`, `selectors.py`, `services.py`,
  `models.py`, `admin.py`, `apps.py`
- `api/common.py`, `api/exceptions.py`, `api/permissions.py`,
  `api/throttling.py`, `api/serializers.py`, `api/views.py`, `api/urls.py`
- Migrations `0001_initial.py`, `0002_production_triggers.py`

Integration changes:

- `backend/config/settings/base.py`: registered
  `apps.inventory.apps.InventoryConfig`, `apps.machines.apps.MachinesConfig`
  and `apps.production.apps.ProductionConfig`; added 12 throttle scopes and
  additive Spectacular enum overrides for Inventory, Machines and Production
  statuses/types.
- `backend/config/settings/test.py`: Inventory/Machines/Production throttle
  scopes raised to `10000/min` for deterministic tests.
- `backend/config/api_urls.py`: mounted `/api/v1/inventory/`,
  `/api/v1/machines/` and `/api/v1/production/`.
- `backend/apps/common/api/exceptions.py`: additive mapping for Inventory,
  Machines and Production domain errors.
- `.env.example`: documented 12 non-secret Inventory/Machines/Production
  throttle defaults.

### 2.2 Tests (new)

- `backend/tests/sprint6_helpers.py` - synthetic material/location/machine/
  operator/stage/production/HTTP helpers.
- `backend/tests/test_sprint6_inventory.py` (13 tests)
- `backend/tests/test_sprint6_machines.py` (7 tests)
- `backend/tests/test_sprint6_production.py` (13 tests)
- `backend/tests/test_sprint6_migrations.py` (5 tests)
- `backend/tests/test_sprint6_concurrency.py` (5 tests)
- `backend/tests/test_sprint6_rate_limit.py` (6 tests)
- `backend/tests/test_sprint6_openapi.py` (1 test)
- `backend/tests/test_sprint6_integration.py` (2 tests)

Total: **52 new tests**.

Existing test file changed:

- `backend/tests/test_orders_migrations.py`: fixed test-isolation defect. When
  the `orders` migration was unapplied, dependent migrations cascaded and the
  test previously left the schema missing later leaf migrations for subsequent
  tests. The test now captures previously applied leaf migrations before
  unapplying and reapplies every missing previously applied leaf afterward.

### 2.3 Documentation

- `docs/sprint-6-plan.md` and `docs/sprint-6-owner-decisions.md` (planning and
  decision records, created before implementation).
- `docs/sprint-6-report.md` (this report).
- `README.md` and `docs/architecture.md` updated for Sprint 6.

## 3. Data model, migrations and database integrity

Thirty models with UUID primary keys and UTC timestamps:

`apps.inventory` (11 models):

- `MaterialCategory`, `Material`, `Warehouse`, `StockLocation`, `MaterialLot` -
  staff-configurable setup with free-text units, optional minimum stock and
  optional lot tracking; no seeded materials, units, capacities or thresholds.
- `StockMovement` - append-only signed Decimal ledger with per-material/location
  sequence, `balance_after >= 0`, movement type, reason, reference type/id and
  actor/request ID; no update/delete.
- `StockReservation` - reservation distinct from consumption with
  active/partially_consumed/consumed/released status, consumed/released
  quantities and release reason.
- `StockCount` - captured system quantity, counted quantity, difference and
  controlled draft/confirmed/cancelled status with adjustment link.
- `StockAdjustment` - append-only signed nonzero difference with mandatory
  reason linked one-to-one to a movement.
- `MaterialUsage` - append-only production material usage linked one-to-one to a
  stock movement and optional reservation, using UUID source references to
  avoid cross-app migration cycles.
- `InventoryIdempotencyRecord` - append-only idempotency record for inventory
  mutations.

`apps.machines` (8 models):

- `Machine`, `MachineCapability`, `MachineMaterialCompatibility` - configurable
  machines, methods, optional dimensions/speeds and material compatibility; no
  seeded machine data.
- `MachineMaintenance` - scheduled/in_progress/completed/cancelled maintenance
  with planned/actual timestamps.
- `MachineDowntime` - breakdown/maintenance/other downtime with mandatory
  reason; active downtime (no end) blocks availability and a partial unique
  constraint allows at most one active downtime per machine.
- `MachineOperatorAssignment` - machine/operator authorization with active flag.
- `MachineProductionLog` - machine/job/stage production log opened/closed by
  production services, read-only API.
- `MachineIdempotencyRecord` - append-only idempotency record.

`apps.production` (11 models):

- `ProductionStageTemplate` - optional product-specific stage templates with
  ordered sequence, required-QC flag and optional planned duration; unseeded.
- `ProductionJob` - server-generated `PRD-<32 uppercase hex>` number, status
  `planned`/`in_progress`/`paused`/`completed`, immutable approved-version
  snapshot JSON with ids/checksums and readiness snapshot hash, pause/cost
  history fields and actor/request ID.
- `ProductionStage` - independent stage status
  `pending`/`in_progress`/`paused`/`completed`, sequence, required-QC flag,
  pause reason, actual times and good/defective integer counts.
- `ProductionAssignment` and `OperatorAssignment` - active machine and operator
  assignments with end timestamps; at most one active machine assignment per
  stage.
- `ProductionMaterialUsage` and `ProductionWaste` - append-only usage/waste
  linked to inventory usage/movements; waste requires a reason.
- `ProductionIssue` - open/resolved issue with type, severity/blocking flag,
  description and resolution note/time.
- `ProductionQualityCheck` - pending/passed/failed checks with checklist/notes,
  checked actor/time; required stage QC must pass before completion.
- `OutsourcedProduction` - full-job or single-stage outsourcing with free-text
  supplier name, planned/in_progress/completed/cancelled lifecycle, optional
  integer Toman cost and actual times; no supplier payment side effect.
- `ProductionIdempotencyRecord` - append-only idempotency record.

Key invariants enforced by services, constraints and PostgreSQL triggers:

- Stock movements are append-only, sequence/balance continuous and nonnegative;
  lot/material/location consistency is verified by triggers; movements cannot
  be updated or deleted.
- Reservations are bounded by available/physical stock and controlled through
  consumption/release; no negative inventory is allowed.
- Stock counts, adjustments and usages preserve linkage to movements and cannot
  be deleted.
- Machine downtime, maintenance and operator authorization states are guarded;
  production log rows are created/closed only by production services and are
  read-only at API level.
- Production jobs/stages enforce status transitions, stage sequence/membership,
  immutable approved-version snapshots, append-only material usage/waste/quality
  records and machine exclusivity (one in-progress stage per machine).
- All three apps' idempotency records are append-only and immutable.
- Django admin registrations for Inventory, Machines and Production are
  read-only/disabled for writes; direct superuser/ORM bypass of triggers remains
  a documented residual limitation.

Migrations are reversible and verified on PostgreSQL by
`test_sprint6_migrations.py`: `inventory`, `machines` and `production`
migrations roll back to zero (tables removed), re-apply cleanly and recreate
tables, custom permissions and triggers, including trigger backstop tests for
ledger immutability/continuity, no-delete, reservation/receipt bounds, status
invariants, production snapshot/QC constraints and idempotency immutability.

## 4. Services and business behavior

All writes are transactional service calls (`apps.inventory.services`,
`apps.machines.services`, `apps.production.services`) with deterministic
PostgreSQL advisory/row locks, idempotency, audit and PostgreSQL backstops.
Sprint 6 writes are synchronous; no new Celery task was required.

### 4.1 Inventory

- **Setup:** material categories, materials, warehouses, locations and lots
  support create/update/deactivation with exact permissions and audit; units
  are free text and no unit conversion or valuation is implemented.
- **Ledger:** `record_stock_receipt`, `transfer_stock`, `adjust_stock`,
  `record_stock_consumption` and stock-count confirmation lock the
  material/location stock scope (`inventory:stock:{material_id}:{location_id}`),
  compute the next sequence and balance, reject non-finite/non-positive/too-many
  decimal-place quantities, reject negative resulting balance, append a
  `StockMovement`, and audit in the same transaction.
- **Reservations:** reserve/release/consume operations are separate from
  physical balance; available quantity is physical balance minus remaining
  active reservations; consumption from a reservation creates an outbound
  movement and updates consumed quantity atomically.
- **Stock counts/adjustments:** counts snapshot system quantity at creation,
  compare counted quantity and confirm through a `StockAdjustment` + movement
  for any nonzero difference with mandatory reason and permission.
- **Usage:** production material usage/waste calls inventory consumption
  atomically and links `MaterialUsage` to the `StockMovement` (and optional
  reservation), idempotently.
- **Balance read model:** balances/list filters expose derived physical
  quantity, reservation/available quantity and `low_stock` when physical balance
  is at or below the configured nullable minimum. No automatic reorder or
  notification is invented.

### 4.2 Machines

- **Setup:** machines, capabilities (method and optional dimension limits),
  material compatibility, operator assignments and maintenance schedules are
  staff-configurable and unseeded.
- **Status/downtime:** machine statuses `ready`/`broken`/`repair`; starting
  breakdown downtime marks the machine `broken`, maintenance downtime or
  starting maintenance marks it `repair`; ending downtime returns `ready` only
  when no other active downtime or in-progress maintenance remains. At most one
  active downtime per machine is enforced.
- **Authorized operators:** `MachineOperatorAssignment` active rows are
  required for production stage operator assignment/start; deactivation is
  explicit and audited.
- **Production logs:** machine production logs are opened when a stage starts
  and closed when the stage completes; the API is read-only.

### 4.3 Production

- **Job creation/start readiness:** creating a production job calls
  `prepress.ensure_order_ready_for_production`, snapshots the exact approved
  version ids/checksums and readiness hash, and fails closed with blockers when
  the order is not ready. Starting re-runs the guard and fails with
  `production_readiness_changed` if the approved set/checksums changed. Sprint 6
  does not mutate `Order.status`; production lifecycle is independent.
- **Stage lifecycle:** stage assignment requires active machine and operator;
  stage start requires the job in progress, a ready machine with no active
  downtime/in-progress maintenance, an active machine assignment, at least one
  active operator authorized for the machine, no other in-progress stage on the
  same machine, compatible production method when configured, and no open
  blocking production issue. Start opens the machine production log atomically;
  completion closes it. Stage pause/job pause require mandatory reasons;
  resume restores the prior state.
- **Completion/QC:** job completion requires all stages completed, no open
  blocking issues, and the latest quality check to be passed for every stage
  marked `requires_quality_check`.
- **Materials/waste:** recording production material usage or waste requires
  both the production permission (`production.record_materialusage`) and
  `inventory.consume_stock`; the call links to inventory consumption atomically
  and idempotently.
- **Outsourcing/cost:** outsourcing supports full job or one stage, start and
  complete with optional integer Toman cost and actual end time; completion does
  not auto-complete the linked stage and has no supplier payment/procurement
  side effect. Job `actual_cost_toman` is staff-entered integer Toman with
  mandatory reason and audit. No cost calculation/valuation is invented.
- **Completion estimate:** returns `available=false` with a structured reason
  when planned durations are missing; it never invents durations or machine
  speed/capacity. When durations are configured it computes queue/planned
  completion.

## 5. API, permissions, throttles and OpenAPI

68 paths under `/api/v1/inventory/admin/` (25),
`/api/v1/machines/admin/` (18) and `/api/v1/production/admin/` (25), all
staff-only. No customer or anonymous endpoint was added in Sprint 6. Every
state-changing `POST`/`PATCH` requires `Idempotency-Key`.

### 5.1 Inventory routes (`/api/v1/inventory/admin/`)

Setup: `material-categories/` (+`{id}/`), `warehouses/` (+`{id}/`),
`locations/` (+`{id}/`), `materials/` (+`{id}/`), `lots/` (+`{id}/`).

Operations: `balances/` (plain list, filterable low-stock/warehouse/material),
`movements/` (+`{id}/` read-only), `movements/receipt/`,
`movements/transfer/`, `adjustments/` (+`{id}/`), `reservations/` (+`{id}/`,
`{id}/release/`), `stock-counts/` (+`{id}/`, `{id}/confirm/`), `usages/`
(+`{id}/` read-only).

### 5.2 Machines routes (`/api/v1/machines/admin/`)

`machines/` (+`{id}/`), `capabilities/` (+`{id}/`), `compatibilities/`
(+`{id}/`), `operator-assignments/` (+`{id}/`, `{id}/deactivate/`),
`maintenances/` (+`{id}/`, `{id}/start/`, `{id}/complete/`), `downtimes/`
(+`{id}/`, `{id}/end/`), `production-logs/` (+`{id}/` read-only).

### 5.3 Production routes (`/api/v1/production/admin/`)

`stage-templates/` (+`{id}/`), `jobs/` (+`{id}/`, `{id}/start/`,
`{id}/pause/`, `{id}/resume/`, `{id}/complete/`, `{id}/estimate/`,
`{id}/actual-cost/`), `jobs/{job_id}/stages/{stage_id}/assign-machine/`,
`jobs/{job_id}/stages/{stage_id}/assign-operator/`,
`stages/{id}/start/`, `stages/{id}/pause/`, `stages/{id}/resume/`,
`stages/{id}/complete/`, `stages/{id}/material-usages/`, `stages/{id}/waste/`,
`jobs/{id}/issues/`, `issues/{id}/resolve/`, `jobs/{id}/quality-checks/`,
`quality-checks/{id}/decide/`, `jobs/{id}/outsourcing/`,
`outsourcing/{id}/start/`, `outsourcing/{id}/complete/`. Outsourcing cancel is
not implemented.

### 5.4 Permissions, idempotency and throttles

Exact codenames (OD-S6-09; no automatic role mapping, admin read-only):

- Inventory: `inventory.view_inventory`, `inventory.manage_inventory_setup`,
  `inventory.move_stock`, `inventory.adjust_stock`, `inventory.reserve_stock`,
  `inventory.consume_stock`.
- Machines: default `machines.view_machine` plus
  `machines.manage_machine`, `machines.log_downtime`.
- Production: default `production.view_productionjob` plus
  `production.manage_productionjob`, `production.execute_production`,
  `production.record_materialusage`, `production.manage_qualitycheck`,
  `production.manage_outsourcing`, `production.manage_stagetemplate`,
  `production.record_cost`.

Recording production material usage/waste requires both the production
permission and `inventory.consume_stock`. Default Django view codenames are not
re-declared in `Meta.permissions`; only non-default custom codenames are
declared.

All 51 state-changing `POST`/`PATCH` routes require `Idempotency-Key`; missing
or malformed keys return `400 invalid_idempotency_key`, replays with the same
actor/operation/key and canonical payload (including `request_id`) return the
original result and changed payloads return `409 idempotency_conflict`. Strict
serializers reject unknown/read-only fields and client-supplied balances,
statuses, actor fields or totals.

Throttle scopes (OD-S6-10; env-configurable non-secret defaults in settings and
`.env.example`, test settings override to `10000/min`):

| Scope | Env var | Default |
| --- | --- | --- |
| `inventory_read` | `DRF_THROTTLE_INVENTORY_READ` | `120/min` |
| `inventory_mutation` | `DRF_THROTTLE_INVENTORY_MUTATION` | `60/min` |
| `inventory_adjustment` | `DRF_THROTTLE_INVENTORY_ADJUSTMENT` | `20/min` |
| `inventory_reservation` | `DRF_THROTTLE_INVENTORY_RESERVATION` | `30/min` |
| `machines_read` | `DRF_THROTTLE_MACHINES_READ` | `120/min` |
| `machines_mutation` | `DRF_THROTTLE_MACHINES_MUTATION` | `60/min` |
| `machines_downtime` | `DRF_THROTTLE_MACHINES_DOWNTIME` | `30/min` |
| `production_read` | `DRF_THROTTLE_PRODUCTION_READ` | `120/min` |
| `production_mutation` | `DRF_THROTTLE_PRODUCTION_MUTATION` | `60/min` |
| `production_execution` | `DRF_THROTTLE_PRODUCTION_EXECUTION` | `60/min` |
| `production_quality` | `DRF_THROTTLE_PRODUCTION_QUALITY` | `30/min` |
| `production_cost` | `DRF_THROTTLE_PRODUCTION_COST` | `20/min` |

Exceeded limits return the structured `429 throttled` envelope with
`Retry-After`; buckets are per-user/scope-isolated.

OpenAPI: `manage.py spectacular --validate` produces no warnings/errors; the
schema validates cleanly (OpenAPI 3.0.3) and contains 191 paths / 297
operations overall, including 68 new Sprint 6 paths / 96 operations (51
mutations, 45 reads) and 83 required `Idempotency-Key` header parameters overall
(32 from Sprint 3–5 plus 51 from Sprint 6). `test_sprint6_openapi.py` asserts
the exact 25 Inventory / 18 Machines / 25 Production paths, operation counts,
tags, required `Idempotency-Key` on POST/PATCH only, response shapes, component
names (`MachineActionSerializer`, `ProductionActionRequest`,
`ProductionIssueCreateRequest`, `ProductionIssueResolveRequest`,
`QualityCheckDecideRequest` with `status`) and absence of forbidden tokens such
as `storage_key`, `token_hash`, `PRIVATE_MEDIA_ROOT`, `HMAC_SECRET` and
`password_hash`.

## 6. Security, concurrency and integrity verification

- Backend authorization at view and service layers; all Sprint 6 APIs are
  staff-only and require exact codenames; no automatic permission grants;
  read-only admin for all models.
- Strict serializers reject unknown/read-only fields, client-supplied
  balances/statuses/actor fields and invalid numeric types; responses expose no
  internal secrets or raw database errors.
- Sensitive mutations write sanitized append-only audit rows in the same
  transaction.
- PostgreSQL triggers/constraints back the append-only stock ledger,
  sequence/balance continuity, no update/delete, reservation/receipt bounds,
  machine downtime/operator state, production snapshot/QC/issue/usage/waste
  immutability and status transitions, idempotency immutability and cross-table
  consistency.
- Advisory xact locks + row locks + idempotency lookup/write inside transaction
  protect concurrent service paths. Deterministic lock scopes:
  `inventory:stock:{material_id}:{location_id}`,
  `inventory:reservation:{id}`, `production:job:{id}`,
  `production:stage:{id}`, `production:order:{id}`. Creating a production job
  acquires the order scope after resolving the order so concurrent duplicate job
  creation yields one success and one `ProductionConflict`.
- True threaded PostgreSQL concurrency tests
  (`test_sprint6_concurrency.py`, 5 tests) cover concurrent reservation /
  consumption / transfer safety, duplicate idempotent request replay and
  concurrent production job creation (one success, one conflict).
- Cross-domain integration tests (`test_sprint6_integration.py`, 2 tests)
  exercise prepress approval -> production job creation/start ->
  operator/machine assignment -> stage execution -> inventory reservation and
  consumption -> stage completion closing the machine log -> job completion,
  verifying `Order.status`/history remain unchanged and that approval
  revocation/new-version invalidation blocks start without mutating the job
  snapshot.
- Defects found and fixed during implementation/verification:
  - OpenAPI duplicate component name warnings for Machines and Production
    action/issue request serializers resolved by unique component serializer
    names (`MachineActionSerializer`, `ProductionActionRequest`,
    `ProductionIssueCreateRequest`, `ProductionIssueResolveRequest`);
    `spectacular --validate` is now warning-free.
  - Test-isolation defect in `tests/test_orders_migrations.py` (dependent
    migrations cascaded when `orders` was unapplied, leaving later leaf
    migrations absent for subsequent tests) fixed by capturing and reapplying
    previously applied missing leaf migrations in the same test. Verified with
    `test_sprint6_concurrency.py` (6 passed in 94.90s at the time).
- No real payment, refund, SMS, supplier or external machine integration was
  simulated.

## 7. Verification results

All commands run from `C:\path\to\project\Chapino\backend` with
`.\.venv\Scripts\python.exe`; PostgreSQL 17 test database used for all
acceptance tests (no SQLite).

| Check | Exact result |
| --- | --- |
| Full PostgreSQL suite `pytest -q --create-db --cov --cov-report=term-missing` | **693 passed in 963.76s (16:03)** (Sprint 0–5 baseline of 641 preserved + 52 new Sprint 6 tests), no failures |
| Overall branch coverage | **92%** (17,990 stmts, 993 missed, 4,554 branches, 571 partial) |
| Sprint 6 combined coverage (`apps/inventory` + `apps/machines` + `apps/production`) | **90%** (5,520 stmts, 384 missed, 1,194 branches, 231 partial); 24 files at 100% coverage; `apps/machines/services.py` 94%, `apps/production/services.py` 90%, `apps/inventory/services.py` 86% |
| Sprint 6-specific tests | 52 collected: inventory 13, machines 7, production 13, migrations 5, concurrency 5, rate limit 6, OpenAPI 1, integration 2 |
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `pip check` | `No broken requirements found.` |
| `compileall apps config` | Exit 0 (`compileall OK`) |
| `manage.py spectacular --validate` | Valid with no warnings/errors; 191 paths / 297 operations / 83 required `Idempotency-Key` headers; schema 546,992 bytes YAML / 1,128,448 bytes JSON |
| Migration rollback/reapply (`test_sprint6_migrations.py`) | Passed on PostgreSQL: inventory/machines/production tables removed at zero, re-applied with expected tables/permissions/triggers |
| `manage.py check --deploy` (production settings, temporary check-only env) | `System check identified no issues (0 silenced).` (local settings check only; not deployment) |
| Live local HTTP smoke (`runserver 127.0.0.1:8127 --noreload`, process-only `CACHE_BACKEND=locmem`, `DJANGO_DEBUG=false`, `HEALTH_CHECK_CACHE=false`) | `/api/v1/health/live/` 200; `/api/v1/health/ready/` 200; `/api/v1/` 200; `/api/v1/schema/` 200; Inventory/Machines/Production admin routes unauthenticated 401 structured envelope; structured request logs |
| Development DB | Sprint 6 migrations not applied to development DB; no data written by smoke; no production/real data touched |

Residual uncovered Sprint 6 branches are defensive guards/error paths (for
example invalid stored state, rare exception fallbacks and non-reachable service
guards), not unexercised primary flows; no 100% coverage is claimed.

## 8. Technical debt register

| ID | Item | Severity | Status / mitigation |
| --- | --- | --- | --- |
| S6-D01 | No real machine inventory/specifications/capacities/speeds, materials, units, thresholds or maintenance intervals | Medium | All owner-provided and unseeded; configurable setup APIs; no invented values |
| S6-D02 | No production stop/cancel/cost workflow after start; no post-production cancellation integration | High if required by policy | Deferred; fail-closed/reserved; owner policy required |
| S6-D03 | No purchasing receipt integration/supplier master/supplier payment yet | Medium | Outsourcing uses free-text supplier name; internal stock receipt service exists and is exposed as inventory receipt route; purchase integration deferred to Sprint 7 |
| S6-D04 | No inventory valuation/costing or automatic reorder/low-stock notification | Medium | Free-text units, no valuation; low-stock read filter only |
| S6-D05 | No automatic reservation expiry/cleanup task | Low/Medium | Manual release only; policy/task pending owner decision |
| S6-D06 | No production ETA/queue optimizer; estimate fails closed when durations missing | Low/Medium | Returns `available=false` with reason; no invented durations/capacity |
| S6-D07 | Shared-cache/Redis verification for throttles pending | Low for correctness | Cache is defense-in-depth; PostgreSQL remains correctness source |
| S6-D08 | Live Redis/Celery worker/beat and synchronous Sprint 6 writes | Medium | Eager Celery in tests; Sprint 6 services synchronous by design |
| S6-D09 | Direct ORM/admin bypass risk | High | Read-only admin and PostgreSQL triggers/constraints; superuser bypass documented residual |
| S6-D10 | Advisory locks cooperative; no exclusion extension | Medium | Deterministic service locks + unique/constraint/trigger backstops; no `btree_gist` enabled |
| S6-D11 | Sprint 6 migrations not applied to development DB | Low | Development DB intentionally untouched; deployment/migrate requires owner approval |
| S6-D12 | Unverified infrastructure carried forward | Medium | Docker/Linux/Nginx/TLS, CI, load, backup/restore, browser E2E and authenticated production HTTP flows remain tracked |
| S6-D13 | Staff role-to-permission mapping / operational assignees pending | Medium | Exact codenames defined; no automatic grants |

## 9. Owner decisions

OD-S6-01..OD-S6-12 baseline implemented as recommended in
`docs/sprint-6-owner-decisions.md`, pending explicit owner confirmation or
revision:

- OD-S6-01: staff-only APIs under `/api/v1/inventory/admin/`,
  `/api/v1/machines/admin/` and `/api/v1/production/admin/`; read-only admin;
  no customer production-status endpoint in Sprint 6.
- OD-S6-02: production creation/start calls
  `prepress.ensure_order_ready_for_production`, snapshots exact approved version
  ids/checksums, re-verifies at start and does not mutate `Order.status`.
- OD-S6-03: job statuses `planned`/`in_progress`/`paused`/`completed`; stage
  statuses `pending`/`in_progress`/`paused`/`completed`; mandatory pause
  reasons; completion requires all stages completed and required QC passed; no
  cancellation/stop-cost workflow.
- OD-S6-04: machine readiness, capability/compatibility, active downtime/
  maintenance blocking, authorized operators, one in-progress stage per machine;
  completion estimate fails closed when durations are missing.
- OD-S6-05: append-only Decimal stock ledger with sequence/balance continuity,
  nonnegative balances, reservation distinct from consumption, no negative
  stock.
- OD-S6-06: finite positive Decimal quantities (3 decimal places), free-text
  units, no unit conversion/valuation, optional lot tracking with matching lot
  validation.
- OD-S6-07: machines/capabilities/compatibility/maintenance/downtime
  configurable and unseeded; status `ready`/`broken`/`repair`; downtime/
  maintenance transitions controlled; no automatic periodic maintenance.
- OD-S6-08: outsourcing free-text supplier name until Sprint 7 supplier master;
  optional integer Toman cost; production actual cost staff-entered with
  mandatory reason/audit; no supplier payment side effect.
- OD-S6-09: exact custom codenames, no automatic grants; production material
  usage/waste requires both production permission and
  `inventory.consume_stock`.
- OD-S6-10: 12 env-configurable throttle scopes documented in `.env.example`.
- OD-S6-11: mandatory `Idempotency-Key` on all state-changing POST/PATCH with
  canonical request hash including `request_id`; strict serializers.
- OD-S6-12: synchronous transactional services, no new Celery task; existing
  Sprint 5 tasks remain eager-tested only.

Explicit owner confirmations still recommended: OD-S6-01..12 as implemented;
real machine inventory/capacities/speeds, materials, units and thresholds;
production stop/cancel/cost and post-production cancellation policy; whether
order status aggregates production state and the exact payment/order gate for
production start; inventory negative-stock exceptions, reservation expiry,
approved unit conversion/valuation/rounding and lot/expiry policy; outsourcing
stage auto-completion and cost approval limits; staff role-to-permission
mapping/assignees; shared-cache/Redis and worker/beat infrastructure; and
development DB migration approval.

## 10. Process compliance and next step

- No commit, push, tag, branch, stash, deployment or production change.
- No real payment/refund/SMS/supplier/provider transaction; guest ordering
  remains disabled.
- No test weakened/deleted; no unresolved debt concealed.
- Next: Sprint 7 (Purchasing, Finance & Delivery) per official
  roadmap/specification, implemented sequentially through Sprint 9. Comprehensive
  independent audit remains deferred until after Sprint 9.
