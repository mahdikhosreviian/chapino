# Chapino Backend - Sprint 4 (Orders) Proposed Implementation Plan

- **Date:** 2026-12-21
- **Status:** **REVISED PROPOSAL - BINDING OWNER DECISIONS 1-10 APPLIED;
  REMAINING RECOMMENDATIONS AWAITING OWNER CONFIRMATION; IMPLEMENTATION NOT
  AUTHORIZED.** The owner reviewed the six-phase structure and accepted it as
  the proposed implementation structure, but explicitly stated implementation
  is not yet authorized. Binding decisions 1-10 are applied throughout this
  document. Refined recommendations for the remaining policy decisions are in
  `docs/sprint-4-owner-decisions.md`; those recommendations are not approved
  until the owner confirms them. No Sprint 3 code, migration, test, setting,
  dependency or existing Sprint 3 documentation was changed.
- **Companion document:** `docs/sprint-4-owner-decisions.md` contains the
  detailed recommendation for each unresolved policy (exact proposed rule,
  alternatives, recommended option, security/financial/operational
  consequences, required permissions, and database constraints/tests).
- **Authoritative roadmap:** `Chapino_Backend_Full_Specification_v1.0.txt`
  Section 24 ("Sprint 4 - Orders") and Section 8 ("Orders (orders)"), read
  together with cross-cutting Sections 0-2, 4-7, 15, 20-25 and the accepted
  Sprint 3 contracts in `docs/sprint-3-report.md`.
- **Roadmap finding:** Sprint 3 Phases 1-6 are complete and accepted. The
  specification defines Sprint 4 as **Orders**, but the repository contains no
  official detailed/phased Sprint 4 plan. This document converts the official
  scope into a proposed phased plan for owner review. It does not add scope
  beyond the specification; every policy-dependent point is marked as a binding
  owner decision or a recommendation awaiting confirmation.
- **Approval gate:** No phase below is authorized. The project owner must
  review the remaining recommendations in `docs/sprint-4-owner-decisions.md`,
  confirm or revise them, and explicitly authorize Sprint 4 (either all phases
  sequentially or phase-by-phase). Until then, **STOP**.
- **Process restrictions:** No commit, push, tag, branch, deployment,
  production access or production modification. No real credentials, secrets,
  real customer/order data, paid provider calls or external integrations. No
  new third-party dependency or PostgreSQL extension without explicit owner
  approval. PostgreSQL is the reference and acceptance database; SQLite must
  not be used for meaningful verification.

## 1. Official roadmap scope and relationship to Sprint 3

### 1.1 Official Sprint 4 scope

The specification's Sprint 4 roadmap entry names:

- Multi-item orders (multi-product basket).
- Online and in-person orders.
- Order status lifecycle.
- Status/history tracking.
- Order revision and cancellation.
- Quote-to-order conversion.

Section 8 details the domain models and capabilities:

- Models: `Order`, `OrderItem`, `OrderStatusHistory`, `OrderNote`,
  `OrderSource`, `OrderCancellationRequest`, `OrderRevision`, `OrderEvent`,
  `OrderContactSnapshot`, `OrderAddressSnapshot`.
- Channels: `online`, `in_person`, `admin_created`.
- Capabilities: multi-item basket; per-item specification and price snapshot;
  staff in-person order entry; order linked to a customer; guest ordering only
  if policy is approved; proforma/quote recording; order confirmation;
  revision with version and difference; cancellation with reason and
  production/payment status review; internal notes and customer-visible
  messages; reorder; custom/outside-catalog product request; multi-destination
  orders if supported; complete status history.
- Rules: state-machine-controlled transitions; every transition recorded in
  `OrderStatusHistory`; confirmed orders snapshot product, price, contact and
  address data; orders with started production must not be simply deleted or
  cancelled and require an approved stop/cancellation/cost process; order
  status is an aggregate view and must not replace independent payment,
  production or delivery status lifecycles.

### 1.2 Relationship to the accepted Sprint 3 implementation

Sprint 3 already provides the immutable pricing contract Sprint 4 must consume:

- Persisted `PriceQuote` with statuses `issued`, `accepted`, `cancelled`,
  `superseded`; immutable header/items/adjustments/snapshot and
  `snapshot_hash`; currency `TOM`; integer Toman totals.
- `PriceQuoteItem` snapshots including product/service target, quantity,
  production method, attribute/schema/input snapshots, applied rule versions,
  internal and customer-visible breakdowns.
- `verify_quote_integrity()` and canonical snapshot/hash helpers.
- Existing `PriceQuoteRequest` intake and staff review workflow; requests
  cannot be converted directly to orders.
- Existing minimal append-only `apps.audit` (`record_audit`) for
  same-transaction audit records.

**Proposed boundary:** Sprint 4 will not modify `backend/apps/pricing/**` or
`backend/apps/audit/**` implementation, migrations or tests. Quote conversion
is owned by `apps.orders` and records conversion through an order-side unique
reference to the accepted `PriceQuote`; it does not add a `converted` status to
`PriceQuote`. Any request to change Sprint 3 behavior (for example a
`converted` quote status or customer direct quote issuance) requires a separate
explicit owner authorization and must not be smuggled into Sprint 4. Additive
wiring in project settings/common exception mapping/OpenAPI metadata is allowed
only in authorized Sprint 4 phases and must leave Sprint 3 behavior and tests
unchanged.

### 1.3 Proposed scope

In scope after explicit authorization:

- New `apps.orders` domain with models, constraints, indexes, PostgreSQL
  integrity/immutability triggers, migrations, services, selectors, locking,
  idempotency, permissions, serializers, APIs, read-only admin and tests.
- Quote-to-order conversion from an accepted persisted `PriceQuote` without
  recalculation, copying the accepted immutable Sprint 3 quote snapshot into
  order items. Currency is integer Toman (`TOM`) at the payable boundary; no
  floating-point money.
- Order creation paths for authenticated customers (`online`) and authorized
  staff (`in_person`, `admin_created`) through the accepted-quote conversion
  path. Guest ordering is disabled; only authenticated customers can create
  orders.
- Order status state machine, initial status handling, append-only status
  history, lifecycle events and snapshots. Payment, files/prepress,
  production, delivery and refund statuses are reserved for their future
  owning modules and are not faked in Sprint 4.
- Immutable order revisions with version numbers, server-computed differences,
  optimistic concurrency and audit. Metadata-only revisions are separate from
  priced revisions; any price/item change requires a new accepted quote and
  required approval, never silent modification of an accepted quote or
  historical order price.
- Pre-production cancellation request/review workflow with reason, permissions,
  state-machine guards and no hard deletion. Cancellation after production
  starts is fail-closed pending an owner-approved production-stop process.
  Refund execution is outside the Orders domain and is not simulated or
  implemented here.
- Internal/customer-visible notes with strict redaction.
- Contact/address snapshots from customer data or approved staff input,
  immutable per revision.
- Audit records for sensitive order actions using the existing `apps.audit`
  service in the same transaction.
- Customer and staff APIs under `/api/v1/orders/`, OpenAPI schema, strict
  permissions, idempotency, throttles, pagination/filter/search/ordering and
  structured errors.
- PostgreSQL unit/integration/API/security/concurrency/regression tests,
  documentation and the mandatory Sprint 4 report.

Explicitly deferred/out of Sprint 4 implementation per binding owner decisions:
reorder, multi-destination orders, and custom/out-of-catalog order workflow.
Tax/VAT, default shipping rates or unapproved shipping charges, payment
capture, and refund execution are out of scope.

### 1.4 Binding owner decisions applied (2026-12-21)

The following owner decisions are binding for Sprint 4 and are reflected
throughout this plan. They are not open for implementation-time re-litigation.

| # | Binding owner decision | Sprint 4 consequence |
| --- | --- | --- |
| 1 | Guest ordering remains disabled. Only authenticated customers can create orders. | No guest/anonymous order route, no nullable-customer order path. Orders require a saved customer. Staff-created orders still link to a customer. |
| 2 | Currency is integer Toman (`TOM`) at the payable amount boundary. Never use floating-point money. | All payable totals are integer `*_toman` columns/serializers; `Decimal` only for non-money quantities/rates; no floats, booleans or non-finite values accepted for money. |
| 3 | Quote-to-order conversion must use the accepted immutable Sprint 3 quote snapshot without recalculating prices. | Orders copy the accepted `PriceQuote` snapshot/hash/totals exactly; no recalculation, no client prices, no parallel manual-price path, no pricing code changes. |
| 4 | Tax/VAT is out of scope. | No tax/VAT fields, rates, calculation or display in Sprint 4. Totals come from the quote snapshot as-is. |
| 5 | No default shipping rates or unapproved shipping charges. | No shipping-rate calculation, default shipping fee or invented delivery charge. Any shipping charge would require a separately approved policy/quote line; baseline has none. |
| 6 | Reorder is deferred. | No reorder endpoint, permission, service, model or test requirement in Sprint 4. |
| 7 | Multi-destination orders are deferred. | One immutable address snapshot per order revision; no multi-destination tables/APIs in Sprint 4. |
| 8 | Custom/out-of-catalog order workflow is deferred. | No direct quote-request-to-order conversion and no custom order workflow in Sprint 4. Existing pricing request/quote flow is unchanged; orders convert only from accepted quotes. |
| 9 | Any price change must go through a new quote and the required approval process. Never silently modify an accepted quote or historical order price. | Priced revisions require a new accepted `PriceQuote` and approval; old revisions/items/accepted quotes are immutable. No direct staff/client price edit. |
| 10 | Refund execution is outside the Orders domain and must not be simulated or implemented here. | No refund gateway, refund ledger, payment capture or simulated refund in Sprint 4; refund statuses are reserved for future Finance integration. |

Policy-gated specification capabilities not covered by the binding decisions
above remain recommendations pending owner confirmation in
`docs/sprint-4-owner-decisions.md`: state machine and initial statuses,
conversion expiration, revision/re-approval rules, cancellation and
production-stop/cost recording, contact/address snapshot requirements, order
number strategy, permission codenames/role mapping, notes, throttles, and
schema/docs gating. Until confirmed, the corresponding behavior fails closed or
remains unimplemented.

### 1.5 Out of scope / non-goals

- No Files/Prepress (Sprint 5), Production/Machines/Inventory (Sprint 6),
  Purchasing/Finance/Delivery (Sprint 7), CRM/Support/Notifications/Reports/
  full Audit (Sprint 8), frontend integration/E2E/load/backup/staging
  (Sprint 9).
- No payment capture, payment gateway, payment allocation, invoices, refund
  execution, refund simulation, Toman/Rial conversion, cash/credit ledger or
  financial reconciliation.
- No production scheduling, machine assignment, inventory reservation, stock
  movement or actual production cost calculation; post-production stop/cost
  recording is fail-closed/deferred as detailed in
  `docs/sprint-4-owner-decisions.md`.
- No file upload/storage, prepress checks, file approval or production start.
- No tax/VAT, shipping-rate calculation, default shipping fee, loyalty/
  marketing rules or invented cancellation/refund fees.
- No reorder, multi-destination orders, custom/out-of-catalog order workflow or
  direct quote-request-to-order conversion (deferred by binding owner
  decisions 6-8).
- No modification of accepted quotes or historical order prices; no silent
  price change (binding decision 9).
- No guest/anonymous orders, public estimate, notifications/Celery tasks,
  support chat or CRM changes.
- No real customer, order, tariff or operational data seeded; tests use
  synthetic fixtures only.
- No modifications to completed Sprint 3 implementation/tests/migrations.
- No independent comprehensive Sprint 3 audit during Sprint 4 implementation.

## 2. Baseline, dependencies and carried-forward debt

### 2.1 Existing baseline

- Sprint 3 Phases 1-6 are complete and accepted by the owner.
- Last verified baseline: **444 tests passed on PostgreSQL**; 175 Sprint 0-2
  tests + 269 Sprint 3 tests; overall coverage 94%, `apps/pricing` 97%;
  `manage.py check`, migration check, `pip check`, `compileall`, OpenAPI
  validation and production `check --deploy` with temporary check-only
  environment were clean.
- PostgreSQL is the reference database. Redis/shared cache, Celery
  worker/beat, Docker/Linux/Nginx/TLS, CI, load testing, backup/restore and
  browser E2E remain unverified locally.

### 2.2 Dependencies on existing modules

| Dependency | Contract used by Sprint 4 | Boundary |
| --- | --- | --- |
| `apps.pricing` | Read persisted `PriceQuote`/items/adjustments/snapshots; verify integrity; enforce one conversion per quote in orders; existing `PriceQuoteRequest` workflow remains unchanged for quote intake/traceability only (no direct order conversion/custom order workflow in Sprint 4); call existing pricing services when a new quote is required for a priced revision. | Do not modify pricing code, models, migrations, APIs or tests. Do not recalculate prices in orders. Do not trust client prices. No reorder. |
| `apps.customers` | `Customer`, `CustomerAddress`, customer profile ownership (`customer__user`), customer contact data for snapshots. | Read-only use; no CRM/credit/organization expansion. |
| `apps.catalog` | Product references and snapshots copied from quotes; product archival must not alter historical orders; PROTECT links prevent destructive deletion where referenced. | No catalog schema changes; no catalog admin restriction work unless separately authorized. |
| `apps.accounts` | Custom user, `IsStaffUser`, `HasCustomerProfile`, `DjangoModelPermissionsWithView`; exact staff permission checks. | No automatic role-to-permission assignment; no auth changes. |
| `apps.audit` | `record_audit()` append-only same-transaction audit and sanitizer. | Reuse service; no full audit API/security-event work. |
| `apps.common` | `BaseModel`/`UserTrackedModel`, UUID IDs, error envelope, request IDs, pagination/filter/search/ordering, health/API conventions. | Additive order error mapping only; keep existing pricing behavior/tests unchanged. |
| Project settings/OpenAPI | Additive registration of `apps.orders`, order throttle scopes and enum overrides in authorized phases. | No Sprint 3 behavior changes; `.env.example` changes only if new non-secret environment settings are approved. |

### 2.3 Carried-forward technical debt (must remain tracked)

- Sprint 2 debt: catalog Django Admin bypasses some service validation; some
  cross-table catalog rules enforced only in services/API; catalog presets not
  revalidated after schema changes; staff role-to-permission mapping undefined;
  supplier domain, product workflow/service availability, customer-selected
  catalog attribute records, binary storage strategy, production timezone,
  payment/refund/shipping/credit/guest/offline policies, real SMS provider,
  production environment, CI/Redis topology and retention policies remain open.
- Sprint 3 debt: no `btree_gist`/database exclusion constraint for overlap;
  advisory locks are cooperative/service-path only; no `Idempotency-Key` on
  pricing configuration/publish/retire/tier writes; configuration write mixins
  lack explicit row lock/refetch; no customer direct quote issuance; API
  concurrency evidence is service-layer; throttling depends on cache (locmem in
  tests; Redis unverified); schema/docs endpoints remain public/unthrottled;
  real pricing configuration and service-code allow-list unseeded; currency
  `TOM` remains unconfirmed as final client-facing string; UUID-derived quote
  numbers; 24-hour quote validity is a technical default; snapshot schema
  evolution strategy deferred; no tax/VAT; no anonymous/guest quotes; residual
  uncovered defensive branches.

Binding owner decisions 1-10 resolve the following for Sprint 4: guest
ordering disabled; integer Toman (`TOM`) payable boundary; no tax/VAT; no
default/unapproved shipping charges; refund execution outside Orders; reorder,
multi-destination and custom order workflow deferred. Carried-forward Sprint
3 documentation is intentionally unchanged; remaining unresolved items are
tracked as OD-01..OD-14 in `docs/sprint-4-owner-decisions.md`.

- Unverified infrastructure: real OTP/SMS provider, Redis/shared cache,
  Celery worker/beat, Docker, Linux production, Nginx/TLS, CI, load testing,
  backup/restore, browser E2E and authenticated production HTTP flows.

## 3. Design principles and invariants

- Business writes live in `apps.orders.services`; complex reads live in
  `apps.orders.selectors`; views/serializers stay thin. No Django signals for
  order, lifecycle, revision, cancellation or audit-critical logic.
- **Single pricing source:** every order item price must originate from an
  accepted persisted `PriceQuote` snapshot (Sprint 3 immutable contract).
  Orders never recalculate prices, never trust client-supplied prices/totals/
  status/customer/group/currency, and never provide a parallel manual-price
  path. Pricing changes must go through the existing pricing services/
  permissions/audit and produce a new quote.
- **No unwanted recalculation:** quote conversion copies immutable item,
  adjustment, total, currency, snapshot hash and rule/version references into
  order snapshots. Later catalog or tariff changes must not alter historical
  orders.
- **One conversion per quote:** a persisted quote can produce at most one order,
  enforced by a PostgreSQL unique constraint on the order-side quote reference
  (and service locking/checks). A quote already converted cannot be converted
  again; order revision/cancellation rules apply instead.
- **Immutability and append-only history:** confirmed order financial data,
  item snapshots, revisions, status history, events, contact/address snapshots
  and idempotency records are immutable/append-only. Orders are never
  hard-deleted; cancellation/revision preserves all prior versions and audit.
- **Binding financial boundaries:** integer Toman (`TOM`) at the payable
  amount boundary; `Decimal` for quantities/rates only; no floats; totals
  invariant `grand_total_toman = subtotal_toman + adjustments_total_toman`;
  no tax/VAT; no default shipping rates or unapproved shipping charges; no
  payment capture; refund execution is outside Orders and is not simulated;
  reorder, multi-destination orders and custom order workflow are deferred.
- **Price-change rule:** any price or priced-item change requires a new
  persisted quote through the pricing domain and the required approval
  process. An accepted quote, historical order revision or historical order
  item price is never silently modified. Customers cannot write order prices
  or totals directly; staff cannot bypass pricing through Orders.
- **State machine fail-closed:** only owner-approved transitions are allowed;
  unknown states/transitions/actors fail closed. Order status is an aggregate
  order workflow state and must not replace future independent payment,
  production or delivery status lifecycles.
- **Authorization fail-closed:** customers access only their own orders and
  can never use staff routes; staff require exact Django/custom permissions;
  no permission is auto-assigned by role. Admin is read-only/disabled so it
  cannot bypass services.
- **Idempotency and PostgreSQL integrity:** sensitive create/convert/revision/
  cancellation/transition/note actions require idempotency keys, row locks and
  atomic transactions; PostgreSQL constraints/triggers are the final backstop.
  Correctness never depends on Redis/cache.
- **Data protection:** customer/staff serializers redact internal notes,
  internal costs/breakdowns, staff-only fields, raw snapshots/hashes and other
  customers' data. Audit payloads never contain passwords, tokens, secrets or
  payment-card data.

## 4. Proposed domain model (`apps.orders`)

All models use UUID primary keys and `BaseModel` timestamps (UTC). Exact field
definitions will be finalized in Phase 2 without changing the rules below. No
seed data is created.

| Model | Proposed responsibility and key rules |
| --- | --- |
| `Order` | Aggregate root: unique nonblank immutable `order_number` (recommended format in `docs/sprint-4-owner-decisions.md` OD-08), required `customer` (`PROTECT`; guest ordering disabled by binding decision 1), optional `customer_group` snapshot (`PROTECT`), `status` (approved status vocabulary), `currency` fixed `TOM`, integer Toman `subtotal_toman`/`adjustments_total_toman`/`grand_total_toman` with non-negative and total-invariant checks, `current_revision_number >= 1`, lifecycle metadata (confirmation/cancellation/on-hold timestamps/actors/reason as approved), actor attribution and request ID. No hard delete; confirmed financial fields immutable and changed only by creating a new revision. |
| `OrderSource` | One-to-one with `Order`; `channel` in `online`/`in_person`/`admin_created`; `quote` one-to-one `PROTECT` to `pricing.PriceQuote` (unique single initial conversion per quote; required); optional `quote_request` `PROTECT` traceability link only, never a direct conversion path; immutable after creation. Channel is set by the service/route, never trusted from a customer payload. No reorder/custom/multi-destination fields. |
| `OrderRevision` | Immutable versioned order snapshot: `order` (`PROTECT`), `revision_number >= 1` unique per order, linear `previous_revision` (`PROTECT`, unique successor backstop), nullable `source_quote` (`PROTECT`) required only for priced revisions and pointing to a new accepted quote (never reuse a quote used by an order or earlier revision), `fulfillment_mode` (`delivery`/`pickup`) as recommended in OD-07, mandatory change reason for revisions after revision 1 (bounds recommended in OD-04), actor/request ID, canonical `snapshot` JSON without floats, `snapshot_hash`, bounded server-computed `diff` JSON, timestamps. Revision 1 is created atomically with the order from the initial accepted quote. Old revisions/items are never mutated or deleted. |
| `OrderItem` | Immutable line snapshot belonging to an `Order` and `OrderRevision`: `line_number` unique per revision, `item_kind` (product/service), product/service-code references copied from quote with `PROTECT` where applicable, quantity > 0, selected production method, attribute/schema/input/pricing snapshot copied exactly from the source quote item, customer-visible breakdown, integer Toman line total, `currency=TOM`, optional source quote item `PROTECT` link. At most one target kind; no recalculation; no direct price writes. |
| `OrderContactSnapshot` | One-to-one immutable snapshot linked to the order revision: receiver/contact name, normalized phone and approved contact fields copied from customer/approved staff input; required for every order/revision; bounded, validated, no secrets. Exact recommendation in OD-07. |
| `OrderAddressSnapshot` | One-to-one immutable snapshot linked to the order revision: receiver name, phone, province, city, postal code, address line copied from the customer's own address or approved staff input; single address snapshot per revision (multi-destination deferred by binding decision 7). Required for `delivery`; optional only for explicit `pickup` per OD-07. |
| `OrderStatusHistory` | Append-only transition history: `order` (`PROTECT`), `sequence >= 1` unique per order, nullable `from_status` (initial creation only), `to_status`, actor or explicit system actor, reason, request ID, timestamp. Every status change including initial status is written atomically; update/delete rejected by trigger. |
| `OrderNote` | Order note with `visibility` (`internal`/`customer_visible`), mandatory nonblank bounded body, staff author (`PROTECT`), order (`PROTECT`), timestamps. Recommended append-only (corrections via new note); customer responses include only `customer_visible` notes; customers cannot write notes in Sprint 4. No support/chat functionality. |
| `OrderCancellationRequest` | Pre-production cancellation workflow record: `order` (`PROTECT`), requester (`PROTECT`), mandatory reason, recommended statuses `pending`/`approved`/`rejected`/`withdrawn`, recorded prior order status for restore-on-reject/withdraw, reviewer/decision reason/reviewed timestamp. Partial unique constraint: at most one `pending` request per order. No hard delete; decision is audited. Post-production cancellation fails closed; production-stop/cost recording is deferred/fail-closed per OD-06. |
| `OrderEvent` | Append-only internal domain event log: `order` (`PROTECT`), `sequence` unique per order, `event_type`, actor/system, safe bounded payload, request ID, timestamp. Used for lifecycle traceability/future notification integration; no Celery/notification sending in Sprint 4. |
| `OrderIdempotencyRecord` | Supporting append-only idempotency record (same pattern as Sprint 3, app-local to avoid modifying pricing): actor FK, `actor_scope`, `operation`, `idempotency_key`, `request_hash`, `result_type`, `result_id`, `response_hash`; unique `(actor_scope, operation, idempotency_key)`; hash-format checks; immutable trigger. |

No reorder, multi-destination, custom-workflow, production-stop or incurred-cost
models/APIs are implemented in Sprint 4 under the binding owner decisions and
recommended deferral. If the owner later authorizes supporting production-stop
or incurred-cost records, they require a separate approved scope change with
their own constraints/tests. The fail-closed production-started cancellation
guard still applies in Sprint 4 (see OD-06).

Proposed status vocabulary from the specification:

`draft`, `awaiting_quote`, `quote_sent`, `awaiting_customer_approval`,
`awaiting_payment`, `paid`, `awaiting_file`, `prepress_review`,
`awaiting_file_revision`, `awaiting_production`, `in_production`,
`quality_control`, `ready_for_delivery`, `shipped`, `delivered`, `completed`,
`cancellation_requested`, `cancelled`, `refund_pending`, `refunded`, `on_hold`,
`rejected`.

Status ownership: Sprint 4-active states are `awaiting_payment` (initial after
accepted-quote conversion), `on_hold`, `cancellation_requested` and `cancelled`.
All other statuses are reserved for future owning modules or future approved
workflows and are not reachable via Sprint 4 active transitions. The exact
recommended transition matrix and initial-status table are in
`docs/sprint-4-owner-decisions.md` (OD-01/OD-02) pending owner confirmation.
No payment, production, delivery, refund or custom-workflow side effect may be
faked in Sprint 4.

Database/trigger backstops proposed:

- Unique: `Order.order_number`; `OrderSource.order`; `OrderSource.quote`;
  `(OrderRevision.order, revision_number)`; unique successor per previous
  revision; `(OrderItem.revision, line_number)`;
  `(OrderStatusHistory.order, sequence)`; `(OrderEvent.order, sequence)`;
  one pending cancellation request per order; idempotency scope/operation/key.
  A quote may be used by at most one order or revision (unique
  `OrderSource.quote` plus trigger/service check against
  `OrderRevision.source_quote`).
- Check constraints: valid enum values; nonblank numbers/codes; order number
  format; non-negative integer Toman amounts; total invariant; currency `TOM`;
  positive revision/line/sequence/quantity values; target-kind exclusivity
  where applicable; cancellation/status metadata consistency; required
  contact snapshot and address snapshot consistency with `fulfillment_mode`.
- PostgreSQL triggers (no extensions): prevent update/delete of immutable
  revisions/items/snapshots/history/events/source/idempotency rows and decided
  cancellation records; prevent hard delete of orders; protect confirmed order
  financial/snapshot content; enforce latest status-history consistency at
  transaction end where feasible; enforce append-only cost/stop records only if
  separately authorized later. Direct-write gaps that triggers cannot fully
  cover must be documented honestly as residual debt, not hidden.
- Read-only/disabled Django Admin for all order models; no add/change/delete
  bypass. No `btree_gist`/exclusion extension planned; if a future need arises,
  explicit owner approval is required.

## 5. Proposed lifecycle, conversion, revision and cancellation rules

### 5.1 State machine and history (recommended; owner confirmation pending)

- Implement the transition matrix as explicit code/config constants in
  `apps.orders.state_machine`, not database-editable rules. Each transition
  declares allowed source/target, actor/domain, required reason and whether it
  is active in Sprint 4 or reserved for a future owning module. The complete
  recommended status list, transition matrix and initial-status table are in
  `docs/sprint-4-owner-decisions.md` OD-01/OD-02.
- Recommended Sprint 4-active transitions:
  - Quote conversion creation -> `awaiting_payment` for `online`, `in_person`
    and `admin_created` channels (initial history row with `from_status=null`).
  - `awaiting_payment` <-> `on_hold` (staff hold/resume with mandatory reason).
  - `awaiting_payment` or `on_hold` -> `cancellation_requested` (customer own
    order or staff requester; mandatory reason).
  - `cancellation_requested` -> `cancelled` (reviewer approval; mandatory
    decision reason; pre-production guard passes).
  - `cancellation_requested` -> recorded previous status (`awaiting_payment` or
    `on_hold`) on reviewer rejection or requester withdrawal.
  - No direct transition to `cancelled` without a cancellation request; no
    transitions to payment, file/prepress, production, delivery, refund or
    custom-workflow statuses in Sprint 4.
- Reserved future-domain statuses/transitions (defined in the recommended
  matrix but inactive in Sprint 4): `draft`, `awaiting_quote`, `quote_sent`,
  `awaiting_customer_approval`, `rejected` (future pre-quote/custom workflow);
  `paid`, `refund_pending`, `refunded` (Sprint 7 Finance; refunds outside
  Orders); `awaiting_file`, `prepress_review`, `awaiting_file_revision`
  (Sprint 5); `awaiting_production`, `in_production`, `quality_control`,
  `ready_for_delivery` (Sprint 6); `shipped`, `delivered`, `completed`
  (Sprint 7 Delivery). They must not be faked or driven by arbitrary staff
  status input in Sprint 4.
- Every transition service call locks the order, checks current status and
  expected revision, validates permission/reason, appends `OrderStatusHistory`
  and `OrderEvent`, updates `Order.status`, writes audit and idempotency in one
  atomic transaction. Unknown/disabled/ambiguous transitions fail closed.
- `Order.status` is an aggregate order workflow view; independent payment,
  production and delivery lifecycles remain future domains and are never
  represented as authoritative Sprint 4 fields. Cancellation after production
  starts is fail-closed per OD-05/OD-06.

### 5.2 Quote-to-order conversion (binding decision 3; eligibility recommendation in OD-03)

- Source must be a persisted `PriceQuote` with status `accepted`, passing
  `verify_quote_integrity()`, belonging to the target customer, currency
  `TOM`, with valid integer Toman totals. A `PriceQuoteRequest` or issued/
  cancelled/superseded quote cannot convert directly. Staff must use the
  existing pricing acceptance flow/permissions if a quote is still issued.
- Copy the exact accepted quote item/adjustment/total/currency/snapshot/hash/
  rule-version data into order revision 1/items; **no recalculation** and no
  price input from client. Store the quote once via `OrderSource`; unique
  constraint enforces one conversion per quote.
- Recommended eligibility/expiration rule (OD-03): conversion is allowed only
  while the accepted quote is within its validity window at conversion time
  using PostgreSQL database time; an expired accepted quote fails closed and
  requires a new quote/approval. No new quote is created and no accepted quote
  is modified by Orders. Owner must confirm this recommendation; if the owner
  selects acceptance-time-only expiry, that alternative is documented in
  OD-03 and must not be mixed with the recommended rule.
- Contact/address snapshots follow OD-07: customer uses own records, staff uses
  customer records or approved staff input; client cannot supply another
  customer's address or arbitrary totals/status. No tax/VAT, no default
  shipping rates, no shipping charge calculation.
- Concurrent conversion is serialized with idempotency locking plus quote row
  locking; the unique `OrderSource.quote` constraint is the final database
  backstop. Same key + identical payload replays the original order; different
  payload conflicts. A quote already converted cannot produce a second order.

### 5.3 Order revisions (binding decision 9; detailed recommendation in OD-04)

- Revisions are immutable snapshots; each creates a new `OrderRevision` with
  incrementing number, full item/contact/address snapshot, canonical hash and
  server-computed diff, and moves the order's current revision atomically under
  an order row lock and expected-revision check. Old revision/items are never
  mutated or deleted.
- Staff with `orders.revise_order` create revisions; customers cannot directly
  create or modify revisions. Customer re-approval for any priced/item change
  is via acceptance of a new quote in the existing pricing flow.
- Metadata-only revisions (contact/address/fulfillment changes with no priced
  change) require mandatory reason, permission, audit and expected revision;
  priced revisions (any product/service/quantity/specification/adjustment/
  total change) require a new persisted `PriceQuote` accepted through the
  pricing domain and its required approval process. Orders copy the new
  accepted quote snapshot exactly and never recalculate or accept client/staff
  price fields. A quote already used by an order/revision cannot be reused.
- Allowed statuses recommendation (OD-04): pre-production, non-cancellation
  states (Sprint 4 active: `awaiting_payment`, `on_hold`; future pre-production
  states only when their owning modules exist). Revisions fail closed in
  `cancellation_requested`, terminal states, production-started states and
  after delivery/completion.
- No automatic payment collection or refund execution on price difference;
  Finance handles future financial settlement outside Orders. No reorder.

### 5.4 Cancellation (binding decision 10; recommendations in OD-05/OD-06)

- `OrderCancellationRequest` supports request -> review -> approved/rejected/
  withdrawn with mandatory reason (optional reason on withdrawal as proposed in
  OD-05), actor/permission checks, order row lock, state machine validation,
  history/event/audit/idempotency, and no hard deletion. At most one pending
  request per order.
- Pre-production active Sprint 4 cancellation: customers may request
  cancellation of their own order in `awaiting_payment`/`on_hold`; staff with
  `orders.request_order_cancellation` may request on behalf; staff with
  `orders.review_order_cancellation` approve/reject. Request moves the order to
  `cancellation_requested`; approval -> `cancelled`; rejection/withdrawal
  restores the recorded prior status with history/audit.
- Post-production cancellation: once production starts (`in_production` or
  later production/post-production statuses, or a production-started marker),
  simple cancellation is forbidden and fails closed. It requires an
  owner-approved production-stop/cost process; Sprint 4 does not enable that
  process because production belongs to Sprint 6 (OD-06). No hard delete.
- Refund execution is outside Orders and is not simulated or implemented.
  Sprint 4 does not create payment/refund records or set `refund_pending`/
  `refunded`; Finance will own those statuses/processes in a future sprint.
- Recommended separation-of-duties and actor rules are detailed in OD-05;
  permission codenames and role mapping are in OD-09.

### 5.5 Notes, events and deferred capabilities

- Notes: staff-authored in Sprint 4 with `orders.add_ordernote`; `internal`
  notes are staff-only, `customer_visible` notes may appear in customer order
  responses. Recommended append-only (OD-10); customers cannot write notes in
  Sprint 4; customer messaging is deferred to Support/Sprint 8.
- Events: append-only order-domain events written atomically; no notifications
  or Celery tasks in Sprint 4.
- Custom/out-of-catalog order workflow: deferred by binding decision 8. No
  direct request conversion and no `awaiting_quote`/draft order workflow in
  Sprint 4; existing pricing request/quote flow remains unchanged.
- Reorder: deferred by binding decision 6; no endpoint, permission, service,
  model or test requirement in Sprint 4.
- Multi-destination: deferred by binding decision 7; single immutable address
  snapshot per order revision.
- Production-stop/cost recording: fail-closed guard only in Sprint 4; full
  post-production stop/cost workflow is deferred to the future owning module
  unless the owner separately authorizes a scope change (OD-06).

## 6. Proposed API, permissions, throttles and audit

### 6.1 Proposed API surface (`/api/v1/orders/`)

Exact request/response shapes will be finalized in Phase 4 without changing
the security rules below. All endpoints require authentication; no guest or
anonymous order endpoint exists.

**Customer routes** (`IsAuthenticated + HasCustomerProfile`, own data only):

| Method/path (proposed) | Purpose | Idempotency |
| --- | --- | --- |
| `GET /orders/` | List own orders (redacted summary; filter status/date; controlled ordering/pagination). | N/A |
| `GET /orders/{id}/` | Own order detail with items, customer-visible notes, status history; cross-owner/missing returns generic 404. | N/A |
| `POST /orders/from-quote/` | Convert own accepted, unexpired quote to order; server verifies ownership/integrity; no client prices/status. | Required |
| `POST /orders/{id}/cancellation-requests/` | Request cancellation of own eligible pre-production order with mandatory reason. | Required |
| `POST /orders/{id}/cancellation-requests/{request_id}/withdraw/` | Withdraw own pending cancellation request; restore prior status. | Required |

No customer reorder, custom-order, direct revision, note-writing or guest route
exists in Sprint 4.

**Staff routes** (`IsStaffUser` + exact Django/custom permissions):

| Method/path (proposed) | Purpose | Idempotency |
| --- | --- | --- |
| `GET /orders/admin/` | List/filter/search/order all orders with appropriate view permission. | N/A |
| `GET /orders/admin/{id}/` | Staff order detail (redacted per serializer/permission). | N/A |
| `POST /orders/admin/from-quote/` | Convert an eligible accepted quote for its customer with `in_person`/`admin_created` channel; channel set server-side. | Required |
| `POST /orders/admin/{id}/transition/` | Service-guarded active state-machine transition (hold/resume only; cancellation uses its own routes) with expected current status/revision and reason where required; reserved transitions fail closed. | Required |
| `POST /orders/admin/{id}/revisions/` | Create immutable revision from metadata inputs or a new accepted quote with expected current revision and reason; no direct price fields. | Required |
| `POST /orders/admin/{id}/notes/` | Add internal or customer-visible note. | Required |
| `GET /orders/admin/{id}/cancellation-requests/` | List cancellation requests for authorized staff. | N/A |
| `POST /orders/admin/{id}/cancellation-requests/{request_id}/approve/` | Approve pre-production cancellation with decision reason. | Required |
| `POST /orders/admin/{id}/cancellation-requests/{request_id}/reject/` | Reject cancellation with decision reason; restore prior status. | Required |
| `POST /orders/admin/{id}/cancellation-requests/{request_id}/withdraw/` | Staff requester withdraws own pending request; restore prior status. | Required |

No reorder route or production-stop/cost route exists in Sprint 4; reserved
future capabilities fail closed/are not exposed. No generic `PATCH`/`PUT`/
`DELETE` for order totals, items, status, snapshots, source quote or history.
All writes go through services; Django Admin is read-only/disabled.

### 6.2 Proposed permissions

Reuse `IsStaffUser`, `HasCustomerProfile` and
`DjangoModelPermissionsWithView`. Recommended custom codenames and role
mapping (detailed in `docs/sprint-4-owner-decisions.md` OD-09; pending owner
confirmation; no automatic assignment):

- `orders.view_order` — staff list/detail reads.
- `orders.convert_pricequote` — staff quote-to-order conversion/create
  (`in_person`/`admin_created`).
- `orders.change_orderstatus` — staff approved active hold/resume transitions.
- `orders.revise_order` — staff revision creation (metadata or new accepted
  quote).
- `orders.add_ordernote` — staff note creation.
- `orders.request_order_cancellation` — staff cancellation request on behalf/
  withdrawal of own staff-created request.
- `orders.review_order_cancellation` — staff approve/reject cancellation
  requests.
- No `orders.reorder_order` permission in Sprint 4 (reorder deferred).
- Future production-stop/cost codenames are not created/exposed in Sprint 4
  (OD-06).

Proposed permission matrix:

| Operation | Anonymous | Customer | Staff without order permission | Staff with exact order permission | Cancellation reviewer | Revision operator |
| --- | --- | --- | --- | --- | --- | --- |
| Convert own quote to order | No | Own accepted, unexpired quote only | No | Authorized customer accepted quote only with `orders.convert_pricequote` | No implicit right | No implicit right |
| View order | No | Own orders only, customer serializer | No | `orders.view_order`, staff serializer | No implicit right | No implicit right |
| Hold/resume status | No | No | No | `orders.change_orderstatus` only for approved active transitions | No implicit right | No implicit right |
| Create revision | No | No | No | No implicit right | No implicit right | `orders.revise_order`; priced change also needs new accepted quote |
| Request/withdraw cancellation | No | Own eligible order/pending request only | No | `orders.request_order_cancellation` on behalf/own staff request | No implicit right | No implicit right |
| Approve/reject cancellation | No | No | No | No implicit right | `orders.review_order_cancellation` | No implicit right |
| Add note | No | No (deferred) | No | `orders.add_ordernote`; internal notes staff-only | No implicit right | No implicit right |

Recommended staff role mapping: Order Viewer (`orders.view_order`); Order Desk
Operator (view, convert, change status, add note, request cancellation); Order
Revision Operator (view, revise, add note); Order Cancellation Reviewer (view,
review cancellation); Order Manager (all active order permissions, with
recommended no-self-approval rule for staff-initiated requests per OD-09).
Existing groups receive no order permissions automatically; owner assigns
groups/assignees after implementation.

### 6.3 Idempotency, throttles, errors and OpenAPI

- Mandatory `Idempotency-Key` on all state-changing POST actions in the
  proposed surface. `OrderIdempotencyRecord` stores actor-scoped
  operation/key, canonical request hash and result reference; identical replay
  returns the original resource; different payload returns `409
  idempotency_conflict`; record and business write commit atomically;
  concurrent races rely on unique constraint plus controlled conflict/replay.
- Recommended throttle scopes (cache-backed defense-in-depth; never
  correctness; exact env names/defaults in OD-11 pending owner approval):
  `orders_read`, `orders_convert`, `orders_mutation`, `orders_cancel_request`,
  `orders_cancel_review`. No reorder scope. 429 responses include
  `Retry-After`; test settings override rates for deterministic tests.
- Stable controlled error codes and envelope, for example:
  `order_not_found`, `quote_not_convertible`, `quote_expired`,
  `quote_already_converted`, `quote_integrity_error`,
  `invalid_order_transition`, `transition_not_enabled`, `order_not_revisable`,
  `revision_conflict`, `cancellation_not_allowed`,
  `production_started_cancellation_forbidden`,
  `cancellation_request_exists`, `idempotency_conflict`,
  `invalid_order_input`, `order_permission_denied`. Additive mapping for
  `OrderError` must not change existing pricing error behavior; no stack
  traces/internal costs in responses.
- OpenAPI 3.0.3 schema via drf-spectacular with explicit request/response
  serializers, auth declarations, error responses, required `Idempotency-Key`
  parameters, enum overrides if needed, and successful `spectacular
  --validate`. Public schema/docs gating remains a carried-forward owner
  decision.
- Customer serializers omit internal notes, internal breakdowns/costs, staff
  actor fields, raw snapshots/hashes, audit data and other customers' data.
  Staff serializers are permission-scoped and never expose secrets/payment-card
  data. Money is integer `*_toman` plus currency; decimal quantities/rates are
  strings; timestamps are ISO 8601 UTC.

### 6.4 Audit

Use existing `apps.audit.record_audit()` synchronously inside the same
transaction as the sensitive action for at least: order creation/quote
conversion, active status transitions (hold/resume), revision creation,
cancellation request, withdrawal and decision, and note creation. Audit
includes actor or explicit system actor, action, entity type/ID, request ID,
reason where applicable and bounded safe before/after state; never passwords,
tokens, secrets, payment-card data or unnecessary PII. Note audit should not
duplicate sensitive internal note bodies. Audit failure rolls back the
sensitive action.

## 7. Concurrency, idempotency and financial/data integrity

- **Quote conversion transaction:** acquire transaction-scoped advisory lock
  for actor/operation/idempotency key; check existing idempotency record; lock
  the source `PriceQuote` row (`select_for_update`) and verify status
  `accepted`, ownership/customer, conversion-time validity (recommended
  OD-03), no prior order/revision quote use, and snapshot integrity; create
  `Order`, `OrderSource` (unique quote), `OrderRevision` 1, `OrderItem`
  snapshots, contact/address snapshots, initial `OrderStatusHistory` and
  `OrderEvent`, audit and idempotency record atomically. Rollback leaves no
  partial order/snapshot/audit/idempotency row. Concurrent conversions of the
  same quote serialize and the unique constraint ensures at most one order.
- **Lifecycle/revision/cancellation transactions:** idempotency lock -> order
  row `select_for_update` -> related revision/cancellation rows; for priced
  revisions also lock the new source quote row; validate current status/
  expected revision, allowed transition and production-started cancellation
  guard; create immutable rows, history/event, audit, idempotency atomically.
  Concurrent revisions/transitions/cancellation decisions serialize; exactly
  one wins, others get controlled conflict or idempotent replay. Stable lock
  order avoids deadlocks in covered workflows.
- **Database time and integrity:** use PostgreSQL transaction timestamp for
  lifecycle/expiry checks; never trust client timestamps. Verify quote
  integrity via existing pricing helper before copying; canonical JSON/hash
  rejects floats and unsupported types; totals invariant enforced by service
  and DB checks; all money fields are integer Toman (`TOM`).
- **No cache/Redis correctness dependency:** throttles may use cache; order
  correctness relies on PostgreSQL transactions, row/advisory locks,
  constraints and triggers.
- **Residual limitations to document:** cooperative advisory locks protect
  service paths only; direct ORM/raw writes that bypass services may bypass
  state-machine checks unless trigger-enforced; full transition-graph
  enforcement in triggers is not promised; no `btree_gist`/exclusion
  extension; direct superuser writes can bypass triggers. These limits must
  be recorded honestly in the Sprint 4 report.
- **Historical immutability and financial boundary:** test end-to-end that
  changing/retiring tariffs, catalog attributes/products or addresses after
  order creation does not change stored order snapshots, totals, hashes or
  historical revisions. Test that accepted quotes and historical order prices
  cannot be modified, any priced revision requires a new accepted quote, and
  no payment/refund side effect is created by order/cancellation/revision
  services (binding decisions 2, 3, 9, 10).

## 8. Test plan and verification (PostgreSQL only for acceptance)

Existing 444 tests must remain intact and green. No test may be deleted,
skipped, xfailed or weakened to obtain a green run. SQLite is not acceptable
for meaningful verification. New tests use synthetic fixtures only.

### 8.1 Unit tests

- State machine: every recommended active transition and every rejected/
  reserved transition, unknown status/transition fail-closed, actor/domain
  restrictions, required reasons, initial status `awaiting_payment` for all
  three creation channels, cancellation restore behavior, production-started
  cancellation guard.
- Order number strategy/collision safety and immutability, strict input
  validation, snapshot canonicalization/hash, diff computation, total
  invariants, integer Toman/currency `TOM` enforcement and rejection of
  floats/booleans/non-finite values/other currencies, quote expiry at
  conversion using database time, idempotency key/hash validation,
  ownership/permission helpers, contact/address requirements per channel/
  fulfillment mode.

### 8.2 Integration, migration and database tests

- Migrations apply/rollback cleanly on PostgreSQL; constraints reject invalid
  enums, totals, currency, invalid order number, duplicate conversion,
  duplicate quote use across orders/revisions, duplicate revision/line/history
  sequences, multiple pending cancellation requests, invalid target kinds,
  missing required contact snapshot, missing delivery address and pickup/address
  inconsistencies.
- Triggers reject update/delete of immutable history/revisions/items/
  snapshots/events/source/idempotency and decided cancellation rows; reject
  hard delete of orders; reject invalid status/history consistency; read-only
  admin cannot bypass services.
- Services: conversion copies exact accepted snapshot without recalculation;
  atomic rollback on injected failures; quote integrity tamper, issued/
  cancelled/superseded/expired/cross-customer quote conversion fail closed;
  one conversion per quote; metadata revisions create new version/diff and
  never mutate prior revision; priced revisions require a new accepted quote
  and customer re-approval; old quote/old revision reuse rejected; cancellation
  request/review/withdraw restore and post-production fail-closed guard; notes
  visibility; events and audit atomicity; quote request cannot convert
  directly; no reorder/multi-destination/custom workflow exists; no payment or
  refund side effect exists.
- Audit entries contain required actor/action/entity/time/reason/request-ID/
  before-after fields, do not duplicate sensitive internal note bodies, and
  contain no secrets/tokens/card data.

### 8.3 API, permissions and security tests

- Customer own list/detail/convert/cancellation request/withdraw; cross-
  customer IDOR returns generic 404; anonymous and guest routes denied;
  customer cannot use staff routes or staff permissions; no reorder/custom/
  multi-destination routes exist.
- Staff exact permissions/codenames and recommended role mapping for
  conversion, hold/resume, revision, notes, cancellation request/review/
  withdraw; missing permission returns 403; no automatic group/permission
  grants; read-only admin; recommended staff self-approval guard if adopted.
- Tampering matrix: client totals, prices, status, customer, group, currency,
  snapshots, override flags, unknown/duplicate fields and nested item fields
  rejected or ignored only where explicitly safe; server snapshot always
  authoritative; no tax/VAT or shipping-rate inputs accepted; no refund/payment
  fields or simulation.
- Idempotency replay/conflict, cross-actor key isolation, missing/invalid
  `Idempotency-Key`, throttle 429 + `Retry-After`, structured error envelope,
  DEBUG=False no stack traces/internal costs, redaction of internal notes/
  costs/other customers, OpenAPI schema validation and auth/error docs.
- Regression: all 444 baseline tests pass unchanged; Sprint 3 pricing/audit
  code untouched; catalog/pricing changes after order creation do not alter
  order snapshots; accepted quote and historical order price remain unchanged
  after revisions/cancellations.

### 8.4 True PostgreSQL concurrency tests

Using threaded PostgreSQL connections and synchronization barriers (not
sequential mocks), verify at least:

- Two concurrent conversions of the same accepted quote yield exactly one
  order; the other gets controlled conflict/idempotent replay.
- Concurrent identical idempotent conversion/revision/cancellation requests
  create one result and replay the same resource; same key + different payload
  conflicts.
- Concurrent revisions/status transitions/cancellation decisions serialize on
  the order row with exactly one winner and consistent history/audit;
  concurrent priced revisions using the same new quote allow at most one use.
- Lock ordering avoids deadlock in covered conversion/revision/cancellation
  workflows; database time boundary behavior (including quote expiry) is
  verified with controlled database clock/testing boundary.
- Quote conversion does not bypass pricing acceptance/override integrity
  checks; accepted quote snapshot remains unchanged; production-started
  cancellation guard cannot be bypassed by concurrent status/cancellation
  operations.

### 8.5 Required verification before Sprint 4 acceptance

- Full PostgreSQL test suite (444 existing + new tests) passes; coverage report
  with target at least 90% for new `apps.orders` modules (behavioral tests
  remain primary; no coverage gaming).
- Acceptance must demonstrate every binding owner decision 1-10: guest routes
  absent/denied; integer Toman only; exact accepted-quote snapshot/no
  recalculation; no tax/VAT; no shipping-rate/default charge; no reorder/
  multi-destination/custom workflow; priced changes require new accepted quote
  with no silent price mutation; no refund execution/simulation.
- `manage.py check`; `makemigrations --check --dry-run`; `pip check`;
  `compileall`; migration verification on PostgreSQL; OpenAPI schema
  generation/validation; production `check --deploy` with temporary
  check-only environment (no real secrets); live HTTP smoke with temporary
  server and documented locmem-cache caveat if Redis is still unavailable.
- No unverified infrastructure (Redis/Celery/Docker/Linux/Nginx/TLS/CI/load/
  backup/E2E) claimed; those remain tracked debt. No destructive operations on
  development data; test database isolated.

## 9. Proposed implementation phases and deliverables

No phase is authorized by this proposal. After owner approval, phases run
sequentially only as explicitly authorized. Each phase ends with a phase
report (`docs/sprint-4-phase-N-report.md`) and an updated consolidated
`docs/sprint-4-report.md`; owner may choose all-phases sequential authorization
or per-phase approval.

| Phase | Deliverables | Dependencies / exit criteria |
| --- | --- | --- |
| **1. Foundation and policy lock (proposed)** | Owner confirmation of remaining recommendations in `docs/sprint-4-owner-decisions.md`; create `apps.orders` foundation modules (constants, errors, approved state-machine transition table, strict input/order-number/snapshot/hash helpers, idempotency helpers) and unit tests. No models, migrations, APIs, app registration, settings changes or data. | Owner confirmation of remaining policies; binding decisions 1-10 already applied. Exit: unit tests pass; unknown/disabled transitions fail closed; existing 444 tests unchanged; no schema/API changes. |
| **2. Data model, migrations and database integrity (proposed)** | Add 10 specification models + supporting idempotency model; constraints/indexes; PostgreSQL immutability/append-only/no-hard-delete/consistency triggers; migrations (reversible); read-only/disabled admin; additive app registration; no seed data; migration/constraint/trigger tests. No reorder/multi-destination/custom/production-stop/cost models. | Phase 1 approved; owner decisions on state/initial status/contact/address/number/revision/cancellation. Exit: migrations apply/rollback on PostgreSQL; constraint/trigger tests pass; 444 baseline tests pass; `makemigrations --check` clean. |
| **3. Domain services, selectors and lifecycle (proposed)** | Accepted-quote conversion without recalculation (expiry per approved OD-03); order creation/snapshots; active state machine/status history/events; metadata and new-quote revisions/diffs; pre-production cancellation request/review/withdraw and fail-closed production-started guard; notes; idempotency/locking; audit integration; selectors; unit/integration/concurrency tests. No reorder/custom/multi-destination/production-stop/cost execution/refund simulation. | Phase 2; approved business policies; no pricing code changes. Exit: exact snapshot/no-recalc tests; one conversion per quote; atomic rollback; threaded concurrency tests pass; full PostgreSQL suite passes. |
| **4. API, permissions and OpenAPI (proposed)** | Customer/staff routes (no guest, no reorder/custom/production-stop routes); strict serializers and redaction; approved permission codenames/role mapping; mandatory `Idempotency-Key`; approved throttle scopes; error mapping; pagination/filter/search/ordering; OpenAPI annotations/schema validation; API/security/IDOR/rate-limit tests; additive settings; `.env.example` only for approved non-secret env names. | Phase 3; approved permission codenames/role mapping/throttle policy. Exit: permission/ownership/redaction/idempotency/throttle/OpenAPI tests pass; 444 baseline tests pass; no pricing behavior change. |
| **5. Tests and hardening (proposed)** | Comprehensive regression/security/edge/concurrency tests covering binding decisions and approved recommendations; fix in-scope defects; full PostgreSQL suite with coverage; Django/migration/dependency/compile/OpenAPI/deploy checks; live smoke with locmem caveat if needed; update debt register with exact residual limitations. | Phases 1-4. Exit: all verification checks pass; no unresolved critical/high in-scope defect; exact results and coverage recorded; tests preserved. |
| **6. Documentation and mandatory report (proposed)** | Update `README.md` and `docs/architecture.md` to Sprint 4 baseline only after implementation; write consolidated `docs/sprint-4-report.md` (scope, binding owner decisions, remaining approved recommendations, environment/dependencies, files changed, data model/migrations, API/permission matrix, security/concurrency/financial findings, exact verification results, defects fixed, debt register, Git/process compliance, next step) and phase reports. | Phases 1-5. Exit: docs consistent with code; complete report and debt register; **stop for explicit owner acceptance before Sprint 5**; no Sprint 5/independent audit started. |

No new external runtime dependency, PostgreSQL extension or Celery/Redis
requirement is planned. Any dependency/extension/scope change requires explicit
owner approval. `.env.example` remains unchanged unless new non-secret order
environment settings are approved in Phase 4.

## 10. Owner decisions required before/within phases

These are policy decisions, not implementation details. Until decided, the
corresponding behavior must fail closed or remain unimplemented; no fake
business rule may be invented in code or tests.

| # | Decision | Status / plan position | Needed before |
| --- | --- | --- | --- |
| 1 | Guest ordering | **BINDING:** disabled; only authenticated customers can create orders; no anonymous/guest route or nullable-customer order. | Applied |
| 2 | Currency/money | **BINDING:** integer Toman (`TOM`) at payable boundary; no floating-point money. | Applied |
| 3 | Quote conversion | **BINDING:** accepted immutable Sprint 3 quote snapshot, no recalculation. | Applied |
| 4 | Tax/VAT | **BINDING:** out of scope. | Applied |
| 5 | Shipping charges | **BINDING:** no default shipping rates or unapproved shipping charges. | Applied |
| 6 | Reorder | **BINDING:** deferred; no endpoint/permission/service/model in Sprint 4. | Applied |
| 7 | Multi-destination orders | **BINDING:** deferred; single address snapshot per revision. | Applied |
| 8 | Custom/out-of-catalog workflow | **BINDING:** deferred; no direct request-to-order conversion/custom workflow. | Applied |
| 9 | Price changes | **BINDING:** any price change requires a new quote and required approval; never silently modify accepted quote/historical order price. | Applied |
| 10 | Refund execution | **BINDING:** outside Orders; not simulated/implemented here. | Applied |
| OD-01 | Complete state machine and transition matrix, active vs reserved transitions | Recommendation in `docs/sprint-4-owner-decisions.md` OD-01; **pending owner confirmation**. | Phase 1 |
| OD-02 | Initial status for each creation path | Recommendation in OD-02 (`awaiting_payment` for online/in_person/admin_created; no other Sprint 4 creation path); **pending owner confirmation**. | Phase 1 |
| OD-03 | Quote conversion eligibility and expiration | Recommendation in OD-03 (accepted-only, ownership/integrity, conversion-time expiry check, one conversion per quote); **pending owner confirmation**. | Phase 3 |
| OD-04 | Revision permissions and customer re-approval | Recommendation in OD-04 (staff-only revisions; metadata vs priced via new accepted quote; allowed statuses); **pending owner confirmation**. | Phase 1/3 |
| OD-05 | Cancellation rules before/after production | Recommendation in OD-05 (pre-production request/review/withdraw; post-production fail-closed; no refund simulation); **pending owner confirmation**. | Phase 1/3/4 |
| OD-06 | Production-stop and incurred-cost recording | Recommendation in OD-06 (fail-closed guard in Sprint 4; stop/cost workflow deferred to Sprint 6 unless separately authorized); **pending owner confirmation**. | Phase 1/3 |
| OD-07 | Contact/address snapshot requirements | Recommendation in OD-07 (contact always; address required for delivery, optional for explicit pickup; immutable per revision); **pending owner confirmation**. | Phase 2/3 |
| OD-08 | Order number strategy | Recommendation in OD-08 (immutable collision-safe `ORD-<UUID hex>` server-generated); **pending owner confirmation**. | Phase 2/3 |
| OD-09 | Permission codenames and role mapping | Recommendation in OD-09; no automatic grants; **pending owner confirmation**. | Phase 4 |
| OD-10 | Notes policy | Recommendation in OD-10 (staff-authored append-only internal/customer-visible; customer notes deferred); **pending owner confirmation**. | Phase 3/4 |
| OD-11 | Order throttle env settings and `.env.example` | Recommendation in OD-11 (env-configurable scopes; update `.env.example` only if approved); **pending owner confirmation**. | Phase 4 |
| OD-12 | Schema/docs endpoint public/unthrottled vs gated | Carried from Sprint 3; recommendation in OD-12 (keep existing convention, track); **pending owner confirmation**. | Not blocking order correctness |
| OD-13 | Production/infrastructure verification (Redis/Celery/Docker/Linux/Nginx/TLS/CI/load/backup/E2E) | Recommendation in OD-13 (remains tracked unverified debt); **pending owner confirmation**. | Before production/staging use |
| OD-14 | Approval of remaining recommendations and phase authorization model | Owner must confirm/revise OD-01..OD-13 and explicitly authorize all six phases sequentially or phase-by-phase; recommendation in OD-14; **pending owner authorization**. | Before any Sprint 4 work |

## 11. Technical debt register and risk notes for Sprint 4

The consolidated technical debt register will be maintained in
`docs/sprint-4-report.md` with stable IDs, severity, owner/decision dependency,
mitigation and target sprint. Initial entries:

| ID | Item | Severity | Position / mitigation |
| --- | --- | --- | --- |
| S4-D01 | Guest ordering policy | Resolved by binding decision 1 | Guest ordering disabled; only authenticated customers create orders; no anonymous route/nullable customer. Reversal requires explicit new owner decision. |
| S4-D02 | Full state machine not DB-enforced for direct ORM/raw writes unless trigger-backed | High/Medium | Service state machine + enum/check constraints + history triggers; latest-history consistency trigger where feasible; document residual direct-write gap; no claim of complete DB transition graph unless implemented/tested. |
| S4-D03 | Quote reuse across orders/revisions | Medium | Unique `OrderSource.quote` for initial conversion; trigger/service check prevents reuse by `OrderRevision.source_quote`; no pricing code change. |
| S4-D04 | No payment/production/delivery/refund modules in Sprint 4 | Medium (expected scope boundary) | Reserve statuses and extension points; do not fake `paid`/production/delivery/refund side effects; future sprints own independent lifecycles. |
| S4-D05 | Production-started cancellation/cost process | High if bypassed | Fail closed for production-started statuses in Sprint 4; stop/cost recording deferred per OD-06 until approved owning module/scope change. |
| S4-D06 | Advisory locks cooperative; no exclusion extension | Medium | Service locking + unique/check/trigger backstops; no `btree_gist` without owner approval; document limitation. |
| S4-D07 | Direct ORM/admin bypass risk | High | Read-only/disabled admin; triggers for immutable/append-only/no-hard-delete; service-only writes; residual superuser bypass documented. |
| S4-D08 | Throttles depend on shared cache; Redis unverified | Low for correctness | Cache defense-in-depth only; PostgreSQL remains correctness source; track multi-instance verification. |
| S4-D09 | No real operational data; order numbering/contact/address policies pending confirmation | Medium | Synthetic tests only; recommendations OD-07/OD-08 require owner confirmation; fail closed for unconfigured policy. |
| S4-D10 | Carried Sprint 2/3 debt and unverified infrastructure | Medium | Keep visible in consolidated report; do not claim resolved by Sprint 4 unless actually addressed and authorized. |
| S4-D11 | Public schema/docs endpoints unthrottled | Low/Medium | Existing convention; owner decision on gating (OD-12); no change silently. |
| S4-D12 | Customer direct quote issuance / request workflow open decision | Medium | Sprint 4 consumes existing accepted-quote/request workflow; no change to Sprint 3 behavior without separate authorization. |
| S4-D13 | Deferred capabilities: reorder, multi-destination, custom/out-of-catalog order workflow | Medium (expected scope boundary) | Binding decisions 6-8 defer them; no partial/hidden implementation; require separate future authorization and plan update. |
| S4-D14 | No tax/VAT, shipping-rate calculation, refund execution/simulation | Low/Medium (scope boundary) | Binding decisions 4, 5, 10; totals copied from quote; future tax/shipping/refund policies require separate approved scope. |
| S4-D15 | Production-stop/cost workflow not implemented in Sprint 4 | Medium/High future risk | Fail-closed guard only (OD-06); no post-production cancellation path until future owning module/owner approval; do not claim full post-production process exists. |

Critical security, authorization, financial, concurrency or data-consistency
defects found within authorized Sprint 4 scope must be fixed before phase
acceptance; items belonging to later sprints, external infrastructure or owner
policy must be recorded as debt/decisions rather than guessed.

## 12. Process compliance and approval gate

- This revision updated `docs/sprint-4-plan.md` and created
  `docs/sprint-4-owner-decisions.md`. No Sprint 3 implementation, test,
  migration, setting, dependency or existing Sprint 3 report/documentation was
  modified. No Sprint 4 code, models, migrations, APIs, tests or data were
  created.
- Binding owner decisions 1-10 are applied in both documents. Remaining
  recommendations in `docs/sprint-4-owner-decisions.md` are **recommendations
  awaiting owner confirmation**, not approved policy and not authorization.
- No commit, push, tag, branch, deployment, production access/modification,
  secret, real provider call or PostgreSQL extension occurred.
- No Sprint 4 implementation and no independent comprehensive Sprint 3 audit
  started. Sprint 3 remains complete and accepted; its code is frozen for
  Sprint 4 integration.
- **Approval requested:** review `docs/sprint-4-owner-decisions.md`, confirm or
  revise OD-01..OD-13, and explicitly authorize Sprint 4 phases (all six
  sequentially or phase-by-phase). Until explicit owner authorization, **STOP**.
- After authorization, each phase must preserve all existing tests, run the
  PostgreSQL verification matrix, fix in-scope defects, update its phase report
  and the consolidated debt register, and stop for owner acceptance before
  proceeding as authorized. Do not start Sprint 5, deployment, commit/push or
  the independent comprehensive audit.
