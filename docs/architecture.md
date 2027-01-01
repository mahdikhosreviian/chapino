# Chapino Backend Architecture (Sprint 9 baseline)

This document records the architecture decisions that are already reflected in
code. It is intentionally narrower than the full specification; business
modules beyond accounts, customers/CRM/organizations, catalog, pricing, orders,
files, prepress, inventory, machines, production, purchasing, finance,
delivery, support, notifications, reports and audit/security/data-access logs
are designed but not implemented yet. No frontend application exists.

## Architectural style

- **Modular monolith**: one Django project (`config`) with domain apps under
  `backend/apps/`.
- Modules have explicit boundaries and communicate through service interfaces,
  not by reaching into each other's internals.
- Microservices are explicitly out of scope until a real need is proven.
- Business write logic belongs in a service layer; complex read logic belongs
  in selectors. Views, serializers and ViewSets stay thin.
- Multi-step writes use `transaction.atomic`.
- Signals are not used for critical order, finance or inventory logic.
- Sensitive changes must produce audit records (minimal append-only `apps.audit`
  arrived in Sprint 3; Sprint 8 added append-only `SecurityEvent`/
  `DataAccessLog`, sanitizer hardening and permission-gated read-only audit/
  security/data-access query APIs).
- Financial and inventory operations must be idempotent by design.

## Implemented modules

| Module | Responsibility (current baseline) |
| --- | --- |
| `apps.common` | Abstract `BaseModel`/`UserTrackedModel`, health API, API root, structured logging, request-ID middleware, global API error envelope, Celery ping task |
| `apps.accounts` | Custom `User`, phone normalization, hashed OTP challenges, staff `EmployeeProfile`, customer provisioning, JWT/OTP auth API, staff-only permission helpers, `seed_roles` command |
| `apps.customers` | `CustomerGroup`, `Customer`, `CustomerAddress`, seeded specification groups, CRM contacts/tags/notes/discounts/append-only activities, `Organization`/seeded `OrganizationRole`/`OrganizationMember`, fail-closed `CustomerCreditAccount`, customer self-service profile/address/contact/organization-read APIs and staff CRM APIs |
| `apps.files` | Private storage, resumable upload sessions/chunks, immutable versions/checksums, processing jobs, single-use download grants, Files customer/staff APIs |
| `apps.inventory` | 11 models: materials/categories/warehouses/locations/lots, append-only Decimal stock ledger with sequence/balance continuity, reservations, stock counts/adjustments, material usage, staff-only APIs |
| `apps.catalog` | `ProductCategory`, `ProductionMethod`, `Product`, links, dynamic attribute schema/presets, option hierarchy with incompatibility rules, variants with unique combinations, image/document URL metadata, seeded defaults, public and staff catalog APIs |
| `apps.machines` | 8 models: machines/capabilities/material compatibility, maintenance, downtime, authorized operators, production logs, staff-only APIs |
| `apps.orders` | Orders aggregate: 11 models with PostgreSQL constraints/triggers, immutable quote-derived revisions and contact/address snapshots, active state machine, pre-production cancellation workflow, staff notes, idempotency, audit/events, customer/staff APIs |
| `apps.prepress` | Profiles/checklists, automatic/manual inspections, issues, revision requests, version-bound customer approvals/events, production readiness guard, Prepress APIs |
| `apps.production` | 11 models: stage templates, production jobs with immutable approved-version snapshots, independent stages, assignments, material usage/waste, issues, quality checks, outsourcing, actual cost, completion estimate, staff-only APIs |
| `apps.pricing` | Decimal money/unit helpers, restricted pricing DSL, typed input registry, 15 versioned pricing/quote/request/idempotency models with PostgreSQL constraints/triggers, validation/calculation/snapshot engine, transactional locking services, and customer/staff pricing APIs |
| `apps.audit` | Append-only `AuditLog`, `SecurityEvent` and `DataAccessLog` models, PostgreSQL append-only triggers, sanitizer, same-transaction/safe audit/security/data-access services, permission-gated read-only query APIs; read-only admin |
| `apps.delivery` | 8 models: shipping providers/rates, shipments/items, address snapshots, delivery dispatch detail, confirmations, idempotency; staff-only APIs with production/QC readiness guard |
| `apps.finance` | 12 models: cash accounts, append-only financial transaction ledger, invoices/items, customer receivables, payments/allocations, refunds, expenses, credit ledger, supplier payables, idempotency; fail-closed gateway abstraction |
| `apps.notifications` | Provider-independent SMS contract plus console, mock and fail-closed disabled providers; notification providers (seeded internal in-app + disabled email/SMS), strict templates/preferences/notifications/deliveries, idempotent dispatch, bounded retry task and permissioned staff APIs |
| `apps.support` | Tickets, messages, private attachments, conversations/participants/messages and append-only moderation events; ownership-scoped customer APIs, permission-gated staff APIs and data-access logging |
| `apps.reports` | 14 permission-mapped management report definitions, 6 own-customer report endpoints, `ReportExportJob` with Celery CSV generation/private storage and fail-closed XLSX/PDF |
| `apps.purchasing` | 10 models: supplier master/contacts/products, price inquiries, purchase orders/items, goods receipts with inventory integration, supplier invoices/payments, idempotency; read-only performance/sourcing comparison |

## Planned domain modules

The specification defines additional scope; it is not implemented yet:
frontend applications, microservices, external SMS/email/payment/carrier/S3
integrations and deeper policy work tracked in
`docs/open-decisions-and-debt-register.md`. Sprint 8 implemented CRM/
organizations, support, expanded notifications, reports and full
security-event/data-access audit APIs.

Each app will follow:

```text
app/
├── models/       (or models.py while small)
├── api/          (views, urls)
├── serializers/
├── permissions.py
├── filters.py
├── services/     (write/use-case logic)
├── selectors/    (complex reads)
├── tasks.py      (thin Celery entry points calling services)
├── admin.py
└── tests/
```

Sprint 1 keeps service logic in `apps/accounts/services.py` and relies on thin
DRF generic views and serializers for customer CRUD. Sprint 2 introduces
`apps/catalog/services.py` for transactional writes/validation and
`apps/catalog/selectors.py` for public/staff querysets and visibility filtering;
catalog views/serializers stay thin and delegate writes to those services.
Sprint 3 adds `apps/pricing` with accepted foundation modules (`money.py`,
`units.py`, `dsl.py`, `inputs.py`, `errors.py`, `constants.py`), domain
services/validation/calculation/snapshot/locking modules, `api/` views,
serializers, permissions, exception mapping and URLs, plus the minimal
`apps.audit` service. As the domain grows, the per-app `services/` and
`selectors/` split above is the target structure.

## Data conventions

- Domain records use **UUID primary keys**; `BaseModel` also provides
  `created_at` and `updated_at`.
- Human-readable reference codes (order number, invoice number) are separate
  fields and never replace UUIDs in APIs.
- Money is stored as an integer in the base unit; for Chapino the internal unit
  is **Toman**. `Float` is not used for money. Gateway Rial/Toman conversion must
  be explicit and tested.
- Dimensions/weights use `Decimal` with unit-bearing field names
  (`width_mm`, `weight_gsm`, `area_m2`, ...).
- All timestamps are stored in UTC (`USE_TZ=True`) and rendered in the
  configured printing-house timezone.
- Confirmed orders, approved payments, payment allocations, financial
  transactions and stock movements must never be hard-deleted. They are
  corrected with reversal/adjustment records and reasons.
- Critical constraints are enforced in the database as well as serializers and
  services.
- `OrderItem` will snapshot product, price, contact and address data; later
  changes to catalog or pricing rules must not rewrite historical orders.
- File approval is version-bound: a new file version invalidates the prior
  approval and production must reference the exact approved version.

Sprint 1 database constraints include:

- One `Customer` per `User` (one-to-one).
- One live OTP challenge per phone number, enforced by invalidating previous
  challenges in the service; only one code is ever usable.
- Unique default address per customer (`UniqueConstraint` with
  `is_default=True`); create/update paths serialize default changes with
  `select_for_update`.
- Legal customers must have a company name (`CheckConstraint` plus serializer
  validation).
- `CustomerGroup.code` is unique and immutable; groups referenced by customers
  are protected from deletion (`PROTECT`, surfaced as `409`).
- Phone numbers are normalized before saving (`+98`, `0098`, spaces and
  separators converge to a canonical form) so equivalent formats cannot create
  duplicate accounts.

Sprint 2 catalog constraints and conventions:

- `ProductCategory` hierarchy rejects self-parenting in the database and cycles
  in model/service validation; categories in use by children/products are
  `PROTECT`ed and deletion surfaces as `409 category_in_use`.
- `Product.availability_status` implements exactly six statuses: `available`,
  `out_of_stock`, `quote_required`, `supplier_sourced`,
  `temporarily_unavailable`, `discontinued`. Active/published products in an
  active category remain publicly visible regardless of availability status,
  including `out_of_stock`.
- `supplier_source` and `supplier_lead_time_days` are interim staff-only fields.
  `supplier_sourced` requires both, enforced by model validation and PostgreSQL
  check constraints; public serializers omit them.
- `ProductAttribute` is the dynamic attribute schema definition (nine data
  types, options, ordering, declarative validation rules). Customer-selected
  order/quote values are not stored in catalog; they belong to pricing quote
  inputs and order revision snapshots.
  `ProductAttributeValue` is a one-to-one product-level preset/default value
  only and is validated against its attribute schema; it is not a customer
  submission.
- `ProductOptionGroup → ProductOption → ProductOptionValue` codes are unique
  within their parent. Incompatibility links are symmetric same-product
  different-option rules; cross-product and self-incompatibility are rejected.
- `ProductVariant` stores a canonical SHA-256 `option_fingerprint` of its sorted
  option-value IDs; combinations are unique per product via service validation
  and a database unique constraint. Variants may select at most one value per
  option and reject incompatible selections.
- Product/category child references (product on attributes/options/variants/
  images/documents/links, parent on options/values) are immutable after creation
  through the services. Option groups/options/values referenced by variants are
  protected from deletion (`409 catalog_item_in_use`).
- Products are archived rather than hard-deleted (`DELETE` sets
  `is_active=False`, `is_published=False`). Production methods in use are
  `PROTECT`ed (`409 production_method_in_use`).
- `ProductImage`/`ProductDocument` URLs are metadata only. Validation allows
  absolute `http://`/`https://` without embedded credentials; the backend never
  fetches them. Binary upload/storage for product media is not implemented;
  documents default to `is_public=False`.
- Data migration `catalog.0002_seed_catalog_defaults` seeds 15 suggested
  categories (Persian names) and 9 production methods; both remain editable and
  deactivatable through the API.
- Curated quote-required products are seeded by the idempotent management
  command `manage.py seed_catalog_products` (`apps/catalog/seed_products.py`),
  not by a data migration. It creates 46 published products across all 15
  categories with production-method links, validated attribute schemas, option
  groups/values, and variants, without prices or supplier metadata. Existing
  products matched by SKU are skipped by default; `--refresh` restores
  seed-managed metadata while preserving extra admin-added child records.

Sprint 3 pricing and audit conventions:

- `apps.pricing` has **15 models**: `PricingServiceCode`, `PricingRule`,
  `PricingRuleVersion`, `PricingFormula`, `PricingComponent`, `PricingTier`,
  `DiscountRule`, `SurchargeRule`, `PricingCondition`, `PriceQuote`,
  `PriceQuoteItem`, `PriceQuoteItemRuleVersion`, `PriceAdjustment`,
  `PriceQuoteRequest`, `PricingIdempotencyRecord`. `apps.audit` has the minimal
  append-only `AuditLog`.
- Rules target exactly one product or service code, optionally with a customer
  group. Published versions are immutable; publishing validates the complete
  rule graph and enforces half-open `[effective_from, effective_to)` UTC
  windows, group-specific precedence and fail-closed ambiguity. Tier ranges are
  half-open `[min_quantity, max_quantity)` where a maximum exists. Service
  codes form an explicit owner-approved allow-list (unseeded).
- Payable amounts persist as integer Toman; rates, percentages, quantities and
  conversion inputs use bounded `Decimal` (no floats/booleans). Quantization is
  `ROUND_HALF_UP`; `currency` is `TOM` and no Rial conversion exists.
- Quote validity is half-open `[valid_from, valid_until)`; acceptance,
  override and replay expiry checks use database time and treat
  `now >= valid_until` as expired. Effective-version resolution uses database
  transaction time and UTC half-open windows.
- Quotes persist a canonical JSON snapshot with schema/policy versions and a
  SHA-256 hash. Snapshot integrity is re-verified on read; frozen
  version/quote/item/adjustment/applied-rule-link/idempotency rows are protected
  by PostgreSQL triggers. Customer-visible breakdowns are separated from
  internal breakdowns/notes and API serializers apply redaction.
- Idempotency records are unique per `(actor_scope, operation, idempotency_key)`
  with canonical request/response hashes and are append-only. Audit rows are
  written synchronously inside the same transaction as the action.
- Pricing migrations `pricing.0001_initial`, `pricing.0002_pricing_triggers`
  (11 functions/15 triggers) and `pricing.0003_alter_pricequote_options_and_more`
  (custom publish/retire/override permissions only) are reversible; `audit`
  has `0001_initial` and `0002_audit_triggers` (1 function/1 trigger). No seed
  data migration was added and no PostgreSQL extension (`btree_gist`) is
  enabled.

Sprint 4 orders conventions:

- `apps.orders` has **11 models**: `Order`, `OrderSource`, `OrderRevision`,
  `OrderItem`, `OrderContactSnapshot`, `OrderAddressSnapshot`,
  `OrderStatusHistory`, `OrderNote`, `OrderCancellationRequest`, `OrderEvent`,
  `OrderIdempotencyRecord`. Migrations `orders.0001_initial` through
  `orders.0004_pickup_address_consistency` are reversible; PostgreSQL triggers
  enforce immutable/append-only records, snapshot completeness/ownership and
  status-history consistency. No seed data or extension is added.
- `Order.order_number` is server-generated, unique, nonblank, immutable and
  formatted `ORD-<32 uppercase UUID hex>`; `Order.customer` is required (guest
  ordering disabled). Currency is fixed `TOM`; totals are integer Toman with
  non-negative `subtotal_toman`/`grand_total_toman` and
  `grand_total_toman = subtotal_toman + adjustments_total_toman`; negative
  `adjustments_total_toman` is valid for pricing discounts.
- `OrderSource.quote` is a unique one-to-one `PROTECT` link to an accepted
  `pricing.PriceQuote`; one quote can create at most one initial order and
  cannot be reused by priced revisions. Conversion copies the immutable quote
  snapshot/hash/items/adjustments/totals exactly with no recalculation.
- `OrderRevision` is immutable and linear per order; revision 1 is the initial
  priced revision created atomically with the order. Metadata revisions change
  contact/address/fulfillment only; priced revisions require a new accepted
  quote. Contact snapshot is mandatory for every revision; address snapshot is
  mandatory for delivery and optional for explicit pickup. Snapshots are
  canonical JSON without floats, SHA-256 hashed, re-verified on read and
  projected to safe bounded diffs without internal breakdowns/hashes.
- Active Sprint 4 statuses are `awaiting_payment`, `on_hold`,
  `cancellation_requested` and `cancelled`; initial status is
  `awaiting_payment` for `online`, `in_person` and `admin_created` creation.
  Other specification statuses/transitions are reserved and fail closed.
  Pre-production cancellation supports request/withdraw/approve/reject with
  mandatory reasons, one pending request per order, no staff self-approval and
  a post-production fail-closed guard; no refund execution or simulation.
- Order notes are staff-authored append-only records with explicit `internal`
  or `customer_visible` visibility and a 4000-character body limit; audit does
  not duplicate note bodies. Order idempotency records are unique per
  `(actor_scope, operation, idempotency_key)` with request hashes including
  `request_id`; audit and internal `OrderEvent` records are written in the same
  transaction.

Sprint 5 files/prepress conventions:

- `apps.files` has **7 models**: `DesignFile`, `FileVersion`, `FileChecksum`,
  `FileUploadSession`, `FileAccessGrant`, `FileProcessingJob` and
  `FileIdempotencyRecord`; migrations `files.0001_initial` and
  `files.0002_file_triggers` are reversible. `apps.prepress` has **7 models**:
  `PrepressProfile`, `PrepressChecklist`, `PrepressInspection`, `PrepressIssue`,
  `FileApproval`, `ApprovalEvent` and `PrepressIdempotencyRecord`; migrations
  `prepress.0001_initial`, `prepress.0002_prepress_triggers` and
  `prepress.0003_prepress_custom_permissions` are reversible. No seed data or
  extension is added.
- Uploaded files are private under `PRIVATE_MEDIA_ROOT` (outside public media)
  with server-generated storage keys; original filenames are sanitized display
  metadata only and never used as paths. No public permanent URL exists.
- Resumable uploads use `FileUploadSession` + chunk `PUT` by index with
  server-computed chunk size/count, exact length checks, optional chunk SHA-256
  verification and completion assembly computing authoritative SHA-256. Format
  is detected by magic bytes (PDF/PNG/JPEG/TIFF) and checked against the
  env-configurable allowlist; extension/Content-Type are not trusted.
- Finalized versions/checksums, approval content/events and idempotency rows are
  immutable/append-only and protected against hard delete by PostgreSQL
  triggers/constraints. Upload-session content is immutable and transitions are
  guarded. New versions revoke active prior approvals (service + trigger
  backstop).
- Download grants store only a SHA-256 token hash; tokens are HMAC-derived,
  short-lived using database time and atomically single-use. Download responses
  stream `application/octet-stream` with attachment disposition and `nosniff`.
- Prepress baseline checks verify stored bytes/checksum/size/format and reliable
  basic metadata; unsupported/deep checks are recorded `not_available` and
  required unavailable checks fail closed. Profiles/checklists are staff-
  configurable and unseeded; no thresholds or malware-clean claims are invented.
- Customer approval is owner-only, requires mandatory approval text, the exact
  current version, a latest inspection that is not `requires_revision` and no
  open blocking issues, and is bound to exact version/checksum. Staff cannot
  approve on the customer's behalf.
- `ensure_order_ready_for_production`/readiness evaluation fail closed unless
  the order is non-terminal, has at least one file, every current version is
  processed, inspected and actively approved, and there are no open blocking
  issues. Sprint 6 production start must call this guard and reference exact
  approved version IDs.

## Pricing architecture (Sprint 3)

- **Foundation:** `money.py` provides strict integer-Toman and canonical
  Decimal helpers with bounded local contexts and finite/range checks;
  `units.py` provides deterministic mm/cm/m, area, mass and percentage
  conversions; `inputs.py` provides a trusted input registry, schema
  normalization and attribute-type validation.
- **Restricted DSL:** `dsl.py` parses and evaluates only decimal literals,
  allow-listed variables, parentheses, unary `+`/`-` and binary `+`, `-`, `*`,
  `/`. There are no function calls, attributes, subscripts, strings, imports,
  `eval`/`exec` or dynamic lookup. Parser/AST version, node/depth/length limits
  and SHA-256 checksum are persisted; publication validates formulas fail-closed.
- **Publication and validation:** `validation.py` checks targets, active
  references, formulas (output basis/units/rates), component mechanisms,
  production-method and attribute conditions, discount/surcharge exclusivity
  and bounds, schema fingerprints, tier completeness/overlap/gaps and complete
  coverage. `selectors.py` resolves a single published version for an instant.
  `services.py` performs creation/update/publish/retire and tier mutations in
  atomic transactions with exact permissions and audit. Retirement does not
  auto-create a replacement; resolution fails closed until a replacement is
  published.
- **Calculation engine:** `calculation.py` is the only pricing math path. It
  validates active targets/methods/schema fingerprints, evaluates components in
  deterministic order, selects one applicable tier or the default mechanism,
  evaluates structured conditions and discounts/surcharges (priority, stacking,
  exclusivity, caps/floors, non-negative clamps), adds explicit minimum-charge
  adjustments, quantizes integer Toman totals and builds the versioned
  canonical snapshot. Views and serializers contain no financial calculation.
- **Quote lifecycle:** Staff with `pricing.add_pricequote` issue quotes;
  customers or staff with `pricing.change_pricequote` accept issued unexpired
  quotes; staff may submit requests on behalf of a customer with
  `pricing.change_pricequote`, and only staff with
  `pricing.change_pricequoterequest` may reject or issue from a request.
  Customers submit/list/view their own requests; direct customer quote creation
  is not exposed. Manual override requires
  `pricing.manual_override_pricequote`, a mandatory reason and request ID, the
  exact expected snapshot hash, an integer target at or above the snapshot
  minimum floor and different from the current total; it creates a superseding
  quote revision, marks the source `superseded`, locks rows and writes
  adjustment/audit/idempotency records atomically. Expiry boundaries are
  half-open (`now >= valid_until` is expired). Quote-request replay helpers
  resolve stored results safely and raise controlled `QuoteIntegrityError` for
  missing/malformed/wrong-type results.
- **Transactions and concurrency:** services use `transaction.atomic`,
  deterministic transaction-scoped PostgreSQL advisory locks (`locking.py`:
  publish scope, tier scope, idempotency scope), `select_for_update` row locks
  and `database_now()` (`SELECT transaction_timestamp()`). Lock order is
  documented and consistent to avoid deadlocks in covered workflows.
  PostgreSQL triggers/constraints are the database backstop for immutability,
  windows, tiers and totals. Advisory locks are cooperative and protect service
  paths only: there is no `btree_gist`/exclusion constraint, direct writes that
  bypass services do not take the locks, a PostgreSQL superuser can bypass
  triggers, and lock scope assumes one shared database.
- **Pricing APIs:** `/api/v1/pricing/` exposes **33 paths / 62 operations**
  (OpenAPI 3.0.3 total: 81 paths / 154 operations). Customer routes cover own
  quote list/detail/accept and own request list/create/detail; staff routes
  cover configuration CRUD, publish/retire, staff quote issue/list/detail/
  accept/override and staff request list/create/detail/reject/issue. All
  pricing APIs require authentication (customer profile or active staff) with
  exact permissions; no anonymous/guest or public estimate route exists.
  Strict serializers reject unknown/read-only keys and floats/booleans for
  numeric inputs; customer and staff responses redact raw snapshots, hashes,
  internal breakdowns/notes and internal costs. Eight quote/request POST actions
  mandate `Idempotency-Key`; configuration/publish/retire/tier writes do not.
  Structured error mapping masks database internals; request IDs are sanitized
  and correlated; 429 responses include `Retry-After`. Seven pricing throttle
  scopes use cache-backed DRF throttles; configuration write mixins
  (`SimpleConfigWriteMixin`/`DraftChildWriteMixin`) do not take explicit row
  locks/refetch (documented residual debt, not changed in Phase 6). Schema and
  docs endpoints remain public, unthrottled and unauthenticated per the
  existing project convention.
- **Audit:** minimal `apps.audit` writes append-only, sanitized, same
  transaction records for pricing configuration, publication/retirement, tier
  changes, quote issuance/acceptance/override and quote-request transitions.
  Audit rows are immutable through API/admin/ORM triggers; Django admin
  pricing/audit registrations are read-only. Sprint 8 later added append-only
  `SecurityEvent`/`DataAccessLog` records and permission-gated read-only audit/
  security/data-access query APIs (see the Sprint 8 section).

## Orders architecture (Sprint 4)

- **Domain separation:** `apps.orders` depends on `apps.pricing` accepted quote
  snapshots and customer/catalog references by `PROTECT` foreign keys; it does
  not modify pricing or recalculate prices. `constants.py`, `errors.py`,
  `state_machine.py`, `snapshots.py` and `locking.py` hold pure domain rules,
  canonical hashing/diff projection and deterministic lock helpers.
- **Services:** `services.py` contains all transactional writes: customer/staff
  conversion from accepted quotes, active hold/resume transitions,
  metadata/priced revisions, staff notes, cancellation request/withdraw/review,
  idempotency, audit and internal events/history. Services use
  `transaction.atomic`, deterministic advisory locks and `select_for_update`
  row locks; customer ownership and exact staff permissions are re-checked at
  the service layer as defence in depth.
- **Reads and API:** `selectors.py` provides customer/staff querysets, filters,
  search/ordering and current revision/snapshot helpers. `api/` contains thin
  generic views, strict input serializers, redacted customer/staff output
  serializers, exception mapping and exact-codename permissions. Fifteen paths
  / sixteen operations live under `/api/v1/orders/`: six customer routes and
  ten staff routes including the staff cancellation-request list. Eleven
  state-changing `POST` routes require `Idempotency-Key`; GET routes do not.
- **Permissions and throttles:** staff routes require exact codenames
  `orders.view_order`, `orders.convert_pricequote`,
  `orders.change_orderstatus`, `orders.revise_order`, `orders.add_ordernote`,
  `orders.request_order_cancellation` and
  `orders.review_order_cancellation`; no grants are automatic and admin is
  read-only. Five cache-backed scopes (`orders_read`, `orders_convert`,
  `orders_mutation`, `orders_cancel_request`, `orders_cancel_review`) are
  env-configurable via `DRF_THROTTLE_ORDERS_*` and documented in
  `.env.example`; exceeded limits return structured 429 with `Retry-After`.
  No `orders_reorder` scope exists.
- **Integrity and limits:** PostgreSQL triggers back immutable revisions/items/
  snapshots/notes/decisions/idempotency records, append-only history/events,
  snapshot ownership and latest-history consistency. Advisory locks are
  cooperative and protect service paths only (no exclusion extension);
  service-level state guards plus DB constraints fail closed for reserved
  statuses, production-started cancellation and post-production transitions.
  No payment, refund, production-stop/cost or delivery side effects are
  simulated.

## Files and Prepress architecture (Sprint 5)

- **Domain separation:** `apps.files` owns private storage, upload sessions,
  versions/checksums, processing jobs, download grants and file access
  idempotency. `apps.prepress` owns profiles/checklists, inspections, issues,
  revision requests, approvals/events and the production readiness guard. Both
  apps depend on Orders/Accounts references by `PROTECT` foreign keys and do
  not mutate order lifecycle statuses. Prepress services call the Files service
  layer; Files processing triggers automatic prepress inspection through a
  service interface.
- **Storage and streaming:** `apps.files.storage` is a local private filesystem
  abstraction under `PRIVATE_MEDIA_ROOT` with strict storage-key validation,
  path-containment checks, atomic writes and chunk temp handling. The original
  filename is sanitized display metadata only. Heavy processing and expired
  upload cleanup are Celery tasks (`apps.files.tasks`) with bounded
  retries/backoff and observable job state; eager execution is used in tests.
- **Services and locking:** `apps.files.services` implements transactional
  upload-session create/chunk/complete, processing, download-grant
  create/consume and cleanup with deterministic advisory/row locks, server-side
  ownership/permission checks, idempotency and audit. `apps.prepress.services`
  implements profile/checklist management, automatic/manual inspections, issues,
  revision requests, customer approvals/revocation and readiness evaluation
  with the same transactional/idempotent patterns. Advisory locks are
  cooperative and protect service paths only.
- **Reads and API:** `selectors.py` in each app provides owner/staff querysets,
  filters/search/ordering and safe projections. `api/` contains thin generic
  views, strict input serializers, redacted output serializers, exception
  mapping and exact-codename permissions. Twenty-seven paths (16 Files, 11
  Prepress) live under `/api/v1/files/` and `/api/v1/prepress/`; the download
  capability route is allow-any with an opaque single-use token and throttle.
  All state-changing `POST` actions require `Idempotency-Key`; chunk `PUT` is
  idempotent by index while in progress.
- **Permissions and throttles:** Files codenames are
  `files.view_designfile`, `files.upload_designfile`,
  `files.download_designfile`; Prepress codenames are
  `prepress.view_prepressinspection`, `prepress.inspect_file`,
  `prepress.manage_prepressissue`, `prepress.request_file_revision`,
  `prepress.view_prepressprofile`, `prepress.manage_prepressprofile`. No
  grants are automatic and admin is read-only. Six cache-backed scopes
  (`files_read`, `files_upload`, `files_download`, `prepress_read`,
  `prepress_mutation`, `prepress_approval`) are env-configurable via
  `DRF_THROTTLE_FILES_*`/`DRF_THROTTLE_PREPRESS_*` and documented in
  `.env.example`; exceeded limits return structured 429 with `Retry-After`.
- **Integrity and limits:** PostgreSQL triggers back immutable/append-only
  finalized versions/checksums/checks/approvals/events/idempotency rows, block
  hard delete, guard upload-session transitions and revoke active approvals on
  new versions. Cross-table triggers validate order/item/file/version/approval/
  inspection membership. Malware scanning is not available and explicitly not
  performed; no uploaded bytes are executed or previewed. Download tokens are
  stored hashed and consumed atomically once. No retention deletion/archival
  policy, S3/MinIO storage, deep preflight engine or production execution is
  implemented; readiness fails closed.

## Inventory, Machines and Production architecture (Sprint 6)

- **Domain separation:** `apps.inventory` owns material/category/warehouse/
  location/lot setup, the append-only `StockMovement` ledger, reservations,
  stock counts/adjustments and `MaterialUsage`; `apps.machines` owns machine
  setup/capabilities/compatibility, maintenance, downtime, authorized operators
  and machine production logs; `apps.production` owns stage templates,
  production jobs/stages, assignments, material usage/waste, issues, quality
  checks, outsourcing, actual cost and completion estimate. Inventory/
  machines/production have no dependency on purchasing/finance/delivery yet;
  production material usage calls the inventory service layer atomically and
  cross-app source references use UUIDs rather than cross-app FKs where migration
  cycles would otherwise arise.
- **Services and locking:** each app has transactional service functions with
  deterministic PostgreSQL advisory/row locks, append-only idempotency records,
  audit and PostgreSQL trigger backstops. Stock operations lock
  `inventory:stock:{material_id}:{location_id}`; reservations lock
  `inventory:reservation:{id}`; production operations lock
  `production:job:{id}`/`production:stage:{id}`/`production:order:{id}`.
  Creating a production job resolves the order before acquiring the order scope
  so concurrent duplicate job creation yields one success and one
  `ProductionConflict`. Advisory locks are cooperative and protect service paths
  only.
- **Inventory integrity:** `StockMovement` is an append-only signed Decimal
  ledger with continuous per-material/location `sequence_number` and
  nonnegative `balance_after`; PostgreSQL triggers verify continuity and block
  update/delete. Negative stock is forbidden; reservations reduce available
  quantity (physical minus remaining active reservations) without changing
  physical balance; release changes no physical stock; consumption appends an
  outbound movement and updates consumed quantity atomically. Quantities are
  finite positive Decimals with at most three decimal places; units are free
  text with no conversion or valuation in Sprint 6; lot-tracked materials
  require a matching lot. Stock counts capture system quantity and confirm
  through a `StockAdjustment` + movement with mandatory reason.
- **Machines integrity:** machine statuses are `ready`/`broken`/`repair`;
  active downtime and in-progress maintenance block stage assignment/start;
  breakdown/maintenance transitions and downtime end-to-ready rules are
  controlled; at most one active downtime per machine is allowed by partial
  unique constraint. Authorized operator rows are required for production
  stage assignment/start; production logs are opened/closed only by production
  services and are read-only over the API.
- **Production readiness and lifecycle:** creating a job calls
  `prepress.ensure_order_ready_for_production`, snapshots exact approved version
  ids/checksums and readiness hash; starting re-runs the guard and fails with
  `production_readiness_changed` if the approved set changed. Sprint 6 never
  mutates `Order.status`. Job statuses are `planned`/`in_progress`/`paused`/
  `completed`; stage statuses are `pending`/`in_progress`/`paused`/`completed`.
  Stage start requires a ready machine with no active downtime/maintenance, an
  active machine assignment, at least one active operator authorized for that
  machine, no other in-progress stage on the same machine, compatible production
  method where configured and no open blocking issue. Stage pause/job pause
  require mandatory reasons; job completion requires all stages completed, no
  open blocking issues and required stage QC passed. Material usage/waste
  requires both the production permission and `inventory.consume_stock` and is
  linked atomically/idempotently to inventory consumption. Outsourcing supports
  full-job or single-stage free-text supplier name with no supplier payment
  side effect; actual cost is staff-entered integer Toman with reason/audit.
  Completion estimate fails closed (`available=false` + reason) when planned
  durations are missing.
- **Reads and API:** `selectors.py` in each app provides staff querysets,
  filters/search/ordering and safe projections. `api/` contains thin generic
  views, strict serializers, exception mapping, exact-codename permissions and
  method-scoped throttles. Sixty-eight paths (25 Inventory, 18 Machines, 25
  Production) / 96 operations (51 mutations, 45 reads) live under
  `/api/v1/inventory/admin/`, `/api/v1/machines/admin/` and
  `/api/v1/production/admin/`. All Sprint 6 APIs are staff-only; every
  state-changing POST/PATCH requires `Idempotency-Key` and strict serializers
  reject unknown/read-only fields and client-supplied balances/statuses/actors.
- **Permissions and throttles:** Inventory codenames are
  `inventory.view_inventory`, `inventory.manage_inventory_setup`,
  `inventory.move_stock`, `inventory.adjust_stock`, `inventory.reserve_stock`,
  `inventory.consume_stock`; Machines are default `machines.view_machine` plus
  `machines.manage_machine`, `machines.log_downtime`; Production are default
  `production.view_productionjob` plus
  `production.manage_productionjob`, `production.execute_production`,
  `production.record_materialusage`, `production.manage_qualitycheck`,
  `production.manage_outsourcing`, `production.manage_stagetemplate`,
  `production.record_cost`. No grants are automatic and admin is read-only.
  Twelve cache-backed scopes (`inventory_read`, `inventory_mutation`,
  `inventory_adjustment`, `inventory_reservation`, `machines_read`,
  `machines_mutation`, `machines_downtime`, `production_read`,
  `production_mutation`, `production_execution`, `production_quality`,
  `production_cost`) are env-configurable via `DRF_THROTTLE_INVENTORY_*`/
  `DRF_THROTTLE_MACHINES_*`/`DRF_THROTTLE_PRODUCTION_*` and documented in
  `.env.example`; exceeded limits return structured 429 with `Retry-After`.
- **Integrity and limits:** PostgreSQL triggers back stock-ledger continuity/
  append-only/no-delete, reservation/receipt bounds, machine downtime/operator
  state, production snapshot/QC/issue/usage/waste immutability, stage/job
  transition and machine-exclusivity invariants, cross-table membership and
  idempotency immutability. Purchasing receipt/supplier integration, production
  stop/cancel/cost workflow, inventory valuation, automatic reservation expiry,
  low-stock notifications, seeded machine/material data and ETA optimization
  are not implemented; estimates and unresolved policy fail closed.

## Purchasing, Finance and Delivery architecture (Sprint 7)

- **Domain separation:** `apps.purchasing` owns supplier master/contacts/
  products, price inquiries, purchase orders/items, goods receipts, supplier
  invoices/payments and read-only performance/sourcing comparison;
  `apps.finance` owns cash accounts, the immutable `FinancialTransaction`
  ledger, customer payments/allocations, invoices/items, receivables, refunds,
  expenses, credit ledger, supplier payables and the gateway abstraction;
  `apps.delivery` owns shipping providers/rates, shipments/items, address
  snapshots, dispatch detail and confirmations. Cross-app references use UUIDs
  where needed to avoid migration cycles; accepted goods receipts call the
  inventory service layer atomically and delivery dispatch calls the production
  readiness guard.
- **Money and integrity:** all payable amounts are positive/appropriate exact
  integer Toman (`BigIntegerField`, currency `TOM`); no float arithmetic.
  PostgreSQL constraints/triggers (30 triggers across initial/trigger migration
  pairs) back immutable/append-only purchase orders/items, receipts, supplier
  invoices/payments, shipment items/address snapshots/confirmations,
  financial transactions, invoices/items, payment allocations, refunds,
  expenses, credit ledger, payables/receivables bounds and idempotency records.
  Purchase orders/items are immutable; receipts track exact cumulative
  accepted/received quantities with no over-receipt tolerance and only advance
  PO status when cumulative accepted reaches ordered quantity. Invoice
  snapshots are copied/validated from the current order revision without price
  recalculation; a nonzero order adjustment is represented once and folded into
  the invoice snapshot total. Payments/refunds never mutate order status.
- **Gateway abstraction:** `apps.finance.gateway.disabled.DisabledPaymentGateway`
  is the default and fail-closed provider; production settings reject any
  non-disabled gateway. Online payments remain pending; the POST-only callback
  is provider-verified, idempotent and requires terminal statuses to carry
  exact non-boolean/non-float integer Toman equal to the payment amount and
  currency `TOM`. Unknown statuses remain pending; invalid callbacks are
  rejected; no card data is stored; no fake success is implemented.
- **Delivery readiness and lifecycle:** shipment creation snapshots revision
  items and, for delivery methods, the order address snapshot; shipping cost is
  explicit recorded Toman or an explicit active-rate snapshot (no formula/
  default tariff). Dispatch requires at least one completed production job, no
  open blocking issue and required stage QC passed. Shipment statuses are
  `planned`/`dispatched`/`in_transit`/`delivered`/`failed`/`cancelled` with
  controlled transitions, mandatory failure/cancel reasons and immutable
  confirmation (recipient, signature-recorded flag, proof note and mandatory
  discrepancy/damage notes). No carrier API/tracking callback/notification or
  signature file upload exists.
- **Reads and API:** each app has thin views, strict serializers, exception
  mapping, exact-codename permissions, selectors and method-scoped throttles.
  Fifty-eight Sprint 7 paths (21 Purchasing, 22 Finance, 15 Delivery) / 82
  operations (33 mutations, 49 reads) live under
  `/api/v1/purchasing/admin/`, `/api/v1/finance/admin/`,
  `/api/v1/delivery/admin/`, plus the provider callback
  `/api/v1/finance/gateway/callback/`. All admin APIs are staff-only; every
  state-changing POST/PATCH requires `Idempotency-Key`; strict serializers
  reject unknown/read-only/client-controlled fields; admin is read-only.
- **Permissions and throttles:** exact codenames are defined in
  `docs/sprint-7-owner-decisions.md` (OD-S7-13); no grants are automatic.
  Twelve cache-backed scopes (`purchasing_read`, `purchasing_mutation`,
  `purchasing_receipt`, `purchasing_payment`, `finance_read`,
  `finance_mutation`, `finance_payment`, `finance_refund`,
  `finance_gateway_callback`, `delivery_read`, `delivery_mutation`,
  `delivery_execution`) are env-configurable and return structured 429 with
  `Retry-After`; callback buckets are per-IP, others per user.
- **Limits:** payment gateway/refund policy, credit/deposit/installment and
  supplier-prepayment rules, tax/VAT/legal invoice fields, purchase returns/
  rounding, shipping formulas/carriers/tracking callback/notifications, seed
  data and reports remain unimplemented/owner decisions and fail closed.

## CRM, Support, Notifications, Reports and Audit architecture (Sprint 8)

- **CRM and organizations:** `apps.customers` adds nine models:
  `CustomerContact`, `CustomerTag`, `CustomerNote`, `CustomerDiscount`,
  `CustomerActivity`, `Organization`, `OrganizationRole`, `OrganizationMember`
  and `CustomerCreditAccount`. Customers read/patch their own profile and
  CRUD own addresses/contacts; staff need exact model permissions. One primary
  contact per customer is enforced by a partial unique constraint and customer
  lock; tags are normalized unique per customer. `CustomerActivity` is
  append-only via PostgreSQL trigger. `CustomerDiscount` stores a percentage
  or fixed-Toman amount with validity/active flag, is audited and can only be
  deactivated (no delete); it is **not** applied by the pricing engine, quote
  calculation or orders. Organization roles are seeded catalog labels
  (`owner`, `orderer`, `approver`) and grant no Django permissions/order/
  payment/credit/data authority. Membership is unique per organization+customer
  and every active organization retains at least one active owner under an
  organization lock (last-owner removal/demotion fails with conflict).
  `CustomerCreditAccount` is one-to-one with bounded non-negative integer Toman
  fields and fail-closed: `CUSTOMER_CREDIT_ENABLED=false`, production rejects
  enabling, create endpoint returns `503 credit_unavailable` and persists
  nothing.
- **Notifications:** `apps.notifications` adds five models:
  `NotificationProvider`, `NotificationTemplate`, `NotificationPreference`,
  `Notification` and `NotificationDelivery`. Providers are seeded with one
  active internal in-app default plus disabled email/SMS providers; a partial
  unique constraint allows one default per channel. Templates are unique per
  event+channel over a 13-event catalog, accept strict scalar `{{ name }}`
  placeholders from per-event allow-lists and reject sensitive key names
  (password/token/secret/card/OTP/national/economic/phone/address/email).
  Preferences resolve per user/channel/event with channel defaults (in-app
  enabled, email/SMS disabled). Notifications are unique per recipient+
  idempotency key with canonical payload-hash conflict detection; one delivery
  row exists per notification+channel with bounded attempts (default 3),
  configurable backoff (default 300s), a Beat due-retry task (every 60s,
  limit 100) and a permissioned manual retry endpoint. Hooks are wrapped
  safely so a notification failure never rolls back the originating business
  transaction; logs avoid bodies/recipients/secrets. Email/SMS flags default
  false and production rejects enabling them; no real email/SMS provider is
  integrated.
- **Support:** new `apps.support` has seven models: `SupportTicket`,
  `TicketMessage`, `TicketAttachment`, `Conversation`,
  `ConversationParticipant`, `ConversationMessage` and `ModerationEvent`.
  Tickets (`TKT-...`) and conversations (`CNV-...`) use generated reference
  numbers and controlled statuses/categories/priorities. Customer APIs are
  ownership-scoped with generic 404s; staff APIs require exact model/custom
  permissions. Private conversations require both `support.view_conversation`
  and `support.access_private_conversation`, and staff ticket/conversation/
  attachment access writes `DataAccessLog`. Attachments reuse the private
  storage root under `support/attachments/` with magic-byte allow-listed
  formats (`pdf,png,jpeg,tiff` default), size bound (default 104,857,600
  bytes), stored checksum and authenticated `nosniff`/`no-store` downloads; no
  public URL exists. `ModerationEvent` is append-only via trigger; reporting
  and moderation actions require a reason, update target visibility atomically
  under locks and are audited; hidden/removed content and internal notes are
  invisible to customers. No malware scanner, automatic deletion or retention
  purge is implemented.
- **Reports:** new `apps.reports` has `ReportExportJob`. Fourteen
  `REPORT_DEFINITIONS` management reports require `reports.view_report` plus a
  per-report domain permission at API and service layers; six customer report
  endpoints expose only own records and customer-safe fields. Report
  aggregations return bounded integer-Toman JSON (no floats), default 30-day/
  max 366-day period, and explicitly report unavailable/incomplete policy data
  (`overdue.available=false`, incomplete cost flags). CSV export creation
  requires `Idempotency-Key` and `reports.export_report` plus the report domain
  permission; a Celery task writes a private file under `reports/exports/` with
  checksum/size/status and audit; only the requester can download it and the
  download records `DataAccessLog`. `xlsx`/`pdf` fail closed with
  `400 export_format_unavailable`; no XLSX/PDF dependency exists.
- **Audit and security:** `apps.audit` adds append-only `SecurityEvent` and
  `DataAccessLog` (existing `AuditLog` unchanged), for four new append-only
  triggers total with `CustomerActivity`/`ModerationEvent`. The sanitizer
  rejects floats, forbidden secret/token/password/card/OTP keys and excessive
  depth/size. `SecurityEvent` records auth/OTP outcomes and Django-admin role/
  group/permission/staff-status changes through safe hooks; `DataAccessLog`
  records private file grant use, staff private support access/downloads and
  report export downloads. Read-only staff query APIs under `/api/v1/admin/`
  require `audit.view_auditlog`, `audit.view_securityevent` or
  `audit.view_dataaccesslog`; admin registrations are read-only.
- **API and OpenAPI:** Sprint 8 adds 75 paths / 117 operations across
  customers/customer-groups/organizations/notifications/support/reports/audit
  with exact codenames, owner scoping, strict serializers/redaction and 15
  cache-backed throttle scopes. Only
  `POST /api/v1/reports/admin/exports/` requires `Idempotency-Key` within
  Sprint 8. The validated schema totals 317 paths / 481 operations with 117
  operations carrying `Idempotency-Key`.

## Integration, verification and staging architecture (Sprint 9)

- **No new domain app, API route or frontend.** Sprint 9 adds verification
  tooling, fail-closed staging settings, tests and documentation only.
- **API E2E and panel contract:** `backend/tests/test_sprint9_e2e.py` (4 tests)
  drives customer and staff panel journeys through real URL routing, DRF
  views/serializers, OTP/JWT auth, permissions, services, private storage,
  eager Celery tasks and audit over the full Django stack with synthetic
  fixtures and mock SMS in tests. It also verifies permission/validation/
  fail-closed boundaries and the connected-panel OpenAPI path/method/security
  contract. No frontend/browser UI exists; browser E2E requires a frontend
  decision.
- **Staging settings guard:** `config.settings.staging` inherits production
  and fails closed unless staging-sensitive values are explicit and safe:
  exact non-wildcard hosts, explicit `https://` CORS/CSRF origins, dedicated
  non-development/non-test `POSTGRES_DB`/`USER`/`HOST`/`PORT`, absolute private
  media outside public `MEDIA_ROOT`, explicit `redis://`/`rediss://` URLs for
  cache/broker/result with Django `RedisCache`, `HEALTH_CHECK_CACHE=true`,
  non-eager Celery with non-empty `CELERY_BEAT_SCHEDULE`, disabled SMS/payment
  providers and dummy email, disabled credit/email/SMS flags, SSL redirect,
  secure cookies and consistent non-negative HSTS. 57 tests in
  `test_sprint9_staging.py`; `.env.staging.example` holds placeholders only.
  No environment is provisioned or deployed.
- **Load tool:** `scripts/load_test.py` issues bounded read-only GET requests
  only against fixed allow-listed public/authenticated paths, defaults to
  loopback, requires explicit exact `--allow-host` plus HTTPS for non-loopback,
  refuses redirects/proxies, never prints response bodies, reads an optional
  bearer token only from `CHAPINO_LOAD_AUTH_TOKEN` and enforces bounds
  (1-500 requests, 1-20 concurrency, max 8 paths, timeout ≤30s, default max
  error rate 0); 37 tests. The real local smoke (60 requests, 4 concurrency,
  3 public paths) returned 60 HTTP 200 with 0 errors in 3.0179s (19.88 req/s;
  mean 197.3 ms, p95 340.6 ms, max 408.8 ms) using LocMemCache because no
  local Redis was running; it is a smoke, not a capacity benchmark.
- **Backup/restore drill tool:** `scripts/backup_restore_drill.py` accepts only
  `test_*`/`chapino_drill_*` sources and `chapino_drill_*` targets (differing,
  non-reserved), requires `--confirm-drill`, passes credentials only through
  libpq environment and redacts `PGPASSWORD`, keeps the custom-format dump in a
  temporary directory removed afterwards, drops the target unless
  `--keep-target`, and compares table row inventories, public-schema object
  counts and `django_migrations` rows; 26 tests. A real drill on local
  PostgreSQL 17.12 passed (156 tables, 912 rows across 8 tables, 1,207
  constraints, 100 triggers, 94 functions, 72 migration rows verified), then
  removed the dump and both disposable databases.
- **Security/dependency review:** read-only OSV snapshot for all 47 pinned
  lock packages found 0 known vulnerabilities; 10 packages have newer releases
  but none were upgraded; `pip-audit`/`safety` are not installed. Findings and
  residual risks S9-SR-01..12 are documented in
  `docs/sprint-9-security-review.md`; dependency evidence is in
  `docs/sprint-9-dependency-scan.json`; staging checklist in
  `docs/sprint-9-staging-readiness.md`; consolidated open decisions and debt in
  `docs/open-decisions-and-debt-register.md`.

## Authentication and authorization

- `AUTH_USER_MODEL = accounts.User` from the first migration.
- The User model has a UUID primary key and an optional unique `phone_number`.
- **Customers** authenticate with phone number + OTP. Unknown phone numbers are
  auto-registered after successful verification. Customer passwords are not
  mandatory; auto-created users have an unusable password.
- **Staff** authenticate with username/password and then an OTP sent to the
  phone number on their account. Tokens are issued only after both steps.
  Customer OTP challenges cannot authenticate staff, and staff challenges
  cannot be used on the customer verify endpoint.
- JWT uses `djangorestframework-simplejwt`: 15-minute access tokens,
  7-day refresh tokens, rotation with blacklist after rotation, logout and
  logout-all. Access tokens remain valid until expiry; `logout-all` blacklists
  refresh tokens.
- OTP challenges are hashed, single-use, expiring, attempt-limited and stored in
  PostgreSQL. The plaintext code exists only in the provider message and in
  memory.
- Per-phone and per-IP hourly limits are DB-backed and serialized with a
  PostgreSQL advisory lock. Cache-backed DRF scoped throttles add a second
  layer (`otp_request`, `otp_verify`, `staff_login`, `token`).
- Authorization is permission-based on the backend. Hiding a frontend button is
  never sufficient.
- Staff customer APIs require `is_staff` plus `DjangoModelPermissionsWithView`,
  so reads require the model `view_*` permission. Staff catalog APIs use the
  same combination per catalog model: reads require `view_*`, create
  `add_*`, update `change_*`, delete `delete_*`; being staff or holding
  another app's permission never grants catalog access.
- Public catalog APIs are explicitly `AllowAny` read-only and query only
  active/published records; staff catalog APIs are under `/admin/` and require
  authenticated staff permissions.
- Customer self-service APIs are scoped to the authenticated user's customer
  profile; object lookups are filtered by that profile to prevent IDOR.
- Staff pricing configuration APIs require the same per-model
  `DjangoModelPermissionsWithView` pattern (`view_*` for reads, `add_*` for
  create, `change_*` for update, `delete_*` for delete). Pricing actions use
  `HasPricingPermission` with exact codenames:
  `pricing.publish_pricingruleversion`, `pricing.retire_pricingruleversion`,
  `pricing.manual_override_pricequote`, `pricing.change_pricequote`,
  `pricing.add_pricequote`, `pricing.change_pricequoterequest`. Pricing
  services repeat sensitive actor/ownership/permission checks as defence in
  depth.
- Customer pricing APIs require an active customer profile and filter quote
  and quote-request lookups to the authenticated user's customer; cross-owner
  or missing IDs return generic 404 responses. No anonymous pricing route
  exists.
- Files customer APIs require an active customer profile and filter design
  files/versions/upload sessions/download grants to the authenticated user's
  customer/orders; cross-owner or missing IDs return generic 404 responses.
  Staff Files/Prepress routes require active staff with exact codenames and
  repeat checks in services. The download capability route is allow-any with
  an opaque single-use token and generic errors for invalid/expired/used
  grants; no public permanent file URL exists.
- Sprint 6 Inventory/Machines/Production APIs are staff-only with exact
  codenames repeated in services; no customer/anonymous endpoint exists and no
  permission is auto-assigned. Default view codenames
  (`machines.view_machine`, `production.view_productionjob`) are not
  re-declared in `Meta.permissions`; only non-default custom codenames are
  declared. Recording production material usage/waste requires both the
  production permission and `inventory.consume_stock`.
- Staff role groups (`owner`, `order_manager`, `prepress`,
  `production_operator`, `warehouse`, `accountant`, `support`, `viewer`) can be
  seeded with `manage.py seed_roles`. Permissions are intentionally not assigned
  automatically; the owner must define the role-to-permission mapping.
- Customer groups use the five specification codes and are seeded by data
  migration. Sprint 8 adds staff profile/group update under
  `customers.change_customer` with before/after audit snapshots; no separate
  group-history model is added and audit records capture the snapshot changes.
- Sprint 8 exact-codename authorization: CRM model permissions for contacts,
  notes, tags, discounts, activities, organizations, organization roles,
  members and credit account; `notifications.manage_notificationprovider`,
  `notifications.retry_notificationdelivery`; `support.access_private_conversation`,
  `support.moderate_content` plus support model permissions;
  `reports.view_report`, `reports.export_report`; `audit.view_auditlog`,
  `audit.view_securityevent`, `audit.view_dataaccesslog`. Private support
  conversations require both `support.view_conversation` and
  `support.access_private_conversation`; services repeat sensitive checks and
  admin registrations are read-only. No role-to-permission mapping is
  auto-assigned.
- Sprint 9 adds no new permissions/routes; API E2E tests verify the 401/403
  boundary matrix (viewer vs mutator, view-only conversation denial without
  access permission, report domain-permission denial, staff/customer route
  separation and staff self-access denial).

## SMS abstraction

- `BaseSMSProvider` defines one provider-independent `send(SMSMessage)` method.
- The active provider is selected by the dotted path `SMS_PROVIDER` and resolved
  lazily on send, so production can start with OTP disabled.
- `ConsoleSMSProvider` prints to stdout in development; `MockSMSProvider`
  captures messages in tests. Both are development/test only.
- `DisabledSMSProvider` raises a controlled error and is allowed in production
  for fail-closed operation until a real provider is approved.
- Production settings reject console/mock providers and require an explicit
  provider.
- Provider failures are normalized to a controlled `503`; OTP challenges created
  in the failed transaction are rolled back.
- SMS sending is synchronous in Sprint 1 (not Celery). A real provider and an
  asynchronous delivery path require owner approval and integration testing.
- Sprint 8 extends `apps.notifications` with a channel/provider abstraction:
  in-app notifications are internal and enabled by default; email and SMS
  channels default to disabled (`NOTIFICATIONS_EMAIL_ENABLED=false`,
  `NOTIFICATIONS_SMS_ENABLED=false`), are rejected by production/staging when
  enabled, and use disabled/dummy providers until owner-approved providers
  exist. Provider/template/delivery CRUD and retry are staff permission-gated;
  templates are strict scalar placeholders with sensitive-key rejection. This
  channel abstraction does not replace the OTP `SMS_PROVIDER` fail-closed
  contract.

## API conventions

- Base path: `/api/v1/`.
- OpenAPI 3 schema at `/api/v1/schema/`; Swagger UI and ReDoc are public. The
  generated schema validates cleanly with 317 paths / 481 operations overall
  (`tests/test_sprint8_openapi.py` asserts the exact Sprint 8 contract of 75
  paths / 117 operations across customers, customer-groups, organizations,
  notifications, support, reports and audit prefixes, plus path params,
  forbidden/sensitive fields and security declarations). 117 operations carry
  an `Idempotency-Key` header parameter (Sprint 3 pricing 8, Sprint 4 orders
  11, Sprint 5 files/prepress 13, Sprint 6 inventory/machines/production 51,
  Sprint 7 purchasing/finance/delivery 33, Sprint 8
  `POST /api/v1/reports/admin/exports/` 1; Sprint 9 adds no routes).
- Standard pagination, filtering, search and ordering are configured globally.
- Successful responses use normal resource payloads; errors use a stable
  envelope `{"error": {"code", "message", "details", "request_id"}}`.
- OTP cooldown and pricing 429 rate-limit responses include `Retry-After`.
- DRF errors and Django-level 400/403/404/500 responses on `/api/` paths share
  that envelope; non-API/admin errors keep Django's HTML responses.
- Error messages are translatable and follow the active language (`fa-ir` by
  default); `LocaleMiddleware` negotiates `Accept-Language`.
- Every API operation must declare a permission.
- Sensitive quote/quote-request actions use mandatory `Idempotency-Key`
  headers (8 POST actions, 8–128 safe characters): same actor/operation/key and
  canonical payload replays the original result, a changed payload returns
  `409 idempotency_conflict`. Configuration/publish/retire/tier writes do not
  take an idempotency key and rely on permissions, locks, state/constraint
  conflicts and audit.
- Pricing request/response serializers are strict: unknown and read-only keys
  are rejected, numeric inputs reject floats/booleans, payable fields are
  integer Toman `*_toman`, and Decimal rates/quantities serialize as strings.
  Customer responses omit raw snapshots, hashes, internal breakdowns/notes,
  other customers' data and actor details; staff quote responses omit raw
  snapshots/internal breakdowns.
- Pricing uses seven cache-backed DRF throttle scopes (`pricing_read`,
  `pricing_request`, `pricing_accept`, `pricing_config`,
  `pricing_config_write`, `pricing_override`, `pricing_request_review`) with
  defaults in settings and optional `DRF_THROTTLE_PRICING_*` environment
  overrides; `.env.example` was intentionally held unchanged. Tests raise the
  scopes and verify 429 envelope/`Retry-After` isolation without leaks.
- The frontend must never be the source of truth for price, permission or final
  status.
- API versioning must not be broken without a compatibility plan.

Sprint 1 endpoint groups:

- `/api/v1/auth/` — customer OTP request/verify, staff login/verify, token
  refresh, logout, logout-all.
- `/api/v1/users/me/` — current user summary and permissions.
- `/api/v1/customers/me/` and `/api/v1/customers/me/addresses/` — customer
  self-service.
- `/api/v1/customers/` and `/api/v1/customers/{id}/` — read-only staff customer
  API.
- `/api/v1/customer-groups/` — staff group CRUD.

Sprint 2 endpoint groups:

- `/api/v1/catalog/categories/`, `/api/v1/catalog/production-methods/`,
  `/api/v1/catalog/products/` (plus `/{id}/` details) — public anonymous
  read-only catalog; products support filters, search and ordering.
- `/api/v1/catalog/admin/` — staff management CRUD for categories, production
  methods, products, product-production-method links, attributes,
  attribute-values, option-groups, options, option-values, variants, images and
  documents, each gated by the corresponding catalog model permission.
- Product writes use `POST`/`PATCH`/`DELETE` only (`PATCH` is partial update;
  `PUT` is not exposed). Staff product `DELETE` archives the product
  (`is_active=False`, `is_published=False`) instead of hard-deleting it.
- Catalog domain errors use the standard envelope with stable codes:
  `409 category_in_use`, `409 production_method_in_use`,
  `409 catalog_item_in_use`; validation errors return `400` with field details.

Sprint 3 endpoint group under `/api/v1/pricing/`:

- Customer routes: own quote list/detail/accept (`quotes/`,
  `quotes/{id}/accept/`) and quote-request list/create/detail
  (`quote-requests/`); authenticated customer profile required, owner-scoped.
- Staff configuration routes under `/api/v1/pricing/admin/`:
  `service-codes/`, `rules/`, `versions/` (+ `{id}/publish/`, `{id}/retire/`),
  `formulas/`, `components/`, `tiers/`, `discounts/`, `surcharges/`,
  `conditions/`; per-model Django permissions plus exact publish/retire custom
  permissions.
- Staff quote/request routes: `admin/quotes/` (list/create issue),
  `admin/quotes/{id}/` (detail), `.../accept/`, `.../override/` and
  `admin/quote-requests/` (list/staff-create), `{id}/` (detail),
  `{id}/reject/`, `{id}/issue/`; exact pricing permissions as above. Every
  quote/request state-changing API action requires `Idempotency-Key` and
  returns the structured envelope on errors with 400/403/404/409 statuses;
  configuration write DB failures map to safe 409 codes (`pricing_item_in_use`,
  `pricing_configuration_conflict`, `pricing_configuration_error`).
- No anonymous/guest quote, public estimate or customer direct quote-creation
  route is exposed; schema/docs endpoints remain public/unthrottled pages with
  no credentials or real pricing data.

Sprint 4 endpoint group under `/api/v1/orders/`:

- Customer routes (active customer profile, owner-scoped, generic 404s):
  `orders/` (list), `orders/from-quote/` (convert accepted own quote),
  `orders/{id}/` (detail), `orders/{id}/cancellation-requests/` (list/create)
  and `orders/{id}/cancellation-requests/{request_id}/withdraw/`.
- Staff routes under `/api/v1/orders/admin/`: list/detail, `from-quote/`,
  `{id}/transition/`, `{id}/revisions/`, `{id}/notes/`,
  `{order_id}/cancellation-requests/` and
  `{id}/cancellation-requests/{request_id}/approve/`, `/reject/`, `/withdraw/`;
  exact order codenames per route. Staff conversion requires explicit
  `in_person`/`admin_created` channel and explicit delivery/pickup fulfillment.
- Order responses are redacted per audience (no raw snapshots, snapshot hashes
  in revision output, internal breakdowns or other customers' data); customer
  notes include only `customer_visible` notes. All 11 state-changing order
  `POST` actions require `Idempotency-Key`. Order errors map to safe structured
  codes (`invalid_order_transition`, `transition_not_enabled`,
  `quote_not_convertible`, `idempotency_conflict`, `order_integrity_error`,
  `order_conflict`, `order_permission_denied`, etc.) without SQL/stack details.

Sprint 5 endpoint groups under `/api/v1/files/` and `/api/v1/prepress/`:

- Files customer routes: own design file list/detail, version compare,
  upload-session create/list-progress/chunk-PUT/complete and version download
  grant create. Files capability route: `files/download-grants/{id}/?token=...`
  (opaque single-use, throttled). Staff routes under `files/admin/`: design
  file list/detail, upload sessions/chunks/completion and version download
  grants with exact Files codenames.
- Prepress customer routes: own order inspection list/detail, file-approval
  list/create. Staff routes under `prepress/admin/`: order inspection
  list/create/detail, inspection issue create, issue resolve, request revision,
  production-readiness check and profile list/create/detail/update with exact
  Prepress codenames.
- Files/Prepress responses are redacted (no storage keys, token hashes, private
  root paths, SQL/driver details or raw stack traces); strict serializers reject
  unknown/read-only fields and client-supplied storage keys/checksums/statuses.
  All state-changing POST actions require `Idempotency-Key`; chunk PUT is
  idempotent by index while in progress. Six cache-backed throttle scopes return
  structured 429 with `Retry-After`.

Sprint 6 endpoint groups under `/api/v1/inventory/admin/`,
`/api/v1/machines/admin/` and `/api/v1/production/admin/`:

- Inventory: setup (`material-categories/`, `warehouses/`, `locations/`,
  `materials/`, `lots/` + `{id}/`), `balances/` (plain list),
  `movements/` (+`{id}/` read-only), `movements/receipt/`,
  `movements/transfer/`, `adjustments/` (+`{id}/`), `reservations/`
  (+`{id}/`, `{id}/release/`), `stock-counts/` (+`{id}/`, `{id}/confirm/`),
  `usages/` (+`{id}/` read-only). Exact Inventory codenames per route.
- Machines: `machines/`, `capabilities/`, `compatibilities/`,
  `operator-assignments/` (+`{id}/deactivate/`), `maintenances/`
  (+`{id}/start/`, `{id}/complete/`), `downtimes/` (+`{id}/end/`),
  `production-logs/` (+`{id}/` read-only), each (`{id}/` detail where
  applicable) with `machines.view_machine`/`machines.manage_machine`/
  `machines.log_downtime`.
- Production: `stage-templates/`, `jobs/` (+`{id}/start/`, `pause/`, `resume/`,
  `complete/`, `estimate/`, `actual-cost/`), stage `assign-machine/`/
  `assign-operator/`, `stages/` (`start/`, `pause/`, `resume/`, `complete/`,
  `material-usages/`, `waste/`), `jobs/` `issues/` + `issues/{id}/resolve/`,
  `quality-checks/` + `quality-checks/{id}/decide/`, `outsourcing/` +
  `outsourcing/{id}/start/`/`complete/`; exact Production codenames, default
  `production.view_productionjob`, no outsourcing cancel.
- All 51 state-changing POST/PATCH routes require `Idempotency-Key` with
  canonical payload hash including `request_id`; missing key returns
  `400 invalid_idempotency_key` and payload mismatch returns
  `409 idempotency_conflict`. Strict serializers reject unknown/read-only fields;
  responses map domain errors to safe codes without SQL/stack details. Twelve
  cache-backed throttle scopes return structured 429 with `Retry-After`.

## Background processing

- Celery is configured with Redis as broker and result backend.
- Celery Beat is included in the development Compose topology.
- Tasks must have bounded retries/backoff, be idempotent when financial or
  otherwise sensitive, and have observable failures.
- Sprint 1 still includes only `common.ping`; OTP delivery is synchronous. The
  test suite executes Celery tasks eagerly.
- Sprint 5 adds Files processing (`process_file_version`) and expired upload
  session cleanup Celery tasks with bounded retries/backoff, observable job
  state/error codes and audit. They are tested eagerly; live Redis/Celery
  worker/beat scheduling and monitoring remain unverified in this workspace.
- Sprint 6 and Sprint 7 writes are synchronous transactional services; no new
  Celery task is required by Sprint 7 rules.
- Sprint 8 adds Celery notification delivery dispatch/processing and report
  export CSV generation tasks plus a periodic `retry_due_notification_deliveries`
  Beat entry (every 60 seconds, due-retry limit 100 by default). They are
  tested eagerly; notification/report failures are isolated from originating
  business transactions. Live Redis/Celery worker/beat verification remains
  unverified locally.
- Sprint 9 adds a fail-closed staging settings module requiring explicit
  `redis://`/`rediss://` cache/broker/result URLs, `RedisCache`,
  `HEALTH_CHECK_CACHE=true`, non-eager Celery and a non-empty Beat schedule; it
  also adds a bounded local read-only load smoke and a disposable-database
  PostgreSQL backup/restore drill. Docker/Linux/Nginx/TLS, CI, live
  Redis/Celery worker/beat, production backup policy and browser E2E remain
  unverified debt/owner decisions (`docs/sprint-9-staging-readiness.md`).

## Logging and observability

- A request-ID middleware accepts a validated client `X-Request-ID` or
  generates a UUID, returns it in the response, and stores it in a context
  variable.
- `JsonFormatter` emits timestamp, level, logger, message, request ID and a
  small allow-list of extra fields. Arbitrary record attributes are not
  emitted, reducing accidental secret leakage.
- Request logging records method, path (without query string), status and
  duration. Bodies, tokens, passwords and OTP codes are not logged. 5xx
  responses are logged at error level.
- OTP delivery failures log only event name, challenge ID and exception type;
  never the phone message body or code.
- `CORS_EXPOSE_HEADERS` exposes `X-Request-ID` to allowed browser clients.
- Health endpoints are intentionally generic: `{"status": "ok"}` or
  `{"status": "unavailable"}` without infrastructure details.

## Environments and deployment posture

| Environment | Settings | Intended use |
| --- | --- | --- |
| development | `config.settings.development` | Local runserver, DEBUG opt-in, console SMS |
| test | `config.settings.test` | pytest, locmem cache, eager Celery, mock SMS |
| staging | `config.settings.staging` | Production-hardened, fail-closed verification environment; requires explicit hosts/HTTPS origins, dedicated DB, private media, Redis/Celery and disabled providers/flags; **not deployed** |
| production | `config.settings.production` | Gunicorn/WSGI behind Nginx, HTTPS, explicit SMS provider, disabled gateway/credit/email/SMS flags |

- Secrets come from environment variables or a secret manager; `.env` is
  git-ignored.
- `.env.example` contains only names and non-sensitive placeholders.
- PostgreSQL is the reference database; SQLite is not accepted for Sprint
  acceptance tests.
- The example Nginx config is an HTTP reverse-proxy starting point; TLS
  termination, the real domain and certificates must be added separately before
  deployment. Nginx must forward `X-Forwarded-Proto`, the request ID and proxy
  headers, and Django's production settings must only trust that header behind
  that proxy.
- Static files are served by Nginx from `backend/staticfiles/` (or
  `/app/staticfiles/` in the container) in a deployment; media/private files
  are **not** exposed through a public URL.
- WSGI/ASGI default to production settings; the Celery app deliberately does
  not set a development default, so it cannot silently override that choice.
- Deployment, commits and pushes require explicit owner approval.

## Security baseline currently configured

- `DEBUG=False` in base/test/production; explicit development opt-in.
- Mandatory secret key in all environments; production also enforces length,
  rejects placeholder/weak test keys, and requires explicit hosts with no
  wildcard.
- Password validators, secure cookies, `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, same-origin referrer policy.
- HTTPS redirect, secure cookies, proxy SSL header and opt-in HSTS in
  production; a non-TLS redirect is refused.
- Explicit CORS origins and CSRF trusted origins; production requires
  `https://` origins and rejects `*`/`null`, weak database passwords and
  wildcard hosts.
- Production requires an explicit `SMS_PROVIDER` and rejects console/mock
  providers; `FINANCE_PAYMENT_GATEWAY` must be the disabled gateway. Production
  rejects enabling `CUSTOMER_CREDIT_ENABLED`, `NOTIFICATIONS_EMAIL_ENABLED` or
  `NOTIFICATIONS_SMS_ENABLED` until an owner-approved provider/policy exists.
- JWT signing uses the Django secret key by default; tokens are short-lived and
  refresh rotation/blacklisting are enabled.
- OTP codes are hashed with Django's password hasher, never stored or logged in
  plaintext, expire, are single-use and are invalidated on resend.
- Enumeration protection: generic OTP responses for known/unknown phones and a
  generic staff credential error.
- Django-level API error handlers return JSON without stack traces in
  production; error text is localized.
- DRF default permission `IsAuthenticated`; public meta/health/docs/auth views
  and the public catalog opt out explicitly. Auth views have scoped throttles.
- Staff reads require model view permissions; customer objects are filtered by
  the authenticated customer; staff catalog writes require per-model
  add/change/delete permissions.
- Public catalog output is separated from staff serializers and selectors:
  internal supplier fields, unpublished products, inactive children and
  non-public documents cannot appear in public responses.
- Catalog attribute rules are declarative whitelists (no user regex/expression/
  eval); metadata URLs are validated as absolute http(s) without credentials
  and never fetched by the backend.
- Variant option combinations are canonicalized with SHA-256 fingerprints and
  unique per product in both services and the database.
- Request ID validation prevents header injection and unbounded values; API
  error envelopes include the request ID and logs stay structured/redacted.
- Sprint 3 pricing enforces exact granular permissions at views and services;
  customer quote/request lookups are owner-scoped with generic 404s.
- Pricing serializers accept no client-provided totals/hashes/rule versions,
  reject unknown/read-only keys and floats/booleans for numeric inputs, and
  produce integer Toman / Decimal-string contracts. Money calculations remain
  backend-only integer Toman `Decimal` with `ROUND_HALF_UP`.
- Pricing snapshots are canonical SHA-256-hashed and re-verified on read;
  manual overrides require dedicated permission, reason, request ID, expected
  snapshot hash, floor check, row lock, audit and a superseding revision.
- Published pricing versions, frozen quote content, quote items/adjustments,
  applied-rule links, idempotency records and audit rows are protected by
  PostgreSQL triggers/constraints; pricing/audit Django Admin is read-only.
- Pricing configuration database errors are mapped to safe structured errors
  without SQL/driver/stack-trace leakage; customer/staff responses and throttle
  errors are scanned by tests for secret/internal markers and internal costs.
- Pricing quote/request replay integrity is validated; malformed/missing/
  wrong-type stored results raise controlled `QuoteIntegrityError`, and
  review audit rows capture the actual previous status.
- Pricing throttles are cache-backed (`ScopedRateThrottle`) with structured 429
  and `Retry-After`; shared-cache (Redis) guarantees remain unverified locally.
- Pricing DSL remains a restricted arithmetic parser/evaluator with no calls,
  attributes, strings, imports or code execution; node/depth/length limits and
  checksum/version checks fail closed.
- Residual database limits are explicit: no `btree_gist`/true exclusion
  constraint; cooperative advisory locks protect service paths only; a
  PostgreSQL superuser can bypass triggers.
- Sprint 4 orders enforce customer ownership and exact staff codenames at view
  and service layers, with read-only admin and no automatic permission grants;
  strict serializers reject unknown/read-only keys and client price/status
  inputs. Quote snapshots are copied without recalculation; revisions,
  snapshots, history, events, notes, cancellation decisions, idempotency
  records and audit rows are protected by PostgreSQL constraints/triggers.
  Pre-production cancellation requires mandatory reasons, allows one pending
  request, blocks staff self-approval and fails closed post-production; no
  refund or payment side effect is simulated. Order throttles return structured
  429 with `Retry-After`; shared-cache guarantees remain unverified. Order
  migrations are reversible and no real order data is seeded; development order
  tables remain uncreated.
- Sprint 5 files/prepress store private files outside public media with
  server-generated keys, magic-byte sniffing and no public permanent URL;
  finalized versions/checksums/checks/approvals/events/idempotency rows are
  immutable/append-only and protected against hard delete by PostgreSQL
  triggers/constraints. Download grants store only a token hash, expire by
  database time and are single-use atomic; no malware scan is claimed.
  Version-bound customer approvals are revoked on new versions (service +
  trigger), production readiness fails closed without active approval of every
  current version, exact codenames/read-only admin/strict serializers/redacted
  responses are enforced, and state-changing POST actions require
  `Idempotency-Key`. Files/prepress migrations are reversible and no real
  profiles/thresholds/data are seeded; development file/prepress tables remain
  uncreated.
- Sprint 6 inventory/machines/production enforce staff-only exact codenames at
  view and service layers, no automatic grants, read-only admin and strict
  serializers; production material usage requires both production and
  `inventory.consume_stock` permissions. The stock ledger is append-only with
  sequence/balance continuity and nonnegative `balance_after`; reservations are
  distinct from consumption and no negative stock is allowed. Production jobs
  snapshot exact approved version ids/checksums after the prepress readiness
  guard, re-verify at start and never mutate `Order.status`; stage/job
  transitions, machine exclusivity, downtime/maintenance blocking, authorized
  operators, required QC and append-only usage/waste/quality/idempotency rows are
  protected by PostgreSQL triggers/constraints. All 51 state-changing POST/PATCH
  routes require `Idempotency-Key`; 12 cache-backed throttle scopes return
  structured 429 with `Retry-After`; migrations are reversible and no real
  machine/material/unit/threshold data is seeded; development Sprint 6 tables
  remain uncreated.
- Sprint 7 adds staff-only purchasing/finance/delivery APIs with exact
  permissions, no automatic grants, read-only admin, strict serializers and
  structured redacted errors. Thirty PostgreSQL triggers/constraints back
  immutable/append-only records, quantity/allocation/payable/receivable bounds,
  controlled lifecycles, cross-domain membership and idempotency immutability.
  All 33 state-changing POST/PATCH routes require `Idempotency-Key`; twelve
  cache-backed throttle scopes return structured 429 with `Retry-After`.
  `FINANCE_PAYMENT_GATEWAY` defaults to disabled and production rejects any
  non-disabled gateway; callback terminal statuses require exact non-boolean/
  non-float integer Toman and `TOM`; no card data is accepted/stored; no
  payment/refund/SMS/carrier operation is simulated or sent. Development
  Sprint 7 tables remain uncreated.
- Sprint 8 CRM/support/notifications/reports/audit enforce exact permissions,
  owner isolation and strict serializers at view and service layers; legal
  identifiers are visible only to the owner or staff with
  `customers.view_customer`; organization roles grant no authority and
  preserve a last active owner; discounts are audited CRM records never applied
  to pricing; credit is fail-closed and production rejects enabling it.
  Notification templates are strict scalar placeholders with sensitive-key
  rejection; email/SMS channels/flags are disabled and production-rejected;
  dispatch is idempotent with payload-hash conflict detection and bounded
  retries that never roll back originating transactions. Support attachments
  use private storage with magic-byte/format/size/checksum protections and
  authenticated `nosniff`/`no-store` downloads; private conversations require
  dual permissions and record `DataAccessLog`; moderation events are
  append-only. Reports enforce per-report domain permissions, integer Toman
  and explicit unavailable/incomplete flags; CSV exports require
  `Idempotency-Key`, write private storage via Celery and are requester-only
  audited; XLSX/PDF fail closed. `SecurityEvent`/`DataAccessLog`/`AuditLog`/
  `CustomerActivity`/`ModerationEvent` are append-only with triggers; payloads
  are sanitized against floats/secret-like keys; query APIs are permissioned
  and read-only. Fifteen cache-backed throttle scopes return structured 429;
  concurrency tests cover locking/idempotency/default invariants. Read-only
  admin still permits superuser ORM writes and PostgreSQL superuser bypass is a
  documented residual risk; no malware scanner or retention/SIEM exists.
- Sprint 9 adds fail-closed `config.settings.staging` checks and 57 tests,
  panel API E2E/OpenAPI contract tests (4 tests, synthetic fixtures, mock SMS
  in tests only), a GET-only bounded load tool (37 tests, local smoke 60/60
  HTTP 200, 0 errors; LocMemCache used because no local Redis was running), a
  disposable PostgreSQL backup/restore drill tool (26 tests; real PG 17.12
  drill passed, both disposable DBs removed) and a read-only OSV dependency
  snapshot (47 pinned packages, 0 vulnerable; 10 outdated, no upgrades).
  Residual risks S9-SR-01..12 are recorded in
  `docs/sprint-9-security-review.md`; no deployment, production change or
  external security certification occurred.

## Open decisions intentionally not guessed

Provider for SMS/email (a real provider is not integrated), payment gateway,
refund/cancellation rules, shipping providers, file size/format limits, real
pricing formulas/tariffs, machine capacity, file retention, organizational
credit rules, exact timezone, guest checkout, offline policy, production
server/domain/resources and whether a local device agent is needed. These remain
per section 25 of the specification. Additional Sprint 1 owner decisions: the
real SMS provider, the exact printing-house timezone, and a Redis/CI
integration environment. Sprint 2 defers `ProductWorkflow`,
`ProductServiceAvailability`, full `Supplier`/`ProductSupplier`/`ProductTemplate`
modeling, customer-selected order/quote attribute values, binary upload/storage
and integration of Django admin catalog forms with service-layer validation;
these are tracked in `docs/sprint-2-report.md`. Sprint 3 keeps these owner
decisions open and adds:

- staff role-to-permission mapping and operational assignees (no pricing
  permission is auto-assigned);
- real operational tariffs, component rates, formulas, minimums, base prices,
  discounts/surcharges and service-code allow-list values (none seeded);
- approved formula function whitelist/parser expansion if operational formulas
  need more than the restricted arithmetic grammar;
- quote validity duration default/expiry policy (24 hours is technical only),
  override reason bounds, second-person approval (if any) and staff-on-behalf
  acceptance policy;
- whether configuration/publish/retire/tier mutations need mandatory
  `Idempotency-Key` replay contracts;
- customer direct quote issuance versus the current request-review workflow;
- `btree_gist`/an approved alternative exclusion mechanism if database-enforced
  concurrent overlap beyond service locks is required, and whether the
  `SimpleConfigWriteMixin`/`DraftChildWriteMixin` config write paths need
  explicit row lock/refetch hardening;
- final client-facing currency string (`TOM` currently) and whether public
  schema/docs endpoints should stay public/unthrottled;
- unlocking Redis, OTP/SMS provider, Docker/Linux/Nginx/TLS, CI, load,
  backup/restore, browser E2E and real infrastructure verification.

Sprint 4 implements the OD-01..OD-14 baseline recommendations pending explicit
owner confirmation or revision and leaves these owner decisions open:

- explicit confirmation or revision of OD-01..OD-14 as documented in
  `docs/sprint-4-owner-decisions.md` and `docs/sprint-4-report.md`;
- staff role-to-permission mapping and operational assignees for order
  conversion, transitions, revisions, notes and cancellation review;
- ownership and policy for payment, refund, production-stop/cost recording and
  post-production cancellation in later sprints;
- shared-cache (Redis) verification for throttle guarantees;
- whether schema/docs endpoints remain public/unthrottled;
- later-sprint lifecycles for production/machines/inventory,
  purchasing/finance/delivery, CRM/support/notifications/reports and
  integrations/release readiness.

Sprint 5 implements the OD-S5-01..13 baseline recommendations pending explicit
owner confirmation or revision and leaves these owner decisions open:

- explicit confirmation or revision of OD-S5-01..13 as documented in
  `docs/sprint-5-owner-decisions.md` and `docs/sprint-5-report.md`;
- final file limits/formats/TTLs, malware scanner/quarantine policy, retention/
  archival/deletion procedure and legal hold, deep preflight tooling and
  thresholds;
- approval policy details (warnings, staff-on-behalf/offline approval, exact
  legal wording) and file-less service exemption from the readiness guard;
- staff role-to-permission mapping and operational assignees for Files and
  Prepress;
- shared-cache (Redis) verification, live Celery worker/beat topology and
  monitoring/alerting, shared private storage (S3/MinIO) and development DB
  migration approval.

Sprint 6 implements the OD-S6-01..12 baseline recommendations pending explicit
owner confirmation or revision and leaves these owner decisions open:

- explicit confirmation or revision of OD-S6-01..12 as documented in
  `docs/sprint-6-owner-decisions.md` and `docs/sprint-6-report.md`;
- real machine inventory/specifications/capacities/speeds, materials, units,
  minimum-stock thresholds and maintenance intervals (all unseeded);
- production stop/cancel/cost workflow and post-production cancellation
  integration; whether order status aggregates production state and the exact
  payment/order gate for production start;
- inventory negative-stock exceptions, automatic reservation expiry, approved
  unit conversion/valuation/rounding and lot/expiry handling;
- outsourcing stage auto-completion, cost categories and approval limits;
- staff role-to-permission mapping and operational assignees for Inventory/
  Machines/Production;
- shared-cache/Redis verification, live Celery worker/beat topology and
  monitoring/alerting, and development DB migration approval.

Sprint 7 implements the OD-S7-01..14 baseline recommendations pending explicit
owner confirmation or revision and leaves these owner decisions open:

- explicit confirmation or revision of OD-S7-01..14 as documented in
  `docs/sprint-7-owner-decisions.md` and `docs/sprint-7-report.md`;
- real payment gateway/provider credentials/callback contract, online refunds
  and refund/cancellation/credit/deposit/installment policies;
- tax/VAT and legal invoice/correction/credit-note policy;
- supplier prepayment/credit, purchase returns/credit notes, over-receipt
  tolerance and fractional-price rounding policy;
- real shipping tariffs/formulas, carrier integrations/tracking callback,
  multi-destination shipment, proof-of-delivery file policy and customer
  delivery notifications;
- real supplier/shipping/cash-account master data and operational assignees;
- staff role-to-permission mapping for Purchasing/Finance/Delivery;
- observed supplier performance criteria and any sourcing scoring/recommendation
  policy (currently only recorded figures);
- shared-cache/Redis verification, live Celery worker/beat topology and
  monitoring/alerting, and development DB migration approval.

Sprint 8 implements the OD-S8-01..12 baseline recommendations pending explicit
owner confirmation or revision and leaves these owner decisions open:

- exact CRM field-level visibility matrix per staff role and customer
  self-management scope (OD-S8-01/11);
- organization role authority/order approval/payment/credit/ticket sharing/
  ownership transfer and data sharing (OD-S8-02);
- customer discount mapping to pricing rules/stacking/rounding/approval
  (OD-S8-03);
- customer credit existence/approval/ceilings/settlement/accounting (OD-S8-04);
- real SMS/email providers, sender identities, credentials, enabling,
  bounce/complaint handling and retention (OD-S8-05/06);
- support categories/priorities/SLA/staff access roles/attachment retention/
  moderation appeal/legal hold/organization ticket sharing (OD-S8-07);
- report KPI/revenue/cost/overdue/period-close/access/large-report policy,
  export formats (XLSX/PDF) and retention (OD-S8-08/09);
- audit/security/data-access retention, archival, per-role access, privacy,
  SIEM shipping and legal hold (OD-S8-10);
- production topology, staging, backup acceptance, dependency scanning/patch
  policy and monitoring/SIEM (OD-S8-12).

Sprint 9 implements the OD-S9-01..08 baseline recommendations pending explicit
owner confirmation or revision and leaves these owner decisions open:

- frontend technology/scope/repository strategy, browser E2E tooling and any
  additional panel workflow contracts (OD-S9-01);
- real staging hosts/domain/DNS/TLS/proxy topology, PostgreSQL/Redis/Celery
  hosting and sizing, persistent private media volume, secrets management,
  staging data policy and deployment/release ownership (OD-S9-02);
- load/capacity profile, staging window, SLOs, authenticated load-test
  credentials and whether soak/capacity testing is required (OD-S9-03);
- production backup frequency/retention, encryption/key custody, offsite
  copies, PITR/WAL archiving, RPO/RTO, drill schedule/operators and whether
  production may be a drill source (OD-S9-04);
- dependency upgrade cadence/approval, CI scanning/SBOM/automated updates,
  major upgrade evaluation, patch SLAs and installing scanning tools
  (OD-S9-05);
- acceptance of security residual risks, external penetration testing/SAST/
  DAST/WAF/secret scanning, malware-scanning strategy, monitoring/SIEM and
  production security sign-off criteria (OD-S9-06);
- staging deployment authorization and the separate production deployment
  decision (OD-S9-07);
- acceptance of Sprint 8-9 deliverables, the deferred comprehensive Sprint 3/4
  audit authorization and resolution/revision of all decisions (OD-S9-08).

The consolidated register covering Sprints 4-9 owner decisions and technical
debt is `docs/open-decisions-and-debt-register.md`.
