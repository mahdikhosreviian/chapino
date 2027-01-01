# Chapino Backend - Sprint 7 (Purchasing, Finance & Delivery) Implementation Plan

- **Date:** 2026-12-22
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt` Section 24
  Sprint 7, Section 14 (Purchasing), Section 15 (Finance), Section 16
  (Delivery), Section 18 (Support/policy boundaries where relevant), Section 20
  (security/audit), Section 21 (API), Section 22 (background processing) and
  Section 23 (tests).
- **Status:** Implementation authorized by the owner's continuous Sprint 4-9
  instruction. Baseline recommendations in `docs/sprint-7-owner-decisions.md`
  are pending explicit owner confirmation or revision; unresolved policy fails
  closed.
- **Scope:** `apps.purchasing` (suppliers/contacts/products, price inquiries,
  purchase orders/items, goods receipts with discrepancy/quality and inventory
  receipt integration, supplier invoices, supplier payments, supplier
  performance and recorded sourcing comparison), `apps.finance` (cash accounts,
  immutable financial transaction ledger, customer payments/allocations,
  invoices/items, customer receivables, refunds, expenses, credit ledger,
  supplier payables, online-gateway abstraction with fail-closed disabled
  provider) and `apps.delivery` (shipping providers/rates, shipments/items,
  address snapshots, delivery detail, confirmations, discrepancy/damage and
  fail-closed production readiness guard).
- **Not invented:** no real payment gateway/provider transaction, no fake
  payment/refund success, no card storage, no tax/VAT, no installment/deposit
  or credit policy, no default or formula-based shipping tariff, no
  multi-destination shipment, no carrier integration, no SMS delivery, no
  automatic order-status mutation, no supplier prepayment/credit policy and no
  real supplier/machine/material master data seeded.

## 1. Requirements mapped from the specification

| Requirement | Implementation |
| --- | --- |
| Supplier file, contacts, supplier-product links | `Supplier`, `SupplierContact`, `SupplierProduct` with staff-only setup APIs, activation flags, exact permissions, audit |
| Price inquiry | `SupplierPriceInquiry` (`RFQ-<32hex>`) open -> responded -> closed with staff-recorded quote/lead/validity; no automatic supplier communication or fake response |
| Purchase order and line control | Immutable ordered `PurchaseOrder` (`PO-<32hex>`) + `PurchaseOrderItem`, exact whole-Toman line totals, cancellation only before accepted receipts, cancellation reason/audit |
| Goods receipt, quantity control, discrepancy | `GoodsReceipt` (`GRN-<32hex>`) locks purchase order/item, accepted <= received <= remaining ordered, rejected quantity requires discrepancy reason, optional quality rating, accepted material quantity posts `inventory.StockMovement` with `reference_type="purchase_receipt"` atomically; no over-receipt |
| Supplier invoice and payment | Immutable `SupplierInvoice` posts `SupplierPayable`; immutable `SupplierPayment` (manual methods + cash account) posts outbound `FinancialTransaction` and reduces payable atomically; no supplier prepayment/credit policy |
| Supplier delivery/quality and sourcing comparison | Read-only supplier performance aggregates recorded delivery timestamps/quality ratings; sourcing comparison returns only recorded production/outsourcing/purchase figures with explicit availability, no score/recommendation |
| Customer cash/card-reader/bank payments | Staff-recorded confirmed `Payment` with positive integer Toman amount, cash account, inbound `FinancialTransaction`, allocations to one or many orders, sum allocations <= payment amount and order total |
| Online payment, callback and reconciliation | Provider interface with default fail-closed `DisabledPaymentGateway`; pending online `Payment`; server-to-server verification callback is idempotent and never trusts browser-only success; reconciliation service requires permission; unknown status stays pending; no card data stored |
| Invoice and receipt | Immutable customer `Invoice`/`InvoiceItem` generated from the current order revision snapshot without price recalculation; `CustomerReceivable` created/updated; confirmed payment acts as receipt (`payment_number`) |
| Refund | Independent immutable `Refund` against confirmed payment, amount <= refundable remainder, mandatory reason, manual method records outbound transaction; online refund provider disabled fails closed; no order status mutation or simulated refund |
| Expense, receivables/payables, credit ledger | Immutable `Expense` posts outbound transaction; `CustomerReceivable` and `SupplierPayable` track paid/outstanding bounds; append-only `CreditLedger` manual entries only with permission, no automatic credit policy/limit |
| Delivery methods and cost | `ShippingProvider`/`ShippingRate` staff setup; explicit recorded `shipping_cost_toman` or explicitly selected active rate copied into immutable shipment; no default/formula tariff |
| Shipment, items, address snapshot | `Shipment` (`SHP-<32hex>`), immutable `ShipmentItem` copied from current order revision lines, `DeliveryAddressSnapshot` copied from order current address snapshot for delivery methods; single active shipment per order; pickup supported without address snapshot |
| Delivery responsible person, tracking, status | `Delivery` dispatch detail with responsible person/tracking code/timestamps; shipment statuses `planned`, `dispatched`, `in_transit`, `delivered`, `failed`, `cancelled` with controlled transitions, mandatory failure/cancel reasons and audit |
| Delivery confirmation, proof, discrepancy/damage | `DeliveryConfirmation` records recipient, signature/proof note/flag, mandatory discrepancy/damage notes when flagged, confirmation actor/time; shipment delivered; no carrier callback/notification integration |
| Production-completed/QC gate for dispatch | `delivery` calls production order delivery readiness guard: requires at least one production job for the order, all completed, no open blocking issue and required stage QC passed; fails closed with blockers |
| Money integrity | All amounts are positive/appropriate integer Toman (`BigIntegerField`), no floats; PostgreSQL check constraints, immutable/append-only triggers, allocation/payable/receivable bounds enforced in services and triggers |
| Audit and security | Every sensitive write writes append-only `AuditLog` in the same transaction; strict serializers; exact permissions; throttles; mandatory `Idempotency-Key` on staff mutations; admin read-only/disabled for writes; callback only via provider verification |

## 2. Domain models

### 2.1 `apps.purchasing`

- `Supplier`: unique `code`, `name`, optional `legal_name`, `phone`, `email`,
  `address`, `notes`, `is_active`, `created_by`.
- `SupplierContact`: supplier, `name`, optional role, `phone`, `email`,
  `is_primary`, `notes`, `is_active`; at most one active primary contact per
  supplier.
- `SupplierProduct`: supplier, optional material (inventory.Material), optional
  product (catalog.Product), `supplier_sku`, `description`, `unit`, optional
  `unit_price_toman`, optional `lead_time_days`, optional
  `minimum_order_quantity`, `is_active`, `notes`; requires material or product.
- `SupplierPriceInquiry`: generated `RFQ-<32hex>`, supplier, optional
  material/product, `description`, positive `quantity` (3 decimals), `unit`,
  status `open`/`responded`/`closed`, request/response timestamps, optional
  quoted integer Toman unit price, quoted lead days, valid-until date and
  response notes, actor/request id.
- `PurchaseOrder`: generated `PO-<32hex>`, supplier, optional order link,
  status `ordered`/`partially_received`/`received`/`cancelled`, currency `TOM`,
  `ordered_at`, optional `expected_delivery_date`, notes, actor/request id.
- `PurchaseOrderItem`: purchase order, line number, optional material and
  supplier product (must belong to same supplier), description, positive
  quantity (3 decimals), unit, nonnegative integer `unit_price_toman` and
  `line_total_toman` (service requires exact whole-Toman product; no rounding).
- `GoodsReceipt`: generated `GRN-<32hex>`, purchase order, item, positive
  `received_quantity`, nonnegative `accepted_quantity` <= received,
  discrepancy reason required when accepted < received, optional location/lot,
  optional one-to-one `inventory.StockMovement`, optional quality rating 1-5,
  quality notes, received actor/time, notes, request id.
- `SupplierInvoice`: supplier, purchase order, supplier invoice number unique
  per supplier, positive integer `amount_toman`, issue/due dates, notes,
  recorded actor/time, request id; immutable; creates `SupplierPayable`.
- `SupplierPayment`: generated `SPAY-<32hex>`, supplier, supplier invoice,
  positive integer `amount_toman`, manual method (`cash`, `card_reader`,
  `bank_transfer`, `other`), finance `CashAccount`, reference text, paid time,
  notes, actor/request id; immutable; updates `SupplierPayable` and posts
  outbound `FinancialTransaction`.

### 2.2 `apps.finance`

- `CashAccount`: unique `code`, `name`, account type (`cash`, `card_reader`,
  `bank`, `online_gateway`), currency `TOM`, `is_active`, notes; derived
  balance from financial transactions (no mutable balance field).
- `FinancialTransaction`: generated `TXN-<32hex>`, cash account, direction
  `in`/`out`, category (`customer_payment`, `refund`, `expense`,
  `supplier_payment`), positive integer `amount_toman`, `occurred_at`,
  reference type/id, description, actor/request id; append-only ledger.
- `Invoice`: generated `INV-<32hex>`, unique order, customer, currency `TOM`,
  nonnegative subtotal/adjustments and positive grand total copied from the
  order snapshot, issued actor/time, request id; immutable.
- `InvoiceItem`: invoice, line number, optional order item, description,
  quantity snapshot, signed `line_total_toman` snapshot (order adjustments
  preserved exactly), unique line number; immutable.
- `CustomerReceivable`: invoice one-to-one, order, customer, positive
  `original_amount_toman`, `paid_amount_toman`, `outstanding_amount_toman`,
  status `open`/`partial`/`settled`; invariant
  `outstanding = original - paid` and `0 <= paid <= original`.
- `Payment`: generated `PAY-<32hex>`, customer, positive integer
  `amount_toman`, method (`cash`, `card_reader`, `bank_transfer`,
  `online_gateway`), status (`pending`, `confirmed`, `failed`, `cancelled`),
  required active cash account for confirmed payments, optional provider and
  unique provider authority/transaction id, reference text, paid/confirmed
  times, failure reason, reconciliation fields, actor/request id; confirmed
  core fields immutable; no card data fields accepted/stored.
- `PaymentAllocation`: unique payment/order allocation row; payment, order,
  positive `amount_toman`, actor/request id/notes; immutable append-only;
  sum per payment <= payment amount and sum per order <= order grand total.
- `Refund`: generated `RFN-<32hex>`, confirmed payment, customer, positive
  `amount_toman`, method, status (`recorded` only for successful manual
  recording; no simulated success), cash account, mandatory reason,
  provider refund reference, actor/time/request id; immutable append-only.
- `Expense`: generated `EXP-<32hex>`, cash account, category, description,
  positive `amount_toman`, incurred time, reference text, actor/request id;
  immutable; posts outbound financial transaction.
- `CreditLedger`: customer, direction `credit`/`debit`, positive
  `amount_toman`, mandatory reason, optional reference, actor/request id;
  append-only manual entries only; no automatic credit limit/usage policy.
- `SupplierPayable`: UUID references/snapshots for supplier and supplier
  invoice (no cross-app migration cycle), positive `original_amount_toman`,
  `paid_amount_toman`, `outstanding_amount_toman`, status
  `open`/`partial`/`paid`; controlled updates only via supplier payment
  posting, no delete.

### 2.3 `apps.delivery`

- `ShippingProvider`: unique code, name, provider type (`courier`, `freight`,
  `postal`, `other`), phone/email, optional tracking URL template, `is_active`,
  notes.
- `ShippingRate`: provider, unique code, name, positive integer
  `price_toman`, `is_active`, notes; owner-provided setup only, never applied
  automatically or used to invent a tariff.
- `Shipment`: generated `SHP-<32hex>`, order, delivery method (`pickup`,
  `courier`, `freight`), optional provider/rate (rate must belong to provider),
  nonnegative integer `shipping_cost_toman`, currency `TOM`, status `planned`,
  `dispatched`, `in_transit`, `delivered`, `failed`, `cancelled`, optional
  tracking code, failure/cancellation reason, dispatched/delivered/cancelled
  timestamps, notes, actor/request id; one non-cancelled shipment per order.
- `ShipmentItem`: shipment, order item, immutable description/quantity
  snapshot.
- `DeliveryAddressSnapshot`: one-to-one shipment with receiver name/phone,
  province, city, postal code, address line copied exactly from the order's
  current revision address snapshot.
- `Delivery`: one-to-one shipment dispatch detail with responsible person
  name, optional tracking code, dispatched/delivered timestamps, notes,
  actor/request id; immutable except delivered timestamp set by confirmation.
- `DeliveryConfirmation`: one-to-one delivery with recipient name, signature
  recorded flag, proof note, discrepancy/damage flags and mandatory notes when
  flagged, confirmed actor/time, request id; immutable.

## 3. Services and invariants

- All writes use transactional services with PostgreSQL advisory/row locks,
  append-only idempotency records, strict validation, audit in the same
  transaction and database trigger backstops. No service uses floating-point
  money/quantity arithmetic.
- Purchasing:
  - Supplier/contact/product setup is create/update/deactivate only; no
    destructive delete; primary contact unique transactionally.
  - Inquiry response only allowed from `open`; close requires reason; no
    automatic communication.
  - PO creation validates nonempty items, line quantity/price and exact whole
    Toman line total, locks supplier; items immutable. Cancel allowed only
    before any accepted receipt and requires reason.
  - Goods receipt locks purchase order/item scope; validates item belongs to
    PO, accepted <= received, received <= remaining ordered (no over-receipt),
    discrepancy reason when rejected, location/lot rules for lot-tracked
    materials; creates receipt id first and posts inventory receipt movement
    for accepted material quantity using `purchase_receipt` reference in the
    same transaction; updates PO status to partially_received/received.
  - Supplier invoice validates PO supplier match and unique supplier invoice
    number; creates payable atomically. Supplier payment locks payable; checks
    positive amount <= outstanding, active cash account and method; creates
    payment, calls finance supplier-payment posting (outbound transaction +
    payable update), audits. Replays idempotent; payload mismatch conflicts.
  - Supplier performance aggregates only recorded fields (order count,
    receipt count, discrepancy count, on-time receipt count where expected date
    exists, average staff quality rating as Decimal text, recorded purchase
    total); missing data is reported as unavailable/null, never scored.
  - Sourcing comparison returns recorded `ProductionJob.actual_cost_toman`,
    `OutsourcedProduction.cost_toman` and linked purchase-order line totals
    with per-component availability; no recommendation or estimated figures.
- Finance:
  - Cash account setup create/update; account balance derived from
    append-only financial transactions.
  - Staff `record_payment` accepts only manual methods, positive integer
    Toman, confirms atomically, creates inbound transaction and optional
    allocations; validates customer/order ownership, active orders (not
    cancelled/rejected/refunded), allocation bounds under locks.
  - `allocate_payment` appends allocations only for confirmed payments and
    enforces payment/order bounds; updates linked `CustomerReceivable` paid/
    outstanding atomically. No order status mutation.
  - `create_online_payment` uses configured gateway; default disabled provider
    fails closed with `payment_gateway_unavailable` (HTTP 503) and persists
    nothing. A test-only provider double verifies the protocol; no real
    provider is shipped/enabled.
  - `handle_online_payment_callback` verifies server-to-server via provider;
    rejects disabled/unverified/amount-mismatch/currency mismatch; duplicate
    terminal callbacks return the same result without duplicate transaction;
    pending -> confirmed/failed transition is controlled; confirmed creates
    exactly one inbound transaction. No browser-supplied success is trusted.
  - `reconcile_payment` requires permission, queries provider by authority,
    applies verified status idempotently, records unknown state without fake
    success, audits.
  - Refund: only confirmed payment, positive amount <= payment amount minus
    existing successful refunds, mandatory reason; manual methods require
    active cash account and create outbound transaction; online method calls
    gateway and fails closed when disabled; immutable record; no order status
    mutation.
  - Invoice generation from order copies current revision item line totals
    and exact adjustment snapshot; invoice + items + receivable created
    atomically; one invoice per order; immutable; idempotent.
  - Expense create posts outbound transaction; immutable.
  - Credit ledger manual append-only entries require permission/reason; no
    credit limit or automatic use.
  - Supplier payable posting/update called from purchasing payment service;
    bounds and controlled fields; no direct API mutation.
- Delivery:
  - Provider/rate setup create/update/deactivate; rates never auto-applied.
  - Shipment creation locks order scope; rejects cancelled/rejected/refunded
    orders; enforces one non-cancelled shipment per order; copies active
    order revision items; for courier/freight requires provider and address
    snapshot and creates immutable address snapshot; pickup requires no
    provider/rate/address; cost must be explicit or copied from explicitly
    selected active provider rate (if both supplied they must match); no
    default cost.
  - Cancel allowed only while `planned` and requires reason.
  - Dispatch requires planned shipment; calls production
    `ensure_order_ready_for_delivery` (at least one job, all completed, required
    QC passed, no open blocking issue) and fails closed with blockers; creates
    immutable `Delivery` dispatch detail and transitions shipment to dispatched.
  - In-transit transition dispatched -> in_transit; failure transition from
    dispatched/in_transit requires reason; confirm transition from
    dispatched/in_transit creates immutable `DeliveryConfirmation` with
    recipient/proof/discrepancy/damage metadata, sets delivered timestamps;
    delivered/failed/cancelled terminal states cannot be reopened or deleted.
- PostgreSQL triggers enforce: append-only ledgers (financial transactions,
  refunds, allocations, credit ledger, invoice/items, supplier invoices/
  payments), immutable business documents, controlled status transitions,
  no delete for transactional records, payable/receivable bounds, payment
  allocation bounds, receipt quantity/discrepancy consistency, shipment item/
  address snapshot immutability and one active delivery/confirmation.

## 4. API routes, permissions and throttles

All staff APIs are under `/api/v1/purchasing/admin/`, `/api/v1/finance/admin/`
and `/api/v1/delivery/admin/`. The sole non-staff route is the provider
callback `/api/v1/finance/gateway/callback/`, which is fail-closed/unavailable
with the default disabled provider and relies on provider server-to-server
verification (never browser parameters alone). Every staff state-changing
`POST`/`PATCH` requires `Idempotency-Key`. Responses use strict serializers,
standard pagination for list views, structured error envelopes and safe
redaction (no secrets, card data or provider credentials).

### 4.1 Purchasing routes (`/api/v1/purchasing/admin/`)

- Setup: `suppliers/` (+`{id}/`, `{id}/performance/`), `supplier-contacts/`
  (+`{id}/`), `supplier-products/` (+`{id}/`).
- Inquiries: `price-inquiries/` (+`{id}/`, `{id}/respond/`, `{id}/close/`).
- Orders/receipts: `purchase-orders/` (+`{id}/`, `{id}/cancel/`),
  `goods-receipts/` (+`{id}/`).
- Invoices/payments: `supplier-invoices/` (+`{id}/`),
  `supplier-payments/` (+`{id}/`).
- Read-only: `sourcing-comparison/` (filter `order`).

### 4.2 Finance routes (`/api/v1/finance/admin/`)

- Setup/ledger: `cash-accounts/` (+`{id}/`, `{id}/balance/`),
  `financial-transactions/` (+`{id}/` read-only), `expenses/` (+`{id}/`).
- Customer money: `payments/` (+`{id}/`, `{id}/allocations/`,
  `{id}/reconcile/`), `refunds/` (+`{id}/`), `invoices/` (+`{id}/`),
  `customer-receivables/` (+`{id}/` read-only).
- Supplier/credit: `supplier-payables/` (+`{id}/` read-only),
  `credit-ledger/` (GET/POST, `{id}/` GET).
- Gateway callback: `/api/v1/finance/gateway/callback/`.

### 4.3 Delivery routes (`/api/v1/delivery/admin/`)

- Setup: `shipping-providers/` (+`{id}/`), `shipping-rates/` (+`{id}/`).
- Operations: `shipments/` (+`{id}/`, `{id}/cancel/`, `{id}/dispatch/`,
  `{id}/in-transit/`, `{id}/fail/`, `{id}/confirm/`), `deliveries/`
  (+`{id}/` read-only), `delivery-confirmations/` (+`{id}/` read-only).

### 4.4 Permissions, throttles and OpenAPI

- Purchasing custom codenames: default view `purchasing.view_supplier` plus
  custom `purchasing.manage_supplier_setup`,
  `purchasing.manage_priceinquiry`, `purchasing.manage_purchaseorder`,
  `purchasing.receive_goods`, `purchasing.manage_supplierinvoice`,
  `purchasing.record_supplierpayment`.
- Finance custom codenames: `finance.view_finance`,
  `finance.manage_cashaccount`, `finance.record_payment`,
  `finance.allocate_payment`, `finance.reconcile_payment`,
  `finance.manage_invoice`, `finance.record_refund`,
  `finance.record_expense`, `finance.manage_credit`.
- Delivery custom codenames: default view `delivery.view_shipment` plus custom
  `delivery.manage_shipping_setup`, `delivery.manage_shipment`,
  `delivery.execute_delivery`, `delivery.confirm_delivery`.
- No automatic permission grants; exact codenames checked at view and service
  layers; no role mapping configured.
- Throttle scopes (env-configurable in `.env.example`, test settings
  10000/min): `purchasing_read` 120/min, `purchasing_mutation` 60/min,
  `purchasing_receipt` 30/min, `purchasing_payment` 20/min, `finance_read`
  120/min, `finance_mutation` 60/min, `finance_payment` 30/min,
  `finance_refund` 20/min, `finance_gateway_callback` 120/min,
  `delivery_read` 120/min, `delivery_mutation` 60/min, `delivery_execution`
  30/min.
- OpenAPI: validate cleanly; tests assert exact path/method sets, tags,
  required `Idempotency-Key` on staff mutations, absent on reads/callback,
  request/response fields, enums, pagination and redaction/forbidden fields
  (no card data, secrets, provider credentials).

## 5. Verification plan (PostgreSQL only)

- Unit: money/quantity validation, state constants, error mapping, strict
  serializers, permission codenames, provider disabled behavior, status maps.
- DB/migration: migrations apply/rollback/reapply for purchasing/finance/
  delivery; all tables/triggers; trigger backstops for immutability,
  append-only ledger, status transitions, receipt bounds, allocation bounds,
  payable/receivable invariants, no delete and snapshot immutability.
- Services: supplier/contact/product/inquiry lifecycle; PO/item exact totals/
  cancel rules; receipts with acceptance/discrepancy/lot/inventory movement
  and no over-receipt; supplier invoice/payable/payment bounds; payment manual
  methods/allocations/over-allocation guards/receivables; invoice snapshot from
  order without recalculation; refunds bounds/manual/online fail-closed;
  expense/credit ledger; cash balance; delivery setup/shipment/address/items/
  production readiness/cancel/dispatch/in-transit/fail/confirm/discrepancy.
- API: auth, staff-only isolation, exact permission denials, unknown/readonly
  field rejection, idempotency replay/conflict, validation errors, pagination,
  throttle 429/Retry-After, callback disabled/fail-closed, OpenAPI schema.
- Concurrency: concurrent allocations cannot over-allocate payment/order;
  concurrent receipts cannot exceed ordered quantity; concurrent supplier
  payments cannot overpay payable; duplicate callback confirms once; duplicate
  idempotent payment/receipt returns one result. Threaded PostgreSQL tests.
- Integration: prepress-ready order -> production job stage/QC completed ->
  order invoice from snapshot -> payment allocations -> receivable/receipt ->
  delivery readiness -> shipment -> dispatch -> confirm -> refund/expense
  financial ledger checks. Supplier -> PO -> receipt -> inventory -> invoice ->
  payable -> payment flow.
- Full PostgreSQL regression with coverage, static checks, OpenAPI validation,
  deploy check and live smoke; exact results and debt in report.

## 6. Deliverables

Apps `apps.purchasing`, `apps.finance`, `apps.delivery`, migrations/triggers,
APIs, provider abstraction/disabled gateway, settings/throttles/
`.env.example`, tests, updated `README.md`, `docs/architecture.md`,
`docs/sprint-7-owner-decisions.md` and `docs/sprint-7-report.md`.
