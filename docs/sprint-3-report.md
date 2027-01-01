# Chapino Backend — Sprint 3 Report (Final: Phases 1–6)

- **Date:** 2026-12-20 (final report consolidated during Phase 6)
- **Status:** Sprint 3 Phases 1–5 were accepted by the project owner. Phase 6
  (documentation and final report) has been implemented and verified locally
  and now awaits explicit owner acceptance. **Phase 7+/Sprint 4 and any
  independent comprehensive audit remain blocked until the project owner
  explicitly approves them.** No commit, push, tag, branch, deployment or
  production change has been performed.
- **Scope:** all authorized Sprint 3 phases:
  - Phase 1 — foundation helpers, restricted DSL and typed input registry.
  - Phase 2 — pricing data model, PostgreSQL integrity triggers/constraints,
    minimal append-only audit app, read-only admins, migrations and tests.
  - Phase 3 — publication/validation, effective-version resolution, Decimal
    calculation engine, quote lifecycle, immutable snapshots, idempotency,
    overrides, transactional locking and concurrency tests.
  - Phase 4 — pricing HTTP API, strict serializers, redaction, permission
    matrix, idempotency header enforcement, error mapping, throttling and
    OpenAPI annotations.
  - Phase 5 — unit, PostgreSQL integration/API, concurrency, security and
    regression tests, hardening fixes, full-suite coverage, static/schema/
    deploy checks, migration rollback/reapply and live local HTTP smoke.
  - Phase 6 — README, architecture and report documentation only.
- **Process:** No commit, amend, push, tag, branch, merge, deployment,
  production access, paid-provider activation, real business data, secret,
  PostgreSQL extension or new third-party dependency was introduced. All work
  remains local to the repository. No test was deleted, skipped, xfailed or
  weakened, and SQLite was never used for migrations, tests or acceptance.

This is the final Sprint 3 report required by `docs/sprint-3-plan.md` Section
12, consolidating Phases 1–6. Detailed phase evidence remains in
`docs/sprint-3-phase-4-report.md`, `docs/sprint-3-phase-5-report.md` and
`docs/sprint-3-phase-6-report.md`.

## 1. Sprint 3 scope delivered

### 1.1 Phase 1 — Foundation (accepted)

`apps.pricing` foundation modules (at that time with no models, migrations,
APIs or app registration):

- `apps/pricing/errors.py` — typed pricing-domain error hierarchy.
- `apps/pricing/money.py` — Decimal-only money helpers, integer-Toman
  quantization with `ROUND_HALF_UP`, canonical decimal strings, bounded
  values, finite-number checks and sum invariants.
- `apps/pricing/units.py` — Decimal conversions for length/area/mass,
  percentage/waste helpers and incomparable-unit rejection.
- `apps/pricing/dsl.py` — restricted pricing DSL tokenizer, canonical AST
  parser, SHA-256 checksum, structural validation and side-effect-free
  evaluator using only decimal literals, trusted variables, parentheses,
  unary `+`/`-` and binary `+`, `-`, `*`, `/`. No function calls, attributes,
  subscripts, strings, imports, `eval`/`exec` or dynamic lookup.
- `apps/pricing/inputs.py` — trusted input registry, schema normalization,
  bounded numeric/unit validation, attribute-type handling and canonical input
  snapshots.
- **97 Phase 1 tests** in `tests/test_pricing_money_units.py`,
  `tests/test_pricing_dsl.py`, `tests/test_pricing_inputs.py`.

### 1.2 Phase 2 — Data model and PostgreSQL integrity (accepted)

- New `apps.audit` app with minimal append-only `AuditLog`, safe synchronous
  `record_audit` service, errors and read-only Django Admin.
- New `apps.pricing` domain with **15 models** covering service-code
  allow-listing, rule identity, immutable published versions, formulas,
  components, tiers, conditions, discounts, surcharges, quote
  headers/items/links/adjustments, quote requests and idempotency records.
- Database-level `CheckConstraint`, `UniqueConstraint` and `PROTECT` foreign
  keys for approved invariants.
- PostgreSQL trigger integrity for identity/content immutability, lifecycle
  rules, published-window overlap, tier overlap, quote/item/adjustment/
  applied-rule-link/idempotency/audit append-only behavior, same-version child
  references and quote item/adjustment consistency.
- Read-only Django Admin registrations for every pricing and audit model.
- Reversible `audit` and `pricing` migrations including trigger migrations.
- **28 Phase 2 tests** in `tests/test_pricing_models.py` and
  `tests/test_audit.py`.
- No real pricing or audit rows are created by migrations or tests.

### 1.3 Phase 3 — Calculation engine and domain services (accepted)

After explicit owner approval, the following were delivered:

- **`locking.py`** — deterministic scope keys and transaction-scoped
  PostgreSQL advisory locks (`pg_advisory_xact_lock`), publish/tier/quote
  scope builders and `database_now()` using `SELECT transaction_timestamp()`.
- **`selectors.py`** — read-only published-version resolution at an instant
  with customer-group precedence, fail-closed ambiguity handling and a
  half-open published-window overlap query.
- **`validation.py`** — complete draft-graph publication validation,
  target/condition/formula/component/tier/discount/surcharge validation,
  schema-fingerprint validation and tier gap/overlap/fallback policy.
- **`calculation.py`** — Decimal-only calculation of quote lines, component
  and tier evaluation, structured condition matching, discount/surcharge
  application, minimum-charge floor, integer-Toman quantization, quote
  snapshot construction, customer-visible redaction helpers, snapshot
  integrity verification and calculation error handling.
- **`snapshots.py`** — deterministic JSON conversion (no floats), canonical
  JSON serialization, SHA-256 hashing and constant-time hash verification.
- **`services.py`** — transactional services for draft version
  creation/update, publication, retirement, tier create/update/delete, quote
  issuance, acceptance, manual override/supersession, quote-request
  submission/rejection/issuance, idempotency, audit and lock orchestration.
- **Custom permissions:** `pricing.publish_pricingruleversion`,
  `pricing.retire_pricingruleversion`, `pricing.manual_override_pricequote`.
- **80 Phase 3 tests** across nine files, including four real PostgreSQL
  threaded concurrency tests.

### 1.4 Phase 4 — API and permissions (accepted)

- New `backend/apps/pricing/api/` package: `permissions.py`, `common.py`,
  `exceptions.py`, `serializers.py`, `customer_views.py`, `staff_views.py`
  and `urls.py`.
- Pricing routes included under `/api/v1/pricing/`; throttle scopes/rates,
  `ScopedRateThrottle`, global API exception handler, OpenAPI settings and
  `ENUM_NAME_OVERRIDES` wired in settings.
- Global error envelope handling added in `apps/common/api/exceptions.py`,
  including structured DRF validation errors, Django `Http404` and
  `DjangoPermissionDenied`, pricing-domain mapping and `Retry-After` for 429.
- Quote-request submission gained an idempotency path: optional at the service
  level for legacy internal callers, mandatory at every API submission route.
- **25 Phase 4 API tests** across five files:
  `test_pricing_api_customer.py` (5),
  `test_pricing_api_staff_config.py` (9),
  `test_pricing_api_staff_operations.py` (6),
  `test_pricing_api_rate_limit.py` (4) and `test_pricing_api_openapi.py` (1).
- No client-side price calculation; all financial/stateful behavior delegates
  to Phase 3 services. No anonymous/guest quote, public estimate or customer
  direct quote-creation route exists.

### 1.5 Phase 5 — Tests and hardening (accepted)

- **39 new PostgreSQL tests** across four files:
  `test_pricing_phase5_unit_defensive.py` (21),
  `test_pricing_security.py` (5),
  `test_pricing_phase5_concurrency.py` (9) and
  `test_pricing_phase5_regression.py` (4).
- **Six hardening fixes** in `backend/apps/pricing/services.py` (Section 10):
  exact review permission at service layer, malformed reject-replay
  validation, half-open expiry boundary (`now >= valid_until`), actual
  previous-status audit capture, controlled malformed `requested_attributes`
  errors and malformed stored-result UUID handling.
- Existing reject/issue service-test actors were granted the exact
  `pricing.change_pricequoterequest` permission to match the corrected
  service-layer requirement; no assertion was removed or weakened.
- Full PostgreSQL suite passed with branch coverage, static checks, OpenAPI
  validation, production deploy check, migration rollback/reapply, development
  DB zero-row checks and live local HTTP smoke.

### 1.6 Phase 6 — Documentation and final report (awaiting acceptance)

Documentation-only phase:

- `README.md` updated from the Sprint 2 baseline to the Sprint 3 Phases 1–6
  baseline: implemented modules, directory tree, Sprint 3 test/coverage
  results, full pricing endpoint/permission/idempotency/throttle summary,
  non-goals, concerns and links to phase reports.
- `docs/architecture.md` updated from the Sprint 2 baseline to the Sprint 3
  baseline: implemented modules, Sprint 3 data/constraint/migration
  conventions, pricing architecture, authorization/API conventions, Sprint 3
  endpoint groups, security baseline, residual limits and open decisions.
- `docs/sprint-3-report.md` (this file) consolidated from the Phases 1–3
  report into the final Phases 1–6 Sprint 3 report.
- `docs/sprint-3-phase-6-report.md` created with Phase 6 scope, changed files,
  capabilities, verification, security, migrations, debt classification,
  owner decisions and process compliance.
- No production code, test, calculation, financial model, migration,
  dependency, setting, URL or `.env.example` change was made in Phase 6.

### 1.7 Explicitly out of scope / not implemented

- No orders, order conversion, payments, payment gateway, inventory,
  machines, purchasing, finance, delivery, prepress, file upload/storage,
  CRM, support, reports, tax/VAT or frontend.
- No individual customer discount (`CustomerDiscount`), customer group
  assignment workflow/audit, customer direct quote issuance, anonymous/guest
  persisted quotes, guest ordering or public non-persisted estimate endpoint.
- No shipping tariffs; only the explicit `ComponentType.SHIPPING` enum exists.
- No DSL function calls or parser expansion beyond the approved arithmetic
  grammar.
- No `btree_gist`/PostgreSQL extension, no real operational tariffs/prices/
  discounts/formulas/minimums/service codes seeded, no role-to-permission
  mapping assigned, no real SMS provider integration.
- No Docker/Linux/Nginx/TLS/CI/load/backup/restore/browser-E2E integration or
  production verification.

## 2. Owner decision compliance

| # | Binding owner decision | Final Sprint 3 evidence |
| --- | --- | --- |
| 1 | No real tariff, price, discount, percentage or business formula seeded | No data/seed migration exists. All tests use synthetic fixtures. `chapino_dev` pricing (15 models) and audit (1 model) tables were verified at **0 rows** before/after Phase 5 and again in Phase 6. |
| 2 | All financial calculations use `Decimal`, never `float` | `calculation.py`, `money.py`, `inputs.py`, `snapshots.py` reject floats/non-finite values. API serializers reject floats/booleans for numeric inputs recursively (including nested `value_json`/attributes). Tests cover float/non-finite rejection. |
| 3 | Payable amounts are integer Toman | Persisted quote totals, line totals, adjustments and floors are integer Toman; calculations are quantized before persistence. API money fields use explicit `*_toman` integer contracts. |
| 4 | Rounding mode `ROUND_HALF_UP` | Shared `money.TOMAN_ROUNDING` / `ROUND_HALF_UP`; versions and quotes persist the rounding policy; no alternative rounding path exists. |
| 5 | UTC half-open effective windows `[from, to)` | Selectors, overlap query, validation and trigger backstops use half-open logic. API/service tests cover past/current/future windows; Phase 5 verifies DB-time expiry at the exact boundary. |
| 6 | Group-specific pricing takes precedence over general pricing | `resolve_published_version` prefers an active group-specific published version, then general. Regression/selector tests cover precedence. |
| 7 | Ambiguous rules fail closed | More than one matching group-specific or general version raises `AmbiguousPricingRule`; no row-order/UUID tie-break. API maps it to a controlled error. |
| 8 | Manual override cannot bypass minimum quantity or minimum charge | Quote issuance rejects quantity below `minimum_quantity`; override floor is read from the immutable snapshot and a lower target raises `OverrideBelowMinimum`. API/service tests cover floor and stale-hash rejection. |
| 9 | Override requires permission, reason, snapshot hash, row lock, audit and a new revision | `override_quote` requires `pricing.manual_override_pricequote`, non-blank bounded reason, non-empty request ID, valid expected snapshot hash, locks the source row, verifies hash/integrity/lifecycle/floor, creates a superseding quote revision, appends a quote-level `MANUAL_OVERRIDE` adjustment, and writes audit/idempotency records atomically. API tests cover replay/conflict/chained override. |
| 10 | Service codes must come from an approved allow-list | `PricingServiceCode` is the explicit allow-list; no operational code was seeded or invented. |
| 11 | Anonymous persisted quotes/guest ordering disabled | Every quote needs a saved customer and an active authenticated actor. All pricing API routes require customer profile or active staff; anonymous tests return 401. |
| 12 | Public non-persisted estimate out of scope | Not implemented; no estimate route exists. |
| 13 | Minimal append-only audit | Publication, retirement, tier changes, config CRUD, quote issuance/acceptance/override and quote-request transitions write synchronized sanitized audit rows in the same transaction as the action. Audit triggers remain append-only. |
| 14 | Individual `CustomerDiscount` deferred | Not implemented. |
| 15 | Tax/VAT outside Sprint 3 | No tax/VAT field, rule or calculation exists. |
| 16 | Shipping only as an explicit component, no assumed tariffs | Only `ComponentType.SHIPPING` exists; no carrier, weight/destination or shipping tariff logic was added. |
| 17 | Internal costs must not leak to customer-facing outputs | Quote items separate internal breakdowns/notes from `customer_visible_breakdown`; customer/staff API serializers omit raw snapshots, hashes, internal breakdowns/notes, actors (customer surface) and other customers' data. Security tests scan responses/errors/throttles for secret/internal markers. |
| 18 | Published versions and quote snapshots are immutable | PostgreSQL triggers freeze published/retired versions, children, quote content, items, adjustments, applied-rule links and idempotency records; snapshots are canonical SHA-256 hashed and re-verified on read, with tamper tests under `session_replication_role = replica`. |
| 19 | Idempotency, transactions and concurrency safety are mandatory | Advisory scopes, `select_for_update` row locks, append-only unique idempotency records, atomic service transactions, mandatory `Idempotency-Key` on the 8 quote/request API actions, and 12 real PostgreSQL threaded concurrency tests plus 1 DB-clock boundary test. |
| 20 | No unauthorized DSL functions | Grammar remains restricted arithmetic with no calls/attributes/strings/imports/code execution. Parser/evaluator versions, AST checksum/loading and allowed variables are validated at publication; node/depth/length limits enforced. |
| 21 | `btree_gist`/true exclusion constraints only with approval | No extension installed or enabled; no migration added. Service-path advisory locks plus triggers/constraints are used, with residual limits documented in Section 11. |
| 22 | No production or Git changes | No commit/push/tag/branch/deploy/production access, no paid provider, no secrets or dependency changes. Repository remains local/uncommitted on `main`. |

## 3. Environment and dependencies

| Item | Verified value |
| --- | --- |
| OS | Windows 10 (10.0.19045) |
| Python | 3.13.9 (`backend/.venv`) |
| Django | 5.2.20 |
| DRF / drf-spectacular | 3.18.3 / 0.30.0 |
| PostgreSQL | 17.12 at `127.0.0.1:55432` |
| Development DB | `chapino_dev` |
| Test DB | `test_chapino` (created/destroyed by pytest-django) |
| Redis server | Not available locally; tests and smoke use locmem cache |
| Docker | Not installed in this workspace |
| New third-party dependency | None |
| PostgreSQL extension enabled | None (`btree_gist` not enabled) |
| SQLite used for acceptance | No |
| Latest migration | `pricing.0003_alter_pricequote_options_and_more` |
| `.env.example` | Unchanged in Sprint 3 |

No new environment variable was required for acceptance; throttle defaults
have optional `DRF_THROTTLE_PRICING_*` process-environment overrides in
`config/settings/base.py`, while `.env.example` was intentionally left
unchanged. Deploy-check values were temporary process-only check-only
placeholders and were never stored in repository files or reports.

## 4. Files created or changed

### 4.1 Pricing app (`backend/apps/pricing/`)

- Foundation/models/admin: `__init__.py`, `apps.py`, `errors.py`, `money.py`,
  `units.py`, `dsl.py`, `inputs.py`, `constants.py`, `models.py`, `admin.py`.
- Engine/services: `locking.py`, `snapshots.py`, `selectors.py`,
  `validation.py`, `calculation.py`, `services.py`.
- API package: `api/__init__.py`, `api/permissions.py`, `api/common.py`,
  `api/exceptions.py`, `api/serializers.py`, `api/customer_views.py`,
  `api/staff_views.py`, `api/urls.py`.
- Migrations: `migrations/__init__.py`,
  `migrations/0001_initial.py`,
  `migrations/0002_pricing_triggers.py`,
  `migrations/0003_alter_pricequote_options_and_more.py`.

### 4.2 Audit app (`backend/apps/audit/`)

- `__init__.py`, `apps.py`, `errors.py`, `models.py`, `services.py`,
  `admin.py`, `migrations/__init__.py`, `migrations/0001_initial.py`,
  `migrations/0002_audit_triggers.py`.

### 4.3 Shared/config wiring

- `backend/apps/common/api/exceptions.py` — global structured exception
  envelope, `Http404`/`DjangoPermissionDenied` mapping, pricing error mapping
  and `Retry-After` for throttles (Phase 4).
- `backend/config/api_urls.py` — include pricing routes under
  `/api/v1/pricing/` (Phase 4).
- `backend/config/settings/base.py` — pricing app registration (Phase 2);
  throttle scopes/rates, `ScopedRateThrottle`, global exception handler and
  OpenAPI settings/enum overrides (Phase 4).
- `backend/config/settings/test.py` — raised test throttle rates for pricing
  scopes (Phase 4).
- No Sprint 0–2 source file other than the above Phase 4 wiring was modified.

### 4.4 Tests (`backend/tests/`)

- Helpers: `pricing_helpers.py`, `pricing_api_helpers.py`.
- Phase 1 (97): `test_pricing_money_units.py`, `test_pricing_dsl.py`,
  `test_pricing_inputs.py`.
- Phase 2 (28): `test_pricing_models.py`, `test_audit.py`.
- Phase 3 (80): `test_pricing_publication.py` (9),
  `test_pricing_calculation.py` (8), `test_pricing_services.py` (9),
  `test_pricing_concurrency.py` (4), `test_pricing_snapshots_locking.py` (6),
  `test_pricing_selectors.py` (6),
  `test_pricing_calculation_branches.py` (16),
  `test_pricing_validation_branches.py` (14),
  `test_pricing_services_branches.py` (8).
- Phase 4 (25): `test_pricing_api_customer.py` (5),
  `test_pricing_api_staff_config.py` (9),
  `test_pricing_api_staff_operations.py` (6),
  `test_pricing_api_rate_limit.py` (4), `test_pricing_api_openapi.py` (1).
- Phase 5 (39): `test_pricing_phase5_unit_defensive.py` (21),
  `test_pricing_security.py` (5), `test_pricing_phase5_concurrency.py` (9),
  `test_pricing_phase5_regression.py` (4).
- Existing Sprint 0–2 tests (175) remain intact and green.
- Phase 5 only granted `"change_pricequoterequest"` to existing reject/issue
  test staff actors in `test_pricing_services.py` and
  `test_pricing_services_branches.py`; no assertion was removed/weakened.

### 4.5 Documentation

- `README.md` — updated to Sprint 3 Phases 1–6 baseline (Phase 6).
- `docs/architecture.md` — updated to Sprint 3 baseline (Phase 6).
- `docs/sprint-3-report.md` — this final Sprint 3 report (Phase 6
  consolidation).
- `docs/sprint-3-phase-4-report.md` — Phase 4 API/permissions report.
- `docs/sprint-3-phase-5-report.md` — Phase 5 tests/hardening report.
- `docs/sprint-3-phase-6-report.md` — Phase 6 documentation/final-report
  verification report.

No production code, test, migration, dependency, lockfile or `.env.example`
file was changed in Phase 6.

## 5. Data model, migrations and PostgreSQL integrity

### 5.1 Models

`apps.pricing` has **15 models**: `PricingServiceCode`, `PricingRule`,
`PricingRuleVersion`, `PricingFormula`, `PricingComponent`, `PricingTier`,
`DiscountRule`, `SurchargeRule`, `PricingCondition`, `PriceQuote`,
`PriceQuoteItem`, `PriceQuoteItemRuleVersion`, `PriceAdjustment`,
`PriceQuoteRequest`, `PricingIdempotencyRecord`.

`apps.audit` has **1 model**: `AuditLog`.

Key model conventions: UUID primary keys; integer Toman payable amounts;
bounded Decimal rates/quantities; `PROTECT`/immutability intent;
`IdempotencyRecord` uniquely constrained by actor scope/operation/key
(`uniq_idempotency_scope_operation_key`).

### 5.2 Constraints and triggers

- Approved invariants are enforced with model/database `CheckConstraint` and
  `UniqueConstraint` definitions plus `PROTECT` foreign keys.
- `pricing.0002_pricing_triggers` installs **11 PostgreSQL functions and 15
  triggers** covering immutability of published/retired versions and their
  children, identity immutability, publish/tier overlap checks, quote/item/
  adjustment/applied-rule-link/idempotency append-only and consistency rules.
- `audit.0002_audit_triggers` installs **1 function and 1 trigger** enforcing
  append-only audit rows.
- Pricing/audit Django Admin registrations are read-only; audit rows are also
  immutable through API/admin/ORM triggers.

### 5.3 Migrations and verification

| Migration | Contents |
| --- | --- |
| `pricing.0001_initial` | All 15 pricing models, indexes and constraints |
| `pricing.0002_pricing_triggers` | 11 functions and 15 triggers |
| `pricing.0003_alter_pricequote_options_and_more` | Permission/options only; no table/column/index/data change and no `RunPython`/`RunSQL` |
| `audit.0001_initial` | `AuditLog`, indexes and constraints |
| `audit.0002_audit_triggers` | 1 append-only function/trigger |

Verified on local PostgreSQL (`chapino_dev`):

- `pricing.0003` rollback to `0002` and reapply completed successfully with
  triggers/functions/permissions restored (Sprint 3 migration verification;
  rollback/reapply repeated cleanly during Phase 5 acceptance checks).
- Final Phase 6 `showmigrations` confirms `pricing.0001`–`0003` and
  `audit.0001`–`0002` all applied.
- `pricing.0002` trigger probe confirmed 15 pricing triggers, 11 pricing
  functions, 1 audit trigger and the three custom pricing permissions.
- Development DB post-verification row counts: pricing 15 models = **0 rows**;
  audit 1 model = **0 rows** (re-confirmed in Phase 6).
- `manage.py makemigrations --check --dry-run` reports `No changes detected`.
- No seed/data migration was added; no PostgreSQL extension was installed or
  enabled.

## 6. Pricing engine, transactions and quote lifecycle

### 6.1 Foundation, inputs and DSL

- Money helpers quantize whole Toman with `ROUND_HALF_UP`; Decimal contexts
  are bounded and reject non-finite/float inputs.
- Units convert mm/cm/m, area (m²), mass and percentages deterministically and
  reject incomparable units.
- Input registry normalizes definitions/schemas, validates attribute values/
  types and builds canonical input snapshots. File attributes, unknown/
  inactive attributes, reserved names and unsupported inputs are rejected.
- The pricing DSL parses/evaluates only decimal literals, allowed variables,
  parentheses, unary `+`/`-` and binary `+`, `-`, `*`, `/`, with explicit
  node/depth/length limits, versioned parser/evaluator and SHA-256 AST
  checksum. No function calls, attributes, strings, imports or code execution.

### 6.2 Locking and concurrency

- State-changing services run in `transaction.atomic` with deterministic
  transaction-scoped PostgreSQL advisory locks (`locking.py`: publish scope,
  tier scope, idempotency scope), `select_for_update` row locks and
  `database_now()`.
- Documented lock order: publish (publish scope → sorted tier scopes → version
  row → validation → write/audit); retire (publish scope → version row);
  tiers (tier scope → version row → component/tier rows); quote operations
  (idempotency scope → idempotency lookup → quote/request row → state/checks →
  writes/audit).
- Triggers/constraints are the database backstop. Advisory locks protect
  authorized service paths only; direct writes bypassing services do not take
  them (Section 11).

### 6.3 Publication, retirement, validation and tiers

- `publish_version` requires `pricing.publish_pricingruleversion`, takes the
  publish-scope and sorted tier-scope locks, locks the version row, validates
  the complete draft graph, target/group windows, formulas, components,
  conditions, discounts/surcharges, schema fingerprints, tier
  completeness/overlap/gaps/fallback and overlap with other published versions,
  then writes publication metadata/schema fingerprints and audit atomically.
- Tier services require staff access/draft version, lock scope/version/
  component/tier, reject component changes/unsupported fields, validate local
  ranges/overlap/formula ownership, audit writes and allow incremental draft
  edits while enforcing full coverage/gap/open-ended rules at publication.
- `retire_version` requires `pricing.retire_pricingruleversion`, locks the
  version and retires only published versions with audit. No automatic
  replacement is created; resolution fails closed until a replacement is
  published.
- `resolve_published_version` uses database time, prefers an active
  group-specific version, falls back to general, and raises
  `AmbiguousPricingRule` if more than one matches at either level.

### 6.4 Calculation, snapshots and redaction

- `calculation.py` is the only pricing math path: validates active targets/
  methods/schema fingerprints; evaluates components in deterministic order;
  selects one applicable half-open tier or component default mechanism;
  evaluates structured conditions; applies discounts then surcharges by
  priority/code/stacking/exclusivity/clamps; adds minimum-charge adjustments
  for shortfalls; quantizes integer Toman totals with `ROUND_HALF_UP`; builds
  the canonical snapshot.
- `build_quote_snapshot` records versioned header/items/adjustments/formulas/
  applied versions/schema fingerprints/currency (`TOM`)/policy+rounding
  versions/minimum floors/totals. `snapshots.py` converts Decimals/UUIDs/dates
  canonically, rejects floats/non-string keys, SHA-256 hashes and verifies
  with constant-time comparison.
- `verify_quote_integrity` re-checks stored hash, header totals, item counts/
  line numbers/totals/subtotals, adjustment details/sequences/placement,
  applied-rule links and quote-level totals; raises `QuoteIntegrityError` on
  mismatch.
- Customer-visible breakdown helpers include only `is_customer_visible`
  components and exclude internal breakdowns/notes; API serializers enforce
  redaction per surface.

### 6.5 Quote lifecycle, overrides and idempotency

- **Issue quote:** requires active actor + saved customer + item inputs + valid
  idempotency key; computes canonical request hash; serializes on scoped lock;
  replays same result or raises conflict; persists idempotency record before
  quote rows in the same transaction; verifies snapshot integrity and audits.
- **Accept quote:** owner customer or staff with `pricing.change_pricequote`;
  row lock; requires `issued`, integrity and unexpired half-open validity
  (`now >= valid_until` is expired); records idempotency/acceptance/audit.
- **Override:** requires `pricing.manual_override_pricequote`, bounded reason,
  non-empty request ID, valid 64-hex expected snapshot hash, integer target at
  or above snapshot minimum floor and different from current total; locks
  source, verifies hash/snapshot/lifecycle/expiry; marks source `superseded`;
  creates a new revision cloning items/links/adjustments and appending a
  quote-level `MANUAL_OVERRIDE` adjustment with actor/request/reason/before/
  after/expected hash; hashes/verifies the new snapshot; writes audit and
  idempotency atomically.
- **Quote requests:** owner customer or staff with `pricing.change_pricequote`
  may submit (staff for another customer needs that permission); submission is
  idempotent at the API via mandatory `Idempotency-Key`. Reject and issue
  require active staff with exact `pricing.change_pricequoterequest`; both are
  row-locked, idempotent, atomic and audited, with issue creating exactly one
  linked quote and replaying it. Review audit captures the actual previous
  status and malformed stored results fail with controlled
  `QuoteIntegrityError`.
- **Idempotency:** keys are 8–128 safe characters scoped by actor/operation/
  key; unique at database level; records store canonical request/response
  hashes and result type/ID; same payload replays, changed payload returns
  `409 idempotency_conflict`; malformed/wrong-type stored results raise
  controlled errors.
- **Audit:** `record_audit` writes sanitized rows in the same transaction for
  config CRUD, tier changes, publish/retire, quote issuance/acceptance/
  override and quote-request transitions; no out-of-band audit commit path.
- Quote numbers are UUID-derived (`Q-<32 uppercase hex>`), documented as a
  deliberate collision-resistant limitation rather than sequential numbering.

## 7. API surface, permission matrix and OpenAPI

### 7.1 Conventions

- Base path `/api/v1/pricing/`; OpenAPI 3 schema at `/api/v1/schema/`;
  Swagger UI `/api/v1/docs/`; ReDoc `/api/v1/redoc/`. Schema/docs remain public
  and unthrottled per existing project convention.
- Schema validated as OpenAPI 3.0.3 with **81 paths / 154 operations** overall
  and **33 pricing paths / 62 pricing operations**, including **8 required
  `Idempotency-Key` header parameters**.
- Errors use the standard envelope
  `{"error": {"code", "message", "details", "request_id"}}`; 429 responses
  include `Retry-After`. Status classes: 400 input/key/validation, 401
  unauthenticated, 403 permission, 404 missing/cross-owner (generic),
  409 lifecycle/idempotency/integrity/conflict/DB-conflict, 429 throttled.
- Strict serializers reject unknown/read-only keys and floats/booleans for
  numeric inputs; money fields are integer Toman `*_toman`; Decimal quantities/
  rates serialize as strings. No client total/hash/rule-version fields are
  accepted.
- All pricing endpoints require authentication: customer routes require
  `IsAuthenticated + HasCustomerProfile` and are owner-scoped; staff routes
  require active staff plus exact model/custom permissions. No anonymous
  quote, public estimate or customer direct `POST /quotes/` route exists.

### 7.2 Customer routes

| Route | Method(s) | Permission/auth | Ownership/scope | Throttle | Idempotency-Key |
| --- | --- | --- | --- | --- | --- |
| `quotes/` | `GET` | Customer profile | Own quotes only (redacted summary) | `pricing_read` | N/A |
| `quotes/{id}/` | `GET` | Customer profile | Own quote detail; cross-owner/missing generic 404 | `pricing_read` | N/A |
| `quotes/{id}/accept/` | `POST` | Customer profile | Own issued, unexpired quote; server expiry/integrity checks | `pricing_accept` | Required |
| `quote-requests/` | `GET`, `POST` | Customer profile | List own requests; create for self | `pricing_request` | Required on `POST` |
| `quote-requests/{id}/` | `GET` | Customer profile | Own request only; cross-owner/missing generic 404 | `pricing_read` | N/A |

Customer quote/request responses omit raw snapshots, snapshot hashes, internal
breakdowns/notes, actor/customer identifiers and other customers' data.

### 7.3 Staff configuration routes

All under `/api/v1/pricing/admin/`; list/create + detail `GET`/`PATCH`/
`DELETE` where listed; no `PUT`. Requires active staff plus
`DjangoModelPermissionsWithView` per model (`view_*` safe methods, `add_*`
create, `change_*` patch, `delete_*` delete):

| Route | Methods | Notes |
| --- | --- | --- |
| `service-codes/`, `{id}/` | list/create; detail GET/PATCH/DELETE | Code immutable on patch; protected delete → 409 `pricing_item_in_use` |
| `rules/`, `{id}/` | list/create; detail GET/PATCH/DELETE | Target product XOR service code; identity fields immutable on patch |
| `versions/`, `{id}/` | list/create; detail GET/PATCH (no delete) | Create via `create_draft_version`; draft-only update; publish/retire via actions |
| `versions/{id}/publish/` | `POST` | Active staff + `pricing.publish_pricingruleversion`; throttle `pricing_config_write` |
| `versions/{id}/retire/` | `POST` | Active staff + `pricing.retire_pricingruleversion`; throttle `pricing_config_write` |
| `formulas/`, `{id}/` | CRUD | Source parsed by restricted DSL; canonical AST/checksum persisted |
| `components/`, `{id}/` | CRUD | Same-version formula required; draft lock; audit |
| `tiers/`, `{id}/` | CRUD | Services `create_tier`/`update_tier`/`delete_tier`; overlap/draft/range validation; component immutable |
| `discounts/`, `{id}/` | CRUD | Percentage XOR amount; type consistency; bounds; draft lock |
| `surcharges/`, `{id}/` | CRUD | Same validation pattern; draft lock |
| `conditions/`, `{id}/` | CRUD | Exactly one same-version target; min/max; recursive float rejection in `value_json`; draft lock |

Configuration CRUD uses throttle `pricing_config`; writes delegate to services/
locks and record synchronous audit. Configuration/write DB errors map to safe
409 codes (`pricing_item_in_use`, `pricing_configuration_conflict`,
`pricing_configuration_error`) without SQL/driver details. Configuration writes
do not take an `Idempotency-Key`.

### 7.4 Staff quote and quote-request routes

| Route | Method(s) | Staff permission | Throttle | Idempotency-Key |
| --- | --- | --- | --- | --- |
| `admin/quotes/` | `GET` | `pricing.view_pricequote` | `pricing_read` | N/A |
| `admin/quotes/` | `POST` (issue) | `pricing.add_pricequote` | `pricing_read` | Required |
| `admin/quotes/{id}/` | `GET` | `pricing.view_pricequote` | `pricing_read` | N/A |
| `admin/quotes/{id}/accept/` | `POST` (on behalf) | `pricing.change_pricequote` | `pricing_accept` | Required |
| `admin/quotes/{id}/override/` | `POST` | `pricing.manual_override_pricequote` | `pricing_override` | Required |
| `admin/quote-requests/` | `GET` | `pricing.view_pricequoterequest` | `pricing_read` | N/A |
| `admin/quote-requests/` | `POST` (staff submit) | `pricing.change_pricequote` | `pricing_read` | Required |
| `admin/quote-requests/{id}/` | `GET` | `pricing.view_pricequoterequest` | `pricing_read` | N/A |
| `admin/quote-requests/{id}/reject/` | `POST` | `pricing.change_pricequoterequest` | `pricing_request_review` | Required |
| `admin/quote-requests/{id}/issue/` | `POST` | `pricing.change_pricequoterequest` | `pricing_request_review` | Required |

Staff quote responses omit raw snapshots and internal breakdowns/notes; staff
can view visible breakdowns, applied rule-version metadata, adjustments with
override audit fields and customer ID. Customer surfaces remain visually and
access-wise separate. Exact permission codenames enforced by views and services
(defence in depth): `pricing.publish_pricingruleversion`,
`pricing.retire_pricingruleversion`, `pricing.manual_override_pricequote`,
`pricing.add_pricequote`, `pricing.view_pricequote`,
`pricing.change_pricequote`, `pricing.view_pricequoterequest`,
`pricing.change_pricequoterequest`, plus per-model configuration permissions.
No staff group/role is automatically granted any pricing permission.

### 7.5 Idempotency and throttling details

- Eight API POST actions require `Idempotency-Key`: customer quote accept,
  customer quote-request create, staff quote create, staff quote accept, staff
  override, staff quote-request create, staff request reject and staff request
  issue. Same actor/operation/key and payload returns the original result;
  changed payload returns `409 idempotency_conflict`. Missing/blank/malformed
  key returns `400 invalid_idempotency_key`.
- Seven cache-backed DRF scopes and defaults: `pricing_read` 120/min,
  `pricing_request` 20/min, `pricing_accept` 20/min, `pricing_config`
  120/min, `pricing_config_write` 30/min, `pricing_override` 10/min,
  `pricing_request_review` 30/min. Test settings raise all scopes to
  `10000/min`; tests patch small limits and clear locmem cache to verify
  structured 429 envelope, positive `Retry-After`, per-user/per-scope isolation
  and no duplicate writes/leaks. Shared-cache/Redis guarantees are unverified
  locally.
- OpenAPI enum overrides resolve collisions for `AdjustmentTypeEnum`,
  `QuoteStatusEnum`, `QuoteRequestStatusEnum` and `RuleVersionStatusEnum`.
  The schema test verifies pricing path/operation counts, the 8 mandatory
  idempotency headers, request/response contracts and absence of forbidden
  internal fields from customer schemas.

## 8. Security findings and controls

- **Authorization before work:** authentication/profile/staff checks and exact
  view permissions run before object work; services repeat sensitive actor/
  permission/ownership checks as defence in depth. Review actions require the
  exact `pricing.change_pricequoterequest` permission at both API and service
  layers (hardened in Phase 5).
- **Ownership/IDOR:** customer quote/request querysets filter by
  `customer__user=request.user`; cross-owner and missing UUIDs return
  indistinguishable generic 404/`quote_not_found`; malformed UUIDs are handled
  safely.
- **Privilege separation:** configuration add/view/change/delete permissions
  are per model; publish, retire, override, issue, staff accept, staff request
  submit and request review are distinct and non-interchangeable. No pricing
  permissions were auto-assigned to roles.
- **Client amount tampering:** request serializers accept no server-computed
  totals/hashes/rule versions/group/visibility fields and reject unknown or
  read-only keys. Calculations happen only in backend services; override needs
  the exact server snapshot hash and cannot bypass lifecycle/floor controls.
- **Redaction:** customer/staff responses, validation errors and throttled
  responses were scanned by tests with synthetic secret markers for internal
  breakdowns/notes, raw snapshots, hashes, actors on customer surfaces, SQL/
  tracebacks and other customers' data. Internal quote breakdowns and notes are
  never placed in customer-visible structures.
- **Immutability and audit:** published/retired versions, children, quotes,
  items, adjustments, applied-rule links, idempotency records and audit rows
  are trigger/constraint-protected; sensitive writes/actions and quote-request
  transitions write sanitized same-transaction audit rows. Review audit rows
  now record the actual previous status. Audit content avoids passwords,
  tokens, secrets, unnecessary PII and internal costs.
- **Snapshot integrity:** canonical JSON rejects floats/non-string keys;
  SHA-256 verification is constant-time; `verify_quote_integrity` detects
  tampering of stored snapshots/rows (tests simulate a superuser bypass under
  `session_replication_role = replica`). Malformed/missing/wrong-type stored
  idempotency results raise controlled `QuoteIntegrityError`; malformed stored
  result UUIDs are wrapped rather than leaking raw exceptions.
- **Input/error hygiene:** strict numeric/type validation rejects floats/
  booleans, malformed/non-finite JSON and malformed `requested_attributes`
  with controlled errors; hostile `X-Request-ID` values are sanitized while
  valid ones are echoed/correlated; production API responses contain no stack
  traces, SQL, driver text or internal markers. Configuration DB failures map
  to safe structured 409 errors.
- **Rate limiting:** pricing scopes/rates configured with structured 429 and
  `Retry-After`; per-scope/per-user buckets tested. Cache-backed limits depend
  on shared cache (Redis unverified) for multi-instance guarantees and are
  defence in depth, not financial correctness.
- **DSL/snapshot safety:** restricted arithmetic DSL remains free of calls/
  attributes/strings/imports/code execution with node/depth/length limits,
  version/checksum checks and fail-closed validation; snapshot conversion
  rejects floats and non-string keys.
- **Database caveats:** no `btree_gist`/true exclusion constraint; advisory
  locks protect service paths only; raw direct writes bypass locks; a
  PostgreSQL superuser can bypass triggers; advisory lock scope assumes one
  shared database at `READ COMMITTED`. These are explicitly reported residual
  limits, not claimed solved.
- **No secrets/real data:** no real tariffs, prices, discounts, formulas,
  minimums, service codes, credentials, tokens or payment data were added;
  synthetic fixtures only; deploy-check placeholders were temporary process
  values.

## 9. Verification results

### 9.1 Test suite

| Check | Exact result |
| --- | --- |
| Full PostgreSQL suite with branch coverage — Phase 5 final run | **444 passed in 81.70s** |
| Full PostgreSQL suite with branch coverage — final Phase 6 documentation verification re-run | **444 passed in 148.88s** |
| Phase 5 targeted new suites (4 files) | **39 passed** |
| Phase 4 targeted API suites (5 files) | **25 passed** |
| Phase 1 / 2 / 3 targeted suites | 97 / 28 / 80 preserved and passing |
| Sprint 0–2 baseline tests preserved | **175** |
| Skipped / xfailed / removed / weakened tests | None |
| SQLite substitute | Not used |

Sprint 3 added **269 new PostgreSQL tests** (97 + 28 + 80 + 25 + 39) on top of
the 175 Sprint 0–2 baseline tests = **444 total**. The Phase 6 re-run was
executed after all documentation edits with no code/test/migration changes and
produced the same 444 passing result.

### 9.2 Coverage

Full-suite branch coverage from the final Phase 6 re-run (identical to Phase 5
because no production code changed in Phase 6; `coverage run --branch -m
pytest -q`):

- **Overall project: 94%** — 7,265 statements, 347 missed; 2,074 branches, 167
  partial.
- **`apps.pricing` total: 97%** — 4,397 statements, 110 missed; 1,560 branches,
  76 partial.

| Pricing package/module | Coverage |
| --- | --- |
| `apps/pricing/services.py` | **99%** (only L1044 defensive override guard) |
| `apps/pricing/api/staff_views.py` | **99%** |
| `apps/pricing/api/customer_views.py` | **98%** |
| `apps/pricing/api/exceptions.py` | **98%** |
| `apps/pricing/api/serializers.py` | **97%** |
| `apps/pricing/validation.py` | **97%** |
| `apps/pricing/calculation.py` | **96%** |
| `apps/pricing/models.py` | **96%** |
| `apps/pricing/money.py` | **96%** |
| `apps/pricing/inputs.py` | **96%** |
| `apps/pricing/dsl.py` | **94%** |
| `apps/pricing/units.py` | **84%** |
| `api/common.py`, `api/permissions.py`, `api/urls.py`, `admin.py`, `apps.py`, `constants.py`, `errors.py`, `locking.py`, `selectors.py`, `snapshots.py`, `__init__.py` files | **100% complete** |

Remaining uncovered lines are defensive guard branches and rare malformed/
unreachable error paths, not unexercised happy-path flows (examples:
`services.py` L1044 unreachable override total-invariant guard without DB
tampering, `api/exceptions.py` L160 generic `PricingError` fallback,
`api/customer_views.py` L107, `api/staff_views.py` L606/L648/L796,
`units.py` `DecimalException` branches, rare DSL limit branches). Coverage is
not claimed as 100% and is not a substitute for behavioral tests.

### 9.3 Concurrency evidence (real PostgreSQL)

The final suite contains **12 barrier-synchronized threaded PostgreSQL tests**
(4 in Phase 3 `test_pricing_concurrency.py`, 8 in Phase 5
`test_pricing_phase5_concurrency.py`) plus **1 database-clock expiry-boundary
test**. Each threaded worker uses an independent connection and a
`threading.Barrier`:

- Phase 3: overlapping publication (one wins), overlapping tier creation (one
  wins), same-idempotency-key `issue_quote` (both return same quote; one record),
  and accept-vs-override race on one quote (exactly one succeeds).
- Phase 5: same idempotency key with different payload conflict; concurrent
  accept with distinct keys; concurrent override with distinct keys; concurrent
  reject with distinct keys; reject-vs-issue request race; concurrent
  issue-from-request with distinct keys; publish-vs-draft-edit serialization;
  distinct-component tier creates without deadlock; exact `valid_until`
  database-clock expiry boundary.
- Resulting guarantees are for the tested service paths only; direct raw writes
  that bypass services do not take the advisory locks (Section 11).

### 9.4 Static, schema, dependency and deploy checks

| Check | Exact result |
| --- | --- |
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `pip check` | `No broken requirements found.` |
| `compileall -q apps config tests` | Exit 0 (`compileall: OK`) |
| `manage.py spectacular --file <temp> --validate` | Exit 0; validated **OpenAPI 3.0.3**; **81 paths / 154 operations** overall, **33 pricing paths / 62 pricing operations**, **8 required `Idempotency-Key` parameters** (Phase 4 measured schema 9,948 lines) |
| Production deploy check `manage.py check --deploy` (`config.settings.production`) with temporary check-only process environment | `System check identified no issues (0 silenced).`, `deploy_check_exit=0` |
| SQLite acceptance | Not used |

**Deploy-check caveat:** local settings-system check only, not a deployment or
production verification. The temporary process environment used explicit host,
check-only long secret, placeholder DB password, explicit example CORS/CSRF
origins, TLS redirect/HSTS, secure cookies and `DisabledSMSProvider`; no real
credential was used or stored. The five development-only warnings previously
recorded (HSTS, SSL redirect, secure session cookie, secure CSRF cookie,
`DEBUG=True`) do not appear under production settings with that environment.

### 9.5 Migration and development DB verification

- `pricing.0003` rollback to `0002` and reapply succeeded on `chapino_dev`
  (`rollback_exit=0`, `reapply_exit=0`); trigger/function/permission probe
  matched 15 pricing triggers, 11 pricing functions, 1 audit trigger and 3
  custom pricing permissions.
- Phase 6 final state: `showmigrations pricing audit` shows all five migrations
  (`pricing.0001`–`0003`, `audit.0001`–`0002`) applied.
- Phase 6 development DB check: `pricing` 15 models = **0 rows**; `audit` 1
  model = **0 rows**.
- No migration was created or edited in Phase 4, 5 or 6; latest remains
  `pricing.0003`.

### 9.6 Live local HTTP smoke (Phase 5)

A temporary `manage.py runserver 127.0.0.1:8124 --noreload` process was run
against local development settings with process-only locmem cache
(`CACHE_BACKEND=django.core.cache.backends.locmem.LocMemCache`) and
`DJANGO_DEBUG=false`; it was stopped afterwards. Development pricing/audit
tables remained at 0 rows.

| Probe | Result |
| --- | --- |
| `GET /api/v1/health/live/`, `/ready/` | `200`, request IDs present |
| `GET /api/v1/schema/` | `200`, 254,912 bytes, 33 pricing path lines |
| `GET /api/v1/docs/` | `200` |
| Anonymous `GET /api/v1/pricing/quotes/`, `admin/quotes/`, `quote-requests/`; `POST quote-requests/` | `401` structured JSON envelopes |
| `GET /api/v1/pricing/quotes/not-a-uuid/`, `GET /api/v1/pricing/does-not-exist/` | `404` structured JSON envelopes with matching `X-Request-ID` |
| `GET /api/v1/health/live/` with hostile `X-Request-ID` | `200`; hostile value rejected/replaced by server-generated UUID |

Authenticated live HTTP flows beyond Django API tests were not exercised via
live server; those flows are covered by the 25 Phase 4 API tests and Phase 5
tests. Redis was not used (locmem only), and schema/docs endpoints remain
public per existing convention with no credentials or real pricing data.

## 10. Defects found and fixed

| # | Phase | Defect found | Fix applied |
| --- | --- | --- | --- |
| 1 | 3 | Django 5.2 removed `django.utils.timezone.utc`, breaking snapshot/test imports. | Replaced references with `datetime.timezone.utc`; full suite passed. |
| 2 | 3 | Manual override request-ID gap: DB constraint required non-empty `request_id` for `MANUAL_OVERRIDE` adjustments while the first service draft accepted empty. | `override_quote` rejects missing/blank request ID before any write; tests assert behavior. |
| 3 | 4 | Draft-version lock query joined nullable `rule__product` via `select_for_update`. | Changed to `select_for_update(of=("self",))` so only the version row is locked. |
| 4 | 4 | Config/draft-child delete audit lost entity ID because PK was read after `delete()`. | Capture entity ID (and draft `version_id`) before deletion; lock draft version before delete/audit. |
| 5 | 4 | Strict serializer/validation gaps (numeric floats/booleans, tier bounds/same-version formula, discount/surcharge type/rate consistency, draft-only writes, tier component change). | Hardened `TomanField`/`StrictIntegerField`/`DecimalRateField`/`QuantityField`/`reject_floats`, added validations/draft-only locks and explicit rejection of tier component changes. |
| 6 | 4 | Global error envelope gaps for Django `Http404`/`DjangoPermissionDenied`. | Mapped to structured generic 404/403 in `apps/common/api/exceptions.py`. |
| 7 | 4 | Quote-request API submission lacked idempotent path. | Added optional service-level key for legacy callers and mandatory API `Idempotency-Key` with scoped lock, payload hash, replay/conflict, atomic record/audit. |
| 8 | 4 | OpenAPI enum-name collisions across pricing serializers. | Added `ENUM_NAME_OVERRIDES` for `AdjustmentTypeEnum`, `QuoteStatusEnum`, `QuoteRequestStatusEnum`, `RuleVersionStatusEnum`; validation clean. |
| 9 | 5 | Review services (`reject_quote_request`, `issue_quote_from_request`) checked only staff status, not exact `pricing.change_pricequoterequest`. | Added `REVIEW_REQUEST_PERMISSION` and `_require_permission`; tests assert denial for staff lacking it and no idempotency write on denial. |
| 10 | 5 | Malformed idempotent reject replay could bypass stored-result validation. | Reject replay now resolves via `_quote_request_result(existing)`, raising controlled `QuoteIntegrityError` for malformed/missing/wrong-type results. |
| 11 | 5 | Quote expiry boundary was inclusive (`now > valid_until`) instead of half-open. | `accept_quote`/`override_quote` now use `now >= quote.valid_until`; database-clock boundary test covers exact `valid_until`. |
| 12 | 5 | Review audit `before_state` hardcoded `SUBMITTED` even when request was `REVIEWING`. | Capture actual `previous_status` before mutation and record it; tests cover `REVIEWING → REJECTED/ISSUED`. |
| 13 | 5 | Malformed `requested_attributes` could raise raw `TypeError`/`ValueError`. | Validate `None` or `Mapping` before conversion and raise controlled `InvalidPricingInput(field="requested_attributes")`. |
| 14 | 5 | Malformed stored result UUIDs escaped `_quote_result`/`_quote_request_result`. | Catch `ValueError`/Django `ValidationError` from UUID lookups and wrap in controlled `QuoteIntegrityError`. |
| 15 | 6 | `README.md` and `docs/architecture.md` still described Sprint 2 baseline; `docs/sprint-3-report.md` covered only Phases 1–3. | Updated both docs and consolidated this final Phases 1–6 report; no code/test/migration changed. |

**Test-only corrections (no production weakening):**

- Phase 3: corrected outdated helper call signatures/normalization
  expectations/fixture state in newly written branch tests.
- Phase 4: adjusted safety assertions to permit echoed client-sent unknown
  field names in validation errors; expiry tests patch `database_now` instead
  of attempting trigger-blocked quote date updates; rate-limit tests patch
  throttle rates and clear locmem cache; staff quote line assertions use the
  documented `item_kind` field.
- Phase 5: existing reject/issue test actors granted exact
  `"change_pricequoterequest"` permission; boundary setup creates boundary
  quotes before patching `database_now`; initial live smoke with development
  default `DEBUG=True` was repeated with temporary `DJANGO_DEBUG=false` to
  verify structured JSON envelopes. These are expected development behaviors,
  not weakened production controls.

No further production defect was found after the final full-suite run. The
`override_quote` total-invariant guard (`services.py` L1044) remains an
intentional defensive path not reachable through normal API/service usage
without database tampering, and remains uncovered.

## 11. Limitations, technical debt and unverified infrastructure

### 11.1 Carried-forward Sprint 0–2 debt (still open)

- Django Admin catalog forms bypass some service-layer validation; catalog
  admin forms are basic and the API remains the authoritative management
  surface. Pricing/audit admin is read-only, but catalog admin restriction
  remains an open owner decision.
- Some cross-table catalog rules are enforced only in services/API, not all at
  database level.
- Catalog preset values are not automatically revalidated after attribute
  schema changes.
- Staff role-to-permission mapping and assignees remain undefined; no pricing
  permission was auto-assigned.
- Supplier domain (`Supplier`/`ProductSupplier`/`ProductTemplate`),
  `ProductWorkflow`, `ProductServiceAvailability`, customer-selected order/
  quote attribute values as catalog records, binary upload/file storage
  strategy, production timezone, payment/refund/shipping/credit/guest-checkout/
  offline policies, real SMS provider, production deployment environment,
  CI/Redis topology and retention policies remain open.
- Sprint 1/2 infrastructure limits (Docker, live Redis, Celery worker/beat,
  Linux production, Nginx/TLS, CI, load, backup/restore, browser E2E, proxy-
  aware IP handling) remain unverified.

### 11.2 Sprint 3 residual limitations and technical debt (code/infra/business)

- **No `btree_gist`/true exclusion constraint:** service-path concurrency is
  protected by advisory locks, but direct ORM/raw writes bypassing services do
  not take those locks; overlap triggers only see committed rows, so two direct
  concurrent writers could still create an overlap. This is the approved
  documented fallback; a database-enforced alternative needs explicit owner
  approval.
- **Advisory-lock scope is cooperative:** any new code path writing overlap/
  tier rows without the same scope can race; lock keys are 64-bit hash-derived
  (collision improbable, not mathematically impossible); locks assume one
  shared PostgreSQL database under `READ COMMITTED`, not `SERIALIZABLE`.
- **No `Idempotency-Key` on configuration/publish/retire/tier writes:** replay
  guarantees exist only for the 8 quote/quote-request API actions.
  Configuration writes rely on permissions, locks, lifecycle/state conflicts,
  constraints and audit; repeated config requests are not guaranteed to replay
  the original result.
- **Configuration write mixins lack explicit row lock/refetch:**
  `SimpleConfigWriteMixin` and `DraftChildWriteMixin` write without explicit
  target-row lock and refetch; concurrent configuration edits are not
  serialized by these mixins. They rely on validation/service controls/
  constraints; audited residual debt, unchanged in Phase 6.
- **No customer direct quote issuance:** customer surface is own quote list/
  detail/accept and own request submission/list/detail; quote issuance is
  staff-only and request review is permission-gated. Confirm request-review
  workflow as intended policy.
- **API tests are sequential; concurrency evidence is service-layer:** 12
  threaded service tests plus 1 DB-clock boundary test; no API-level parallel
  threaded test (API views delegate to the same services).
- **Throttling cache dependency:** tests/smoke use locmem; Redis unavailable.
  Multi-instance production rate-limit guarantees require a shared cache and
  verification; financial correctness does not depend on cache.
- **OpenAPI/docs endpoints remain public and unthrottled** (`/schema/`,
  `/docs/`, `/redoc/`) per existing convention; gating/throttling is a
  separate owner decision.
- **Pricing/business configuration unseeded:** real tariffs, rates, formulas,
  minimums, base prices, discounts, surcharges and service-code allow-list
  values were not invented/seeded. The 24-hour quote validity default is a
  technical default, not an approved business policy.
- **Currency identifier `TOM`** remains stored/serialized from Phase 3 data;
  any client-facing currency renaming needs explicit contract decision.
- **Other documented engine limits:** UUID-derived quote numbers (not
  sequential); retirement has no automatic replacement (resolution fails
  closed until replacement published); customer visibility depends on
  correctly configured `is_customer_visible`; snapshot schema evolution in
  future needs compatibility/migration strategy; restricted DSL has no named
  functions (`min`/`max` etc.) unless approved; no tax/VAT; shipping only as
  explicit component enum; individual `CustomerDiscount` deferred; no
  anonymous/guest quotes or public estimates.
- **Residual uncovered defensive paths:** coverage is 94% overall / 97% pricing
  (not 100%); examples include `services.py` L1044 toggle guard, generic
  exception fallbacks, rare DSL/units branches. Not treated as behavioral test
  substitutes.

### 11.3 Phase 6 debt classification

Phase 6 classified Phase 5 residual items: documentation/decision-tracking
items belonged to Phase 6 and were updated (stale README/architecture baselines
and final report consolidation). All code, migration, infrastructure, data and
policy debts above remain documented residual limitations and were **not
changed** in Phase 6 (which was documentation-only); they are tracked for owner
decision or later authorized work.

### 11.4 Unverified infrastructure

- Production OTP/SMS provider integration (synchronous SMS send path; no live
  provider), Redis/shared cache, Celery worker/beat, Docker build/run, Linux
  production, Nginx/TLS, CI, load/concurrency infrastructure beyond local
  threaded PostgreSQL tests, backup/restore, browser E2E and authenticated live
  production HTTP flows remain unverified in this workspace.
- Production deploy check is a local settings-system check only; live HTTP
  smoke was local development with locmem cache and `DJANGO_DEBUG=false`.
- No claim of a clean Git state, release or production readiness is made.

## 12. Owner decisions still required

1. **Accept Phase 6 and the final Sprint 3 report**, and explicitly authorize
   any next step (Phase 7+/Sprint 4 plan or prerequisite work). Until then
   Phase 7+/Sprint 4 and the independent comprehensive audit remain blocked.
2. Approve/revise the exact **staff role-to-permission mapping and operational
   assignees** for configuration, publish, retire, quote issue, staff accept,
   request review (`pricing.change_pricequoterequest`) and side-by-side
   override duties.
3. Provide/authorize **operational pricing data** (real tariffs, component
   rates, formulas, minimums, base prices, discounts/surcharges) and the
   **service-code allow-list** values.
4. Confirm **formula function whitelist/parser expansion** if operational
   formulas need more than the restricted arithmetic grammar.
5. Confirm **quote validity/expiry policy**, override reason length bounds,
   second-person approval (if any), staff-on-behalf acceptance policy and the
   default validity duration (24 hours currently technical only).
6. Confirm whether **configuration/publish/retire/tier mutations** also need
   mandatory `Idempotency-Key` replay contracts.
7. Confirm the **request-review workflow** versus a future customer direct
   quote-issuance endpoint.
8. Decide on **`btree_gist`/an alternative exclusion mechanism** if
   database-enforced concurrent overlap beyond service locks is required.
9. Confirm the **final API currency string (`TOM`)** and whether public
   schema/docs endpoints should remain public/unthrottled or be gated.
10. Decide whether **`SimpleConfigWriteMixin`/`DraftChildWriteMixin`** config
    write paths need explicit row-lock/refetch hardening for concurrent
    editing.
11. Decide/authorize **production/infrastructure verification** (Redis,
    OTP/SMS provider, Docker/Linux/Nginx/TLS, CI, load, backup/restore,
    browser E2E) if desired before Sprint 4.
12. Carried-forward open items still requiring owner input: exact
    printing-house timezone, real SMS provider, payment/refund/cancellation/
    shipping policies, file size/format/retention policies, supplier domain
    modeling, catalog admin restriction, tax/VAT policy if ever in scope, and
    any individual customer discounts/credit rules.

## 13. Git and process compliance

- No commit, amend, push, tag, branch, merge or deployment was performed. The
  repository still has no commits on `main`; all files are local/untracked.
- No production access/modification, production DB change or paid provider
  activation occurred.
- No PostgreSQL extension was installed/enabled; no extension migration was
  added.
- No new third-party dependency or lockfile change was made.
- `.env.example` was not changed. Settings changes in Sprint 3 were limited to
  wiring app registration, exception handler, throttles/rates and OpenAPI
  metadata in `config/settings/base.py` and test throttle rates in
  `config/settings/test.py` (Phase 2/4).
- No real tariff, price, discount, minimum, formula, operational service code
  or customer data was seeded; all tests use synthetic fixtures; `chapino_dev`
  pricing/audit tables are empty (0 rows).
- No secret or credential was added to repository files or reports; deploy
  check used temporary process-only placeholders.
- No Sprint 0–2 test was deleted, skipped, xfailed or weakened; SQLite was not
  used for migrations/tests/acceptance.
- Phases 1–5 were each implemented only after explicit owner authorization and
  accepted by the owner; Phase 6 was implemented only after explicit owner
  authorization and is documentation/reporting only.
- No Phase 7+/Sprint 4 work and no independent comprehensive audit was
  started.

## 14. Acceptance gate and next step

Sprint 3 Phases 1–6 are complete locally and documented. Phase 6 awaits
explicit review and acceptance by the project owner.

- If the owner accepts Phase 6 and the final Sprint 3 report, the next step is
  whatever the owner explicitly authorizes next (Sprint 4/Phase 7 planning or
  prerequisite owner decisions/infrastructure verification). No later sprint,
  commit, push, deployment or independent comprehensive audit is authorized by
  this report.
- If the owner requests changes, they should be handled as an explicit
  follow-up instruction before any later phase begins.

**STOP.** Phase 7+/Sprint 4 and all later work remain blocked until explicit
project-owner approval.
