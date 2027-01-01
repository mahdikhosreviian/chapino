# Chapino Backend — Sprint 3 Phase 4 Report (API & Permissions)

- **Date:** 2026-12-19
- **Status:** Phase 4 was implemented and verified locally. It now awaits
  explicit project-owner review and acceptance. **Phase 5 and later phases have
  not been started and remain blocked.**
- **Scope:** HTTP API and permissions layer around the accepted Sprint 3
  Phase 3 pricing engine: staff pricing configuration CRUD, staff quote issue/
  accept/override and quote-request review APIs, customer-owned quote/request/
  accept APIs, strict serializers and redaction, service-error mapping,
  idempotency enforcement, throttling, OpenAPI annotations and PostgreSQL API
  tests.
- **Process:** No commit, push, tag, branch, merge, deployment, production
  access, real business data, secrets/credentials, PostgreSQL extension or new
  third-party dependency was introduced. All work remains local and
  uncommitted.

## 1. Scope delivered

- **Pricing API package** under `backend/apps/pricing/api/`:
  - `urls.py` registers all pricing routes under `/api/v1/pricing/`.
  - `customer_views.py` implements customer-owned quote list/detail/accept and
    quote-request list/create/detail APIs.
  - `staff_views.py` implements permission-gated staff configuration CRUD,
    publish/retire actions, staff quote issue/detail/list/accept/override,
    and staff quote-request list/create/detail/reject/issue APIs.
  - `serializers.py` implements strict input validation, integer-Toman and
    Decimal-string fields, read-only response contracts and safe redaction.
  - `permissions.py` implements `HasPricingPermission` for exact pricing
    permissions without encoding any role-to-permission mapping.
  - `common.py` implements mandatory `Idempotency-Key` checks, redacted quote
    detail querysets, row-locked draft version lookup and safe config audit
    state snapshots.
  - `exceptions.py` maps pricing-domain failures to safe DRF errors and hides
    database internals during configuration writes.
- **Routing/config wiring:** pricing routes included in `config/api_urls.py`;
  throttle scopes/rates and OpenAPI settings added in
  `config/settings/base.py`; test throttle rates raised in
  `config/settings/test.py`.
- **Global API error handler:** `apps/common/api/exceptions.py` now wraps
  DRF errors in a structured envelope, maps Django `Http404` to a generic
  structured 404, maps Django `PermissionDenied` to DRF 403, preserves
  pricing-error mapping and adds `Retry-After` for throttled responses.
- **Quote-request idempotency gap closed:** `apps/pricing/services.py` and
  `apps/pricing/constants.py` extend `submit_quote_request` with an optional
  idempotency key for legacy internal callers while every API submission
  mandates the header. Replay/conflict/idempotency/audit all commit atomically.
- **Verification coverage:** 25 new Phase 4 API tests across five test files;
  full PostgreSQL suite now has **405 passing tests**.
- **Explicitly not implemented:** Phase 5+ work, customer direct quote
  creation via `POST /api/v1/pricing/quotes/` (quote issuance is staff-only),
  anonymous/guest quotes, public estimate endpoints, orders/conversion,
  payments, inventory, machines, tax/VAT, frontend, deployment or role-to-
  permission assignment. No real tariff/price/service-code/discount data was
  seeded.

## 2. Owner decision compliance

| # | Binding owner decision | Phase 4 evidence |
| --- | --- | --- |
| 1 | API contains no pricing calculation logic | Views only validate input, enforce permissions/idempotency and call Phase 3 services (`issue_quote`, `accept_quote`, `override_quote`, `submit_quote_request`, `reject_quote_request`, `issue_quote_from_request`, tier services). All financial and stateful behavior stays in the existing engine/services. |
| 2 | All financial calculations use `Decimal`, never `float` | API views contain no arithmetic; `TomanField`, `StrictIntegerField`, `DecimalRateField`, `QuantityField` and `reject_floats` reject JSON floats and booleans for integer/decimal/quantity/rate inputs, including nested JSON attributes/`value_json`. All calculations remain in the Phase 3 Decimal engine. |
| 3 | Integer Toman and Decimal-string response fields; no floats/booleans accepted for numeric inputs | Response money fields end in `_toman` and serialize as integers; Decimal quantities/rates serialize as strings. Strict serializers reject floats/booleans as described above. |
| 4 | Never expose internal costs, raw snapshots, internal notes or other customers' data | Customer serializers omit snapshots, hashes, internal breakdowns, internal notes, actor fields, override reasons and customer identifiers. Staff quote serializers also omit raw snapshots and `internal_breakdown`; staff lines expose only safe `visible_breakdown` and applied rule-version metadata. Tests scan successful, error and throttled responses for `SECRET_MARKER`, `INTERNAL_LABEL`, `internal_breakdown`, `internal_notes`, `snapshot`, tracebacks and database-driver text. |
| 5 | Customer quote access only to own quotes/requests | Customer views require `IsAuthenticated + HasCustomerProfile` and filter querysets by `customer__user=request.user`; ownership misses become indistinguishable `404 quote_not_found` via service mapping. Cross-customer access tests cover list/detail/accept/request reads. |
| 6 | Staff access requires real granular Django permissions | Configuration CRUD uses `IsStaffUser + DjangoModelPermissionsWithView` per model (`view_` for safe methods, `add_`/`change_`/`delete_` for writes). Publish, retire, override, staff accept, quote issue and quote-request actions use exact `HasPricingPermission` codenames. No role mapping or automatic permission grant is encoded. |
| 7 | Manual override retains all Phase 3 controls | Override endpoint requires `pricing.manual_override_pricequote`, mandatory header `Idempotency-Key`, non-blank body `request_id`, bounded non-blank reason, 64-hex `expected_snapshot_hash` and integer `new_grand_total_toman >= 0`. It calls `override_quote`, which enforces snapshot hash match, issued/unexpired lifecycle, minimum floor, row lock, superseding quote revision, adjustment, audit and idempotent replay/conflict. Tests cover floor rejection, stale hash, repeated/chained overrides, replay and conflict. |
| 8 | No anonymous quotes, guest orders or public estimate endpoints | Every pricing endpoint requires either an authenticated customer profile or active staff; no anonymous/public pricing route exists. Anonymous and customer-on-staff-endpoint denial tests cover the route surface. |
| 9 | No changing calculation rules, financial model or owner policy decisions | No pricing model, migration, calculation rule, minimum, rounding policy or financial field was changed in Phase 4. `pricing.0003` remains the latest migration. |
| 10 | Quote validity default 24h is technical only; no approved business policy invented | Existing Phase 3 technical default remains unchanged and is not documented as an owner-approved business duration. |
| 11 | No real tariffs/prices/discounts/service codes seeded | All Phase 4 tests use synthetic fixtures only. Development pricing/audit tables were verified to contain zero rows after migration verification. |
| 12 | No `btree_gist` or extension without approval | No extension was enabled; no migration was added. Existing documented Phase 3 advisory-lock/trigger limitation remains. |
| 13 | No commit/push/tag/branch or production/real data/secrets | Repository remains uncommitted/untracked; no remote or production action was performed; no secrets or new dependencies were added. |

## 3. Environment and dependencies

| Item | Verified value |
| --- | --- |
| OS | Windows 10 (10.0.19045) |
| Python | 3.13.9 (`backend/.venv`) |
| Django | 5.2.20 |
| PostgreSQL | 17.12 at `127.0.0.1:55432` |
| Development DB | `chapino_dev` |
| Test DB | `test_chapino` (pytest-django test database) |
| Redis server | Not available locally; tests use locmem cache |
| Docker / Linux / Nginx / TLS / CI | Not used or verified locally |
| New third-party dependency | None |
| PostgreSQL extension enabled | None (`btree_gist` not enabled) |
| SQLite used for acceptance | No |

No environment variable or `.env.example` change was required. No new runtime
dependency or lockfile change was made.

## 4. Files created or changed

### 4.1 Production/configuration files

- `backend/apps/pricing/constants.py` — added quote-request-submit idempotency
  operation support used by the external API path.
- `backend/apps/pricing/services.py` — `submit_quote_request` accepts an
  optional idempotency key for legacy internal callers and performs scoped
  lock/replay/conflict/idempotency-record handling when supplied; all other
  Phase 3 services and calculation behavior remain unchanged.
- `backend/apps/pricing/api/__init__.py` — API package marker.
- `backend/apps/pricing/api/permissions.py` — exact custom pricing permission
  constants and `HasPricingPermission`.
- `backend/apps/pricing/api/common.py` — idempotency header helper, OpenAPI
  header parameter, redacted quote queryset/prefetching, ownership lookup,
  draft-version row lock and safe config audit state helpers.
- `backend/apps/pricing/api/exceptions.py` — safe pricing-domain error mapping
  and database-safe configuration write helper.
- `backend/apps/pricing/api/serializers.py` — all customer/staff request and
  response serializers, strict validation, numeric/type guards, formula/version
  validations and field redaction.
- `backend/apps/pricing/api/customer_views.py` — customer quote list/detail/
  accept and quote-request list/create/detail views.
- `backend/apps/pricing/api/staff_views.py` — staff configuration CRUD/audit,
  publish/retire, quote issue/list/detail/accept/override and quote-request
  list/create/detail/reject/issue views.
- `backend/apps/pricing/api/urls.py` — all `/api/v1/pricing/` routes.
- `backend/apps/common/api/exceptions.py` — structured global exception
  envelope, `Http404`/`DjangoPermissionDenied` handling and `Retry-After`
  support.
- `backend/config/api_urls.py` — includes pricing API routes under
  `/api/v1/pricing/`.
- `backend/config/settings/base.py` — pricing throttle scopes/rates,
  `ScopedRateThrottle`, global API exception handler and OpenAPI metadata/enum
  overrides.
- `backend/config/settings/test.py` — raised test throttle rates for all
  pricing scopes so tests are deterministic without disabling throttles.

### 4.2 Test files

- `backend/tests/pricing_api_helpers.py` — synthetic catalog/staff/customer API
  helpers and marker constants.
- `backend/tests/test_pricing_api_customer.py` — 5 tests.
- `backend/tests/test_pricing_api_staff_config.py` — 9 tests.
- `backend/tests/test_pricing_api_staff_operations.py` — 6 tests.
- `backend/tests/test_pricing_api_rate_limit.py` — 4 tests.
- `backend/tests/test_pricing_api_openapi.py` — 1 test.

### 4.3 Documentation

- `docs/sprint-3-phase-4-report.md` — this report.

No migration was added or altered in Phase 4 (`apps/pricing/migrations/0003_alter_pricequote_options_and_more.py` remains the latest migration). No earlier test was deleted, skipped, xfailed or weakened.

## 5. API routes and permission matrix

All routes are under `/api/v1/pricing/`. The OpenAPI schema contains **33
pricing paths** and **62 path/method operations**.

### 5.1 Customer routes

| Route | Method(s) | Authentication / permission | Ownership / scope | Throttle scope | Idempotency-Key |
| --- | --- | --- | --- | --- | --- |
| `quotes/` | `GET` | Authenticated + customer profile | Own quotes only | `pricing_read` | N/A |
| `quotes/{id}/` | `GET` | Authenticated + customer profile | Own quote only; otherwise generic 404 | `pricing_read` | N/A |
| `quotes/{id}/accept/` | `POST` | Authenticated + customer profile | Own issued, unexpired quote only; server checks expiry/integrity | `pricing_accept` | Required |
| `quote-requests/` | `GET`, `POST` | Authenticated + customer profile | List own requests; create for self only | `pricing_request` | Required on `POST` |
| `quote-requests/{id}/` | `GET` | Authenticated + customer profile | Own request only; otherwise generic 404 | `pricing_read` | N/A |

### 5.2 Staff configuration routes

All staff configuration routes require an active staff user plus model-level
Django permissions via `DjangoModelPermissionsWithView`:
`view_<model>` for safe methods, `add_<model>` for `POST`, `change_<model>`
for `PATCH`, and `delete_<model>` for `DELETE`. Detail routes accept `PATCH`
(no `PUT`) and expose `DELETE` only where listed.

| Route | Methods | Django model permissions (per model) | Throttle scope | Notes |
| --- | --- | --- | --- | --- |
| `admin/service-codes/` | `GET`, `POST` | `view_pricingservicecode` / `add_pricingservicecode` | `pricing_config` | Safe audit create; unique code validation returns 400 `invalid`. |
| `admin/service-codes/{id}/` | `GET`, `PATCH`, `DELETE` | `view_` / `change_` / `delete_pricingservicecode` | `pricing_config` | Code immutable on patch; delete protected if referenced. Audit written. |
| `admin/rules/` | `GET`, `POST` | `view_pricingrule` / `add_pricingrule` | `pricing_config` | Exactly one of product/service_code required; identity targets immutable on patch; audit written. |
| `admin/rules/{id}/` | `GET`, `PATCH`, `DELETE` | `view_` / `change_` / `delete_pricingrule` | `pricing_config` | Identity/code/name/targets immutable on patch; audit written. |
| `admin/versions/` | `GET`, `POST` | `view_pricingruleversion` / `add_pricingruleversion` | `pricing_config` | Create delegates to `create_draft_version`; effective window validated; draft audit written. |
| `admin/versions/{id}/` | `GET`, `PATCH` | `view_` / `change_pricingruleversion` | `pricing_config` | No delete route; draft-only update through `update_draft_version`; published/retired content locked. |
| `admin/versions/{id}/publish/` | `POST` | Active staff + `pricing.publish_pricingruleversion` | `pricing_config_write` | Exact custom permission; calls `publish_version` under service locks/validation/audit. |
| `admin/versions/{id}/retire/` | `POST` | Active staff + `pricing.retire_pricingruleversion` | `pricing_config_write` | Exact custom permission; calls `retire_version` under service locks/audit. |
| `admin/formulas/` | `GET`, `POST` | `view_pricingformula` / `add_pricingformula` | `pricing_config` | Formula source parsed by restricted DSL; canonical AST/checksum stored; no raw executable input exposed as response. |
| `admin/formulas/{id}/` | `GET`, `PATCH`, `DELETE` | `view_` / `change_` / `delete_pricingformula` | `pricing_config` | Version immutable on patch; draft lock enforced; source re-parsed on edit. |
| `admin/components/` | `GET`, `POST` | `view_pricingcomponent` / `add_pricingcomponent` | `pricing_config` | Integer/decimal validation; formula must belong to same version; draft lock. |
| `admin/components/{id}/` | `GET`, `PATCH`, `DELETE` | `view_` / `change_` / `delete_pricingcomponent` | `pricing_config` | Version immutable; draft lock; audit written. |
| `admin/tiers/` | `GET`, `POST` | `view_pricingtier` / `add_pricingtier` | `pricing_config` | Create delegates to `create_tier`; overlap/draft/range validation and audit through service. |
| `admin/tiers/{id}/` | `GET`, `PATCH`, `DELETE` | `view_` / `change_` / `delete_pricingtier` | `pricing_config` | Patch/delete delegate to `update_tier`/`delete_tier`; component immutable; no silent component change. |
| `admin/discounts/` | `GET`, `POST` | `view_discountrule` / `add_discountrule` | `pricing_config` | Exactly one of percentage/amount_toman; type-consistent; bounds validated; draft lock. |
| `admin/discounts/{id}/` | `GET`, `PATCH`, `DELETE` | `view_` / `change_` / `delete_discountrule` | `pricing_config` | Version immutable; draft lock; audit written. |
| `admin/surcharges/` | `GET`, `POST` | `view_surchargerule` / `add_surchargerule` | `pricing_config` | Same strict validation pattern as discounts; draft lock. |
| `admin/surcharges/{id}/` | `GET`, `PATCH`, `DELETE` | `view_` / `change_` / `delete_surchargerule` | `pricing_config` | Version immutable; draft lock; audit written. |
| `admin/conditions/` | `GET`, `POST` | `view_pricingcondition` / `add_pricingcondition` | `pricing_config` | Exactly one target in same version; min/max validated; `value_json` rejects floats recursively; draft lock. |
| `admin/conditions/{id}/` | `GET`, `PATCH`, `DELETE` | `view_` / `change_` / `delete_pricingcondition` | `pricing_config` | Version immutable; draft lock; audit written. |

Configuration writes record audit entries inside the same transaction as the
write. Safe ORM errors are mapped: protected deletion -> 409
`pricing_item_in_use`; integrity conflicts -> 409
`pricing_configuration_conflict`; other database errors -> 409
`pricing_configuration_error`. Serializer duplicate/invalid checks return 400
with safe field messages instead of leaking database errors.

### 5.3 Staff quote and quote-request routes

| Route | Method | Staff permission requirement | Throttle scope | Idempotency-Key |
| --- | --- | --- | --- | --- |
| `admin/quotes/` | `GET` | Active staff + `pricing.view_pricequote` | `pricing_read` | N/A |
| `admin/quotes/` | `POST` | Active staff + `pricing.add_pricequote` | `pricing_read` | Required |
| `admin/quotes/{id}/` | `GET` | Active staff + `pricing.view_pricequote` | `pricing_read` | N/A |
| `admin/quotes/{id}/accept/` | `POST` | Active staff + `pricing.change_pricequote` | `pricing_accept` | Required |
| `admin/quotes/{id}/override/` | `POST` | Active staff + `pricing.manual_override_pricequote` | `pricing_override` | Required |
| `admin/quote-requests/` | `GET` | Active staff + `pricing.view_pricequoterequest` | `pricing_read` | N/A |
| `admin/quote-requests/` | `POST` | Active staff + `pricing.change_pricequote` | `pricing_read` | Required |
| `admin/quote-requests/{id}/` | `GET` | Active staff + `pricing.view_pricequoterequest` | `pricing_read` | N/A |
| `admin/quote-requests/{id}/reject/` | `POST` | Active staff + `pricing.change_pricequoterequest` | `pricing_request_review` | Required |
| `admin/quote-requests/{id}/issue/` | `POST` | Active staff + `pricing.change_pricequoterequest` | `pricing_request_review` | Required |

All non-configuration pricing quote/request operations delegate to Phase 3
services. Exact permission strings in `HasPricingPermission` are:

- `pricing.publish_pricingruleversion`
- `pricing.retire_pricingruleversion`
- `pricing.manual_override_pricequote`
- `pricing.change_pricequote`
- `pricing.add_pricequote`
- `pricing.change_pricequoterequest`

Permission checks run before service locks/writes, and the services repeat
sensitive permission/ownership checks as defence in depth.

## 6. Request/response contracts

### 6.1 Shared conventions

- Successful responses use standard JSON serializers; list endpoints use the
  existing DRF pagination/filter/search/ordering backends.
- Error responses use the structured global envelope:
  `{"error": {"code": "...", "message": "...", "details": ..., "request_id": "..."}}`
  (`request_id` when present on the request). `Retry-After` is added on 429.
- Strict serializers reject unknown keys and read-only input keys with 400
  validation errors. Numeric integers reject booleans/floats; Decimal fields
  reject booleans/floats and require decimal strings; nested JSON attributes
  reject floats recursively.
- Money fields are integer Toman values with explicit `_toman` names. Decimal
  quantity/rate fields are serialized as decimal strings. `currency` remains
  the stored `TOM` identifier from Phase 3.

### 6.2 Customer contracts

- `GET /quotes/` returns `CustomerQuoteSummary`: `id`, `quote_number`,
  `status`, `currency`, `valid_from`, `valid_until`, `subtotal_toman`,
  `adjustments_total_toman`, `grand_total_toman`, `accepted_at`, `created_at`.
- `GET /quotes/{id}/` returns `CustomerQuoteDetail`: summary fields plus
  `items`. Each item has `line_number`, `kind`, `quantity`, `components`
  (`label`, `amount_toman`), `adjustments` (`label`, `amount_toman`) and
  `line_total_toman`. Raw snapshot, snapshot hash, internal breakdown, internal
  notes and actor/customer identifiers are absent.
- `POST /quotes/{id}/accept/` body is `{ "request_id": optional string <=64 }`
  with mandatory `Idempotency-Key`; response is `CustomerQuoteDetail` with
  status accepted. No client amount is accepted.
- `POST /quote-requests/` body: exactly one of `product` or `service_code`
  UUID, optional `requested_attributes` object (no floats), optional `notes`
  <=2000 characters, optional `request_id` <=64; mandatory
  `Idempotency-Key`; response `CustomerQuoteRequest`: `id`, `status`,
  `product_id`, `service_code_id`, `requested_attributes`, `notes`,
  `created_at`, `updated_at`, `reviewed_at`, `resulting_quote_id`.
- `GET /quote-requests/` and `GET /quote-requests/{id}/` return the same safe
  request representation scoped to the authenticated customer.

### 6.3 Staff configuration contracts

- **Service code:** `id`, `code`, `label`, `description`, `is_active`,
  `created_at`, `updated_at`; `code` immutable on patch; `id`/timestamps
  read-only.
- **Rule:** `id`, `code`, `name`, `description`, `product`, `service_code`,
  `customer_group`, `created_at`, `updated_at`; target must be product XOR
  service code; identity fields (`code`, `name`, targets) immutable on patch.
- **Rule version:** `id`, `rule`, `version_number`, `status`,
  `effective_from`, `effective_to`, `base_price_toman`, `minimum_quantity`,
  `minimum_charge_toman`, `currency`, `pricing_policy_version`,
  `rounding_policy`, `change_summary`, `attribute_schema_fingerprints`,
  `created_by`, `published_by`, `published_at`, `retired_by`, `retired_at`,
  `created_at`, `updated_at`, write-only `request_id`. `rule` immutable after
  create; lifecycle content editable only while draft; publish/retire via
  dedicated actions.
- **Formula:** `id`, `version`, `code`, `label`, `output_basis`,
  `output_unit`, `source` (write-only input; parsed to canonical AST/checksum),
  `ast_checksum`, `parser_version`, `evaluator_version`,
  `referenced_variables`, `created_at`, `updated_at`.
- **Component:** `id`, `version`, `code`, `label`, `component_type`,
  `pricing_basis`, `unit`, `rate_amount` (write input), `percentage_rate`
  (write input), `formula`, `production_method`, `is_customer_visible`,
  `internal_notes`, `sort_order`, `created_at`, `updated_at`; version immutable
  on patch; formula must belong to same version.
- **Tier:** `id`, `component`, `version_id` (read-only), `code`,
  `min_quantity` integer >=1, `max_quantity` integer > min if present,
  `unit_rate` decimal string, `percentage_rate` 0–100 decimal string,
  `formula` same-version, `created_at`, `updated_at`; at least one rate/formula
  required; component immutable on patch.
- **Discount/surcharge:** `id`, `version`, `code`, `label`,
  `discount_type`/`surcharge_type`, `percentage`, `amount_toman`,
  `cap_toman`, `floor_toman`, `min_quantity`, `max_quantity`, `priority`,
  `stacking_behavior`, `is_active`, `created_at`, `updated_at`; exactly one of
  `percentage`/`amount_toman`; type/rate consistency; max > min; version
  immutable.
- **Condition:** `id`, `version`, `component`, `discount_rule`,
  `surcharge_rule`, `condition_type`, `attribute_code`, `operator`,
  `value_json`, `min_value`, `max_value`, `production_method`,
  `expected_boolean`, `sort_order`, `created_at`, `updated_at`; exactly one
  target in the same version; `min_value <= max_value`; floats rejected in
  `value_json`.
- **Version actions:** `POST .../publish/` and `POST .../retire/` accept
  optional `request_id` <=64 and optional `reason` <=2000 and return
  `StaffPricingRuleVersion`.
- Tier/config deletes return `204 No Content` where allowed; publish/retire and
  patch return the serializer representation.

### 6.4 Staff quote and quote-request contracts

- `POST admin/quotes/` body: `customer` UUID, `items` non-empty list (max 100)
  where each item has exactly one of `product`/`service_code`, optional
  `quantity` decimal string >=1, optional `attributes` object (no floats),
  optional `selected_production_method`; optional `request_id`; mandatory
  `Idempotency-Key`; success `201` `StaffQuoteDetail`.
- `StaffQuoteDetail` fields: `id`, `quote_number`, `customer_id`, `status`,
  `currency`, `subtotal_toman`, `adjustments_total_toman`,
  `grand_total_toman`, `valid_from`, `valid_until`, `supersedes_id`,
  `created_at`, `snapshot_hash`, `minimum_floor_toman`, `created_by_id`,
  `accepted_by_id`, `accepted_at`, `items`, `adjustments`.
  - Staff quote line: `id`, `line_number`, `item_kind`, `product_id`,
    `service_code_id`, `selected_production_method_id`, `quantity`,
    `line_total_toman`, `visible_breakdown` (`components`, `adjustments`),
    `applied_rule_versions` (`version_id`, `version_number`, `rule_code`).
  - Staff adjustment: `id`, `kind`, `label`, `source_reference`,
    `amount_toman`, `sequence`, `item_line_number`, `actor_id`, `request_id`,
    `reason`, `before_total_toman`, `after_total_toman`,
    `expected_snapshot_hash`.
  - Raw snapshot, `internal_breakdown` and internal notes are absent.
- `GET admin/quotes/` / `GET admin/quotes/{id}/` return staff summary/detail
  representations with the same safe boundaries.
- `POST admin/quotes/{id}/accept/` body optional `request_id`; mandatory
  `Idempotency-Key`; accepts an issued/unexpired quote on behalf of its
  customer under `pricing.change_pricequote`; returns `StaffQuoteDetail`.
- `POST admin/quotes/{id}/override/` body (all required):
  `new_grand_total_toman` integer >=0, non-blank `reason` <=2000,
  `expected_snapshot_hash` 64 lowercase hex, non-blank `request_id` <=64;
  mandatory `Idempotency-Key`; calls `override_quote`; returns the new
  superseding `StaffQuoteDetail`. Minimum quantity/floor and snapshot integrity
  cannot be bypassed.
- `POST admin/quote-requests/` body: customer UUID + customer request fields
  (`product` XOR `service_code`, `requested_attributes`, `notes`,
  `request_id` optional); mandatory `Idempotency-Key`; requires
  `pricing.change_pricequote`; returns `StaffQuoteRequest`.
- `StaffQuoteRequest` fields: `id`, `customer_id`, `status`, `product_id`,
  `service_code_id`, `requested_attributes`, `notes`, `created_at`,
  `updated_at`, `reviewed_at`, `reviewer_id`, `decision_reason`,
  `resulting_quote_id`.
- `POST admin/quote-requests/{id}/reject/` body non-blank `reason` required,
  optional `request_id`; mandatory header; returns `StaffQuoteRequest`.
- `POST admin/quote-requests/{id}/issue/` body optional `quantity` decimal >=1,
  `decision_reason` <=2000 and `request_id`; mandatory header; returns
  `StaffQuoteDetail`; one-quote linkage and idempotent replay enforced by the
  service.

### 6.5 Structured errors and status classes

Observed stable error codes/statuses:

| Condition | HTTP | Error code |
| --- | --- | --- |
| Missing/blank/malformed idempotency key | 400 | `invalid_idempotency_key` |
| Same key/actor/operation with different request payload | 409 | `idempotency_conflict` |
| Missing/cross-owner quote/request or malformed UUID lookup | 404 | `quote_not_found` / `not_found` |
| Permission failure | 403 | `permission_denied`, `pricing_permission_denied`, `override_permission_denied` |
| Quote not acceptable/lifecycle state conflict | 409 | `quote_not_acceptable` |
| Expired quote acceptance | 409 | `quote_expired` |
| Snapshot/integrity failure | 409 | `quote_integrity_error` |
| Invalid/ambiguous published target/rule | 400/409 | `invalid_pricing_target`, `pricing_rule_not_found`, `pricing_ambiguous_rule`, `pricing_version_not_published` |
| Input contract/schema/minimum failures | 400 | `pricing_input_mismatch`, `minimum_quantity_not_met`, `minimum_charge_not_met`, `pricing_schema_changed` |
| Draft/publish/validation conflicts | 400/409 | `pricing_version_not_draft`, `pricing_version_not_published`, `pricing_version_not_publishable`, `pricing_window_overlap`, `pricing_tier_overlap`, `invalid_pricing_tier` |
| Override snapshot/floor/permission/reason failures | 400/403/409 | `override_snapshot_mismatch`, `override_below_minimum`, `override_permission_denied`, `override_reason_required`, `invalid_pricing_input` |
| Rate limit exceeded | 429 | `throttled` with numeric `Retry-After` header |

The global handler also wraps DRF validation errors (typically code `invalid`)
and unknown errors into the structured envelope. Production responses contain
no stack traces, SQL, database messages, internal cost data or tracebacks.

## 7. Idempotency status

Every quote/quote-request state-changing API submission requires an
`Idempotency-Key` header; the header is trimmed and validated by the Phase 3
service as 8–128 characters with the approved character set. Passwords,
tokens, internal costs and secrets are never stored in idempotency records.

| API action | Service operation | Header | Body `request_id` | Replay / conflict behavior |
| --- | --- | --- | --- | --- |
| Staff issue quote (`POST admin/quotes/`) | `quote.create` | Mandatory | Optional | Same actor/operation/key/payload returns the same quote; changed payload -> 409 `idempotency_conflict`. |
| Customer accept (`POST quotes/{id}/accept/`) | `quote.accept` | Mandatory | Optional | Same accepted result replays; conflicting payload/state rejected. |
| Staff accept (`POST admin/quotes/{id}/accept/`) | `quote.accept` | Mandatory | Optional | Same accepted result replays under staff actor scope; conflicting payload rejected. |
| Manual override (`POST admin/quotes/{id}/override/`) | `quote.override` | Mandatory | Mandatory non-blank | Replays the same superseding quote; changed override payload -> 409 conflict. Chaining/repeated override uses a distinct key and source revision. |
| Customer quote-request submit (`POST quote-requests/`) | `quote_request.submit` | Mandatory | Optional | Same actor/customer/key/payload replays the same request; no duplicate request row. Legacy internal callers may omit service key; API view always enforces it. |
| Staff quote-request submit (`POST admin/quote-requests/`) | `quote_request.submit` | Mandatory | Optional | Staff-scoped replay/conflict; cross-customer submission requires `pricing.change_pricequote`. |
| Staff reject request (`POST admin/quote-requests/{id}/reject/`) | `quote_request.reject` | Mandatory | Optional | Same rejection replays; changed reason/payload conflicts. |
| Staff issue from request (`POST admin/quote-requests/{id}/issue/`) | `quote_request.issue` | Mandatory | Optional | Replays same resulting quote; prevents duplicate issuance; changed payload conflicts. |

Status of other state-changing endpoints:

- Staff configuration CRUD, tier create/update/delete, publish and retire do
  **not** use or require an `Idempotency-Key` header. They remain protected by
  exact permissions, transactional services, advisory/row locks, lifecycle
  state conflicts (409), model uniqueness/constraints and synchronous audit.
  Repeating a publish/retire or config write is therefore not a replayable
  idempotent operation; it is a controlled new request/error as appropriate.
- `publish`/`retire` accept optional `request_id` only as audit metadata.

## 8. Rate limiting and throttling

Global DRF throttling adds `ScopedRateThrottle` alongside existing anonymous
and user throttles. Pricing scope defaults in `config/settings/base.py` (all
overridable by environment via `env`):

| Scope | Default rate | Applied routes |
| --- | --- | --- |
| `pricing_read` | `120/min` | Customer quote list/detail and request detail; staff quote/request list/detail; staff quote issue POST (list/create view scope) |
| `pricing_request` | `20/min` | Customer quote-request list and create |
| `pricing_accept` | `20/min` | Customer and staff quote acceptance |
| `pricing_config` | `120/min` | Staff configuration CRUD reads/writes and tier service endpoints |
| `pricing_config_write` | `30/min` | Staff version publish/retire |
| `pricing_override` | `10/min` | Staff manual override |
| `pricing_request_review` | `30/min` | Staff request reject/issue |

Test settings use `10000/min` for every scope; rate-limit tests temporarily
patch `ScopedRateThrottle.THROTTLE_RATES` to small per-scope limits and clear
the locmem cache to assert:

- 429 responses use the structured `throttled` envelope and include a positive
  `Retry-After` header.
- Buckets are isolated per user and per scope; another pricing scope remains
  usable after one is exhausted.
- Throttled responses contain no internal markers, snapshots, stack traces or
  database text.
- Rate-limited quote/request operations do not create duplicate lifecycle or
  audit rows.

Throttling is defense-in-depth, not a financial-correctness mechanism. No
Redis is available locally; cache-backed throttling limits are per-process/
locmem in the test environment and require shared cache infrastructure for
multi-instance production guarantees.

## 9. OpenAPI status

- Schema endpoint: `GET /api/v1/schema/` (existing public Swagger/ReDoc
  project pattern with `PublicSpectacularAPIView`: no authentication,
  permission, or throttle classes; `SERVE_INCLUDE_SCHEMA=False`).
- `manage.py spectacular --file <temp> --validate` exited `0` with no errors;
  generated OpenAPI 3.0.3 schema is **9,948 lines**.
- Schema enumerates all **33 pricing paths** and **62 operations** with their
  tags, methods and request/response serializers.
- Exactly **8 POST operations** document a required `Idempotency-Key` header:
  customer quote accept, customer quote-request create, staff quote create,
  staff quote accept, staff override, staff quote-request create, staff
  request reject and staff request issue. Other operations do not advertise
  the header.
- Schema test asserts request contracts (including required/optional fields,
  Toman/decimal field types and absence of forbidden fields such as raw
  `snapshot`/`snapshot_hash`/`internal_breakdown`/`internal_notes` where they
  must not appear), customer vs staff response schemas, and the absence of
  internal breakdown/snapshot fields from customer schemas.
- `ENUM_NAME_OVERRIDES` resolves enum-name collisions for
  `AdjustmentTypeEnum`, `QuoteStatusEnum`, `QuoteRequestStatusEnum` and
  `RuleVersionStatusEnum`.
- Existing Swagger UI `/api/v1/docs/` and ReDoc `/api/v1/redoc/` remain public
  HTML documentation pages; no credentials or pricing records are embedded in
  the generated schema.

## 10. Verification results

All commands were run from `C:\path\to\project\Chapino\backend` using
`.\.venv\Scripts\python.exe` and PostgreSQL test settings.

### 10.1 Test suite

| Check | Exact result |
| --- | --- |
| Phase 4 targeted API suites (five files) | **25 passed in 15.07s** |
| Full PostgreSQL regression with coverage | **405 passed in 65.48s** |
| Skipped / xfailed / removed tests | None |
| Baseline before Phase 4 | 380 tests passed (Sprint 0–2 + Sprint 3 Phases 1–3); preserved and all still pass |
| SQLite substitute | Not used |

Phase 4 test files:

| File | Tests | Focus |
| --- | --- | --- |
| `tests/test_pricing_api_customer.py` | 5 | Own quote/request list/detail, ownership isolation, redaction, accept idempotency/tampering, expired/invalid/cross-customer acceptance, quote-request submit/replay/validation, anonymous/profile gating. |
| `tests/test_pricing_api_staff_config.py` | 9 | Per-model staff CRUD permissions, audit rows/immutability, service-code/rule identity immutability, version lifecycle/publish/retire permissions/errors, formula/component/discount/surcharge/condition/tier draft CRUD and published lock, tier service overlap/validation, cross-model permission non-interchangeability, anonymous/customer denial. |
| `tests/test_pricing_api_staff_operations.py` | 6 | Staff quote issue/accept permissions, validation, idempotent replay/conflict and redaction; override validation/floor/replay/supersession/chained audit; quote-request submit/reject/issue permissions/idempotency/redaction; malformed/nonexistent UUIDs; expired accept/override via DB time patch; anonymous/non-staff/no-permission gating. |
| `tests/test_pricing_api_rate_limit.py` | 4 | Configured pricing scopes, 429 structured errors/Retry-After, per-user and per-scope isolation, quote/request/override/config/publish/retire throttle behavior without leaks or duplicate writes. |
| `tests/test_pricing_api_openapi.py` | 1 | 33 paths/62 operations, 8 mandatory Idempotency-Key headers, request/response schema contracts, forbidden internal field absence, enum overrides. |
| **Total** | **25** | |

The full suite includes the existing Phase 3 PostgreSQL concurrency tests
(`test_pricing_concurrency.py`, 4 tests using independent connections/threads
and barriers) and all Sprint 0–3 regression tests. Phase 4 adds no new
API-level threaded concurrency test; API views exercise the same
transactional services covered by the service concurrency suite.

### 10.2 Coverage

Full-suite coverage (`coverage run -m pytest`, branch coverage) totals:
overall project **93%**; `apps/pricing` total **95%**.

| Pricing module | Coverage |
| --- | --- |
| `apps/pricing/api/staff_views.py` | **99%** |
| `apps/pricing/api/customer_views.py` | **98%** |
| `apps/pricing/services.py` | **98%** |
| `apps/pricing/validation.py` | **97%** |
| `apps/pricing/models.py` | **96%** |
| `apps/pricing/calculation.py` | **95%** |
| `apps/pricing/dsl.py` | **94%** |
| `apps/pricing/api/serializers.py` | **94%** |
| `apps/pricing/api/common.py` | **92%** |
| `apps/pricing/inputs.py` | **89%** |
| `apps/pricing/money.py` | **88%** |
| `apps/pricing/units.py` | **84%** |
| `apps/pricing/api/permissions.py` | **80%** |
| `apps/pricing/api/exceptions.py` | **72%** |
| `locking.py`, `selectors.py`, `snapshots.py` | **100%** (complete) |
| **Pricing total** | **95%** |

Remaining uncovered lines are defensive guard branches and rare malformed or
non-reachable error paths, not unexercised happy-path API flows.

### 10.3 Static, schema and migration checks

| Check | Exact result |
| --- | --- |
| `manage.py check` (test settings) | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `pip check` | `No broken requirements found.` |
| `compileall apps config tests` | Exit 0 |
| `manage.py spectacular --validate` | Exit 0; schema 9,948 lines; OpenAPI 3.0.3 |
| Migration rollback/reapply on `chapino_dev` | `pricing.0003` unapplied to `0002` successfully, then re-applied successfully (`rollback_exit=0 reapply_exit=0`) |
| Development DB pricing/audit row counts after verification | All 15 pricing/audit model tables: `0` rows |
| SQLite acceptance | Not used |

The previously recorded `check --deploy` result (five development-only
warnings: HSTS, SSL redirect, secure session cookie, secure CSRF cookie,
`DEBUG=True`) remains applicable; Phase 4 changed no deployment/security
setting in production configuration.

## 11. Defects found and fixed during Phase 4 verification

1. **Draft-version lock included nullable outer join** — `locked_draft_version`
   originally used a `select_for_update` query whose `rule__product` join could
   attempt to lock a nullable joined table. It was changed to
   `select_for_update(of=("self",))` so only the pricing version row is locked,
   preserving the intended per-row serialization and avoiding nullable join
   lock behavior.
2. **Delete audit entity ID lost after delete** — both
   `SimpleConfigWriteMixin.perform_destroy` and `DraftChildWriteMixin.perform_destroy`
   initially read `instance.pk` after `instance.delete()`, when Django clears
   the PK, producing an empty/None audit entity ID. Both now capture the
   entity ID (and draft `version_id`) before deletion; the draft-delete path
   also locks the version using the captured ID before deleting and auditing.
3. **Strict serializer gaps closed** — numeric fields hardened to reject JSON
   floats and booleans (`TomanField`, `StrictIntegerField`, `DecimalRateField`,
   `QuantityField`, recursive `reject_floats`); tier max/min and
   same-version-formula validation added; discount/surcharge type-vs-rate
   consistency added; draft-only writes enforced through locked service paths;
   staff tier component changes rejected explicitly rather than silently
   ignored.
4. **Global error envelope gaps** — Django `Http404` and
   `DjangoPermissionDenied` could bypass a consistent structured envelope.
   `apps/common/api/exceptions.py` now maps them to structured generic 404/403
   responses, preserving indistinguishable missing/cross-owner behavior and
   hiding framework internals.
5. **Quote-request API lacked idempotent submission path** — Phase 3 had
   documented quote-request submission as not idempotent. Phase 4 adds optional
   service-level idempotency for legacy callers and mandates it at every API
   submission path, with scoped lock, request hash, replay/conflict, atomic
   record and audit.
6. **OpenAPI enum collisions** — enum component names collided across pricing
   serializers; `ENUM_NAME_OVERRIDES` in `SPECTACULAR_SETTINGS` fixed schema
   validation with zero warnings/errors.
7. **Test-only corrections (no production weakening)** — safety assertions
   were adjusted to permit echoed client-sent unknown-field names in validation
   errors (not server-side disclosure); expiry tests patch
   `database_now` instead of attempting trigger-blocked quote date updates;
   rate-limit tests patch throttle rates and clear the locmem cache; staff
   quote line assertions use the documented `item_kind` field.

No further production defect was found after the final full-suite run.

## 12. Security findings and regression status

- **Authorization before work:** authentication, staff/customer profile
  checks, model permissions and exact `HasPricingPermission` checks occur
  before object work; Phase 3 services repeat sensitive actor/ownership/
  permission checks as defence in depth.
- **Ownership/IDOR:** customer querysets are owner-scoped; cross-customer or
  missing UUID lookups return generic 404/`quote_not_found` rather than
  distinguishing existence. Malformed/nonexistent UUID tests pass.
- **Privilege separation:** staff configuration add/change/delete/view
  permissions are per model; publish, retire, override, quote issue, staff
  accept, request submit and request review use exact distinct permissions.
  Tests assert non-interchangeability (for example, config add does not imply
  view/change/delete, and override permission alone does not grant other
  pricing operations).
- **Client amount tampering:** request serializers accept no server-computed
  quote totals, hashes, rule versions, group or visibility flags; unknown and
  read-only keys are rejected. Quote calculations occur only in Phase 3
  services; override requires the expected server snapshot hash and cannot
  bypass floor/lifecycle controls.
- **Redaction:** customer responses/errors/throttles omit internal costs,
  notes, snapshots, hashes, actors and other customers' identifiers. Staff
  quote responses omit raw snapshots and internal breakdowns. Tests use
  synthetic secret markers and scan serialized responses for leaks.
- **Immutability and audit:** frozen quote/item/adjustment/version triggers
  remain active; API creates superseding override revisions instead of editing
  quote content. Sensitive writes and lifecycle actions record synchronous
  audit entries in the same transaction with safe payloads (no passwords,
  tokens, secrets or unnecessary customer PII).
- **Error hygiene:** mapped errors expose stable codes and safe messages; no
  stack traces, SQL, database-driver text or internal cost data appear in API
  responses, including validation and throttle failures.
- **Rate limiting:** pricing scopes/rates configured; 429 `throttled` envelope
  and `Retry-After` tested with per-user and per-scope isolation; locmem test
  cache and no Redis remain a deployment caveat, not a correctness dependency.
- **Regression:** all 405 PostgreSQL tests pass; no existing baseline test was
  removed, skipped, xfailed or weakened.

## 13. Limitations, technical debt and open owner decisions

### 13.1 Carried-forward and Phase 4 limitations

- **Role-to-permission mapping remains unapproved and unencoded.** No staff
  group was auto-granted pricing permissions; operational staff cannot safely
  use these endpoints until the owner defines role/group assignments and
  assignees.
- **Throttling cache dependency:** test runs use locmem cache; no Redis is
  available locally. Production multi-instance rate-limit guarantees require a
  shared cache and verification; financial correctness does not rely on cache.
- **No Idempotency-Key on config/publish/retire/tier writes.** Explicit
  idempotent replay is implemented for all eight quote/quote-request API
  submission actions only. Configuration/admin writes use lock/state/
  constraint/error controls and are audited, but repeated config requests are
  not guaranteed to replay the original result. If the owner expects uniform
  idempotency keys on every mutating endpoint, that is a separate policy/API
  extension decision.
- **Customer direct quote creation is not exposed.** The delivered customer
  surface is own quote list/detail/accept and own quote-request submission/
  list/detail; quote issuance is staff-only (`pricing.add_pricequote`), and
  staff request issuance is separately permission-gated. Confirm this
  request-review workflow as the intended owner policy if a customer `POST
  /quotes/` route was expected.
- **API tests are sequential; concurrency evidence is service-layer.** The
  four real PostgreSQL threaded concurrency tests cover publication overlap,
  tier overlap, idempotent quote issuance and accept-vs-override races at the
  service layer. No new API-level parallel threaded test was added; API views
  delegate directly to those services.
- **OpenAPI/docs endpoints remain public** (`/api/v1/schema/`, `/api/v1/docs/`,
  `/api/v1/redoc/`) matching the existing Sprint 1/2 project convention. The
  schema contains no credentials or real pricing data; if the owner wants
  schema/docs gated or throttled, that is a separate change.
- **Phase 3 residual database limits remain:** no `btree_gist`/true exclusion
  constraint was added; service-path advisory locks are cooperative; direct
  raw writes that bypass services do not take those locks; a PostgreSQL
  superuser can bypass triggers; the single-database advisory-lock assumption
  remains.
- **Pricing/business configuration still unseeded:** real tariffs, component
  rates, formulas, minimums, base prices, discounts, surcharges, service-code
  allow-list values and validity/expiry operational rules must be supplied by
  the owner; the 24-hour quote validity default is technical only and not an
  approved business decision.
- **Currency identifier `TOM`** is currently serialized from stored Phase 3
  data; if the owner wants a different API currency string, that requires an
  explicit contract decision and coordinated update.
- **No live external verification:** Redis, Docker, Linux production,
  Nginx/TLS, CI, load testing, backup/restore, production OTP/SMS and browser
  E2E remain unverified in this workspace.

### 13.2 Owner decisions still required

1. Approve or revise the exact staff role-to-permission mapping and
   operational assignees for configuration, publish, retire, quote issue,
   staff accept, quote-request submit/review and side-by-side override duties.
2. Provide/authorize operational pricing data and service-code allow-list
   values (none were seeded or invented).
3. Confirm quote validity/expiry policy, override reason length bounds,
   second-person approval (if any) and staff-on-behalf acceptance policy.
4. Confirm whether configuration/publish/retire/tier mutations also require
   mandatory `Idempotency-Key` replay contracts.
5. Confirm the customer request/accept workflow versus a future customer
   direct quote-issuance endpoint.
6. Decide on `btree_gist`/an alternative exclusion mechanism if database-
   enforced concurrent publication/tier overlap beyond service locks is
   required.
7. Confirm final API currency string (`TOM`) and whether schema/docs endpoints
   should remain public.
8. Authorize Phase 5+ and final Sprint 3 report/verification scope (including
   any live HTTP smoke test if infrastructure is made available).

## 14. Git and process compliance

- No commit, amend, push, tag, branch or merge was performed.
- The repository has no commits yet; all Phase 4 files remain local/untracked.
- No deployment, production access/modification, paid provider activation or
  network side effect was performed.
- No PostgreSQL extension was installed/enabled.
- No real tariff, price, discount, minimum, formula, service code or customer
  data was seeded; synthetic test fixtures only.
- No secrets or credentials were added; no new dependency was introduced.
- No Phase 5+ work and no unauthorized scope expansion was started.

## 15. Next step

Phase 4 is complete and awaits owner review/acceptance. If the owner accepts
this phase and explicitly authorizes the next step, proceed according to the
approved Sprint 3 plan; until then, **Phase 5+ and any commit/deployment work
remain blocked**.

**STOP.**
