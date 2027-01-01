# Sprint 7 (Purchasing, Finance & Delivery) - Owner Decisions Baseline

- **Date:** 2026-12-22
- **Status:** Baseline recommendations implemented under the owner's continuous
  Sprint 4-9 authorization. Each item remains pending explicit owner
  confirmation or revision. Where policy is unresolved, behavior fails closed,
  remains unavailable, or is deferred; no fake financial, tax, tariff,
  payment-provider or carrier rule is encoded.

## Binding requirements from the specification and earlier decisions

1. Sprint 4 binding decisions remain in force: guest ordering disabled,
   integer Toman (`TOM`) only, tax/VAT out of scope, no default/unapproved
   shipping rates, multi-destination orders deferred, no refund execution
   inside Orders, no automatic price mutation, and no simulated real
   payments/refunds.
2. Payment amount must be positive; total allocations must not exceed the
   payment amount; a confirmed payment is immutable; refunds are independent
   `Refund` records; financial transactions are atomic.
3. Payment callbacks may arrive multiple times; duplicate processing must not
   create duplicate payments; unknown transaction status must be reconcilable;
   no payment success may be accepted solely from a browser/customer response
   - server-to-server provider verification is required.
4. No bank card data may be stored; manual amount/status changes require
   permission and audit; internal currency is Toman and any provider contract
   currency conversion must be explicit and documented (no provider is enabled
   in this sprint).
5. Purchase receipts must control quantities and record discrepancies; supplier
   invoices, payments, payables, customer invoices/receivables and shipment
   costs must be traceable to immutable records.
6. Delivery can be pickup, courier or freight; address is captured as a
   snapshot; shipping cost is recorded or calculated only from an explicitly
   selected approved rate - never invented.
7. Completed production without required QC must not become ready for delivery;
   Sprint 7 dispatch fails closed until production/QC readiness is satisfied.
8. No floating-point money arithmetic; no seeded real suppliers, products,
   prices, tariffs, providers, cash accounts, users or transactional data.

## Decisions (implemented baseline pending owner confirmation)

### OD-S7-01 - Staff-only module boundary and APIs

- **Baseline:** Sprint 7 exposes staff-only APIs under
  `/api/v1/purchasing/admin/`, `/api/v1/finance/admin/` and
  `/api/v1/delivery/admin/`. The only non-staff route is the provider
  server-to-server callback `/api/v1/finance/gateway/callback/`, which is
  fail-closed with the disabled gateway and never trusts browser parameters.
  No customer-facing purchasing, finance or delivery endpoint is added; customer
  order/invoice/delivery visibility is deferred to the Sprint 8/9 integration
  work. Admin registrations are read-only/disabled for writes.
- **Required owner decision:** which finance/invoice/delivery details may be
  exposed to customers and through which future endpoints.

### OD-S7-02 - Payment gateway abstraction and fail-closed default

- **Baseline:** Finance defines a provider-neutral gateway interface and a
  default `DisabledPaymentGateway`. No real gateway credentials, provider
  names, callback secrets, currency conversion rules or card fields are shipped
  or accepted. Creating an online payment with the default configuration fails
  closed (`payment_gateway_unavailable`, HTTP 503) and persists nothing. The
  callback route calls server-to-server verification through the configured
  gateway and refuses when disabled; browser success parameters are never
  trusted. No card data (PAN, CVV, expiry, track data) is accepted, stored,
  logged or serialized. A test-only provider double verifies the protocol in
  tests; it is never enabled in default/production settings.
- **Required owner decision:** payment provider/gateway, merchant credentials,
  server-to-server verification contract, Toman/Rial conversion contract,
  callback URL/secret management and reconciliation operational policy.

### OD-S7-03 - Customer payments, deposits, installment policy and allocation

- **Baseline:** Staff can record confirmed manual payments (`cash`,
  `card_reader`, `bank_transfer`) with a positive integer Toman amount and an
  active `CashAccount`; recording creates one inbound `FinancialTransaction`
  atomically. Online payments can only be created/confirmed through an enabled
  verified gateway, which is not configured by default. Payments may be
  allocated to one or many orders, and total allocations may not exceed the
  payment amount or the order `grand_total_toman`; allocation rows are
  append-only and bounded under locks/triggers. Only orders in
  `awaiting_payment` or `on_hold` may receive allocations; cancelled,
  cancellation-requested and non-active/terminal states fail closed. No
  deposit, installment or partial-payment business policy is enabled because
  none is approved; partial amounts are only accepted as explicitly recorded
  payments/allocations. Confirmed payments expose no edit/delete endpoint;
  order status is not mutated by payment/allocation. Payment numbers act as
  the receipt reference.
- **Required owner decision:** deposit/installment rules, which order states
  may receive payment, automatic `Order.status` transitions (`paid` etc.) and
  payment correction/void workflow.

### OD-S7-04 - Refund policy and execution

- **Baseline:** `Refund` is an independent immutable record against a
  confirmed `Payment`. Amount must be positive integer Toman and must not
  exceed the payment amount minus already recorded successful refunds;
  reason is mandatory; actor and time are recorded and audited. Manual refund
  methods require an active cash account and create an outbound
  `FinancialTransaction` in the same transaction. Online refunds call the
  gateway interface and fail closed when no verified gateway is configured;
  no fake success is recorded. Refunds do not mutate `Order.status`,
  cancellation requests or receivables; no stage-based refund/cancellation
  entitlement rules are invented.
- **Required owner decision:** exact refund/cancellation rules per order stage,
  who may approve refunds, refund method eligibility, online refund provider
  contract and how refunds interact with receivable/order status/reporting.

### OD-S7-05 - Customer invoices, invoice items and receivables

- **Baseline:** Generating a customer `Invoice` for an order snapshots the
  order's current revision/address/items without recalculating prices:
  subtotal, adjustments total and grand total are copied exactly; each order
  item snapshot (description, quantity, signed line total) becomes an immutable
  `InvoiceItem`; a nonzero order adjustment is represented by one explicit
  adjustment line so item sums reconcile to `grand_total_toman`. One invoice
  may exist per order (idempotent service; duplicate generation returns the
  existing invoice only for matching input rules or conflicts on mismatch). A
  `CustomerReceivable` is created/updated atomically from the invoice and
  existing/ future payment allocations to that order; `outstanding =
  original - paid`, bounded `0 <= paid <= original`. Invoice/receivable
  records are immutable except receivable paid/outstanding/status updates
  performed only by the allocation service. No tax/VAT, e-invoice provider,
  numbering format beyond `INV-<32hex>`, or credit-note/payment-receipt PDF is
  invented.
- **Required owner decision:** official invoice numbering/legal fields,
  e-invoicing integration, invoice correction/void/cancellation workflow and
  refund interaction with receivables.

### OD-S7-06 - Expenses, credit ledger, cash balances and reports

- **Baseline:** `Expense` is immutable, requires an active `CashAccount`,
  positive integer Toman amount, category and description, and posts one
  outbound `FinancialTransaction` atomically. `CreditLedger` is append-only
  manual entries (`credit`/`debit`) for a customer with mandatory reason and
  audit; no automatic credit limit, credit usage, installment or settlement
  policy is encoded. Cash account balance is derived from append-only
  financial transactions (never a mutable balance field). Income/expense/profit
  reports, CSV/XLSX/PDF export and dashboard aggregates are deferred to Sprint
  8 Reports; no report calculation is added to Sprint 7.
- **Required owner decision:** corporate credit rules/limits, expense
  categories/approval limits and report definitions.

### OD-S7-07 - Supplier master, supplier contacts and supplier-product links

- **Baseline:** `Supplier`, `SupplierContact` and `SupplierProduct` are
  staff-maintained setup records with no seeded data. Contacts/products are
  created/updated/deactivated (no destructive delete); a supplier has at most
  one active primary contact. A `SupplierProduct` must link a material, a
  catalog product or both; optional unit price is integer Toman and optional
  lead time/minimum order quantity are recorded owner data, never auto-applied
  or used to compute costs. Supplier codes/names are staff-supplied. Sprint 6
  `OutsourcedProduction.supplier_name` free text is left unchanged; automatic
  link/migration to Sprint 7 suppliers is deferred until the owner defines the
  outsourcing/procurement workflow.
- **Required owner decision:** supplier master data ownership, duplicate
  handling, supplier-product approval/price validity rules and outsourcing
  supplier link migration.

### OD-S7-08 - Price inquiries, purchase orders and goods receipts

- **Baseline:** `SupplierPriceInquiry` (`RFQ-<32hex>`) supports staff-recorded
  supplier price responses (`open` -> `responded` -> `closed`; close requires
  reason) and never automatically contacts suppliers or invents responses.
  `PurchaseOrder` (`PO-<32hex>`) has immutable items; each line quantity is a
  positive 3-decimal value, unit price is nonnegative integer Toman and line
  total must equal `quantity * unit_price` exactly in whole Toman - no
  rounding rule is invented, so non-whole-Toman products fail validation.
  Cancellation is allowed only before any accepted goods receipt and requires a
  reason. `GoodsReceipt` (`GRN-<32hex>`) locks the purchase order/item,
  requires `0 <= accepted_quantity <= received_quantity`, allows cumulative
  accepted quantity up to ordered quantity with no over-receipt, requires a
  discrepancy reason when accepted < received, optional 1-5 quality rating and
  notes, and accepts only material lines into inventory (service lines cannot
  post stock). Accepted material quantity posts an inventory `StockMovement`
  with `reference_type="purchase_receipt"` and the receipt id atomically in
  the same transaction; lot-tracked materials follow Sprint 6 lot rules and
  non-lot-tracked materials reject a lot. No purchase return workflow is
  implemented; discrepancies are recorded, not auto-credited.
- **Required owner decision:** rounding policy for per-unit prices,
  over-receipt tolerance, purchase returns/credit notes, and service-line
  receipt acceptance policy.

### OD-S7-09 - Supplier invoices, payables and supplier payments

- **Baseline:** `SupplierInvoice` is immutable, requires a supplier matching
  the purchase order, unique supplier invoice number per supplier and
  positive integer Toman amount;
  recording creates a `SupplierPayable` atomically. `SupplierPayment`
  (`SPAY-<32hex>`) is immutable and may only pay an existing supplier
  invoice/payable; amount must be positive and not exceed outstanding; manual
  methods are `cash`, `card_reader`, `bank_transfer`, `other` with an active
  `CashAccount`; it posts one outbound `FinancialTransaction` and reduces the
  payable atomically under locks/triggers. Supplier prepayments/advances,
  credit notes, early-payment discounts and supplier refunds are not
  implemented (fail closed/deferred). Supplier payable changes occur only via
  these controlled postings; no direct API mutation.
- **Required owner decision:** whether supplier payments require purchase
  order/invoice match, prepayment/deposit policy, tax/deduction handling and
  supplier credit terms.

### OD-S7-10 - Supplier performance and sourcing comparison

- **Baseline:** Supplier performance endpoints aggregate only recorded data:
  purchase order count, receipt count, discrepancy receipt count, on-time
  receipt count where both expected delivery date and receipt date exist,
  average staff quality rating (Decimal text or null), total recorded purchase
  line value and total supplier payments (integer Toman). Missing data is
  reported as `null`/`available=false`; no score, ranking or recommendation is
  invented. Sourcing comparison for an order returns recorded production job
  actual cost, recorded outsourced production cost and recorded linked purchase
  order line totals with explicit availability flags and no calculated
  estimates, unit conversions or recommendation. `OutsourcedProduction`
  free-text suppliers remain separate until owner-approved migration.
- **Required owner decision:** comparison formula/cost allocation basis and
  whether outsourcing records should link to suppliers and purchase orders.

### OD-S7-11 - Delivery methods, shipping providers, rates and cost

- **Baseline:** `ShippingProvider` and `ShippingRate` are staff-maintained setup
  records; no default rate, default provider or formula tariff is created or
  automatically applied. `Shipment` (`SHP-<32hex>`) supports `pickup`,
  `courier` and `freight`; multi-destination shipment is deferred (Sprint 4
  binding decision) and one active (non-cancelled) shipment per order is
  enforced. `pickup` requires no provider/rate/address snapshot and has
  `shipping_cost_toman = 0`; courier/freight require an active provider (and
  optionally an active rate belonging to that provider) plus an address
  snapshot copied exactly from the order's current revision address snapshot.
  `shipping_cost_toman` must be explicitly recorded or copied from the
  explicitly selected active rate; if both are supplied they must match. No
  shipping cost is computed from distance/weight or defaulted.
- **Required owner decision:** approved shipping methods/providers/rates,
  multi-destination organizational order policy and shipping-cost calculation
  rules (if any).

### OD-S7-12 - Shipment lifecycle, dispatch readiness and delivery confirmation

- **Baseline:** Shipment statuses are `planned`, `dispatched`, `in_transit`,
  `delivered`, `failed`, `cancelled`. Creation copies the current order
  revision items into immutable `ShipmentItem` snapshots, rejects
  cancelled/rejected/refunded/terminal orders, and stores the order link;
  items/address snapshot are immutable. Cancel is allowed only from `planned`
  and requires a reason; failed requires a reason from `dispatched` or
  `in_transit`; terminal statuses cannot be reopened or deleted. Dispatch from
  `planned` calls the production delivery-readiness guard
  (`production.ensure_order_ready_for_delivery` baseline: at least one
  production job exists for the order, every job is `completed`, no blocking
  production issue remains open and latest required QC is passed) and fails
  closed with blockers; it then creates the immutable `Delivery` dispatch
  record (responsible person name, optional tracking code, dispatch time) and
  moves the shipment to `dispatched`. `in_transit` is a controlled transition
  from `dispatched`; `delivered` confirmation is allowed from `dispatched` or
  `in_transit` (pickup may be confirmed directly after dispatch) and creates an
  immutable `DeliveryConfirmation` with recipient, signature-recorded flag,
  proof note, discrepancy/damage flags plus mandatory notes when flagged.
  No carrier API/integration, tracking callback or customer notification is
  implemented (notifications belong to Sprint 8); tracking code is staff
  free text. Signature/proof is metadata/note only in Sprint 7; no signature
  image/file upload is added.
- **Required owner decision:** carrier integrations, tracking, notification
  policy, proof-of-delivery file requirements, pickup vs delivered confirmation
  workflow and failed-delivery/re-attempt policy.

### OD-S7-13 - Permissions, throttles, idempotency and admin

- **Baseline:** No automatic permission grants or role mapping. Exact
  codenames, checked at API and service layers:
  - Purchasing: `purchasing.view_supplier` (Django default view codename),
    `purchasing.manage_supplier_setup`,
    `purchasing.manage_priceinquiry`,
    `purchasing.manage_purchaseorder`, `purchasing.receive_goods`,
    `purchasing.manage_supplierinvoice`,
    `purchasing.record_supplierpayment`.
  - Finance: `finance.view_finance`, `finance.manage_cashaccount`,
    `finance.record_payment`, `finance.allocate_payment`,
    `finance.reconcile_payment`, `finance.manage_invoice`,
    `finance.record_refund`, `finance.record_expense`,
    `finance.manage_credit`.
  - Delivery: `delivery.view_shipment` (Django default view codename),
    `delivery.manage_shipping_setup`, `delivery.manage_shipment`,
    `delivery.execute_delivery`, `delivery.confirm_delivery`.
  All staff state-changing `POST`/`PATCH` routes require `Idempotency-Key`
  (8-128 chars; same actor/operation/key/payload including `request_id`
  replays the original result; changed payload returns `409
  idempotency_conflict`). Strict serializers reject unknown/read-only fields
  and client-supplied statuses/balances/actors; callbacks are exempt from the
  header but verified server-to-server. Scoped throttles with env-configurable
  rates: `purchasing_read` 120/min, `purchasing_mutation` 60/min,
  `purchasing_receipt` 30/min, `purchasing_payment` 20/min, `finance_read`
  120/min, `finance_mutation` 60/min, `finance_payment` 30/min,
  `finance_refund` 20/min, `finance_gateway_callback` 120/min,
  `delivery_read` 120/min, `delivery_mutation` 60/min, `delivery_execution`
  30/min (`DRF_THROTTLE_*` env vars, documented in `.env.example`; tests use
  10000/min). Structured errors/pagination/read-only admin follow Sprint 4-6
  conventions.
- **Required owner decision:** role-to-permission mapping, operational
  assignees, rate tuning and production cache topology.

### OD-S7-14 - Background processing, infrastructure and deferred items

- **Baseline:** Sprint 7 writes are synchronous transactional services; no new
  Celery task is required. Sprint 5/6 infrastructure debt remains unverified:
  Redis/shared cache, live Celery worker/beat, Docker/Linux/Nginx/TLS, CI,
  load, backup/restore, browser E2E, authenticated production HTTP flows,
  malware scanner, S3/MinIO and production monitoring. Real gateway/carrier/
  SMS providers are not configured or simulated. Development database
  migrations for Sprint 7 are not applied automatically; deployment/migrate
  requires owner approval.
- **Required owner decision:** production topology, monitoring/alerting and
  which reconciliation/cleanup/reporting jobs should become scheduled tasks.

## Unresolved technical debt introduced or carried by Sprint 7

- No real payment gateway, provider credentials, verified callback contract or
  online refund; online payments/refunds fail closed.
- No deposit, installment, credit-limit, supplier prepayment or stage-based
  refund/cancellation policy; no automatic order status transitions on payment
  or refund.
- No tax/VAT, invoice correction/void/credit-note, legal invoice fields,
  payment receipt PDF or report endpoints.
- No purchase returns/credit notes, over-receipt tolerance, rounding rule for
  fractional unit prices or supplier-outsourcing link migration.
- No multi-destination shipment, carrier integration, tracking callback,
  shipping formula/default rate, signature file upload or customer delivery
  notification.
- No seeded real suppliers, products, price lists, shipping providers/rates,
  cash accounts or transactional data.
- Shared-cache/Redis, live Celery worker/beat, Docker/Linux/Nginx/TLS, CI,
  load, backup/restore, browser E2E and authenticated production HTTP flows
  remain unverified; development database migrations are not applied
  automatically.

## Verification status (2026-12-23)

The OD-S7-01..OD-S7-14 baseline above was implemented and locally verified on
PostgreSQL 17:

- Full PostgreSQL suite: **754 passed** in 607.69s with **91% overall branch
  coverage** (Sprint 0-6 baseline of 693 preserved + 61 new Sprint 7 tests
  across APIs, services, concurrency, integration, migrations/triggers, OpenAPI
  and rate limits).
- `manage.py check`, `makemigrations --check --dry-run`, `pip check`,
  `compileall`, `spectacular --validate --fail-on-warn` and temporary
  production-settings `check --deploy --fail-level WARNING` all clean.
- Live local HTTP smoke verified health/root/schema 200 and unauthenticated
  Sprint 7 admin routes returning structured 401 envelopes.
- No development DB migrations were applied; no commit/push/tag/branch,
  deployment, production change, real provider transaction or secret was
  created. No existing test was deleted, skipped, xfailed or weakened.
- Exact evidence, defects fixed and the Sprint 7 debt register are in
  `docs/sprint-7-report.md`. The decisions above remain pending explicit owner
  confirmation or revision; unresolved policy still fails closed.
