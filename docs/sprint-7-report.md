# Chapino Backend - Sprint 7 (Purchasing, Finance & Delivery) Final Report

- **Date:** 2026-12-23
- **Status:** Implemented, tested and locally verified. Awaiting explicit
  project-owner acceptance. No commit, push, tag, branch, deployment or
  production change was performed.
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt`
  Section 24 (Sprint 7 - Purchasing, Finance & Delivery), Section 14
  (Purchasing), Section 15 (Finance), Section 16 (Delivery), Section 18
  (support/policy boundaries where relevant), Section 20 (security/audit),
  Section 21 (API), Section 22 (background processing) and Section 23 (tests),
  read with `docs/sprint-7-plan.md` and
  `docs/sprint-7-owner-decisions.md`.
- **Scope:** `apps.purchasing` (suppliers/contacts/products, price inquiries,
  purchase orders/items, goods receipts with discrepancy/quality and inventory
  receipt integration, supplier invoices, supplier payments, supplier
  performance and recorded sourcing comparison), `apps.finance` (cash accounts,
  immutable financial transaction ledger, customer payments/allocations,
  invoices/items, customer receivables, refunds, expenses, credit ledger,
  supplier payables, online-gateway abstraction with fail-closed disabled
  provider) and `apps.delivery` (shipping providers/rates, shipments/items,
  address snapshots, delivery dispatch detail, confirmations,
  discrepancy/damage and fail-closed production readiness guard), with
  staff-only APIs, exact permissions, idempotency, throttling, audit,
  PostgreSQL integrity triggers, comprehensive PostgreSQL tests and
  documentation. CRM/support/notifications/reports remain future sprints; real
  gateways/carriers/SMS, tax/VAT, credit/deposit/installment/refund policies,
  shipping formulas, multi-destination shipment and order-status mutation from
  payment/refund remain out of scope or fail closed.
- **Process:** Synthetic fixtures only. No real business data, secrets,
  credentials, new third-party dependency, PostgreSQL extension or production
  access was introduced. No existing test was deleted, skipped, xfailed or
  weakened. SQLite was not used for acceptance.

## 1. Scope delivered

| Area | Deliverable | Status |
| --- | --- | --- |
| Planning | Requirements mapping, domain/API/security design, OD-S7-01..14 baseline and unresolved owner decisions | Implemented |
| Configuration | `apps.purchasing`, `apps.finance`, `apps.delivery` registration, 12 scoped throttles, fail-closed production gateway setting, `.env.example`, OpenAPI overrides | Implemented |
| Purchasing domain | 10 models: supplier master, contacts, supplier products, price inquiries, purchase orders/items, goods receipts, supplier invoices, supplier payments, idempotency | Implemented |
| Finance domain | 12 models: cash accounts, append-only financial transaction ledger, invoices/items, customer receivables, payments/allocations, refunds, expenses, credit ledger, supplier payables, idempotency | Implemented |
| Delivery domain | 8 models: shipping providers/rates, shipments/items, address snapshots, delivery dispatch detail, confirmations, idempotency | Implemented |
| Integrity | Reversible migrations, PostgreSQL triggers/constraints (30 triggers), immutable snapshots, append-only records, controlled lifecycles, cross-domain membership and idempotency backstops, read-only admin | Implemented |
| API | 58 paths (21 Purchasing, 22 Finance, 15 Delivery) / 82 operations (33 mutations, 49 reads), strict serializers, exact permissions, throttles, OpenAPI | Implemented |
| Verification | 61 new PostgreSQL tests across 9 files (APIs, services, concurrency, integration, migrations/triggers, OpenAPI, rate limits); full regression, static/schema/deploy checks and live smoke | Implemented |
| Documentation | `README.md`, `docs/architecture.md`, `docs/sprint-7-plan.md`, `docs/sprint-7-owner-decisions.md`, this report | Implemented |

The OD-S7-01..OD-S7-14 recommendations in
`docs/sprint-7-owner-decisions.md` are implemented as the baseline pending
explicit owner confirmation or revision.

## 2. Files created or changed

### 2.1 Production code

- `apps/purchasing/`: `models.py`, `constants.py`, `errors.py`, `locking.py`,
  `selectors.py`, `services.py`, `admin.py`, `apps.py`, `migrations/0001_initial.py`,
  `migrations/0002_purchasing_triggers.py`, `api/{exceptions,permissions,serializers,throttling,urls,views}.py`.
- `apps/finance/`: `models.py`, `constants.py`, `errors.py`, `locking.py`,
  `selectors.py`, `services.py`, `admin.py`, `apps.py`, `gateway/{__init__,base,disabled}.py`,
  `migrations/0001_initial.py`, `migrations/0002_finance_triggers.py`,
  `api/{exceptions,permissions,serializers,throttling,urls,views}.py`.
- `apps/delivery/`: `models.py`, `constants.py`, `errors.py`, `locking.py`,
  `selectors.py`, `services.py`, `admin.py`, `apps.py`,
  `migrations/0001_initial.py`, `migrations/0002_delivery_triggers.py`,
  `api/{exceptions,permissions,serializers,throttling,urls,views}.py`.
- `apps/common/domain.py`: shared validation/idempotency/audit domain helpers.
- `apps/common/api/exceptions.py`: Sprint 7 domain error mappings.
- `config/settings/base.py`, `config/settings/test.py`,
  `config/settings/production.py`, `config/api_urls.py`: app registration,
  throttle scopes, production fail-closed gateway validation and URL mounts.
- `.env.example`: 12 Sprint 7 throttle env placeholders and gateway baseline.
- `apps/audit/` and `apps/orders/` were not modified except shared error
  mapping/config wiring; no existing financial snapshot or order lifecycle was
  changed.

### 2.2 Tests (new)

- `tests/test_sprint7_apis.py`
- `tests/test_sprint7_purchasing_services.py`
- `tests/test_sprint7_finance_services.py`
- `tests/test_sprint7_delivery_services.py`
- `tests/test_sprint7_concurrency.py`
- `tests/test_sprint7_integration.py`
- `tests/test_sprint7_migrations.py`
- `tests/test_sprint7_openapi.py`
- `tests/test_sprint7_rate_limit.py`
- `tests/sprint7_helpers.py`, `tests/sprint7_gateway.py` (synthetic test
  gateway/provider helpers).
- Migration-isolation hardening in existing migration tests
  (`tests/test_orders_migrations.py`, `tests/test_files_prepress_migrations.py`,
  `tests/test_sprint6_migrations.py`) so cascaded leaf migrations are restored
  after each migration test; no test assertions were removed or weakened.

### 2.3 Documentation

- `docs/sprint-7-plan.md`
- `docs/sprint-7-owner-decisions.md`
- `docs/sprint-7-report.md` (this file)
- `README.md` and `docs/architecture.md` updated for Sprint 7.

## 3. Data model, migrations and database integrity

Sprint 7 adds **30 models** and **6 reversible migrations** (initial + trigger
migration per app; each trigger migration is its own leaf):

| App | Models | Migration leaves | Triggers |
| --- | --- | --- | --- |
| Purchasing | `Supplier`, `SupplierContact`, `SupplierProduct`, `SupplierPriceInquiry`, `PurchaseOrder`, `PurchaseOrderItem`, `GoodsReceipt`, `SupplierInvoice`, `SupplierPayment`, `PurchasingIdempotencyRecord` | `purchasing.0001_initial`, `purchasing.0002_purchasing_triggers` | 10 |
| Finance | `CashAccount`, `FinancialTransaction`, `Invoice`, `InvoiceItem`, `CustomerReceivable`, `Payment`, `PaymentAllocation`, `Refund`, `Expense`, `CreditLedger`, `SupplierPayable`, `FinanceIdempotencyRecord` | `finance.0001_initial`, `finance.0002_finance_triggers` | 12 |
| Delivery | `ShippingProvider`, `ShippingRate`, `Shipment`, `ShipmentItem`, `DeliveryAddressSnapshot`, `Delivery`, `DeliveryConfirmation`, `DeliveryIdempotencyRecord` | `delivery.0001_initial`, `delivery.0002_delivery_triggers` | 8 |

Key invariants enforced by PostgreSQL constraints/triggers and service locks:

- Money is integer Toman (`BigIntegerField`) everywhere; no float or Decimal
  rounding of payable amounts; currency is literal `TOM`.
- Purchase orders/items, goods receipts, supplier invoices/payments, shipment
  items/address snapshots, delivery confirmation, financial transactions,
  invoices/items, payment allocations, refunds, expenses, credit ledger and
  idempotency records are immutable/append-only after creation (with controlled
  updates only where the lifecycle requires them, e.g. payable/receivable
  outstanding totals and shipment status/timestamps).
- Purchase-order receipt quantities are bounded by ordered quantity and exact
  cumulative accepted quantity; rejected-only receipts do not advance PO status;
  a PO becomes `received` only when cumulative accepted quantity reaches the
  ordered quantity. No over-receipt tolerance is implemented.
- Supplier payments, customer payments/allocations, refunds, invoices,
  receivables and payables enforce nonnegative/positive bounds and linkage
  bounds in services, constraints and triggers (including
  `finance_receivable_order_unique` on `("order",)`).
- Payment confirmed core fields are immutable; allocation sums cannot exceed
  the payment amount or order grand total; refunds cannot exceed the confirmed
  payment's refundable remainder; supplier payable/receivable outstanding values
  cannot go out of bounds.
- Shipment quantity/item snapshots are tied to the order's current revision;
  one active (non-cancelled) shipment per order; status transitions are
  controlled; address snapshots for delivery methods are required and copied
  from the order snapshot.
- All three apps have read-only admin registrations with no write bypass via
  admin forms.

Migration tests verify apply, full rollback to zero, and clean reapply on
PostgreSQL with expected tables, permissions and all 30 triggers, plus three
domain trigger-backstop tests (immutability, quantity/allocation bounds,
idempotency append-only).

## 4. Services and business behavior

All Sprint 7 writes go through transactional services using PostgreSQL
advisory/row locks, append-only idempotency records, strict validation and
same-transaction audit. No service simulates provider success or performs
floating-point money calculation.

### 4.1 Purchasing

- Supplier/contact/supplier-product setup is create/update/deactivate only (no
  destructive delete); a single active primary contact per supplier is enforced
  transactionally.
- Price inquiries (`RFQ-<32hex>`) flow `open -> responded -> closed`; responses
  record staff-entered quotation data without automatic supplier communication;
  close requires a reason.
- Purchase orders (`PO-<32hex>`) and exact whole-Toman line totals are immutable
  once created; cancellation is allowed only before accepted receipts and
  requires a reason.
- Goods receipts (`GRN-<32hex>`) lock the PO and item, validate
  `accepted <= received <= remaining ordered`, require a discrepancy reason when
  `accepted < received`, support optional quality rating/notes, and atomically
  post accepted material quantity to `inventory.StockMovement` with
  `reference_type="purchase_receipt"`. Rejected-only receipts leave PO status
  unchanged; no over-receipt tolerance exists.
- Supplier invoices are immutable, unique per supplier invoice number and post a
  `finance.SupplierPayable`; supplier payments are immutable, support manual
  methods and a finance cash account, atomically post an outbound
  `FinancialTransaction` and reduce the payable (no prepayment/credit policy).
- Supplier performance is a read-only aggregation over recorded receipts and
  timestamps; sourcing comparison returns only recorded production, outsourcing
  and purchasing figures with explicit availability flags and no invented score
  or recommendation.

### 4.2 Finance

- Cash accounts have derived balances from `FinancialTransaction` (no mutable
  balance field); account setup/update is permissioned and audited.
- Customer payments are staff-recorded confirmed payments (cash, card reader,
  bank transfer) with positive integer Toman amounts, active cash account,
  inbound ledger transaction, and allocations to one or more orders bounded by
  payment amount and order grand total.
- Online payment creation is pending and routed through the gateway abstraction.
  The default `DisabledPaymentGateway` fails closed (`503`/gateway unavailable);
  no production gateway is enabled. The server-to-server callback route is
  POST-only, unauthenticated/exempt from idempotency header but verified by the
  provider interface; it is idempotent, never trusts browser-only success and
  accepts terminal callbacks only with exact non-boolean/non-float integer
  `amount_toman` equal to the payment amount and `currency == "TOM"`. Invalid
  callbacks are rejected; unknown statuses remain pending; no card data is
  accepted or stored.
- Invoices (`INV-<32hex>`) and items are immutable snapshots from the current
  order revision without price recalculation; snapshot lines are validated
  against order items and adjustment totals, with a nonzero order adjustment
  folded into the invoice total/item semantics; creating an invoice creates or
  updates the order's `CustomerReceivable`. Confirmed payment numbers act as
  receipts.
- Refunds are independent immutable records against a confirmed payment, bounded
  by the refundable remainder, require a reason and a manual method with an
  outbound transaction; online refunds fail closed with the disabled provider.
  Payments/refunds never mutate order status.
- Expenses post outbound transactions. `CreditLedger` is append-only manual
  entry only (no automatic credit limit/usage policy). `SupplierPayable` tracks
  paid/outstanding bounds and is reduced only via supplier payment posting.

### 4.3 Delivery

- Shipping providers and rates are staff setup only; rates are never applied
  automatically and no tariff/formula/default is invented.
- Shipment creation (`SHP-<32hex>`) copies immutable items from the current
  order revision and, for delivery methods, copies the order address snapshot
  into `DeliveryAddressSnapshot`. Pickup is supported without an address
  snapshot. Shipping cost is an explicit recorded integer Toman amount or an
  explicitly selected active rate copied onto the immutable shipment snapshot.
- Dispatch requires the production/QC delivery readiness guard: at least one
  production job for the order, all jobs completed, no open blocking issue and
  required stage QC passed; it fails closed with blockers. Dispatch creates the
  immutable `Delivery` detail with responsible person/tracking code/timestamps
  and moves the shipment to `dispatched`.
- Controlled shipment transitions: `planned -> dispatched -> in_transit ->
  delivered`, with dispatch allowed to `delivered` confirmation (pickup) and
  `failed`/`cancelled` with mandatory reasons from allowed states. In-transit
  records shipment tracking code (does not mutate dispatch delivery tracking
  code). Confirmation creates immutable `DeliveryConfirmation` with recipient,
  signature-recorded flag, proof note and discrepancy/damage flags with
  mandatory notes; no carrier integration, tracking callback, signature file
  upload or customer notification is implemented.
- Shipment failure/cancellation and confirmation are audited and idempotent;
  no order status mutation occurs.

## 5. API, permissions, throttles and OpenAPI

All Sprint 7 routes are staff-only and require active staff plus exact
permission codenames (view checked at API and service layers). Admin
registrations are read-only/disabled for writes. All 33 state-changing
`POST`/`PATCH` routes require `Idempotency-Key` (8-128 chars; same
actor/operation/key/payload including `request_id` replays the original result;
changed payload returns `409 idempotency_conflict`). Strict serializers reject
unknown/read-only fields and client-supplied ids/statuses/amounts/balances/
actors. The gateway callback is exempt from the header but verified
server-to-server.

### 5.1 Purchasing routes (`/api/v1/purchasing/admin/`)

| Method | Path | Permission / notes |
| --- | --- | --- |
| `GET`, `POST` | `suppliers/` | `purchasing.view_supplier` / `purchasing.manage_supplier_setup` |
| `GET`, `PATCH` | `suppliers/{id}/` | Read / setup permission |
| `GET` | `suppliers/{id}/performance/` | `purchasing.view_supplier`; recorded aggregates only |
| `GET`, `POST` | `supplier-contacts/` | Read / setup permission |
| `GET`, `PATCH` | `supplier-contacts/{id}/` | Read / setup permission |
| `GET`, `POST` | `supplier-products/` | Read / setup permission |
| `GET`, `PATCH` | `supplier-products/{id}/` | Read / setup permission |
| `GET`, `POST` | `price-inquiries/` | `purchasing.view_supplier` / `purchasing.manage_priceinquiry` |
| `GET` | `price-inquiries/{id}/` | Read permission |
| `POST` | `price-inquiries/{id}/respond/`, `price-inquiries/{id}/close/` | `purchasing.manage_priceinquiry` |
| `GET`, `POST` | `purchase-orders/` | `purchasing.view_supplier` / `purchasing.manage_purchaseorder` |
| `GET` | `purchase-orders/{id}/` | Read permission |
| `POST` | `purchase-orders/{id}/cancel/` | `purchasing.manage_purchaseorder` |
| `GET`, `POST` | `goods-receipts/` | `purchasing.view_supplier` / `purchasing.receive_goods` |
| `GET` | `goods-receipts/{id}/` | Read permission |
| `GET`, `POST` | `supplier-invoices/` | `purchasing.view_supplier` / `purchasing.manage_supplierinvoice` |
| `GET` | `supplier-invoices/{id}/` | Read permission |
| `GET`, `POST` | `supplier-payments/` | `purchasing.view_supplier` / `purchasing.record_supplierpayment` |
| `GET` | `supplier-payments/{id}/` | Read permission |
| `GET` | `sourcing-comparison/?order=` | `purchasing.view_supplier`; explicit order query required |

### 5.2 Finance routes (`/api/v1/finance/admin/`)

| Method | Path | Permission / notes |
| --- | --- | --- |
| `GET`, `POST` | `cash-accounts/` | `finance.view_finance` / `finance.manage_cashaccount` |
| `GET`, `PATCH` | `cash-accounts/{id}/` | Read / manage permission |
| `GET` | `cash-accounts/{id}/balance/` | Read permission; derived balance |
| `GET` | `financial-transactions/`, `financial-transactions/{id}/` | `finance.view_finance`; append-only ledger read |
| `GET`, `POST` | `expenses/` | `finance.view_finance` / `finance.record_expense` |
| `GET` | `expenses/{id}/` | Read permission |
| `GET`, `POST` | `payments/` | `finance.view_finance` / `finance.record_payment` |
| `GET` | `payments/{id}/` | Read permission |
| `GET`, `POST` | `payments/{id}/allocations/` | Read / `finance.allocate_payment` |
| `POST` | `payments/{id}/reconcile/` | `finance.reconcile_payment` |
| `GET`, `POST` | `refunds/` | `finance.view_finance` / `finance.record_refund` |
| `GET` | `refunds/{id}/` | Read permission |
| `GET`, `POST` | `invoices/` | `finance.view_finance` / `finance.manage_invoice` |
| `GET` | `invoices/{id}/` | Read permission |
| `GET` | `customer-receivables/`, `customer-receivables/{id}/` | `finance.view_finance` |
| `GET` | `supplier-payables/`, `supplier-payables/{id}/` | `finance.view_finance` |
| `GET`, `POST` | `credit-ledger/` | `finance.view_finance` / `finance.manage_credit` |
| `GET` | `credit-ledger/{id}/` | Read permission |
| `POST` | `/api/v1/finance/gateway/callback/` | Provider-verified callback; POST-only, no auth/idempotency header, 200 `Payment` or rejection |

### 5.3 Delivery routes (`/api/v1/delivery/admin/`)

| Method | Path | Permission / notes |
| --- | --- | --- |
| `GET`, `POST` | `shipping-providers/` | `delivery.view_shipment` / `delivery.manage_shipping_setup` |
| `GET`, `PATCH` | `shipping-providers/{id}/` | Read / setup permission |
| `GET`, `POST` | `shipping-rates/` | Read / setup permission |
| `GET`, `PATCH` | `shipping-rates/{id}/` | Read / setup permission |
| `GET`, `POST` | `shipments/` | `delivery.view_shipment` / `delivery.manage_shipment` |
| `GET` | `shipments/{id}/` | Read permission |
| `POST` | `shipments/{id}/cancel/` | `delivery.manage_shipment`; mandatory reason |
| `POST` | `shipments/{id}/dispatch/` | `delivery.execute_delivery`; production/QC readiness guard |
| `POST` | `shipments/{id}/in-transit/` | `delivery.execute_delivery` |
| `POST` | `shipments/{id}/fail/` | `delivery.execute_delivery`; mandatory reason |
| `POST` | `shipments/{id}/confirm/` | `delivery.confirm_delivery`; discrepancy/damage notes when flagged |
| `GET` | `deliveries/`, `deliveries/{id}/` | `delivery.view_shipment` |
| `GET` | `delivery-confirmations/`, `delivery-confirmations/{id}/` | `delivery.view_shipment` |

### 5.4 Permissions, throttles and OpenAPI

- Exact permission codenames:
  - Purchasing: `purchasing.view_supplier` (Django default view codename),
    `purchasing.manage_supplier_setup`,
    `purchasing.manage_priceinquiry`, `purchasing.manage_purchaseorder`,
    `purchasing.receive_goods`, `purchasing.manage_supplierinvoice`,
    `purchasing.record_supplierpayment`.
  - Finance: `finance.view_finance`, `finance.manage_cashaccount`,
    `finance.record_payment`, `finance.allocate_payment`,
    `finance.reconcile_payment`, `finance.manage_invoice`,
    `finance.record_refund`, `finance.record_expense`,
    `finance.manage_credit`.
  - Delivery: `delivery.view_shipment` (Django default view codename),
    `delivery.manage_shipping_setup`, `delivery.manage_shipment`,
    `delivery.execute_delivery`, `delivery.confirm_delivery`.
- No permission is auto-assigned; no role-to-permission mapping is invented.
- Twelve scoped throttles: `purchasing_read` 120/min, `purchasing_mutation`
  60/min, `purchasing_receipt` 30/min, `purchasing_payment` 20/min,
  `finance_read` 120/min, `finance_mutation` 60/min, `finance_payment` 30/min,
  `finance_refund` 20/min, `finance_gateway_callback` 120/min, `delivery_read`
  120/min, `delivery_mutation` 60/min, `delivery_execution` 30/min. Buckets are
  per authenticated user; the callback uses per-IP; tests use 10000/min.
  Exceeded limits return `429` with the structured
  `{"error":{"code":"throttled",...}}` envelope and `Retry-After`.
- OpenAPI: 58 Sprint 7 paths / 82 operations (21 purchasing + 22 finance + 15
  delivery paths) and 33 required `Idempotency-Key` headers; callback is
  `requestBody=None`, `security in (None, [])`, POST-only, response 200
  `Payment`; `Shipment.address_snapshot` and `SupplierPerformance.availability`
  are read-only; all list GETs expose ordering/page/search; exact tags
  `Purchasing`/`Finance`/`Delivery`; no forbidden secret/card fields.
  `spectacular --validate --fail-on-warn` is clean.

## 6. Security, concurrency and integrity verification

- Backend authorization is enforced at both view and service layers; customer
  data is never exposed to staff-only serializers; strict serializers reject
  mass-assignment and floats/booleans where integers are required.
- Advisory/row locks serialize conflicting writes: purchase order receipt and
  cancellation; payment/refund/invoice/receivable allocation; supplier
  payable/payment; shipment lifecycle; idempotency keys. Concurrent duplicate
  requests yield one success and one deterministic conflict or idempotent replay
  (verified with `transaction=True` threaded tests on PostgreSQL).
- Idempotency records are append-only and bound to actor/operation/key and
  canonical payload hash including `request_id`; changed payloads return
  `409 idempotency_conflict`; service-level validation raises
  `InvalidIdempotencyKey` consistently in all three domains.
- Every sensitive write calls `apps.audit.record_audit` (validated call sites:
  purchasing 15, finance 19, delivery 12) with sanitizer protections (no floats,
  sensitive keys, depth/size limits). PostgreSQL triggers backstop immutability,
  append-only records, quantity/allocation bounds, lifecycle transitions and
  cross-table membership; read-only admin; superuser ORM bypass remains a
  documented residual risk.
- The finance gateway callback fails closed: default disabled gateway raises
  `PaymentGatewayUnavailable` whenever `gateway.enabled` is false; terminal
  callback statuses require exact non-boolean/non-float integer
  `amount_toman == payment.amount_toman` and `currency == "TOM"`; invalid
  callbacks are rejected (`PaymentCallbackRejected`) and never mutate state.
- No real payment/refund/SMS/Shipping provider was contacted or simulated.
  Guest ordering remains disabled. No order status was mutated by payment or
  refund operations.

## 7. Verification results

All commands run from `C:\path\to\project\Chapino\backend` with
`.\.venv\Scripts\python.exe`; PostgreSQL 17 test database used for all
acceptance tests (no SQLite).

| Check | Exact result |
| --- | --- |
| Full PostgreSQL suite `pytest -q --create-db --cov --cov-report=term-missing` | **754 passed in 607.69s (10:08)**, no failures (Sprint 0-6 baseline of 693 preserved + 61 new Sprint 7 tests) |
| Overall branch coverage | **91%** (23,169 stmts, 1,411 missed, 5,772 branches, 856 partial); 147 files at 100% skipped from report |
| Sprint 7-specific tests | 61 collected across `test_sprint7_apis.py`, `test_sprint7_purchasing_services.py`, `test_sprint7_finance_services.py`, `test_sprint7_delivery_services.py`, `test_sprint7_concurrency.py`, `test_sprint7_integration.py`, `test_sprint7_migrations.py`, `test_sprint7_openapi.py`, `test_sprint7_rate_limit.py`; all pass on PostgreSQL |
| Migration isolation rerun | Targeted migration/trigger/concurrency set (`test_orders_migrations.py`, `test_files_prepress_migrations.py`, `test_sprint6_migrations.py`, `test_sprint7_migrations.py`, `test_sprint7_concurrency.py`) passed 21 tests in 222.28s after restoring cascaded leaf migrations |
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `pip check` | `No broken requirements found.` |
| `compileall -q apps config` | Exit 0 |
| `manage.py spectacular --file NUL --validate --fail-on-warn` | Valid with no warnings/errors; 58 Sprint 7 paths / 82 operations / 33 idempotent mutations verified by `test_sprint7_openapi.py` |
| `manage.py check --deploy --fail-level WARNING` (production settings, temporary check-only env with explicit hosts/origins, secret, real DB password placeholder, `DisabledSMSProvider`, TLS redirect and HSTS) | `System check identified no issues (0 silenced).` (settings check only; not deployment) |
| Live local HTTP smoke (`runserver 127.0.0.1:8127 --noreload`, process-only locmem cache, `DJANGO_DEBUG=false`, `HEALTH_CHECK_CACHE=false`) | `/api/v1/health/live/` 200; `/api/v1/health/ready/` 200; `/api/v1/` 200; `/api/v1/schema/` 200; `/api/v1/purchasing/admin/suppliers/`, `/api/v1/finance/admin/payments/`, `/api/v1/delivery/admin/shipments/` unauthenticated 401 structured envelope; structured request logs emitted |
| Development DB | No Sprint 7 migrations applied to development DB; no data written by smoke; no production/real data touched |

Notes on defects found and fixed during Sprint 7 verification:

- Migration tests initially cascaded Sprint 7 leaf migrations in the full
  suite, causing concurrency tests to hit missing tables; migration tests now
  restore all leaf migrations they unapply before leaving. Re-run passed.
- Finance invoice snapshot handling was hardened: validates snapshot items
  against order items and adjustment sum consistency; adds an adjustment
  `InvoiceItem` only when `order_adjustments_total != 0`; single-item order
  with adjustments folds into one invoice item total (integration test asserts
  this).
- Finance gateway callback validation was hardened (exact integer amount,
  currency, disabled-gateway fail-closed, terminal-only strict validation).
- Service idempotency validation now raises `InvalidIdempotencyKey` via
  `_validate_key` in all three domains; delivery staff test helper accepts bare
  codenames; `confirm_shipment_delivery` returns the updated `Shipment`.
- All fixes were verified by the final full PostgreSQL suite; no test was
  weakened.

Residual uncovered branches are defensive guards/error paths and rare
fallbacks, not unexercised primary flows; no 100% coverage is claimed.

## 8. Technical debt register

| ID | Item | Severity | Status / mitigation |
| --- | --- | --- | --- |
| S7-D01 | No real payment gateway/provider credentials/callback contract or online refund | High if online payments required | Fail-closed `DisabledPaymentGateway`; production rejects non-disabled gateway; simulated test gateway only |
| S7-D02 | No deposit/installment/credit-limit/supplier prepayment or stage-based refund/cancellation policy; no automatic order status mutation from payment/refund | High if required by policy | Baseline manual/confirmed recording only; owner policy required |
| S7-D03 | No tax/VAT, invoice correction/void/credit-note, legal invoice fields, payment receipt PDF or report endpoints | Medium | Out of scope for Sprint 7; immutable invoice snapshots only; owner decisions required |
| S7-D04 | No purchase returns/credit notes, over-receipt tolerance, fractional-price rounding rule or supplier-outsourcing link migration | Medium | No over-receipt; exact whole-Toman line total required; owner decisions required |
| S7-D05 | No multi-destination shipment, carrier integration, tracking callback, shipping formula/default rate, signature file upload or customer delivery notification | Medium | Single shipment/order; explicit cost/rate snapshot; notifications deferred to Sprint 8; staff free-text tracking |
| S7-D06 | No real seeded suppliers, products, price lists, shipping providers/rates, cash accounts or operational data | Medium | All setup APIs empty by default; owner-provided data required |
| S7-D07 | Shared-cache/Redis throttle guarantees unverified; live Celery worker/beat not used for Sprint 7 synchronous writes | Low for correctness | Cache defense-in-depth; PostgreSQL is correctness source; eager Celery in tests |
| S7-D08 | Development database migrations for Sprint 7 not applied | Low | Intentionally untouched; deployment/migrate requires owner approval |
| S7-D09 | Unverified infrastructure carried forward (Docker/Linux/Nginx/TLS, CI, load, backup/restore, browser E2E, S3/MinIO, malware scanner, authenticated production HTTP flows, monitoring) | Medium | Tracked in prior reports and Sprint 9 readiness work |
| S7-D10 | Staff role-to-permission mapping and operational assignees pending | Medium | Exact codenames defined; no automatic grants |
| S7-D11 | Read-only admin with residual superuser ORM bypass; advisory locks cooperative without exclusion extension | Medium | Triggers/constraints backstop service paths; superuser bypass documented; no `btree_gist` enabled |
| S7-D12 | Real refund/cancellation/credit/shipping/tax policies and customer visibility of finance/delivery details unresolved | High if required | Fail-closed/absent behavior; see owner decisions and Section 25 |

## 9. Owner decisions

OD-S7-01..OD-S7-14 baseline implemented as recommended in
`docs/sprint-7-owner-decisions.md`, pending explicit owner confirmation or
revision:

- OD-S7-01: staff-only module boundaries and APIs; read-only admin; no
  customer-facing finance/delivery endpoints added.
- OD-S7-02: gateway abstraction with fail-closed default; production rejects
  non-disabled gateways; callback POST-only and provider-verified.
- OD-S7-03: cash/card-reader/bank-transfer confirmed payments recorded by
  staff; no online success simulation; allocations bounded; no deposit/
  installment policy.
- OD-S7-04: manual refunds only against confirmed payments, bounded by
  refundable remainder, mandatory reason; online refund fails closed; no order
  status mutation.
- OD-S7-05: immutable invoice/items snapshots from current order revision;
  receivables; confirmation/payment acts as receipt; no legal/tax invoice
  policy invented.
- OD-S7-06: expenses, manual credit ledger, derived cash balances, supplier
  payables; principal figures from ledger; report endpoints deferred.
- OD-S7-07: configured supplier master/contacts/products; no seeded suppliers;
  historical orders untouched.
- OD-S7-08: inquiries/POs/goods receipts; exact cumulative accepted receipt
  quantity with no over-receipt; rejected-only receipt does not advance PO;
  accepted stock posts inventory movement atomically.
- OD-S7-09: immutable supplier invoices/payables and manual supplier payments
  posting outbound transactions; no prepayment policy.
- OD-S7-10: read-only recorded supplier performance and sourcing comparison
  with explicit availability, no scores/recommendations.
- OD-S7-11: shipping setup/rates configurable and unseeded; explicit shipping
  cost/rate snapshot; no default/formula tariff.
- OD-S7-12: shipment lifecycle with dispatch production/QC guard; immutable
  delivery detail/confirmation; discrepancy/damage notes; no carrier API or
  customer notification.
- OD-S7-13: exact permission codenames, 12 throttle scopes, mandatory
  `Idempotency-Key` on 33 state-changing routes, strict serializers, read-only
  admin, structured errors/pagination/OpenAPI.
- OD-S7-14: synchronous transactional writes; no new Celery task required;
  infrastructure debt tracked.

Required owner decisions remain open: payment gateway/provider/refund rules;
credit/deposit/installment and cancellation policies; tax/VAT and invoice
legal fields; shipping tariffs/carriers/notification policy; purchase returns/
over-receipt/rounding; real master data; staff role-to-permission mapping and
operational assignees; production topology/monitoring/scheduled jobs;
development DB migration and deployment approval; customer visibility of
finance/delivery data.

## 10. Process compliance and next step

- No Git commit, push, tag, branch, stash or other repository history change
  was performed.
- No production changes, deployments, real provider transactions, real secrets,
  destructive DB operations or development DB migrations were performed.
- Existing tests were preserved; only migration test isolation was hardened to
  restore cascaded leaves; no assertions were deleted/skipped/weakened.
- PostgreSQL was the acceptance database; SQLite was not used.
- Guest ordering remains disabled; no costs/tariffs/taxes/discounts/policies
  were invented; financial snapshots remain immutable.
- **Next step:** proceed to Sprint 8 (CRM, Support, Notifications, Reports &
  Audit) under the owner's continuous Sprint 4-9 authorization, preserving
  Sprint 7 baselines and fail-closed policy decisions.
