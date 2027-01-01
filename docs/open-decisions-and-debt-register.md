# Chapino Backend - Open Decisions and Debt Register

- **Date:** 2026-12-25
- **Status:** Consolidated register after Sprint 9 verification. Nothing in this
  document is approved automatically; every baseline below remains pending
  explicit project-owner confirmation or revision. Policy-dependent behavior
  stays fail-closed, unavailable or explicitly flagged until resolved.
- **Scope:** Owner decisions and technical debt introduced or carried from
  Sprint 4 through Sprint 9 (plus earlier-sprint items explicitly carried in
  those reports). Sprint 0-3 baseline decisions are recorded in
  `docs/sprint-0-report.md` through `docs/sprint-3-report.md` and remain in
  force.
- **Authoritative sources:** `docs/sprint-4-owner-decisions.md`,
  `docs/sprint-4-report.md`, `docs/sprint-5-owner-decisions.md`,
  `docs/sprint-5-report.md`, `docs/sprint-6-owner-decisions.md`,
  `docs/sprint-6-report.md`, `docs/sprint-7-owner-decisions.md`,
  `docs/sprint-7-report.md`, `docs/sprint-8-owner-decisions.md`,
  `docs/sprint-8-report.md`, `docs/sprint-9-owner-decisions.md`,
  `docs/sprint-9-plan.md`, `docs/sprint-9-security-review.md`,
  `docs/sprint-9-staging-readiness.md`, `docs/sprint-9-report.md` and Section 25
  of `Chapino_Backend_Full_Specification_v1.0.txt`.

## 1. Binding constraints that remain in force

1. No invented prices, tariffs, taxes, VAT, discounts, credit limits, SLA,
   shipping formulas, financial policies, role mappings or credentials.
2. Guest ordering disabled; integer Toman (`TOM`) only; no floating-point money
   arithmetic; immutable financial/history snapshots; no order-status mutation
   from payment/refund/notification side effects.
3. No real payment/refund/SMS/email/carrier transaction or simulation of one;
   providers and feature flags default to disabled/false and production/staging
   reject unsafe enabling.
4. Backend authorization and owner isolation; exact codenames; no automatic
   permission grants; private files outside public media; append-only audit.
5. PostgreSQL is the acceptance database (SQLite not accepted); all existing
   tests preserved (no deletion/skip/xfail/weakening).
6. No commit, push, tag, branch, stash, deployment, production/staging change,
   dependency upgrade, destructive database operation or deferred comprehensive
   Sprint 3/4 audit without explicit owner authorization.

## 2. Owner decisions pending confirmation or revision

### 2.1 Sprint 4 - Orders (OD-01..OD-14)

| ID | Topic | Implemented baseline | Required owner decision |
| --- | --- | --- | --- |
| OD-01 | Order state machine | Active statuses/transitions; reserved later statuses fail closed | Confirm or supply full transition matrix |
| OD-02 | Initial order status | `awaiting_payment` for all Sprint 4 creation paths | Confirm initial status per channel |
| OD-03 | Quote conversion | Accepted immutable quote only; ownership/integrity checks; conversion-time expiry; one use per order | Confirm conversion/expiry policy |
| OD-04 | Revisions | Staff-only metadata/priced revisions; expected revision + reason + audit/idempotency; customer re-approval policy deferred | Confirm revision permissions and customer re-approval rules |
| OD-05 | Cancellation | Pre-production request/withdraw/review; mandatory reasons; no self-approval; post-production fails closed | Confirm cancellation rules by stage |
| OD-06 | Production-stop/cost | Not implemented; fail-closed guard | Confirm post-start stop/cost recording policy |
| OD-07 | Contact/address snapshots | Contact snapshot always; delivery address required; pickup address optional; immutable snapshots | Confirm required snapshot fields |
| OD-08 | Order numbers | Server-generated `ORD-<32 uppercase UUID hex>` | Confirm numbering strategy |
| OD-09 | Permissions | Exact order codenames; no role-to-permission mapping | Assign codenames to operational roles/assignees |
| OD-10 | Notes | Staff notes policy baseline; internal-only | Confirm customer visibility/notes policy |
| OD-11 | Order throttles | Env-configurable order throttle scopes/settings | Confirm production rates/tuning |
| OD-12 | Schema/docs exposure | Public/unthrottled schema/docs baseline from Sprint 0-3 | Confirm public vs gated/throttled schema/docs |
| OD-13 | Production verification | Local PostgreSQL/threaded concurrency only | Confirm production/infrastructure verification requirements |
| OD-14 | Phase authorization | Continuous Sprint 4-9 authorization used | Confirm/revise future phase authorization model |

### 2.2 Sprint 5 - Files & Prepress (OD-S5-01..OD-S5-13)

| ID | Topic | Implemented baseline | Required owner decision |
| --- | --- | --- | --- |
| OD-S5-01 | Private storage | Local private filesystem under `PRIVATE_MEDIA_ROOT`; server-generated keys; storage abstraction | Approve storage backend (local/S3/MinIO) and multi-instance policy |
| OD-S5-02 | File limits/formats/TTLs | Provisional env-configurable limits (`FILES_*`), allow-list `pdf,png,jpeg,tiff`, TTLs | Confirm final limits, formats, chunk/session/grant TTLs |
| OD-S5-03 | Upload protocol | Resumable chunk PUT, server chunk sizing, completion verification, idempotent session creates | Confirm resumable protocol/overwrite policy |
| OD-S5-04 | Malware scanning | Not performed; explicitly reported `not_performed`; never claimed clean | Select scanner/quarantine policy and fail-closed behavior |
| OD-S5-05 | Download grants | Short-lived single-use token grant, hash-only storage, expiry by DB time | Confirm grant TTL/revocation policy |
| OD-S5-06 | Retention/archival/deletion | Deferred; no hard delete of finalized records | Define retention, archival, legal hold and deletion procedure |
| OD-S5-07 | Prepress checks/profiles | Baseline integrity/metadata checks; configurable profiles/checklists; unsupported checks `not_available` | Confirm profiles, thresholds and deep preflight tooling (bleed/resolution/color/font) |
| OD-S5-08 | Customer approval/revocation | Owner-only, bound to exact current version, revoked on new version | Confirm approval wording, warnings, offline/staff-on-behalf approval |
| OD-S5-09 | Permissions/admin | Exact codenames; read-only admin | Assign role mappings/assignees |
| OD-S5-10 | Throttles | Six cache-backed file/prepress throttle scopes | Confirm production cache topology and tuning |
| OD-S5-11 | Readiness guard | Fail closed requiring at least one approved file version | Decide file-less service exemption/configuration |
| OD-S5-12 | Idempotency/strict inputs | Mandatory `Idempotency-Key` on state-changing actions; strict serializers | Confirm whether future bulk/archive operations need replay contract |
| OD-S5-13 | Background processing | Celery file processing and cleanup tasks tested eagerly | Confirm live worker/beat topology, monitoring and cleanup schedule |

### 2.3 Sprint 6 - Production, Machines & Inventory (OD-S6-01..OD-S6-12)

| ID | Topic | Implemented baseline | Required owner decision |
| --- | --- | --- | --- |
| OD-S6-01 | Staff-only APIs | Staff-only endpoints under admin prefixes; read-only admin; no customer production endpoint | Decide customer-facing production/ETA visibility |
| OD-S6-02 | Readiness/order status | Production creation/start verifies prepress readiness, snapshots exact approved versions, re-verifies; never mutates `Order.status` | Decide order-status aggregation and payment/production gate |
| OD-S6-03 | Production/stage lifecycle | Job/stage statuses and transitions; mandatory pause reasons; completion requires all stages + QC; no cancel/stop workflow | Approve stop/cancel/post-start policy |
| OD-S6-04 | Machine assignment/scheduling | Machine readiness/capability/compatibility/downtime/authorized operators; one in-progress stage per machine; ETA estimate fails closed when durations missing | Provide real capacities/speeds/queue policy; decide multi-operator/multi-machine/ETA rules |
| OD-S6-05 | Inventory ledger | Append-only Decimal ledger with sequence/balance continuity; nonnegative balances; reservations separate; no negative stock | Decide negative-stock exceptions and reservation expiry |
| OD-S6-06 | Quantity/unit/lot | Finite positive Decimal quantities, free-text units, no unit conversion/valuation, optional lot tracking | Approve units, precision/rounding, conversions, valuation/costing and lot/expiry handling |
| OD-S6-07 | Machine setup/maintenance | Configurable setup records; maintenance/downtime overlap rules fail closed as implemented | Provide machine inventory/specs/maintenance intervals; confirm downtime overlap |
| OD-S6-08 | Outsourcing/actual cost | Free-text outsourcing and staff-entered actual cost | Define supplier integration, cost categories, auto-completion and approval limits |
| OD-S6-09 | Permissions/admin | Exact codenames; read-only admin | Assign codenames/operational roles/assignees |
| OD-S6-10 | Throttles | 12 production/machine/inventory throttle scopes | Confirm cache topology and rates |
| OD-S6-11 | Idempotency | Mandatory keys on state-changing actions | Decide future bulk/import replay needs |
| OD-S6-12 | Background/unverified infrastructure | Synchronous writes; eager tasks in tests | Confirm topology, monitoring, scheduled ETA/reporting tasks |

### 2.4 Sprint 7 - Purchasing, Finance & Delivery (OD-S7-01..OD-S7-14)

| ID | Topic | Implemented baseline | Required owner decision |
| --- | --- | --- | --- |
| OD-S7-01 | Staff-only boundary | Staff-only finance/delivery APIs; no customer finance/delivery endpoints in Sprint 7 (partly resolved by OD-S8-11 customer reports) | Confirm customer visibility of finance/delivery details |
| OD-S7-02 | Payment gateway | Fail-closed `DisabledPaymentGateway`; production rejects non-disabled gateway; no card data stored | Approve gateway/provider, credentials, callback/reconciliation, currency conversion and callback security |
| OD-S7-03 | Payments/deposits/installments | Manual confirmed cash/card-reader/bank-transfer payment records with bounded allocations; no deposit/installment policy; no online success simulation | Approve deposit/installment/credit rules, order states eligible for payment and correction/void workflow |
| OD-S7-04 | Refunds | Manual refunds only against confirmed payments, bounded by refundable remainder, mandatory reason; online refund fails closed; no order status mutation | Approve refund/cancellation policy, approvers, methods, provider contract and order/reporting interaction |
| OD-S7-05 | Invoices/receivables | Immutable invoice/items snapshot from current order revision; receivables; no legal/tax invoice fields | Approve official invoice numbering/legal fields, e-invoicing, correction/void/credit notes |
| OD-S7-06 | Expenses/credit ledger/cash | Manual expenses, credit ledger entries, derived cash balances, supplier payables; principal from ledger; report endpoints deferred to Sprint 8 | Approve corporate credit rules/limits, expense categories/approval limits and report definitions |
| OD-S7-07 | Supplier master | Configured suppliers/contacts/product links; no seed data | Define supplier master ownership, duplicate handling, product/price validity rules |
| OD-S7-08 | Inquiries/POs/receipts | Inquiries, POs, goods receipts with exact cumulative accepted quantity/no over-receipt; rejected-only receipt does not advance PO | Confirm fractional-price rounding, over-receipt tolerance, purchase returns/credit notes, service-line receipts |
| OD-S7-09 | Supplier invoices/payables/payments | Supplier invoices/payables and manual payments recorded | Decide PO/invoice match requirement, prepayment/deposit, tax/deduction handling, supplier credit terms |
| OD-S7-10 | Supplier performance | Recorded supplier performance/sourcing comparison | Approve comparison formula/cost allocation basis and outsourcing link policy |
| OD-S7-11 | Shipping methods/providers/rates | Configured shipping providers/methods with explicit cost/rate snapshot; no invented rates or formulas | Approve shipping providers/methods/rates, multi-destination policy, cost formula/rules |
| OD-S7-12 | Shipment lifecycle | Staff-only dispatch/transit/fail/confirm with production/QC dispatch guard and immutable confirmation; free-text tracking | Approve carrier integration/tracking, notification policy, proof-of-delivery, pickup vs delivered workflow, failed-delivery policy |
| OD-S7-13 | Permissions/throttles/idempotency | Exact codenames, 12 throttle scopes, mandatory idempotency, read-only admin | Assign role mappings/assignees; tune rates; confirm cache topology |
| OD-S7-14 | Background/infrastructure | Synchronous transactional writes; eager tests | Confirm production topology, monitoring and scheduled reconciliation/cleanup/reporting jobs |

### 2.5 Sprint 8 - CRM, Support, Notifications, Reports & Audit (OD-S8-01..OD-S8-12)

| ID | Topic | Implemented baseline | Required owner decision |
| --- | --- | --- | --- |
| OD-S8-01 | CRM visibility | Customers read/update own profile, addresses, contacts and read own organization memberships; staff need model permissions; legal IDs restricted to owner or `customers.view_customer`; audit/activity recorded | Confirm field-level visibility matrix per staff role; customer self-management scope |
| OD-S8-02 | Organizations/roles | Seeded roles (`owner`, `orderer`, `approver`); last active owner invariant; roles grant no Django permissions/order/payment/credit/data authority | Decide whether org roles authorize order placement/approval, payment/credit, ticket sharing, order visibility, data sharing and ownership transfer |
| OD-S8-03 | Customer discounts | Stored/audited/deactivation-only `CustomerDiscount` (percentage or fixed Toman, validity, active); **not** applied by pricing engine or orders | Approve mapping to pricing rules, stacking/priority, approval workflow, rounding/floor/cap and customer visibility |
| OD-S8-04 | Customer credit | `CustomerCreditAccount` fail-closed (`CUSTOMER_CREDIT_ENABLED=false`, production rejects enabling); create endpoint returns 503 `credit_unavailable` | Decide whether credit exists, approval workflow, ceilings, settlement/aging, order eligibility, reconciliation and accounting |
| OD-S8-05 | Notification channels/providers | In-app default enabled; seeded active internal in-app provider + disabled email/SMS providers; `NOTIFICATIONS_EMAIL_ENABLED`/`NOTIFICATIONS_SMS_ENABLED` false and production-rejected; no credentials | Approve SMS/email providers, sender identities, credentials, contracts, enabling, retry/escalation, bounce/complaint handling and retention |
| OD-S8-06 | Notification events/templates/retries | 13-event catalog; strict scalar templates and sensitive-key rejection; preferences; idempotent dispatch; bounded attempts/backoff; Celery retry task and permissioned manual retry; failure never rolls back source transaction | Approve template wording, sender identities, quiet hours, opt-out rules, retry limits/backoff and retention |
| OD-S8-07 | Support | Ownership-scoped tickets/conversations/messages; private attachments; permission-gated private conversations with `DataAccessLog`; append-only moderation events; no SLA/retention/malware scanner | Approve categories/priorities/SLA, staff access roles, attachment limits/retention, moderation appeal, data retention/legal hold, organization ticket sharing |
| OD-S8-08 | Reports definitions/access | 14 management reports with per-report domain permission; customer six own reports; integer Toman; default 30-day/max 366-day range; overdue unavailable; profitability flags incomplete cost data | Approve KPI definitions (revenue recognition, cost components, gross profit, overdue/SLA, period close/timezones, role access, large-report limits) |
| OD-S8-09 | Report exports | CSV via Celery to private storage; requester-only audited download; XLSX/PDF fail closed `export_format_unavailable`; no retention/cleanup | Approve required formats/templates, XLSX/PDF dependencies, retention/cleanup and sharing permissions |
| OD-S8-10 | Audit/security logs | Append-only `AuditLog`/`SecurityEvent`/`DataAccessLog`; payload sanitizer; read-only permissioned query APIs; no retention/archival/SIEM | Approve retention/archival, per-role access, IP/user-agent privacy policy, external log shipping and legal hold |
| OD-S8-11 | Customer visibility | Customer report endpoints expose own order/payment/invoice/quote/file metadata/delivery fields; exclude internal costs, notes, provider errors, other customers, storage keys | Confirm exact customer-visible field set (including tracking codes/address snapshots) |
| OD-S8-12 | Security/infrastructure boundaries | Permissions, validation, private files, throttles, OpenAPI, audit/access logs; production fail-closed flags; Sprint 9 covers E2E/load/backup/security/staging | Decide production topology, staging, backup acceptance, dependency scanning/patch policy, monitoring/SIEM |

### 2.6 Sprint 9 - Integration, Verification & Staging Readiness (OD-S9-01..OD-S9-08)

| ID | Topic | Implemented baseline | Required owner decision |
| --- | --- | --- | --- |
| OD-S9-01 | Panel connectivity/E2E scope | No frontend repository; four API E2E tests over full Django stack and OpenAPI panel contract test; synthetic fixtures; mock SMS only in tests | Select frontend technology/scope/repository strategy, browser E2E tooling/environments, any additional panel workflow contracts |
| OD-S9-02 | Staging settings/prerequisites | Fail-closed `config.settings.staging` (57 tests): explicit hosts/origins/DB/private media/Redis/Celery, disabled providers/flags, secure cookies/SSL/HSTS sanity; `.env.staging.example` placeholders only | Provide real staging domain/hosts, DNS/TLS, proxy/topology, hosting/sizing for PostgreSQL/Redis/Celery, persistent private volume, secrets management, data policy, deployment/release owner |
| OD-S9-03 | Load testing scope | Bounded read-only `scripts/load_test.py`; local smoke 60 GET requests/4 concurrency/3 public paths, all 200, 0 errors, ~19.88 req/s; no Redis/Celery used locally | Define traffic/concurrency profile, staging target/window, SLOs, auth load-test credentials, monitoring and whether soak/capacity testing is required |
| OD-S9-04 | Backup/restore drill/backup policy | Disposable drill tool with strict DB-name guards, confirm flag, libpq-only password/redaction, temp dump removal, target drop default; real local drill passed on PostgreSQL 17.12 (156 tables/912 rows, 72 migration rows verified), both drill DBs removed | Define production backup frequency/retention, encryption/key custody, offsite/secondary copies, PITR/WAL archiving, RPO/RTO, drill schedule/operators, production DB drill eligibility |
| OD-S9-05 | Dependency scanning/upgrade policy | Read-only OSV querybatch for 47 pinned lock packages: 0 vulnerable; `pip list --outdated`: 10 newer releases listed; no upgrades; `pip-audit`/`safety` not installed | Approve upgrade cadence/approval policy, CI scanning/SBOM/automated updates, major upgrade evaluation (e.g. Django 5.2 LTS→6.x), patch SLAs, scanning-tool installation |
| OD-S9-06 | Security review acceptance | Local code/config/script/dependency review; findings/residual risks recorded (no malware scanner, superuser/admin bypass, cooperative locks, unverified Redis/Celery, no external test, no retention/SIEM, point-in-time dependency snapshot, unprovisioned env, local-only load, proxy IP limits, local-only storage) | Accept residual risks for staging/pre-production; approve external penetration test/SAST/DAST/WAF/secret scanning, malware strategy, monitoring/SIEM and production security sign-off criteria |
| OD-S9-07 | Staging/production deployment gate | No staging/production deployment, provisioning, DNS/TLS, monitoring, migrations or commit/push; readiness documented | Authorize staging deployment and its infra/operations owner; after staging verification and blocking decisions, make a separate explicit production deployment decision |
| OD-S9-08 | Scope stop/deferred audit | Work stops after Sprint 9; deferred comprehensive Sprint 3/4 audit not started | Accept Sprint 8-9 deliverables; authorize follow-up revisions, deferred comprehensive audit and resolution/revision of each open decision in this register |

## 3. Consolidated technical debt register (carried and Sprint 8-9)

Severity is an engineering assessment for planning; the owner decides
acceptance. Every "fail-closed" item means the unimplemented policy is not
silently approximated.

### 3.1 Policy-dependent / fail-closed capability debt

| Theme | Source IDs | Status / mitigation |
| --- | --- | --- |
| Customer discounts not applied to pricing/quotes/orders | S8-D01, OD-S8-03 | CRM records only; pricing engine uses versioned rules; immutable snapshots untouched |
| Customer credit fail-closed | S8-D02, S7-D02, OD-S8-04 | `CUSTOMER_CREDIT_ENABLED=false`; production rejects enabling; create endpoint returns `503 credit_unavailable` |
| Payment gateway/online refunds absent | S7-D01, S7-D02, S4-D14, OD-S7-02/03/04 | `DisabledPaymentGateway`; production rejects non-disabled; manual confirmed payments/manual refunds only; no order-status mutation |
| Tax/VAT/legal invoice policy absent | S7-D03, S4-D14 | No tax/VAT fields/rates invented; immutable invoice snapshots only |
| Deposits/installments/credit terms/supplier prepayment policy absent | S7-D02, OD-S7-03/09 | Manual bounded allocations/payments only |
| Purchase returns/over-receipt tolerance/price rounding absent | S7-D04, OD-S7-08 | No over-receipt; exact whole-Toman line totals; owner rules required |
| Shipping rates/formulas/carrier integration/tracking callbacks absent | S7-D05, S7-D11/12 | Configured methods/rates with explicit snapshot; free-text tracking; production/QC dispatch guard |
| Machine capacities/material data/units/thresholds unseeded; no ETA optimizer | S6-D01, S6-D04, S6-D06, OD-S6-04/06/07 | All owner-provided via setup APIs; ETA estimate returns unavailable when data missing |
| Production stop/cancel/cost workflow post-start absent | S4-D05, S4-D15, S6-D02, OD-06, OD-S6-03 | Fail-closed/reserved; no post-production cancellation path |
| Inventory valuation/costing, auto-reorder, reservation expiry absent | S6-D04, S6-D05, OD-S6-05/06 | Free-text units, no valuation; manual release only |
| Real SMS/email providers, sender/retention/quiet-hours/bounce policy absent | S8-D03, S8-D04, OD-S8-05/06 | In-app works; email/SMS flags false and production-rejected; providers disabled/dummy |
| Notification retry task runs only in eager tests locally | S8-D04, S5-D11, S6-D08 | Bounded retries/due-retry task implemented; live worker/beat verification and retention pending |
| Support SLA/categories/moderation appeal/organization sharing/retention absent | S8-D05, OD-S8-07 | Ownership scoping, private attachments, access logs, append-only moderation only |
| Report KPI/overdue/cost allocation definitions and XLSX/PDF exports absent | S8-D06, OD-S8-08/09 | Explicit unavailable/incomplete flags; CSV-only; requester-only audited download |
| Organization roles grant no authority/data sharing | S8-D08, OD-S8-02 | Seeded labels only; last-owner invariant; no permission amplification |
| Audit/SecurityEvent/DataAccessLog retention, archival, SIEM, legal hold absent | S8-D07, OD-S8-10 | Append-only triggers + sanitizer + permissioned read APIs; no deletion |

### 3.2 Authorization, visibility and administration debt

| Theme | Source IDs | Status / mitigation |
| --- | --- | --- |
| Staff role-to-permission mapping and operational assignees undefined | S4 OD-09, S5-D09, S6-D13, S7-D10, S8-D09 | Exact codenames exist; no automatic grants; owner must assign roles |
| Read-only admin still permits superuser ORM writes; PostgreSQL superuser can bypass triggers | S4-D07, S5-D12, S6-D09, S7-D11, S8-D07, S9-SR-02 | Admin registrations read-only; append-only triggers/constraints; superuser custody is infrastructure policy |
| Legal-identifier/contact/customer-history field visibility matrix per role undefined | S8-D01, S8-D09, OD-S8-01/11 | Current baseline: legal IDs only to owner or `customers.view_customer`; excluded from org self-service/reports/support |
| Customer visibility of finance/delivery fields (tracking/address snapshots) unconfirmed | OD-S7-01, OD-S8-11 | Own-data customer reports with documented field set; no mutation |
| Public/unthrottled schema/docs endpoints | S4-D11, OD-12 | Existing convention; owner decision to gate/throttle |

### 3.3 Data integrity and concurrency debt

| Theme | Source IDs | Status / mitigation |
| --- | --- | --- |
| Cooperative service-path advisory/row locks; no `btree_gist` or exclusion extension | S4-D06, S5-D13, S6-D10, S7-D11, S8, S9-SR-03 | Threaded PostgreSQL concurrency tests cover key invariants; triggers/unique/check constraints backstop; extension adoption is owner decision |
| Order state machine not enforced for every transition at DB level | S4-D02 | Service state machine + enum/check constraints + history triggers; direct-write gap documented |
| Proxy-aware client IP handling for throttles not implemented | S9-SR-10 | IP-based OTP/callback throttles use `REMOTE_ADDR`; deployment must configure trusted reverse proxy; owner decision if proxy-aware middleware is needed |

### 3.4 Infrastructure, verification and operational debt

| Theme | Source IDs | Status / mitigation |
| --- | --- | --- |
| Shared Redis cache throttle guarantees and live Celery worker/beat unverified locally | S4-D08, S5-D10/D11, S6-D07/D08, S7-D07, S8-D11, S9-SR-04 | Cache is defense-in-depth; PostgreSQL constraints are correctness authority; staging settings require Redis + `HEALTH_CHECK_CACHE=true` + non-eager Celery + Beat schedule |
| Bundle: Docker/Linux/Nginx/TLS, CI, live load, backup/restore, browser E2E and authenticated production HTTP flows unverified in real infrastructure | S4-D10/D13, S5-D16, S6-D12, S7-D09, S8-D11, S9-SR-05/07/08/09 | Sprint 9 adds local API E2E, bounded local load smoke, disposable PostgreSQL drill and check-only production settings check; real staging/production infrastructure requires owner deployment approval |
| Private local storage only; no S3/MinIO/shared-storage verification | S5-D02, S8, S9-SR-12 | Storage abstraction + explicit private root; staging requires absolute persistent private path outside public media; multi-instance consistency unverified |
| No malware scanner/quarantine | S5-D01, S8-D05, S9-SR-01 | Scan explicitly not performed; magic-byte sniffing + allow-list + size bounds + private storage + access logging; never claimed clean; scanner selection pending |
| Retention/archival/deletion for files, notices, reports, audit absent | S5-D05, S8-D05/D06/D07 | No hard delete/purge; append-only/immutable records; owner policy required |
| Real operational data unseeded (tariffs, machines, materials, units, suppliers, shipping setups, cash accounts, staff role mappings) | S4-D09, S6-D01, S7-D06 | Intentionally empty; setup APIs ready; owner must provide approved data |
| Development database migrations not applied for Sprints 3-8 | S4-D16, S5-D15, S6-D11, S7-D08, S8-D10 | Development DB intentionally untouched; migration/deployment requires explicit approval; test DB `test_chapino` used for acceptance |
| Dependency upgrade cadence/tooling undefined; 10 outdated packages; `pip-audit`/`safety` absent | S9-SR-07, OD-S9-05 | OSV snapshot: 0 vulnerable among 47 pinned packages; no upgrade/install performed; owner approval required |
| No frontend application or browser UI E2E | S8-D12, S9-SR-05, OD-S9-01 | API E2E + OpenAPI panel contract verified; frontend/browser tooling selection is an owner decision |
| Deferred comprehensive Sprint 3/4 audit (and Sprint 3 carried debt) | S4-D10, OD-S9-08 | Deferred until all sprints complete and explicit owner authorization; not started during Sprint 9 |
| Security review external validation absent (pentest/SAST/DAST/WAF/secret scan/malware scan/certification) | S9-SR-05 | Local code/config/dependency review only; findings and acceptance pending OD-S9-06 |

## 4. Release gate checklist (not yet satisfied / not authorized)

- [ ] Explicit owner acceptance of Sprint 4-9 baseline decisions or documented
      revisions (Sections 2.1-2.6).
- [ ] Frontend/browser E2E scope decided if customer/management UI is required
      (OD-S9-01).
- [ ] Real staging hosts/domain/DNS/TLS/proxy/secrets/Redis/Celery/persistent
      private media provisioned and verified (OD-S9-02/07).
- [ ] Staging load/capacity verification and SLOs approved (OD-S9-03).
- [ ] Backup/restore production policy (encryption, offsite, PITR, RPO/RTO,
      drill cadence, operators) approved and tested in real infrastructure
      (OD-S9-04).
- [ ] Dependency upgrade/scanning policy and any approved upgrades applied and
      re-verified (OD-S9-05).
- [ ] Security residual risks accepted; any required external testing/tooling
      completed (OD-S9-06).
- [ ] Blocking policy decisions resolved or explicitly accepted as fail-closed
      scope for launch (Sections 2 and 3).
- [ ] Separate explicit production deployment decision (OD-S9-07) and, when
      desired, authorization of the deferred comprehensive Sprint 3/4 audit
      (OD-S9-08).
- [ ] Operational monitoring/alerting/SIEM, runbooks, incident response and
      support/SLA plan approved (OD-S8-05/07/10, OD-S9-06).
- [ ] Real master/operational data and staff role-to-permission assignments
      approved (S4/S5/S6/S7 decision tables).
- [ ] Legal/accounting review of invoices, tax/VAT, retention and privacy
      obligations (OD-S7-05, OD-S8-07/10, OD-S9-06).

Until these gates are satisfied and explicitly authorized, no deployment or
production change may occur and all policy-dependent behavior remains
fail-closed.
