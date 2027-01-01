# Chapino Backend - Sprint 4 (Orders) Final Report

- **Date:** 2026-12-21
- **Status:** Implemented, tested and locally verified. Awaiting explicit
  project-owner acceptance. No commit, push, tag, branch, deployment or
  production change was performed.
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt`
  Section 24 (Sprint 4 - Orders) and Section 8 (Orders), read with
  `docs/sprint-4-plan.md` and `docs/sprint-4-owner-decisions.md`.
- **Scope:** Sprint 4 Orders only: order conversion from accepted immutable
  Sprint 3 quotes, immutable revisions/snapshots, active lifecycle transitions,
  staff notes, pre-production cancellation request/review/withdraw workflow,
  customer/staff APIs, exact permissions, idempotency, throttling, audit/events,
  PostgreSQL integrity triggers, comprehensive PostgreSQL tests and live
  verification. Guest ordering, tax/VAT, shipping rates, reorder,
  multi-destination orders, custom/out-of-catalog order workflow, payment and
  refund execution remain out of scope or fail closed.
- **Process:** Synthetic fixtures only. No real business data, secrets,
  credentials, new third-party dependency, PostgreSQL extension or production
  access was introduced. No existing test was deleted, skipped, xfailed or
  weakened. SQLite was not used for acceptance.

## 1. Scope delivered by phase

| Phase | Deliverable | Status |
| --- | --- | --- |
| 1 | Domain constants, errors, state machine, snapshots/hash/diff, locking, permission/decision baseline | Implemented |
| 2 | 11 models, initial migration, PostgreSQL integrity triggers, admin read-only/disabled writes | Implemented |
| 3 | Transactional services: conversion, active transitions, metadata/priced revisions, cancellation workflow, notes, idempotency, audit, events, history | Implemented |
| 4 | 15 customer/staff API routes, strict serializers, redacted outputs, exact permissions, five scoped throttles, OpenAPI | Implemented |
| 5 | Unit, service, PostgreSQL DB, API, throttle, OpenAPI, integrity, migration and true-concurrency tests; full regression and live verification | Implemented |
| 6 | Documentation (`README.md`, `docs/architecture.md`, `.env.example` order throttle entries) and this final report | Implemented |

### Binding owner decisions applied

1. Guest ordering disabled: authenticated customer only; `Order.customer` is
   required and no anonymous/guest route exists.
2. Integer Toman (`TOM`) at the payable boundary; no floating-point money.
3. Conversion copies the accepted immutable Sprint 3 quote snapshot/hash/totals
   without recalculation.
4. Tax/VAT is out of scope; no tax/VAT fields or calculations.
5. No default shipping rates or unapproved shipping charges.
6. Reorder deferred; no endpoint, permission, service, model or test
   requirement.
7. Multi-destination orders deferred; one immutable address snapshot per
   revision.
8. Custom/out-of-catalog order workflow deferred; orders convert only from
   accepted quotes.
9. Any price change requires a new accepted quote; historical order prices are
   never silently modified.
10. Refund execution is outside Orders and is not simulated.

Recommendations OD-01..OD-14 in `docs/sprint-4-owner-decisions.md` were treated
as the implementation baseline pending explicit owner revision, preserving
fail-closed behavior wherever policy is unresolved (see Section 9).

## 2. Files created or changed

### 2.1 Production code

New app `backend/apps/orders/`:

- `constants.py`, `errors.py`, `state_machine.py`, `snapshots.py`, `locking.py`
- `models.py`, `admin.py`, `apps.py`, `selectors.py`, `services.py`
- `api/exceptions.py`, `api/permissions.py`, `api/common.py`,
  `api/serializers.py`, `api/customer_views.py`, `api/staff_views.py`,
  `api/urls.py`
- Migrations `0001_initial.py`, `0002_order_triggers.py`,
  `0003_fix_order_history_consistency_trigger.py`,
  `0004_pickup_address_consistency.py`

Integration changes:

- `backend/config/settings/base.py`: registered `apps.orders.apps.OrdersConfig`;
  added five order throttle scopes (`DRF_THROTTLE_ORDERS_*` env-configurable
  with defaults); added additive Spectacular enum overrides for order status,
  channel, fulfillment, revision type, cancellation and note visibility.
- `backend/config/settings/test.py`: order throttle scopes raised for
  deterministic tests.
- `backend/config/api_urls.py`: mounted `/api/v1/orders/`.
- `backend/apps/common/api/exceptions.py`: additive mapping for `OrderError`.
- `backend/apps/audit` was not modified; orders uses the existing append-only
  `record_audit` service in the same transaction.
- `.env.example`: documented the five non-secret order throttle defaults
  (`DRF_THROTTLE_ORDERS_READ`, `_CONVERT`, `_MUTATION`, `_CANCEL_REQUEST`,
  `_CANCEL_REVIEW`).

### 2.2 Tests (new)

- `backend/tests/orders_helpers.py` - synthetic customer/staff/quote/order
  fixtures and API helpers.
- `backend/tests/test_orders_unit.py` (10 tests)
- `backend/tests/test_orders_integrity_unit.py` (12 tests)
- `backend/tests/test_orders_services.py` (36 tests)
- `backend/tests/test_orders_db.py` (10 tests)
- `backend/tests/test_orders_api_customer.py` (6 tests)
- `backend/tests/test_orders_api_staff.py` (6 tests)
- `backend/tests/test_orders_api_rate_limit.py` (4 tests)
- `backend/tests/test_orders_api_openapi.py` (1 test)
- `backend/tests/test_orders_concurrency.py` (10 tests)
- `backend/tests/test_orders_migrations.py` (1 test)

Total: **96 new tests**.

### 2.3 Documentation

- `docs/sprint-4-plan.md` and `docs/sprint-4-owner-decisions.md` (planning and
  decision records, created before implementation).
- `docs/sprint-4-report.md` (this report).
- `README.md`, `docs/architecture.md`, `.env.example` updated for Sprint 4.

## 3. Data model, migrations and database integrity

Eleven models in `apps.orders`, all with UUID primary keys and UTC timestamps:

`Order`, `OrderSource`, `OrderRevision`, `OrderItem`,
`OrderContactSnapshot`, `OrderAddressSnapshot`, `OrderStatusHistory`,
`OrderNote`, `OrderCancellationRequest`, `OrderEvent`,
`OrderIdempotencyRecord`.

Key invariants:

- `Order.order_number` is unique, nonblank, immutable and server-generated as
  `ORD-<32 uppercase UUID hex>` (OD-08). No client-supplied order number.
- `Order.currency` is fixed `TOM`; `subtotal_toman >= 0`,
  `grand_total_toman >= 0`, all totals are integers and
  `grand_total_toman = subtotal_toman + adjustments_total_toman`. Negative
  `adjustments_total_toman` is valid and expected for pricing discounts.
- `OrderSource.quote` is one-to-one `PROTECT` to `pricing.PriceQuote`, so one
  quote can create at most one initial order. A quote used by an order or
  revision cannot be reused by a priced revision.
- `OrderRevision` is immutable and linear per order; revision 1 is an initial
  priced revision created atomically with the order. Priced revisions require a
  new accepted quote; metadata revisions require no quote. Contact snapshot is
  mandatory for every revision; address snapshot is mandatory for delivery and
  optional for explicit pickup (OD-07).
- Snapshots are canonical JSON without floats, SHA-256 hashed and re-verified
  on read; server-computed diffs are bounded and projected to safe fields
  (internal breakdowns/notes/hashes are not exposed).
- `OrderStatusHistory` and `OrderEvent` are append-only and sequence-numbered
  per order; initial history row is written atomically on creation.
- `OrderNote` is append-only, staff-authored, visibility `internal` or
  `customer_visible`, body 1..4000 characters; audit records note metadata and
  must not duplicate the note body.
- `OrderCancellationRequest` has at most one `pending` request per order
  (partial unique constraint); decided rows are immutable.
- `OrderIdempotencyRecord` is append-only with unique
  `(actor_scope, operation, idempotency_key)`, hash-format checks and request
  hashes that include `request_id` (consistent with Sprint 3).

Migrations are reversible:

- `0001_initial` creates all 11 tables and constraints.
- `0002_order_triggers` installs PostgreSQL guard/immutability/consistency
  triggers and functions.
- `0003_fix_order_history_consistency_trigger` corrects the deferred
  history-consistency trigger.
- `0004_pickup_address_consistency` aligns the revision completeness trigger
  with OD-07 so pickup revisions may have no address snapshot while delivery
  revisions require one; snapshot ownership guards remain.

`test_orders_migrations.py` verifies on PostgreSQL that all `orders` migrations
roll back to zero (tables removed), re-apply cleanly and recreate the expected
tables and triggers.

Django admin for orders is read-only/disabled for writes; direct ORM/superuser
bypass of triggers remains a documented residual limitation.

## 4. Services and business behavior

All writes are transactional service calls (`apps/orders/services.py`) with
row/advisory locking and idempotency/audit/event/history recording in the same
transaction.

### 4.1 Conversion

- Customer online conversion accepts only an accepted, owned, unexpired quote
  (expiry checked against PostgreSQL database time), ignores client
  `fulfillment_mode` and uses the online delivery baseline; pickup is not
  enabled for online conversion without owner approval.
- Staff conversion (`in_person` / `admin_created`) requires the explicit
  `fulfillment_mode` and explicit target customer/address selection; staff must
  choose delivery or pickup. Delivery requires an address; pickup may omit it.
- No pricing recalculation: quote snapshot, items, adjustments, totals and hash
  are copied exactly; catalog/pricing later changes do not rewrite orders.
- Conversion is one-use per quote, enforces ownership/integrity, and records
  source, initial revision/items/snapshots, history, audit, event and
  idempotency records.
- Initial status is `awaiting_payment` for all three Sprint 4 creation channels
  (OD-02).

### 4.2 Active lifecycle transitions

Only `awaiting_payment`, `on_hold`, `cancellation_requested` and `cancelled`
are active in Sprint 4 (OD-01). Active transitions: hold (`awaiting_payment` ->
`on_hold`), resume (`on_hold` -> `awaiting_payment`) and cancellation review
outcomes. All other specification statuses/transitions are reserved and fail
closed (`transition_not_enabled` / `invalid_order_transition`). No payment,
production, delivery or refund side effect is simulated.

### 4.3 Revisions

- Staff-only (`orders.revise_order`), with mandatory reason, expected revision
  number, idempotency and audit.
- Metadata revisions may change contact/address/fulfillment only and create a
  new immutable revision without a quote.
- Priced revisions require a new accepted quote (never a reused quote) and
  customer acceptance policy; totals are copied, never recalculated.
- Revisions fail closed in `cancellation_requested`, terminal states,
  production-started/reserved states and whenever policy guards are not met.
- Old revisions/items/snapshots are never mutated or deleted.

### 4.4 Cancellation workflow (pre-production)

- Customer or staff may request cancellation with a mandatory reason while the
  order is `awaiting_payment` or `on_hold`; order moves to
  `cancellation_requested` and prior status is recorded.
- One pending request per order (service + partial unique constraint).
- Customer owner or staff requester (with
  `orders.request_order_cancellation`, own staff-created request) may withdraw
  with an optional reason; order restores to the recorded prior status.
- Staff with `orders.review_order_cancellation` approve/reject with a mandatory
  review reason; approval sets `cancelled`, rejection restores prior status.
- Staff cannot approve their own staff-initiated request (self-approval guard).
- Post-production/production-started cancellation fails closed; no refund
  execution or simulation (OD-05/OD-06).

### 4.5 Notes

Staff with `orders.add_ordernote` append notes with explicit `internal` or
`customer_visible` visibility, max 4000 characters. Customers see only
`customer_visible` notes; audit stores metadata only (no note body).

## 5. API, permissions, throttles and OpenAPI

15 order paths under `/api/v1/orders/`:

Customer routes (active customer JWT, owner-scoped, generic 404 for
cross-owner/missing):

- `GET /api/v1/orders/` - own list with filters/search/ordering/pagination
- `POST /api/v1/orders/from-quote/` - convert own accepted quote
  (`Idempotency-Key`)
- `GET /api/v1/orders/{id}/` - own detail (redacted)
- `GET /api/v1/orders/{id}/cancellation-requests/` - own cancellation requests
- `POST /api/v1/orders/{id}/cancellation-requests/` - request cancellation
  (`Idempotency-Key`)
- `POST /api/v1/orders/{id}/cancellation-requests/{request_id}/withdraw/` -
  withdraw own pending request (`Idempotency-Key`)

Staff routes (active staff with exact codenames; admin read-only):

- `GET /api/v1/orders/admin/` - staff list/filter/search/order
- `POST /api/v1/orders/admin/from-quote/` - staff conversion
  (`Idempotency-Key`)
- `GET /api/v1/orders/admin/{id}/` - staff detail
- `POST /api/v1/orders/admin/{id}/transition/` - hold/resume
  (`Idempotency-Key`)
- `POST /api/v1/orders/admin/{id}/revisions/` - metadata/priced revision
  (`Idempotency-Key`)
- `POST /api/v1/orders/admin/{id}/notes/` - append note (`Idempotency-Key`)
- `GET /api/v1/orders/admin/{order_id}/cancellation-requests/` - staff list
- `POST /api/v1/orders/admin/{id}/cancellation-requests/{request_id}/approve/`
  - approve (`Idempotency-Key`)
- `POST /api/v1/orders/admin/{id}/cancellation-requests/{request_id}/reject/`
  - reject (`Idempotency-Key`)
- `POST /api/v1/orders/admin/{id}/cancellation-requests/{request_id}/withdraw/`
  - staff requester withdrawal (`Idempotency-Key`)

Exact permission codenames (OD-09; no automatic grants, admin read-only):

`orders.view_order`, `orders.convert_pricequote`,
`orders.change_orderstatus`, `orders.revise_order`, `orders.add_ordernote`,
`orders.request_order_cancellation`, `orders.review_order_cancellation`.

11 state-changing POST routes require `Idempotency-Key`; GET routes do not.
Replays with the same actor/operation/key and same canonical payload (including
`request_id`) return the original result; changed payloads return
`409 idempotency_conflict`.

Throttle scopes (OD-11; env-configurable, non-secret defaults in settings and
`.env.example`, test settings override to 10000/min):

| Scope | Env var | Default |
| --- | --- | --- |
| `orders_read` | `DRF_THROTTLE_ORDERS_READ` | `120/min` |
| `orders_convert` | `DRF_THROTTLE_ORDERS_CONVERT` | `20/min` |
| `orders_mutation` | `DRF_THROTTLE_ORDERS_MUTATION` | `60/min` |
| `orders_cancel_request` | `DRF_THROTTLE_ORDERS_CANCEL_REQUEST` | `20/min` |
| `orders_cancel_review` | `DRF_THROTTLE_ORDERS_CANCEL_REVIEW` | `30/min` |

Exceeded limits return the structured `429 throttled` envelope with
`Retry-After`; buckets are per-user and scope-isolated. No `orders_reorder`
scope exists.

OpenAPI: schema validates cleanly with `manage.py spectacular --validate`;
tests assert the 15 order paths/methods, required `Idempotency-Key` on the 11
state-changing POST routes only, and redacted customer/staff schemas and tags.

Customer/staff responses omit raw snapshots, snapshot hashes (staff revision
serializer excluded), internal breakdowns, other customers' data and secrets.
Strict input serializers reject unknown/read-only fields and non-integer
amounts; clients never supply prices, totals or status side effects.

## 6. Security, concurrency and integrity verification

- Backend authorization at view and service layers; customer ownership scoping
  with generic 404s; exact staff codenames; no permission auto-grants.
- Immutable quote snapshots copied without recalculation; later catalog/pricing
  mutation does not alter historical orders.
- PostgreSQL triggers back immutable/append-only tables, revision snapshot
  completeness, history consistency and ownership of snapshots.
- True threaded PostgreSQL concurrency tests (`test_orders_concurrency.py`, 10
  tests) cover: same-key/same-quote conversion replay, distinct-key/same-quote
  race, concurrent hold transitions, concurrent metadata revisions, concurrent
  priced revisions sharing a quote, concurrent approve/reject, concurrent
  cancellation requests, concurrent withdraw/approve, staff self-approval guard
  and production-started cancellation guard.
- Defects found and fixed during implementation/verification:
  - History-consistency trigger ordering issue fixed by migration `0003`.
  - Pickup optional-address snapshot rule corrected by migration `0004` (OD-07)
    with service/trigger/test alignment.
  - Financial invariant interpretation corrected so legitimate pricing
    discounts produce negative `adjustments_total_toman` while totals remain
    non-negative integers satisfying the total invariant.
  - Test/fixture assumptions corrected (contact vs address receiver fallback,
    timestamp encoding, staff fixture return type, history insert/update
    ordering under autocommit, deferred trigger consistency, error-code
    expectations). No production weakening or test deletion occurred.
- No real payment, refund, SMS or external integration was simulated.

## 7. Verification results

All commands run from `C:\path\to\project\Chapino\backend` with
`.\.venv\Scripts\python.exe`; PostgreSQL 17 test database used for all
acceptance tests (no SQLite).

| Check | Exact result |
| --- | --- |
| Full PostgreSQL suite `pytest -q --create-db --cov --cov-report=term-missing` | **540 passed in 150.89s** (baseline 444 preserved + 96 new Sprint 4 tests) |
| Overall branch coverage | **94%** (9365 stmts, 416 missed, 2616 branches, 222 partial) |
| `apps.orders` coverage | **95%** (2094 stmts, 65 missed, 538 branches, 54 partial); 12 order files at 100% |
| Order-specific test files | 96 collected: unit 10, integrity unit 12, services 36, DB 10, customer API 6, staff API 6, rate limit 4, OpenAPI 1, concurrency 10, migrations 1 |
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `pip check` | `No broken requirements found.` |
| `compileall -q apps config tests` | Exit 0 (`compileall OK`) |
| `manage.py spectacular --validate` | Valid; generated schema 308,363 bytes containing order paths |
| Migration rollback/reapply (`test_orders_migrations.py`) | Passed on PostgreSQL: orders tables removed at zero, re-applied with all expected tables/triggers |
| `manage.py check --deploy` (production settings, temporary check-only env) | `System check identified no issues (0 silenced).` (local settings check only; not deployment) |
| Live local HTTP smoke (`runserver 127.0.0.1:8126 --noreload`, process-only `CACHE_BACKEND=locmem`, `DJANGO_DEBUG=false`) | `/api/v1/health/live/` 200 `{"status":"ok"}`; `/api/v1/health/ready/` 200; `/api/v1/schema/` 200 with order paths (308,363 bytes); `/api/v1/orders/` 401 structured `not_authenticated` envelope; `/api/v1/orders/admin/` 401 structured envelope; unknown route 404 structured envelope; all with `X-Request-ID` |
| Development DB | Orders migrations not applied to development DB; no data written by smoke; no production/real data touched |

Residual uncovered order branches are defensive guards/error paths (for example
rare malformed stored snapshot/state paths, defensive API exception fallback
and non-reachable service guards), not unexercised primary flows; no 100%
coverage is claimed.

## 8. Technical debt register

| ID | Item | Severity | Status / mitigation |
| --- | --- | --- | --- |
| S4-D01 | Guest ordering policy | Resolved by binding decision 1 | Guest ordering disabled; authenticated customer only; reversal requires explicit owner decision |
| S4-D02 | Full state machine not DB-enforced for every transition | Medium | Service state machine + enum/check constraints + history triggers; residual direct-write gap documented; reserved transitions fail closed |
| S4-D03 | Quote reuse across orders/revisions | Medium | Unique `OrderSource.quote`, service/trigger checks for revision source quote reuse |
| S4-D04 | No payment/production/delivery/refund modules in Sprint 4 | Medium (scope boundary) | Reserved statuses; no simulated side effects |
| S4-D05 | Production-started cancellation/cost process | High if bypassed | Fail-closed guard; stop/cost workflow deferred to Sprint 6/owner approval |
| S4-D06 | Advisory locks cooperative; no exclusion extension | Medium | Service locking + unique/check/trigger backstops; no `btree_gist` enabled |
| S4-D07 | Direct ORM/admin bypass risk | High | Read-only/disabled admin; triggers for immutable/append-only/no-hard-delete; superuser bypass documented |
| S4-D08 | Throttles depend on shared cache; Redis unverified | Low for correctness | Cache is defense-in-depth; PostgreSQL remains correctness source; multi-instance verification tracked |
| S4-D09 | No real operational data; order numbering/contact/address policies | Medium | Synthetic tests only; OD-07/OD-08 baseline implemented pending explicit confirmation |
| S4-D10 | Carried Sprint 2/3 debt and unverified infrastructure | Medium | Tracked in consolidated report; not claimed resolved by Sprint 4 |
| S4-D11 | Public schema/docs endpoints unthrottled | Low/Medium | Existing convention; OD-12 remains open |
| S4-D12 | Customer direct quote issuance / request workflow | Medium | Sprint 4 consumes existing accepted-quote workflow unchanged |
| S4-D13 | Deferred capabilities: reorder, multi-destination, custom order workflow | Medium (scope boundary) | Binding decisions 6-8; require separate future authorization |
| S4-D14 | No tax/VAT, shipping-rate calculation, refund execution/simulation | Low/Medium (scope boundary) | Binding decisions 4, 5, 10 |
| S4-D15 | Production-stop/cost workflow not implemented | Medium/High future risk | Fail-closed only (OD-06); no post-production cancellation path until approved |
| S4-D16 | Orders migrations not applied to local development DB | Low | Development DB intentionally untouched; acceptance tests and migration verification use PostgreSQL test DB; deployment/migrate requires owner approval |

Unverified infrastructure carried forward: Redis/live cache, Celery
worker/beat, Docker/Linux/Nginx/TLS, CI, load testing, backup/restore, browser
E2E and authenticated live production HTTP flows.

## 9. Owner decisions

OD-01..OD-14 baseline implemented as recommended in
`docs/sprint-4-owner-decisions.md`, pending explicit owner confirmation or
revision:

- OD-01/02: active states and transitions; initial `awaiting_payment` for all
  three Sprint 4 creation channels; all other statuses reserved/fail-closed.
- OD-03: accepted-only quote conversion, ownership/integrity, conversion-time
  expiry using database time, one use per quote/order/revision.
- OD-04: staff-only metadata/priced revisions, expected revision + reason +
  audit/idempotency, fail-closed guards.
- OD-05/06: pre-production cancellation request/withdraw/review with mandatory
  reasons, no self-approval, post-production fail-closed, no refund execution.
- OD-07/08: contact snapshot always; delivery address required, pickup address
  optional; immutable address snapshot; server-generated
  `ORD-<32 uppercase UUID hex>`.
- OD-09/10: exact seven permission codenames, no auto grants, admin read-only;
  staff append-only notes with explicit visibility, max 4000 chars, audit
  without note body.
- OD-11: five env-configurable order throttle scopes with documented non-secret
  defaults and `.env.example` entries.
- OD-12/13: schema/docs public convention unchanged; infrastructure
  verification remains tracked debt.
- OD-14: sequential implementation authorized by the owner; this report
  requests acceptance of Sprint 4 and records the baseline recommendations for
  explicit confirmation.

Explicit owner confirmations still recommended: OD-01..OD-14 as implemented;
staff role-to-permission mapping and operational assignees; shared-cache/Redis
and infrastructure verification; later-sprint ownership of payment, refund,
production-stop and delivery lifecycles.

## 10. Process compliance and next step

- No commit, push, tag, branch, stash, deployment or production change.
- No real payment/refund/SMS/provider transaction; guest ordering remains
  disabled.
- No test weakened/deleted; no unresolved debt concealed.
- Next: Sprint 5 (Files & Prepress) per official roadmap/specification, planned
  and implemented sequentially through Sprint 9. Comprehensive independent audit
  remains deferred until after Sprint 9.
