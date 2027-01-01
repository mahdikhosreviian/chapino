# Chapino Backend — Sprint 3 (Pricing Engine) Implementation Plan

- **Date:** 2026-12-15
- **Status:** **Approved with conditions by the project owner on 2026-12-15.** Only **Phase 1 (Foundation)** is authorized; Phase 1 was implemented and verified locally on 2026-12-15 and now awaits explicit owner approval. Phases 2–6 require separate explicit owner approval.
- **Approval gate:** Phase 1 may implement only Section 10 Phase 1. The mandatory full Sprint 3 report will be produced in `docs/sprint-3-report.md` after all authorized Sprint 3 phases are complete.
- **Authoritative source:** `Chapino_Backend_Full_Specification_v1.0.txt`, especially sections 0–2, 4–8, 11–12, 15, 20–25. Owner decisions below are binding. Remaining open configuration items are explicitly listed in Section 11; no real tariffs, prices, formulas, discounts, percentages, minimums, service codes or rates are invented or seeded.
- **Process restrictions:** No commit, push, tag, deployment, production modification or paid external service activation is authorized. This document and the planned implementation stay local to the repository.

## Owner approval record — 2026-12-15

Sprint 3 was **APPROVED WITH CONDITIONS** and Phase 1 was authorized. The following owner decisions are binding and supersede any conflicting open/default wording in this document:

1. No real tariff, price, discount percentage or business formula is seeded.
2. All financial calculations use `Decimal`, never `float`.
3. Payable amounts are stored as integer Toman.
4. Rounding mode is `ROUND_HALF_UP`.
5. Effective windows are UTC half-open intervals `[effective_from, effective_to)`.
6. Group-specific pricing takes precedence over general pricing.
7. Ambiguous rules fail closed.
8. Manual override is **not allowed** to bypass minimum quantity or minimum charge.
9. Every override requires a dedicated permission, mandatory reason, expected snapshot hash, row lock, audit record and a superseding quote revision.
10. Service codes must come from an approved allow-list.
11. Anonymous persisted quotes and guest ordering are disabled.
12. Public non-persisted estimate is currently **out of scope**.
13. A minimal append-only `apps.audit` module in Sprint 3 is authorized.
14. Individual `CustomerDiscount` is not implemented now.
15. Tax/VAT is outside Sprint 3.
16. Shipping is allowed only as an explicit component and without assumed tariffs.
17. Internal costs must not be exposed through public APIs.
18. Quote snapshots and published pricing versions are immutable.
19. Idempotency, concurrency safety and PostgreSQL integrity are mandatory.

Phase 1 implementation is limited to the foundation deliverables in Section 10; no models, migrations, APIs, app registration or later phases are started in Phase 1.

## 1. Purpose, scope and non-goals

### 1.1 Sprint 3 goal

Implement a restricted, versioned and auditable pricing engine in a new `apps.pricing` Django app that:

- Calculates all prices on the backend using `Decimal` arithmetic and integer Toman totals.
- Supports product and service pricing rules without hard-coding real business rates.
- Supports dynamic, catalog-attribute-based pricing using Sprint 2 `ProductAttribute` schemas and validation rules.
- Models production-method, machine-estimate, material-consumption, design, prepress, setup/plate, packaging, post-press, urgency, waste, supplier and optional shipping cost components as configurable versioned data.
- Supports base prices, minimum quantities, minimum charges and quantity tiers.
- Supports customer-group pricing (including seeded `permanent`, `partner`, `wholesale`, `organizational` and `normal` groups), explicit discounts and surcharges, and wholesale/partner price lists without hard-coded percentages.
- Supports manual price overrides only through a dedicated permission, a mandatory reason, concurrency checks and an immutable audit trail.
- Uses immutable price versions with effective dates and deterministic rule resolution.
- Produces immutable quote snapshots with complete input, rule-version, calculation-breakdown, validity and adjustment records.
- Prevents client-side price manipulation, IDOR, mass assignment and leakage of internal cost details.
- Enforces concurrency safety, idempotency and financial consistency with PostgreSQL constraints and atomic transactions.
- Adds comprehensive unit, integration, security and regression tests on PostgreSQL.

### 1.2 In scope for Sprint 3

- New `apps.pricing` domain with models, services, selectors, APIs, permissions, serializers, filters, tests and read-only/admin safeguards.
- A minimal append-only `apps.audit` trail for sensitive pricing operations (approved; see Section 8), designed to integrate with the future Sprint 8 audit module.
- Versioned price-list/rule publishing, effective-date selection, quote calculation, persisted quotes, quote validity, customer acceptance, quote requests for `quote_required` items, and manual override/reissue (without bypassing minimum quantity/charge).
- Stable integration contracts needed by Sprint 4 (orders) and later Sprint 6 (machines/inventory), without implementing those future domains.
- Documentation updates and the mandatory Sprint 3 verification report after implementation.

### 1.3 Out of scope for Sprint 3

- Order creation, order item tables, state machines, order revisions and quote-to-order conversion UI/business flow (Sprint 4). Sprint 3 will guarantee that a persisted quote is immutable and expose the snapshot needed for Sprint 4 to convert without recalculation.
- Machine master data, scheduling, live machine telemetry, maintenance, inventory stock movements, material reservation or actual material consumption (Sprint 6). Sprint 3 calculates configurable estimated costs and explicitly does not touch stock.
- Payment gateways, payment allocation, refunds, invoices, Toman/Rial gateway conversion and credit accounts (Sprint 7). Amounts in Sprint 3 are Toman pricing results only.
- Binary design uploads, file inspection, prepress approval and production workflows (Sprints 5 and later).
- Automatic tax/VAT rules, loyalty points or arbitrary marketing campaign logic; no such rule exists in the specification's pricing section and none will be invented. If the owner requires tax, it must be specified before implementation.
- CRM changes to customer group assignment beyond consuming the existing `CustomerGroup` model, individual `CustomerDiscount`, and real SMS/payment/supplier integrations.
- Anonymous persisted quotes, guest ordering, and public non-persisted instant-price estimate are disabled/out of scope. Pricing APIs require authenticated staff or an authenticated customer profile.
- Real production tariff configuration. Sprint 3 provides the mechanism; actual tariffs and formulas must be entered or approved by the owner and are not seeded as real operational values.

## 2. Baseline, integration points and carried-forward debt

### 2.1 Existing baseline

- Modular monolith (`config` plus apps under `backend/apps/`), UUID primary keys and `BaseModel`/`UserTrackedModel` conventions.
- Authentication and authorization: staff JWT + OTP, customer OTP, `IsStaffUser`, `DjangoModelPermissionsWithView`, customer ownership scoping and object-level filtering.
- `apps.customers` provides seeded `CustomerGroup` records with codes `normal`, `permanent`, `partner`, `wholesale`, `organizational`.
- `apps.catalog` provides `Product`, `ProductionMethod`, `ProductProductionMethod`, `ProductAttribute` schemas, presets, options and variants. Catalog entities are staff-managed through service-backed APIs; products are archived rather than hard-deleted.
- Sprint 2 final verification baseline: **175 tests passed on PostgreSQL**, 89% coverage, `manage.py check` clean, no pending migrations, OpenAPI 3.0.3 schema validated. These tests must remain green after Sprint 3.
- PostgreSQL is the reference and acceptance database; SQLite acceptance is not allowed. Local Redis/Celery worker/beat, Docker, Linux production, Nginx/TLS, CI, load testing, backup/restore and browser E2E remain unverified.

### 2.2 Pricing integration points

- **Catalog:** Pricing targets reference catalog `Product` records or explicit typed service identifiers resolved by the pricing app; production-method components reference `ProductionMethod`. Catalog records referenced by published rules or quotes must be protected from destructive deletion; catalog archival remains safe because quotes store snapshots.
- **Customers/accounts:** Customer group is resolved server-side from the authenticated customer's profile and snapshotted into the quote. Client-provided group, customer identity or discount values are never trusted. Staff may price for a selected customer only with appropriate permission and that customer's actual active group.
- **Orders (Sprint 4 contract):** A quote stores immutable item snapshots, total, currency, validity, customer reference and pricing-version references. Sprint 4 must reference the persisted quote and copy its snapshot into order items; future tariff changes must never trigger recalculation of accepted quotes/orders. The order conversion path must enforce one conversion per accepted quote with a database unique constraint in Sprint 4.
- **Production/machines/inventory (Sprint 6 contract):** Pricing uses versioned estimated machine/material cost parameters. Actual machine assignment, material stock deduction, supplier invoices and `StockMovement` remain outside Sprint 3; no placeholder records are written into future apps.
- **Finance (Sprint 7 contract):** All persisted payable amounts are integer Toman and carry an explicit `currency=TOM`-style constant (exact code to be finalized consistently in shared money utilities). No Rial conversion occurs in pricing.
- **Audit (Sprint 8 compatibility):** Sensitive pricing events use a minimal service-written audit record with actor/action/entity/timestamp/reason/request-ID/before-after data; full audit query APIs, security-event coverage and retention remain Sprint 8.

### 2.3 Carried-forward Sprint 2 technical debt (must remain tracked)

These items are **not closed** by producing this plan and must remain visible in the Sprint 3 report:

- Django Admin bypasses service-level validation for some existing catalog rules. Sprint 3 must not repeat this pattern: all pricing models will be read-only or disabled in Django Admin, with writes only through services/API.
- Cross-table catalog rules (cross-product references, option incompatibility, longer category cycles) are enforced in services/API but not all at database level. Pricing will add explicit PostgreSQL constraints/triggers where feasible and will document any residual cross-table limits honestly.
- Existing catalog preset values are not automatically revalidated after an attribute schema changes. Pricing will snapshot and validate attribute schemas/values at quote input boundaries and will reject incompatible input rather than silently mutate historical quotes; full catalog revalidation remains debt.
- Redis-backed throttles/cache, Celery worker/beat, Docker Compose, Linux production, Nginx/TLS, CI, load/concurrency infrastructure, backup/restore and browser E2E remain unverified in this workspace.
- Open Sprint 1/2 decisions remain open: staff role-to-permission mapping, catalog Django Admin restriction, supplier domain, file storage strategy, production timezone, payment/refund/shipping policies, real SMS provider, production deployment environment, CI/Redis topology and retention policies.

## 3. Design principles and financial conventions

### 3.1 Architecture rules

- Business writes live in `apps.pricing.services`; complex reads live in selectors; views, serializers and ViewSets stay thin.
- Multi-record writes and publication/override/acceptance flows use `transaction.atomic` with explicit row locks where state or uniqueness can race.
- No Django signals are used for pricing, quotation, override or audit-critical logic.
- Published pricing definitions and issued quote snapshots are immutable. Corrections are made by publishing a new version or issuing a superseding quote revision, never by editing history.
- Pricing configuration is data, not code. No stored Python/JavaScript, template expression, `eval`/`exec`, dynamic import or raw database expression is allowed.
- Sensitive financial operations are idempotent by design and fail closed on ambiguity, missing configuration or unsupported input.
- Client-side prices, component amounts, discounts, customer group, rule identity, currency and manual override flags are never accepted as authoritative.

### 3.2 Money, Decimal and rounding policy

The owner fixed the financial policy: integer Toman payable amounts, `Decimal`-only calculations, no `float`, and `ROUND_HALF_UP` rounding.

- Persisted **payable amounts** (base/minimum charge, component line amounts, adjustment amounts, quote subtotal/totals, override before/after values) are `BigIntegerField` values in whole Toman with `CheckConstraint`s on allowed sign. They are serialized as JSON integers with an explicit Toman currency field (exact serialized currency identifier to be fixed consistently before API implementation; no assumption of another currency).
- **Rates and non-money quantities** (per-square-meter rates, per-1000 rates, percentages, machine rates, material consumption, waste fractions, dimensions, gsm, area) are `DecimalField` with documented units in field names, explicit max digits/decimal places, non-negative checks where applicable, and Decimal string parsing/validation on API input. JSON outputs decimals as strings, never floats. `FloatField` is forbidden for all pricing/financial values.
- All arithmetic uses a local, deterministic `decimal.Decimal` context; binary floats are rejected at parsing, and `NaN`, `Infinity` and `-Infinity` are rejected explicitly.
- Conversion from exact computed `Decimal` to whole Toman happens only in shared money helpers at documented boundaries using `ROUND_HALF_UP`. The approved plan baseline rounds each named monetary component/adjustment line after evaluating its rate/quantity formula, then sums rounded lines into totals; the minimum charge applies as an explicit adjustment line. Any change to rounding boundaries or calculation ordering requires explicit owner approval and a new pricing-policy version.
- Formula/input validation enforces finite values, bounded magnitudes and precision limits before arithmetic so overflow or pathological precision cannot corrupt results or exhaust resources. Central constants and guards are shared by models, services, DSL evaluator and tests.
- A `PricingPolicy`/code-level policy version identifier is stored in quote snapshots so historical calculations remain explainable even if a future sprint introduces a new rounding policy. Changing rounding behavior requires an explicit new policy version and owner approval; it must never rewrite old quotes.

## 4. Proposed pricing domain model

All domain records use UUID primary keys and `BaseModel` timestamps unless stated otherwise. The specification's named models are retained; small supporting tables (for example quantity tiers, quote requests and idempotency records) may be added where they make constraints enforceable. Exact field definitions will be finalized during implementation without changing the rules in this plan.

### 4.1 Versioned rules and price lists

| Model | Responsibility and proposed key rules |
| --- | --- |
| `PricingRule` | Stable identity of a price list/policy, identified by immutable unique `code` and name. Target is either a catalog `Product` (`PROTECT`) or an explicit service identifier (`service_code`, validated against an allow-listed service-code registry/configuration because no dedicated service catalog exists yet); a check constraint requires exactly one target kind. Optional `CustomerGroup` FK (`PROTECT`) makes the rule group-specific; no group means the general price list. Group-specific rules provide normal/permanent/partner/wholesale/organizational pricing without hard-coded code branches. No percentage or tariff is stored here. |
| `PricingRuleVersion` | Immutable-after-publish version of a rule. Unique `(rule, version_number)`, status (`draft`, `published`, `retired`), UTC `effective_from`, nullable `effective_to` with `effective_to > effective_from`, integer `base_price_toman >= 0` (default 0 mechanism), `minimum_quantity >= 1`, nullable `minimum_charge_toman >= 0`, currency (Toman constant), pricing/rounding policy code, change summary, publisher/actor fields and publication metadata. Proposed effective window semantics: `[effective_from, effective_to)` in UTC. Publishing freezes the version and all children; changes require a new version. Retirement is an audited lifecycle transition, not content editing. |
| `PricingCondition` | Structured predicate, never an expression string. Types cover dynamic attribute comparison/membership (against the product's Sprint 2 attribute schema), quantity/color-count numeric ranges, selected production method, boolean flags and approved structured inputs. Owned by a version and bound to at most one component/discount/surcharge target (check constraint); multiple conditions on one target are combined with AND. Values are validated against attribute data type/unit/options and bounded numeric ranges. |
| `PricingComponent` | Cost/price line definition belonging to a version: unique code per version, label, component type (base/setup, fixed fee, per-unit, area/quantity-based, production method, machine cost, material consumption, design, prepress/plate, post-processing, packaging, urgency, waste, outsourced/supplier supply, optional shipping, other approved category), pricing basis/unit, optional rate fields and/or `PricingFormula`, customer-visible flag and internal notes. Components are non-negative; signed changes belong in adjustments. |
| `PricingTier` (supporting) | Optional quantity-tier rows for a component: `min_quantity`, nullable `max_quantity` (`max > min`), and tier-specific rate/formula reference. Proposed ranges are integer half-open `[min, max)` and must be non-overlapping per component with validated gaps/fallback behavior at publish; exactly one matching tier or the component default must resolve. No silent "nearest tier" or arbitrary winner. |
| `PricingFormula` | Version-owned formula with unique code, declared output basis/unit, canonical restricted-DSL AST stored as validated JSON (not raw Python/JavaScript or free-form executable source), AST checksum, parser/evaluator version and referenced-variable allowlist. Immutable after publication. Formula evaluation is side-effect-free and returns `Decimal`. |
| `DiscountRule` | Version-owned structured discount: type (percentage, fixed Toman amount, group price adjustment or approved tier amount), bounded rate/value, optional cap and floor, conditions/quantity bounds, priority and explicit stacking behavior. All effective dates come from the owning published version. Discounts may target catalog products/groups/services only through validated configuration, never client-supplied parameters. |
| `SurchargeRule` | Version-owned structured surcharge, used for urgency, approved handling/services and similar configured fees. Same structured type/precedence/condition controls as discounts; no hidden percentage, script or free-text formula. |

Rule resolution is deterministic and fail-closed:

1. The server uses database transaction time (not a client timestamp) to select published versions whose effective window contains the calculation instant.
2. Candidate selection matches target (`Product` or service code) and exact customer group (group-specific rule preferred over the general rule). Wholesale/partner pricing is simply group-scoped pricing plus optional quantity tiers/discounts; no hard-coded group behavior exists in code.
3. Only one active version may exist for a rule at an instant. Overlapping published windows for the same rule are rejected by service validation, a publish-time lock and a PostgreSQL exclusion constraint where representable. Cross-rule ambiguity for the same target/group/specificity is rejected on publish and rechecked at runtime; the engine never resolves ties by row order or UUID.
4. Missing rules, no matching version, ambiguous rules, unsupported attributes, unavailable production methods or unsatisfied minimum quantity produce typed domain errors; no fallback to a guessed/default tariff.

### 4.2 Quote, snapshot and adjustment models

| Model | Responsibility and proposed key rules |
| --- | --- |
| `PriceQuote` | Immutable persisted pricing result header with unique `quote_number`; `Customer` FK (`PROTECT`) for customer-facing/interactive quotes; creator/actor; status limited to lifecycle states such as `issued`, `accepted`, `cancelled`, `superseded` (expiry is evaluated from `valid_until` and server time, not a background job); `valid_from`, `valid_until` with `valid_until > valid_from`; customer-group snapshot; currency; subtotal, adjustments total and non-negative grand total in integer Toman; pricing/rounding policy version; canonical snapshot SHA-256; link to `supersedes` quote when a revision is issued; request ID. Quote price/content fields never change after creation. Expiry means no acceptance; it does not rewrite the snapshot. |
| `PriceQuoteItem` | Immutable line snapshot belonging to a quote: line number, item kind (`product` or `service`), catalog product FK (`PROTECT`) or service code, quantity, selected normalized attribute values plus the attribute schema/unit metadata needed to interpret them, selected production method, reference to every applied `PricingRuleVersion`, input snapshot, formula/rate snapshot, component breakdown, line adjustments and line total in Toman. Stores internal breakdown separately from customer-visible breakdown. Cumulative `(quote, line_number)` is unique. |
| `PriceAdjustment` | Immutable signed adjustment row attached to a quote and optionally an item: kind (`discount`, `surcharge`, `minimum_charge`, `manual_override`, etc.), source/rule reference, label, snapshot of rate/value/cap, signed `amount_toman`, deterministic sequence, actor/request metadata, and mandatory reason for manual override. Manual override rows additionally record the before and after totals in Toman, actor, timestamp, request ID and reason; check constraints require a non-blank reason and non-negative resulting total. |
| `PriceQuoteRequest` (supporting) | Thin intake for `quote_required`/custom requests: customer, product/service, normalized requested attributes and notes, status (`submitted`, `reviewing`, `issued`, `rejected`, `cancelled`), reviewer and linked resulting `PriceQuote`. It is never a price authority and cannot be converted directly to an order. |
| `PricingIdempotencyRecord` (supporting) | Stores actor/scope, operation, idempotency key, canonical request hash, resulting resource reference and response hash under a unique constraint, enabling safe replay/conflict detection inside the same transaction. |

Snapshot requirements:

- Every persisted quote stores the complete **input snapshot**, **pricing-rule/version and effective-date snapshot**, **formula/rate/component snapshot**, **adjustment snapshot**, **rounding-policy version**, **customer-group snapshot**, **validity window** and **resulting Toman totals**. The snapshot is canonical JSON serialized deterministically and hashed; it must be sufficient to explain/reproduce the result without relying on future rule rows.
- Customer-facing APIs receive only customer-visible breakdowns and redact internal supplier costs, machine cost internals, internal notes, actor details and private override reasons.
- Draft mutable quote rows are not persisted as authoritative prices. Issuing a quote calculates and writes the frozen quote, items, adjustments, audit and idempotency records in one atomic transaction. Changing a quote creates a **new** `PriceQuote` that `supersedes` the prior quote; the prior quote and its snapshot remain unchanged. If a quote is already accepted or referenced by a future order, it cannot be superseded for that order; Sprint 4 will use order revision/cancellation rules instead.
- PostgreSQL triggers prevent `UPDATE`/`DELETE` on frozen quote items/adjustments and block deletion of quotes. Quote header updates are restricted to explicit lifecycle fields (`status`, acceptance/cancellation metadata) by the service; price/snapshot columns are immutable. No pricing history is hard-deleted.

### 4.3 Manual overrides

- Manual override is a staff-only action with a dedicated permission (for example `pricing.manual_override_pricequote`), separate from ordinary quote view/create/change permissions. No customer or anonymous endpoint can set a manual price.
- A request must include the target quote/item, an explicit non-blank reason (trimmed, bounded length with safe text validation), expected current quote snapshot hash/revision for optimistic concurrency, and an idempotency key. The client sends only the desired **resulting total** or approved override mode/amount; it cannot submit arbitrary unvalidated component internals.
- The service locks the source quote (`select_for_update`), verifies it exists, is not accepted/cancelled/expired/superseded and matches the expected snapshot, recalculates the source context/server-derived floor checks, then creates a new frozen quote revision with a `manual_override` adjustment containing old total, new total, actor, server timestamp, reason, request ID and links to the superseded quote.
- Manual overrides **cannot bypass** minimum quantity or minimum charge. Any attempt to override a result below an applicable minimum is rejected, never silently accepted or flagged as an exception. Within those fixed lower bounds, staff holding the dedicated permission may create a superseding revision with an adjusted payable amount; every override records actor, mandatory reason, expected snapshot hash, timestamp, request ID, old/new totals and audit in the same transaction.
- Because overrides never mutate frozen quotes, tariff audit and quote immutability are preserved simultaneously. Audit and override records are written in the same transaction; failure rolls back both price change and audit entry.

## 5. Pricing mechanics and requirement coverage

### 5.1 Trusted inputs and validation boundary

The calculation service accepts only a narrow, typed request contract: target product/service, quantity, selected attribute values, allowed production method choice (if the product permits a choice), and approved non-price option codes (for example a post-press service choice, urgency level or explicitly requested shipping inclusion where the owner defines such options). It also resolves the authenticated customer/customer group and creator server-side. Fields such as unit price, component amounts, subtotal, total, discount, customer group, rule version, rounding policy, cost, override flag and currency are never writable; attempts to submit forbidden pricing keys are rejected rather than silently ignored.

Inputs are validated in this order: request structure and bounds → product/service exists and is active/published or staff-authorized as appropriate → catalog attribute schema/options/requiredness → production-method compatibility via `ProductProductionMethod` → published rule existence and input contract → minimum quantity. Required raw inputs are normalized to canonical `Decimal`/typed values and stored in the snapshot with units and schema metadata. Missing, unknown, inactive, wrong-type, non-finite or out-of-range values fail with a stable API error. File attributes are not treated as automatic pricing inputs in Sprint 3 because upload/prepress inspection is not implemented; if a rule requires inspecting a file value, calculation returns a controlled quote-required/unsupported-input error instead of guessing.

### 5.2 Calculation pipeline

The exact tariff formulas are owner-supplied configuration, but the engine pipeline is fixed and deterministic:

1. Resolve customer/group from the server-side profile (or staff-authorized customer context) and create a safe customer-group snapshot.
2. Resolve the single matching published rule version at database transaction time using target/group specificity; fail on none or ambiguity.
3. Validate all request inputs against the product schema and the version's declared input contract.
4. Apply minimum-quantity validation. A request below minimum returns a structured domain error; manual override cannot bypass this. Minimum-charge validation likewise remains a hard lower bound, including on override revisions.
5. Evaluate the base price and applicable components in deterministic sequence. Conditions are evaluated only against trusted normalized inputs; quantity tiers select exactly one tier or the default; restricted formulas are evaluated with `Decimal` and finite/bounds checks. Components record their inputs, rates, consumption/quantity basis and exact/rounded results in the breakdown.
6. Evaluate applicable `DiscountRule`/`SurchargeRule` rows in the version's declared deterministic order, respecting caps, floors, stacking rules and non-negative bounds. No client-provided discount, coupon or group flag is accepted.
7. Apply minimum-charge handling as an explicit adjustment line, produce subtotal/adjustments/total in integer Toman, and verify sum invariants before persistence.
8. If requested through the authorized manual override flow, create a new superseding revision with an explicit manual adjustment that cannot go below the calculated minimum quantity/charge constraints; never modify the original calculation in place.

Approved calculation ordering is base + cost components → discount/surcharge rules → minimum charge floor → final non-negative total, with manual override last on a superseding revision and never below minimum quantity/charge.

### 5.3 Requirement-to-mechanism mapping

| Required area | Planned mechanism |
| --- | --- |
| Product and service pricing rules | `PricingRule` targets either catalog `Product` or an explicit approved service code. Product rules use catalog identity/production methods; service rules price design/prepress or other service codes without inventing a new catalog model. Physical and service rules share the same version, effective-date, Decimal, adjustment, quote and audit machinery. |
| Dynamic attribute-based pricing | Conditions reference product `ProductAttribute` codes and are validated against Sprint 2 schema data types/options/units. Supported scalar types include text, integer, decimal, choice, multi-choice, boolean, dimension, color and numeric values with explicit units; multi-choice ordering is canonicalized. Conditions are structured predicates, not stored expressions. A version records a schema fingerprint for referenced attributes; if the catalog schema changes incompatibly after publication, calculation fails closed until a new version is published, and historical quotes keep their own snapshot. |
| Production method and machine cost components | Method-scoped components link `ProductionMethod` and can price setup/run charges using versioned rates/formulas. Machine cost components use versioned estimated machine rate/time bases and an optional machine reference (string/configuration) because the Machine domain arrives in Sprint 6; future integration resolves that reference to live `Machine` data through a service interface. Client input cannot supply machine hourly rates or arbitrary cost parameters. |
| Material consumption and cost | Material components combine net consumption per unit/area, quantity, waste allowance and a versioned material unit-cost rate. Consumption formulas run through the safe DSL and shared unit conversions; snapshots record estimated consumed quantity/unit and rate. No stock is reserved or deducted in Sprint 3. Supplier-sourced material costs come from explicit owner-configured versioned rates, not client-submitted costs. |
| Design and prepress fees | Fixed or conditional components cover design, setup, plate/zinc and prepress fees at product/service/order-line scope as configured by the rule version. Waivers or discounts are explicit discount rules/overrides, not hidden exceptions. |
| Minimum quantities and base prices | `minimum_quantity >= 1`, integer `base_price_toman >= 0` and nullable `minimum_charge_toman >= 0` live on the version. Base price is emitted as a base component line; minimum-charge enforcement is an explicit adjustment line; below-minimum quantity fails validation. |
| Customer-group pricing and discounts | Optional `CustomerGroup` FK on `PricingRule` selects group-specific tariffs with effective dates; structured version-owned `DiscountRule`s apply bounded percentage/fixed amounts with deterministic ordering, caps and explicit stacking. Group is server-resolved and snapshotted. No group codes or percentages are hard-coded. |
| Wholesale and partner pricing | Seeded `wholesale` and `partner` groups use the same group-scoped versioned price lists, quantity tiers and discount conditions as other groups. Quantity tiers use explicit `[min, max)` bounds; wholesale/partner status cannot be self-asserted by the client. |
| Urgency, post-press, packaging and shipping | Optional components/surcharges driven by approved typed option codes or conditions; urgency percentages/amounts are configured in a version, never supplied by client. Shipping is priced only when a version explicitly includes an approved shipping component/input; no live carrier integration is claimed. |
| Manual overrides | Dedicated permission, mandatory reason, expected snapshot hash, row lock, superseding quote revision, immutable adjustment with before/after totals/time/actor/request ID and same-transaction audit; minimum quantity and minimum charge cannot be bypassed. |
| Versioned price lists and effective dates | `PricingRuleVersion` holds publication status and UTC `[effective_from, effective_to)` window; versions are immutable after publish; overlapping active versions per rule are blocked; effective selection uses database transaction time. |
| Immutable quote snapshots | Canonical JSON captures inputs, schema metadata, rule versions, rates/formulas/components, adjustments, group, rounding policy and validity; SHA-256 hash stored; PostgreSQL triggers block updates/deletes of frozen rows; changes create superseding quotes. |
| Decimal-only financial calculations | Integer Toman persisted amounts, Decimal rates/quantities, shared parsing/unit/conversion/rounding module, local Decimal context, no floats, finite/bounds guards. |
| Client-manipulation protection | Backend recomputation only; strict input allowlist; server-side identity/group; persisted quote required for acceptance/conversion; public output redacts internal costs; permissions and object-level ownership checks; no trust in client totals. |

### 5.4 Unit conversion and domain helpers

A shared, tested Decimal utility module will own unit-bearing conversion (for example millimetres/metres/centimetres, square-area calculations, gsm-to-mass where applicable, percentages/fractions, quantity scaling and money quantization). Field and input names always carry units (such as `width_mm`, `area_m2`, `weight_gsm`, `quantity_pieces`). Conversions are exact Decimal operations within declared precision; unsupported unit combinations are rejected rather than heuristically converted. Formula output declarations and component bases are validated at publish time so a per-area rate cannot silently be applied to a length or a fixed fee cannot be treated as per-piece.

## 6. Restricted pricing DSL and safe evaluation

- No Python, JavaScript, SQL, shell, template expression, `eval`/`exec`, dynamic import or executable raw expression is stored or evaluated. Conditions, discounts, surcharges and tier bounds use structured model fields/enums rather than the formula DSL wherever structured fields suffice.
- Where a calculation genuinely needs a formula (for example material consumption or a rate combination), staff submit formula text through a staff-only API. The parser tokenizes and parses it into a canonical AST; only the validated canonical AST JSON, checksum, declared output basis/unit and referenced-input allowlist are stored. Raw input text is not retained as executable database content.
- Approved minimal grammar for Phase 1: decimal numeric literals, named variables from a trusted registry, parentheses, unary `+`/`-` and binary `+`, `-`, `*`, `/`. No function calls are enabled in Phase 1; adding named pure functions later requires explicit owner approval. No attribute access, subscripts, strings, booleans, comparisons, loops, comprehensions, lambdas, assignments, imports, dunder names, keyword arguments or arbitrary function calls. The smallest set is intentionally implemented to reduce attack surface.
- Publishing validation checks syntax, AST node count/depth, formula length, allowed node types/operators/functions, variable allowlist and uniqueness, declared output basis/unit compatibility, numeric literal bounds, absence of identifiers outside the registry and absence of division-by-constant-zero. Unknown variables or non-finite/oversized literals are rejected.
- The evaluator is a small pure interpreter over AST node types, not `eval`. It uses a fresh local `Decimal` context per calculation, rejects missing/non-Decimal variables, division by zero, invalid operations, non-finite intermediate/final results and values outside configured bounds. It enforces a step/node evaluation limit and never performs I/O, database writes, dynamic lookup or code loading.
- Rate/quantity variable names come from a versioned trusted input registry that maps normalized request inputs and rule-configured rates/constants to formulas. Client-supplied dictionaries cannot inject keys into evaluator scope. Components define whether a formula produces a quantity (for example estimated material consumption) or a Toman rate; output conversion/rounding happens only through shared money helpers at declared boundaries.
- Formula evaluation is side-effect-free; all validation failures raise typed domain errors with safe messages. Formula ASTs are frozen once the owning version is published; a formula change requires a new version.

## 7. PostgreSQL constraints, transactions, concurrency and idempotency

### 7.1 Database constraints and integrity controls

PostgreSQL is the acceptance database and constraints are part of the design, not only serializer checks. Planned controls include:

- Unique constraints: `PricingRule.code`; `(PricingRuleVersion.rule, version_number)`; component/formula/tier codes scoped to their version; `(PriceQuoteItem.quote, line_number)`; unique idempotency record scope/operation/key; unique quote number; unique single-conversion constraint to be added by Sprint 4 orders on source quote.
- Check constraints: exactly one target kind per rule (`product` XOR `service_code`); valid status/enum values; `effective_to IS NULL OR effective_to > effective_from`; `valid_until > valid_from`; `minimum_quantity >= 1`; quantity `>= 1`; non-negative rates/amounts and bounded percentages/rates; signed-adjustment rules; `base_price_toman >= 0`; `minimum_charge_toman >= 0`; quote subtotal/adjustments/total non-negative where required; non-blank trimmed override reason; tier `max_quantity IS NULL OR max_quantity > min_quantity`; and override-only fields present only for manual override rows. Application services validate cross-field business meaning before insert as well.
- Foreign keys use `PROTECT` for catalog/customer/group/rule/version/quote references that must survive historical records, `CASCADE` only for draft child rows not referenced by frozen data, and no cascade path that can delete published configuration or quotes.
- Overlapping effective windows for published versions of the same rule are blocked with service validation under lock plus a PostgreSQL exclusion constraint on a time range where representable (using a GiST time-range constraint and enabling the required extension in migration only if approved and available on PostgreSQL 17; otherwise a documented equivalent constraint/trigger + lock and honest residual limitation).
- Non-overlapping quantity tiers per component can use a PostgreSQL exclusion constraint on integer ranges, plus gap/fallback validation in the publish service.
- PostgreSQL triggers protect immutability: no `DELETE` on `PriceQuote`, `PriceQuoteItem`, `PriceAdjustment` or frozen child data; no `UPDATE`/`DELETE` of `PriceQuoteItem` and `PriceAdjustment`; header price/input/snapshot/customer/validity columns cannot change after insert (only audited lifecycle fields); published `PricingRuleVersion` and its conditions/components/formulas/tiers/discounts/surcharges reject content changes and deletion. Draft rows remain editable through services. Trigger creation/removal is migration-managed and tested against PostgreSQL.
- Sensitive tables are registered read-only/disabled in Django Admin so admin forms cannot bypass service validation, triggers or audit creation. This directly addresses the Sprint 2 Django-admin bypass debt for the new app; restriction of existing catalog admin remains separately tracked.
- Database state checks and model validation are not treated as substitutes for services; tests include direct-ORM/raw-write attempts to confirm database-level guards behave as intended.

### 7.2 Transaction boundaries and locking

- **Rule version publish/retire:** one `transaction.atomic` validates complete draft graph (conditions, formulas, components, tiers, discounts/surcharges), checks effective-window conflicts under a PostgreSQL advisory transaction lock keyed by target/group scope, verifies no conflicting active rules, sets published/retired lifecycle state, freezes content and writes audit. A unique/exclusion constraint backstops concurrent publication races. Either all child snapshots/audit commit or none do.
- **Quote issuance/calculation persistence:** calculation reads are side-effect-free; the service then writes quote header, items, adjustments, audit and idempotency record in one atomic transaction. Database transaction time (`now()`/transaction timestamp captured consistently) determines effective-version selection and `valid_from` so application-node clock skew and long-running transactions cannot select inconsistent versions. No email/SMS/external calls run inside this transaction or are required for pricing commit.
- **Quote acceptance/expiry:** acceptance locks the quote row with `select_for_update`, verifies ownership and lifecycle state, compares server/database time against `valid_until`, and transitions `issued -> accepted` once with acceptor/timestamp/request ID. Replay with the same idempotency key returns the same accepted result; a different actor or conflicting state is rejected. Expiry is computed from immutable timestamps, so it requires no background Celery job.
- **Manual override/superseding revision:** lock the source quote (and relevant version references as needed), check expected snapshot hash, verify lifecycle not accepted/cancelled/expired/superseded, recalculate deterministic context where needed, create the new frozen quote/items/adjustments plus audit and link `supersedes` in one transaction. Concurrent override attempts on the same source quote serialize on the row lock; exactly one succeeds unless a later request targets the newly created revision explicitly. Old quote remains unchanged.
- **Quote request review:** state transitions/rejection use `select_for_update`; issuing a quote from a request links only one resulting quote through a unique constraint/service check and is idempotent. Manual staff decisions require audit and reason where rejecting/issuing exceptional pricing.
- **Deadlock/retry discipline:** services acquire locks in a documented stable order (scope/rule then quote/item then idempotency rows), keep transactions short, avoid holding locks while rendering/sending anything, and return retryable conflict responses rather than internally retrying side-effecting blocks blindly. Database integrity errors are mapped to controlled conflict/validation errors and logged with request ID without financial details or secrets.
- No signals, background worker, cache or Redis lock is part of financial correctness. Cache-backed throttling may remain an auxiliary layer only; correctness relies on PostgreSQL transactions and constraints.

### 7.3 Idempotency and replay semantics

- Sensitive create/override/accept endpoints require a client-supplied `Idempotency-Key` header with documented length/character format and rate limits. The stored record is scoped to authenticated actor (and operation/endpoint) and key, with unique `(actor_scope, operation, idempotency_key)` constraint.
- The service canonicalizes the request payload and stores its SHA-256 hash. Same actor + operation + key + identical request hash returns the original result/resource (including status/body hash) without recalculating or creating a duplicate. Same key with a different request hash returns `409 idempotency_conflict`. Keys from one customer/staff actor are not usable by another actor.
- Record creation and business write commit atomically. Concurrent identical requests race on the unique constraint: one transaction commits; the loser handles the integrity conflict by reading the committed record and replaying the same result or returning a controlled conflict if not yet visible/committed. Tests must cover true concurrent threads/connections on PostgreSQL, not eager/sequential mocks.
- Quote/version/adjustment DB uniqueness constraints act as final backstops even if an idempotency record is missing. Quote number generation must be collision-safe (sequence/DB-backed or UUID-backed identifier) and unique.

### 7.4 Financial consistency invariants

- All arithmetic is `Decimal`/integer; no float enters calculations or persistence. Totals are recomputed from item/adjustment lines and checked before commit; persisted quote snapshot hash covers canonical money and input data.
- Money/quantity bounds prevent overflow beyond PostgreSQL `bigint` and Decimal field capacities; exact arithmetic precision/rounding is deterministic and tested at boundaries.
- The engine fails closed on missing/ambiguous/overlapping rules, incompatible schema fingerprints, invalid inputs, unsupported units and non-finite/overflowing results.
- Historical immutability is tested end-to-end: changing/retiring a tariff, catalog attribute or product after quote issuance does not change old quote JSON/hash/totals; accepting or converting in Sprint 4 must reuse the snapshot and never invoke recalculation.
- Accepted quotes and manual override history cannot be deleted; cancellation/supersession preserve links and audit. No external side effect or partial write survives a rolled-back transaction.

## 8. API, permissions, audit and security plan

### 8.1 Proposed API surface

Final URL prefixes follow existing project routers; the proposed shapes are:

- **Staff pricing configuration (staff JWT + model permissions):**
  - `/api/v1/admin/pricing/rules/` and rule detail: create/list/retrieve/update stable rule identity; rule deletion only when never published/referenced and through service rules (`PROTECT` otherwise).
  - Nested version/draft endpoints under `/api/v1/admin/pricing/rules/{rule_id}/versions/`: create draft, retrieve/list, edit draft children (conditions, components, formulas, tiers, discounts, surcharges), and dedicated `publish`/`retire` actions. Published version content is read-only; draft replacement is done by creating a new version. Publish/retire return controlled domain errors for validation/conflicts and require explicit permissions.
  - `/api/v1/admin/pricing/quote-requests/`: staff review/list/detail, issue a `PriceQuote` or reject/cancel with reason; object access requires staff pricing permissions.
  - `/api/v1/admin/pricing/quotes/`: list/retrieve any authorized quote, including internal breakdown where permitted; no generic PATCH/DELETE of price fields. A dedicated `override` action requires the manual-override permission and mandatory reason, expected snapshot hash and idempotency key, and returns the new superseding quote.
- **Customer pricing API (authenticated customer + ownership scoping):**
  - `POST /api/v1/pricing/quotes/` creates and persists a calculated quote for the authenticated customer (idempotency key required), returning the frozen customer-visible quote; `GET /api/v1/pricing/quotes/` lists only that customer's quotes; `GET /api/v1/pricing/quotes/{id}/` retrieves only their own quote; `POST /api/v1/pricing/quotes/{id}/accept/` accepts an issued, unexpired own quote with idempotency/row locking. Customers cannot request another customer's group/price list, edit totals or call staff endpoints.
  - `POST /api/v1/pricing/quote-requests/` and own list/detail endpoints allow requesting a quote for `quote_required`/custom items; issuance by staff creates the authoritative quote.
  - Anonymous persisted quotes, guest ordering and public non-persisted instant estimate are out of scope. Pricing endpoints require staff or authenticated customer identity.
- **Schema/docs:** DRF serializers with explicit read-only/forbidden fields, OpenAPI method/error/permission annotations, existing cookieAuth/jwtAuth declarations, successful OpenAPI schema validation, and controlled error codes (for example `pricing_rule_not_found`, `pricing_ambiguous_rule`, `minimum_quantity_not_met`, `invalid_pricing_input`, `pricing_rule_out_of_date`, `quote_expired`, `idempotency_conflict`, `override_reason_required`, `quote_immutable`). Production errors never expose stack traces or internals.

Request/response conventions: money is an integer Toman value plus explicit currency code; decimal quantities/rates are strings with unit-bearing names; client timestamps never select tariffs or validity; internal cost breakdown is only serialized to staff with the relevant permission/serializer, never in customer/public representations. No raw quote, audit or idempotency record contains passwords, tokens or payment-card data.

### 8.2 Permission matrix

Existing `IsStaffUser` + `DjangoModelPermissionsWithView` and `HasCustomerProfile` patterns are reused; staff still need explicit model permissions and are not granted any catalog/pricing access solely by being staff. Proposed matrix:

| Operation | Anonymous | Authenticated customer | Staff without pricing permission | Staff pricing viewer/configurer | Staff with dedicated manual-override permission |
| --- | --- | --- | --- | --- | --- |
| Calculate own quote/request quote | No | Yes, own identity only | No | Only through staff quote permission for authorized customers | Only through staff quote permission for authorized customers |
| View quote | No | Own quotes only (customer-visible serializer) | No | Authorized staff quotes with appropriate view permission | Authorized staff quotes |
| Accept quote | No | Own issued unexpired quote only | No | Only own-context authorized staff flow if owner approves staff acceptance | Same, no implicit extra right |
| Create/edit draft pricing rules, conditions, formulas, components, tiers, discounts/surcharges | No | No | No | Yes with per-model add/change/view permissions and service validation | Config perms still required separately |
| Publish/retire price rule version | No | No | No | Yes only with explicit publish/retire permission + publish workflow; audit required | Publish perm still required separately |
| Override price / issue superseding revision | No | No | No | No | Yes with dedicated manual-override permission, mandatory reason, audit; separate from config/publish permissions |
| View/manage staff quote requests | No | Own submitted requests only | No | Yes with appropriate quote-request model permissions | Override perm does not imply request access by itself |
| View audit records | No | No | No | Only via future audited audit permissions (Sprint 8); no admin edit/delete | No automatic access |

Owner-defined role-to-permission mapping remains an open decision; the plan does not auto-assign pricing/override permissions to existing staff groups. Django Admin for pricing models is read-only/disabled so nobody can bypass service validation, reasons, locks or audit, even with admin access.

### 8.3 Auditability

- **Approved decision:** Introduce a minimal `apps.audit` append-only `AuditLog` model/service in Sprint 3 instead of deferring all audit storage to Sprint 8. It will contain at least actor (user or explicit system actor), action, entity type, entity ID, UTC timestamp, reason, request ID, and bounded/safe before-after JSON, matching specification section 20. Full audit query APIs/UI, security-event catalog, data-access logs, retention/export and any other modules' integration remain Sprint 8.
- Audit entries are written synchronously by pricing services inside the same `transaction.atomic` block as the sensitive action (no signals, no best-effort background task). If the action rolls back, its audit entry rolls back with it; if commit succeeds, audit is guaranteed committed.
- Mandatory Sprint 3 audit events include rule/version publication and retirement, sensitive tariff/discount/component changes through publish workflow, quote issuance/request decisions, quote supersession, quote acceptance/cancellation, and every manual override with old total, new total, actor, timestamp, reason, quote/item IDs and request ID. Draft edit auditing may be added if owner requires it, but publication snapshot plus change summary must at minimum capture what became effective.
- Audit rows reject update/delete through service policy and PostgreSQL trigger; admin registration is read-only/disabled. Before/after payloads contain only limited safe pricing fields and IDs, never passwords, tokens, bank-card data, secrets or unnecessary customer personal data. Override reasons are retained for audit and not exposed to customer quote serializers.

### 8.4 Security controls and threat coverage

- **Client price manipulation:** writable serializers exclude all financial/group/rule fields; service rejects forbidden pricing keys; totals are computed and persisted server-side; acceptance/conversion uses stored snapshot only. Tests attempt tampering at top level, nested items, attributes, headers and query parameters.
- **Privilege escalation/mass assignment:** staff config, publish, override and quote-request permissions are separate; object lookups are scoped; customers cannot choose group, rule version, internal flag or override; no generic update endpoint for frozen quote fields; Django Admin bypass disabled.
- **IDOR/data leakage:** customer quote/request querysets filter by authenticated customer profile; staff require explicit permissions; customer serializer omits internal supplier/machine costs, internal notes, actor data and private override reasons; list endpoints avoid leaking other customers' identifiers.
- **Injection/RCE via rules:** structured conditions plus canonical restricted AST interpreter; no `eval`/dynamic lookup; bounded parser/evaluator; malicious formula, attribute and filter inputs covered by security tests.
- **Financial abuse/race conditions:** idempotency, row locks, unique/exclusion constraints, expiry checks on DB time, single acceptance/override wins, rate limits on public/authenticated quote endpoints; no trusting cached prices or client timestamps. Cache/Redis throttles remain defense-in-depth, not correctness dependencies.
- **Error/logging hygiene:** stable error codes/messages, no stack traces or decimal/internal-cost leakage in Production responses; logs include request ID/correlation without secrets or sensitive customer data beyond necessary IDs. OpenAPI/schema checks and permission tests are part of verification.

## 9. Test plan (PostgreSQL only for acceptance)

Tests use real PostgreSQL behavior (constraints, triggers, row locks, concurrent connections) and the existing project test layout. No SQLite acceptance run substitutes for PostgreSQL. Existing 175 tests remain required regression coverage. Proposed target is comprehensive branch coverage of money/units, DSL parser/evaluator, rule resolution, calculation, snapshots, overrides and transactional services (goal: at least 90% coverage of new pricing modules, without treating coverage numbers as a substitute for behavioral tests).

### 9.1 Unit tests

- **Money/Decimal/units:** integer Toman persistence; rate/quantity Decimal parsing from strings; rejection of floats, booleans, non-finite and overflow values; rounding at exact `.5`/negative/zero/boundary points; precision limits; mm/cm/m and area/gsm/weight/percentage conversions; incomparable unit rejection; deterministic local Decimal context and no float use.
- **DSL parser/evaluator:** valid operator precedence, unary operators, parentheses, approved functions, variable references; rejection of syntax errors, forbidden nodes/operators, attribute/subscript/dunder names, strings, calls, imports, `eval`-style payloads, unknown variables, oversized/deep/long formulas, excessive literal precision and constant division by zero; runtime division by zero, non-finite/overflow result and node-limit enforcement; immutable AST checksum/parser version.
- **Conditions/attributes:** every supported Sprint 2 attribute data type and operator; multi-choice canonical ordering; required/inactive option/type mismatches; schema fingerprint mismatch fail-closed; unsupported/file attribute behavior; quantity and color-count range boundaries; production-method and boolean conditions; combined AND conditions.
- **Rule/version resolution:** publication status; effective window inclusivity/exclusivity at exact UTC microseconds; group-specific vs general precedence; product vs service target; ambiguity/missing rule errors; retired/future/expired versions ignored; no fallback or row-order tie breaking.
- **Calculation components:** fixed/base, per-piece/per-area/per-tier/rate formulas, material net consumption/waste/unit-cost, machine setup/run estimates, method cost, design/prepress/plate fees, optional post-press/packaging/urgency/shipping components; minimum quantity/minimum charge/base price; discount/surcharge percentage/fixed/cap/floor, stacking and ordering; below-zero prevention; tier gaps/overlaps/fallback and exact tier boundaries; expected totals and breakdown labels.
- **Snapshots/adjustments/overrides:** canonical JSON determinism/hash, customer-visible vs internal breakdown redaction, mandatory nonblank override reason, before/after totals, old quote supersession linkage and rejection of override on non-overridable lifecycle states.
- **State machines/errors:** quote request and quote lifecycle transitions, expiry at `valid_until` boundary, controlled domain error codes/messages and preservation of arithmetic invariants.

### 9.2 Integration, API and database tests

- **Migrations and constraints:** all migrations apply/rollback cleanly on PostgreSQL; check/unique/exclusion constraints reject invalid targets, negative amounts, inverted effective/validity windows, overlapping versions per rule, overlapping tiers per component, duplicate line numbers, duplicate quote numbers and invalid enum/status values; protected deletes fail; direct ORM/raw update/delete attempts on frozen quotes/items/adjustments/published versions are rejected by PostgreSQL triggers.
- **Transactional services:** publish writes all children/lifecycle/audit atomically and rolls back entirely on validation or race failure; quote issuance writes header/items/adjustments/audit/idempotency atomically; injected failure in a later step leaves no orphan quote/audit/idempotency row; override supersession and acceptance are atomic; audit failure prevents sensitive commit.
- **True concurrency tests:** using threaded PostgreSQL connections and synchronization barriers (not sequential mocked calls), verify only one of two concurrent publishes with overlapping windows succeeds; concurrent identical idempotent quote requests create one quote and return the same result; same key with different payload conflicts; concurrent manual overrides from the same source snapshot yield one superseding revision; concurrent acceptance yields one state transition/winner; lock ordering avoids deadlock in covered workflows. Database time vs application clock is verified with controlled time/testing boundaries.
- **API contracts/permissions:** customer create/list/retrieve/accept own quote; ownership scoping prevents cross-customer IDOR; customer cannot use staff/admin endpoints; anonymous pricing/estimate endpoints do not exist; staff per-model CRUD permissions and publish/retire permissions enforced; override permission separate from config/quote permissions; staff without override receives 403; response money/currency/Decimal string formats; forbidden pricing fields rejected; OpenAPI schema validates and documents auth/errors.
- **Quote request flow:** authenticated customer submits request for quote-required/custom item, sees only own requests; authorized staff can review/issue/reject with audit; request cannot be converted directly to order and one request cannot issue duplicate authoritative quotes.
- **Customer-visible redaction:** API responses and schema do not expose supplier cost, machine rate internals, internal notes, other customers' data, actor details or private override reasons.

### 9.3 Security tests

- Price tampering payload matrix: client `total`, `unit_price`, component amounts, `discount`, `customer_group`, `rule_version`, `currency`, `override`, negative/scientific/NaN/Infinity numbers, malformed Decimal strings, duplicate/unknown keys and nested item tampering are rejected or ignored only where explicitly safe; persisted total always equals backend calculation.
- Formula/DSL attack payloads: Python/JavaScript snippets, `__import__`, attribute traversal, dunder access, function-call injection, huge nested expressions, regex/DoS-style inputs, oversized numbers, division by zero/non-finite literals and SQL/format-string characters in text fields; no code execution, no data leakage, bounded response time/memory.
- Authorization abuse: customer trying another customer's quote/request IDs, staff with only view permission attempting writes/publish/override, staff with override permission but no quote permission, cross-actor idempotency key reuse, forged request headers/request IDs, authenticated customer supplying staff fields/group or override flag.
- Error/log/audit hygiene: DEBUG=False responses contain no stack traces/internal costs; audit and logs contain required actor/action/reason/request ID/before-after fields without passwords, tokens, card data or secrets; audit rows cannot be edited/deleted via API/admin/ORM; Django Admin pricing pages are read-only/disabled.

### 9.4 Regression and immutability tests

- Tariff-change regression: issue quote under version A, publish/retire/replace with version B, verify old quote's serialized breakdown/snapshot hash/totals/validity are identical and accessible; new quotes use version B only when effective.
- Catalog-change regression: change product attributes/schema, method links or archive product after quote issuance; old quote snapshots remain unchanged and readable; new calculations fail closed on incompatible schema/retired rule; Sprint 2 catalog tests all remain green.
- Required specification section 23 cases relevant to Sprint 3: prices at different circulation tiers, minimum amount/circulation behavior, tariff change after quote, unchanged quote/order snapshot contract, role permissions, cross-customer access, audit for sensitive/manual price changes, negative/duplicate/race scenarios replaced or extended by pricing tests, plus prior auth/catalog regressions.
- No-unwanted-recalculation contract test: serialized persisted quote snapshot provides all fields Sprint 4 needs; a helper/contract test asserts quote response and stored snapshot are canonical and unchanged after future-style catalog/rule updates.

### 9.5 Expected verification before Sprint 3 acceptance

- Full PostgreSQL test suite (existing 175 + new pricing tests) passes; `manage.py check` clean; `makemigrations --check --dry-run` clean; `pip check` clean; `compileall` clean; PostgreSQL migration verification from current dev state; OpenAPI schema generation/validation clean; production `check --deploy` with temporary check-only environment (no real secrets); live HTTP smoke test with temporary server and documented locmem cache caveat if Redis still unavailable.
- No Redis/Celery/Docker/Linux/Nginx/TLS/CI/load/backup/E2E verification will be claimed unless actually performed with available infrastructure; those remain tracked as unverified technical debt in the Sprint 3 report.

## 10. Proposed implementation phases and deliverables

Only after explicit owner approval of this plan:

1. **Foundation (authorized for Phase 1 — implemented and verified 2026-12-15; awaiting approval):** confirm owner decisions; add shared Decimal/money/unit helpers and tests; implement restricted DSL parser/AST/evaluator with security/unit tests; define input registry/schema normalization helpers.
2. **Data model and migrations (requires separate approval):** add `apps.pricing` models, constraints, indexes, PostgreSQL immutability/exclusion triggers/constraints, minimal `apps.audit` append-only model/service, read-only admin registrations; migration tests and constraint tests. No real pricing seed data is created.
3. **Domain services/selectors (requires separate approval):** rule draft/publish/retire, effective-version resolution, validation/calculation engine, component/tier/discount/surcharge evaluators, quote/request issuance, snapshot/hashing, acceptance, override/supersession, idempotency and transactional/concurrency behavior.
4. **API and permissions (requires separate approval):** staff config/quote/request/override endpoints, customer quote/request/accept endpoints, selectors/redaction, serializers, OpenAPI annotations, error mapping and throttles; no anonymous/estimate endpoints.
5. **Tests and hardening (requires separate approval):** unit, PostgreSQL integration, concurrency, security, snapshot/regression tests; full suite, static checks, OpenAPI, deploy check and live smoke; fix defects found and record honestly.
6. **Documentation and mandatory report (after authorized phases):** update `README.md` and `docs/architecture.md` for implemented Sprint 3 behavior (only after coding), write `docs/sprint-3-report.md` with scope, environment, files changed, data model/migrations, API/permission matrix, security findings, exact verification results, bugs fixed, limitations/technical debt, unverified infrastructure, open decisions, Git/process compliance and next step. Stop for owner acceptance.

No new external runtime dependency is planned for the parser/evaluator (standard-library Decimal/JSON/parser code); any dependency change, extension activation or scope expansion requires explicit owner approval. `.env.example` stays unchanged unless a real new environment setting is introduced and approved; no secrets go into docs or code.

## 11. Approved decisions and remaining configuration items

The owner decisions in the approval record at the top of this document are final for Sprint 3. No real operational pricing data is seeded. The following items remain owner-provided configuration or deferred policy decisions; none authorizes inventing business rules in code or seeds:

| # | Item | Current position | Needed before |
| --- | --- | --- | --- |
| 1 | Real product/service tariffs, component rates, formulas, minimums, base prices, waste percentages, design/prepress fees, machine/material rates, shipping components and discount/surcharge values | Engine supports configurable versioned rules; **no real tariff/formula/price/discount data is seeded**; tests use synthetic fixtures only. Operational values are entered/approved by the owner through staff APIs after implementation. | Production pricing use, after Sprint 3 APIs exist. |
| 2 | Service-code allow-list values and management | Approved constraint: service codes must come from an owner-approved allow-list. Actual codes and the approval/storage workflow are not invented in Sprint 3 Phase 1. | Before service-rule APIs/seed-like configuration are used. |
| 3 | Formula function whitelist | Approved restricted DSL baseline uses decimal literals, allowed variables, parentheses, unary `+`/`-` and binary `+`, `-`, `*`, `/`. Phase 1 implements the minimal set with no arbitrary function calls; adding named pure functions such as `min`/`max` requires explicit owner approval. | Before approving operational formulas that need functions. |
| 4 | Printing-house timezone and validity boundary nuances | Storage/effective windows are UTC `[effective_from, effective_to)` per owner decision. Printing-house timezone for display remains the existing configurable Django setting/open spec item; no local-time tariff math is assumed. | Presentation/scheduling requirements; not Phase 1. |
| 5 | Staff role-to-permission mapping, publisher/override assignees and override reason bounds | Override requires a separate permission, mandatory reason, expected snapshot hash, row lock, audit and superseding revision and cannot bypass minimum quantity/charge. Existing groups are not auto-assigned pricing permissions; exact reason length and second-person approval are not invented. | Before staff operational use of publish/override APIs. |
| 6 | Quote request/acceptance details and default validity duration | Authenticated customers can own/request/accept quotes per approved plan; staff workflows, staff-on-behalf acceptance and default validity durations must be explicitly configured rather than hard-coded. No anonymous/guest path exists. | Before quote API/workflow implementation in later phases. |
| 7 | Currency serialization identifier | Internal payable amounts are integer Toman and calculations follow approved Decimal/ROUND_HALF_UP policy. Exact API currency field string is fixed consistently before API implementation; no alternative currency or Rial conversion is assumed. | Before API serializers in a later phase. |
| 8 | PostgreSQL exclusion-constraint extension | Use exclusion constraints where feasible. If `btree_gist` or another extension is required, explicit owner approval is needed before Phase 2 migration; otherwise a documented constraint/trigger/lock fallback must be recorded as residual limitation. | Before Phase 2 migrations. |
| 9 | Individual customer discounts | Approved deferred (`CustomerDiscount` not built in Sprint 3); remaining technical debt. | Future CRM/owner request. |
| 10 | Carried-forward Sprint 2 admin/role debt | Pricing Django Admin will be read-only/disabled; restricting existing catalog admin and defining role mapping remain open carried debt. | Separate owner decision/tracking in Sprint 3 final report. |

## 12. Approval gate and report requirement

- Sprint 3 is **approved with conditions**, and only **Phase 1** is authorized. Phase 1 implements only the foundation modules and tests in Section 10 item 1; it creates no models, migrations, APIs, app registration or real pricing configuration.
- Phases 2–6 remain blocked until the project owner explicitly approves each next phase after reviewing the Phase 1 result and tests.
- No commit, push, tag, deployment, production change, paid external service or real provider activation is authorized. Existing Sprint 0–2 tests must remain intact and green.
- The mandatory full report after every Sprint remains in force. After all authorized Sprint 3 phases are complete, a complete `docs/sprint-3-report.md` must document scope, environment/dependencies, files changed, data model and PostgreSQL migration verification, APIs and permission matrix, security findings and controls, exact verification results, defects fixed, limitations/technical debt (including all carried-forward Sprint 2 debt and unverified infrastructure), open decisions, Git/process compliance and next step, followed by an explicit acceptance gate before Sprint 4.


