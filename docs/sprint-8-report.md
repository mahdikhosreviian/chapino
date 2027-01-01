# Chapino Backend - Sprint 8 (CRM, Support, Notifications, Reports & Audit) Final Report

- **Date:** 2026-12-25
- **Status:** Implemented, tested and locally verified. Awaiting explicit
  project-owner acceptance. No commit, push, tag, branch, deployment or
  production change was performed.
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt`
  Section 24 (Sprint 8), Section 5 (customers/CRM), Section 17 (notifications),
  Section 18 (support), Section 19 (reports), Section 20 (audit/security),
  Section 21 (API), Section 22 (background processing), Section 23 (tests) and
  Section 25 (open policies), read with `docs/sprint-8-plan.md` and
  `docs/sprint-8-owner-decisions.md`.
- **Scope:** extend `apps.customers` (CRM contacts, tags, internal notes,
  discounts, activities, organizations/members/roles and fail-closed customer
  credit), extend `apps.notifications` (templates, providers, preferences,
  notifications, deliveries, Celery dispatch/retry and event hooks), add
  `apps.support` (tickets, messages, private attachments, conversations and
  moderation), add `apps.reports` (customer and management reports, permission
  matrix, asynchronous CSV export and fail-closed XLSX/PDF) and extend
  `apps.audit` (`SecurityEvent`, `DataAccessLog`, query APIs and security-event
  hooks). Staff and customer APIs, exact permissions, throttling, audit,
  PostgreSQL triggers/constraints, tests and documentation were added.
- **Process:** Synthetic fixtures only. No real business data, SMS/email/payment
  provider credentials, gateway/SMS transaction, new third-party dependency,
  PostgreSQL extension or production access was introduced. No existing test was
  deleted, skipped, xfailed or weakened. SQLite was not used for acceptance.

## 1. Scope delivered

| Area | Deliverable | Status |
| --- | --- | --- |
| CRM / organizations | 9 new `customers` models: contacts, tags, staff notes, customer discounts, append-only activity, organizations, seeded roles, memberships and credit account; customer self-service contacts/read-only organization memberships; staff CRM APIs | Implemented |
| Notifications | 5 models: providers, templates, preferences, notifications, deliveries; seeded internal/disabled providers; 13-event catalog; strict scalar templates; Celery dispatch/retry, due-retry Beat task, manual retry API | Implemented |
| Support | New `apps.support`: 7 models for tickets, messages, private attachments, conversations/participants/messages and append-only moderation events; customer/staff APIs, moderation, private access logging | Implemented |
| Reports | New `apps.reports`: 14 management report definitions with per-report domain permissions, 6 customer self-report endpoints, permission-gated catalog/detail, CSV export jobs with Celery generation, XLSX/PDF fail-closed | Implemented |
| Audit | 2 new append-only models (`SecurityEvent`, `DataAccessLog`), 4 new PostgreSQL append-only triggers in total, read-only audit query APIs, auth/OTP/admin/security hooks and data-access hooks across files, support, reports and private conversations | Implemented |
| API / security | 75 paths / 117 operations across the Sprint 8 prefixes, exact permissions, 15 throttle scopes, strict serializers, structured errors, OpenAPI overrides, read-only admin and PostgreSQL backstops | Implemented |
| Verification | 144 new Sprint 8 tests across 10 files; full PostgreSQL suite 898 passed; migration/trigger integrity, true concurrency, permission boundaries, OpenAPI, rate limits and hooks verified | Implemented |
| Documentation | `docs/sprint-8-plan.md`, `docs/sprint-8-owner-decisions.md`, this report, `README.md`, `docs/architecture.md`, `.env.example` | Implemented |

The OD-S8-01..OD-S8-12 recommendations in
`docs/sprint-8-owner-decisions.md` are implemented as the baseline pending
explicit owner confirmation or revision. Policy-dependent behavior fails closed.

## 2. Files created or changed

### 2.1 Production code

- `apps/customers/`: `models.py`, `constants.py`, `errors.py`, `selectors.py`,
  `services.py`, `admin.py`, `migrations/0003_crm_organizations.py`,
  `migrations/0004_seed_organization_roles.py`,
  `migrations/0005_customer_triggers.py`, `api/{exceptions,serializers,views,urls,group_urls}.py`
  and new `api/organization_urls.py`.
- `apps/notifications/`: `models.py`, `constants.py`, `errors.py`,
  `selectors.py`, `services.py`, `tasks.py`, `admin.py`,
  `migrations/0001_initial.py`, `migrations/0002_seed_notifications.py`,
  `api/{exceptions,serializers,views,urls}.py`.
- `apps/support/` (new): `models.py`, `constants.py`, `errors.py`,
  `selectors.py`, `services.py`, `admin.py`, `apps.py`, `__init__.py`,
  `migrations/0001_initial.py`, `migrations/0002_support_triggers.py`,
  `api/{__init__,exceptions,serializers,views,urls}.py`.
- `apps/reports/` (new): `models.py`, `constants.py`, `errors.py`,
  `selectors.py`, `services.py`, `tasks.py`, `admin.py`, `apps.py`,
  `__init__.py`, `migrations/0001_initial.py`,
  `api/{__init__,exceptions,serializers,views,urls}.py`.
- `apps/audit/`: `models.py`, `errors.py`, `services.py`, `admin.py`,
  `migrations/0003_securityevent_dataaccesslog.py`,
  `migrations/0004_audit_triggers.py`,
  `api/{__init__,exceptions,permissions,selectors,serializers,views,urls}.py`.
- `apps/accounts/`: `api/views.py` and `admin.py` security-event/audit hooks.
- Existing domain services were wired with safe notification hooks and/or
  data-access/security hooks where required (accounts/auth, orders, files,
  prepress, production, finance, delivery, customers and support paths); no
  existing financial snapshot or order lifecycle rule was changed.
- `config/settings/base.py`: Sprint 8 feature flags, notification/report/support
  settings, 15 throttle defaults, Celery Beat due-retry schedule, OpenAPI enum
  overrides; `config/settings/production.py`: fail-closed rejections for
  customer credit and email/SMS notification enabling; `config/api_urls.py`:
  mounts for `/organizations/`, `/notifications/`, `/support/`, `/reports/` and
  `/admin/` audit routes.
- `apps/common/api/exceptions.py`: shared mapping for Sprint 8 typed errors.
- `.env.example`: Sprint 8 feature flags, retry/report/support settings and 15
  throttle env placeholders.

### 2.2 Tests (new)

- `tests/test_sprint8_audit.py` (31 tests)
- `tests/test_sprint8_customers.py` (32 tests)
- `tests/test_sprint8_concurrency.py` (15 tests)
- `tests/test_sprint8_hooks.py` (8 tests)
- `tests/test_sprint8_migrations.py` (6 tests)
- `tests/test_sprint8_notifications.py` (25 tests)
- `tests/test_sprint8_openapi.py` (2 tests)
- `tests/test_sprint8_rate_limit.py` (6 tests)
- `tests/test_sprint8_reports.py` (8 tests)
- `tests/test_sprint8_support.py` (11 tests)
- `tests/sprint8_helpers.py` (synthetic fixture helpers)

No existing test was removed, skipped, xfailed or weakened. The Sprint 0-7
baseline of 754 tests remained part of the full regression.

### 2.3 Documentation

- `docs/sprint-8-plan.md`
- `docs/sprint-8-owner-decisions.md` (including appended verification status)
- `docs/sprint-8-report.md` (this file)
- `README.md`, `docs/architecture.md` and `.env.example` updated for Sprint 8.

## 3. Data model, migrations and database integrity

Sprint 8 adds **24 models** and **10 reversible migrations** (5 migration
leaves across 5 apps):

| App | New models | Migration leaves | New append-only triggers |
| --- | --- | --- | --- |
| Customers | 9: `CustomerContact`, `CustomerTag`, `CustomerNote`, `CustomerDiscount`, `CustomerActivity`, `Organization`, `OrganizationRole`, `OrganizationMember`, `CustomerCreditAccount` | `customers.0003_crm_organizations`, `customers.0004_seed_organization_roles`, `customers.0005_customer_triggers` | 1 (`customers_customeractivity_append_only_trg`) |
| Notifications | 5: `NotificationProvider`, `NotificationTemplate`, `NotificationPreference`, `Notification`, `NotificationDelivery` | `notifications.0001_initial`, `notifications.0002_seed_notifications` | 0 |
| Support | 7: `SupportTicket`, `TicketMessage`, `TicketAttachment`, `Conversation`, `ConversationParticipant`, `ConversationMessage`, `ModerationEvent` | `support.0001_initial`, `support.0002_support_triggers` | 1 (`support_moderationevent_append_only_trg`) |
| Reports | 1: `ReportExportJob` | `reports.0001_initial` | 0 |
| Audit | 2 new: `SecurityEvent`, `DataAccessLog` (existing `AuditLog` unchanged) | `audit.0003_securityevent_dataaccesslog`, `audit.0004_audit_triggers` | 2 (`audit_securityevent_append_only_trg`, `audit_dataaccesslog_append_only_trg`) |

Seed migrations insert only catalogs: organization roles (`owner`, `orderer`,
`approver`) and notification providers (`internal` active default in-app,
`email_default` disabled, `sms_default` disabled). No operational templates,
discounts, credit limits, notifications or business data are seeded.

Key database/service invariants:

- `CustomerActivity`, `ModerationEvent`, `SecurityEvent` and `DataAccessLog`
  reject `UPDATE`/`DELETE` through PostgreSQL triggers and have READ-ONLY admin
  registrations. `AuditLog` keeps its existing append-only trigger.
- `CustomerActivity` is append-only; staff note creation/update, organization
  and role changes, contact and discount changes record audit snapshots and
  activity where applicable. `CustomerDiscount` cannot be deleted through the
  API; it is deactivated via `is_active` and audited before/after.
- `CustomerContact` enforces a single primary contact per customer under a
  customer lock (plus partial unique database constraint); tags are normalized
  and unique per customer.
- `OrganizationRole` is a seeded catalog; `OrganizationMember` is unique per
  organization+customer and requires an active `owner` to remain under an
  organization lock (last-owner demotion/removal fails with a conflict).
- `CustomerCreditAccount` is one-to-one with customer, uses integer Toman and
  enforces non-negative/bounded limits; creation fails closed with
  `credit_unavailable` (HTTP 503) until an approved policy enables it.
- Notification providers enforce one default per channel (partial unique),
  channel/kind choices and code/name constraints; templates are unique per
  event+channel with code/body/placeholder validation. Notifications are unique
  per recipient+idempotency key; deliveries are unique per
  notification+channel and constrained on channel/status/attempt bounds.
- Support tickets and conversations use `TKT-` / `CNV-` numbers, stored status,
  priority/category choices and controlled status transitions. Messages enforce
  non-blank bounded bodies; attachments enforce format/size/storage-key/checksum
  constraints and private storage under `support/attachments/`; moderation
  events store target, action, reason and actor metadata with append-only
  protection.
- `ReportExportJob` enforces unique requester+idempotency key, format/status
  choices, bounded parameters and safe storage-key/checksum constraints.
- All migrations were tested for apply, rollback to zero and reapply on
  PostgreSQL 17.12, including seed recreation, four new triggers and direct-row
  constraint backstops.

## 4. Services and business behavior

All Sprint 8 write paths use transactional services, row/advisory locks,
strict validation and same-transaction audit where sensitive. No service
simulates an external provider or invents pricing/credit/discount policy.

### 4.1 CRM and organizations

- Customers can read/patch their own profile and CRUD their own addresses and
  contacts (`/customers/me/...`), and read their own organization memberships;
  legal identifiers (`national_id`, `economic_code`) remain visible to the
  owning customer or staff with `customers.view_customer` and are excluded from
  organization self-service, reports and support serializers.
- Staff CRM APIs support profile/group updates, contacts, tags, internal notes,
  discounts (create/list/detail/update, no delete) and append-only activities.
  Group/profile and discount changes require audit with before/after snapshots;
  customer group/profile changes are permission-gated and owner scoped for
  customers.
- `CustomerDiscount` records are stored only as CRM facts; they are **not**
  applied by the pricing engine, quote calculation or order creation until the
  owner approves mapping/stacking/rounding policy.
- Organizations and memberships are staff-managed with explicit permissions;
  organization roles are labels/setup records only and grant no Django
  permissions, order approval, payment authority, credit or customer-data
  access in Sprint 8.

### 4.2 Notifications

- Event catalog: `order_registered`, `quote_sent`, `payment_succeeded`,
  `payment_failed`, `file_revision_requested`, `file_approved`,
  `production_started`, `ready_for_delivery`, `shipment_dispatched`,
  `delivery_confirmed`, `support_request`, `payment_reminder`,
  `approval_reminder`.
- Templates use strict `{{ name }}` scalar placeholders with per-event
  allow-lists; sensitive key names (password/token/secret/card/OTP/national/
  economic/phone/address/email) are rejected when saving and rendering.
  Templates are staff CRUD with exact permissions, validation and audit.
- Preferences resolve per user/channel/event with channel default fallback:
  in-app enabled by default, email/SMS disabled by default. Customer inbox
  endpoints are owner-scoped; staff delivery/provider/template endpoints are
  permission-gated.
- Dispatch is idempotent by recipient + idempotency key with canonical payload
  hash conflict detection; one delivery row exists per notification+channel.
  Delivery rows are created in the caller transaction; Celery sends them.
  Disabled/unavailable providers record failed status/error without real
  messages. Bounded attempts (default 3), configurable backoff (default 300s),
  due-retry limit (default 100) and a Beat schedule every 60 seconds for
  `retry_due_notification_deliveries` are implemented; manual retry requires
  `notifications.retry_notificationdelivery`.
- Notification/event hooks are wrapped safely: a notification or template
  failure never rolls back the originating business transaction and logs avoid
  sensitive bodies/recipients. `NOTIFICATIONS_EMAIL_ENABLED` and
  `NOTIFICATIONS_SMS_ENABLED` default false and production rejects enabling
  them; no real email or SMS provider is integrated.

### 4.3 Support

- Customers create/read their own tickets (`TKT-<32hex>`) and conversations
  (`CNV-<32hex>`), add messages, upload private attachments and report content;
  all queries are ownership-scoped and cross-owner/missing IDs return generic
  404s.
- Staff ticket/conversation APIs require explicit model/custom permissions.
  Private conversation access requires both `support.view_conversation` and
  `support.access_private_conversation`; staff ticket, conversation and
  attachment access is recorded in `DataAccessLog`.
- Attachments reuse the private storage root and existing helper protections
  (server-generated key under `support/attachments/`, size/format sniffing
  allow-list `pdf,png,jpeg,tiff`, default 104,857,600-byte limit, checksum and
  authenticated download with `nosniff`/`no-store`); no public URL exists and
  no malware scanner is claimed.
- Moderation events are append-only; reporting and moderation actions require a
  reason, update target visibility state atomically under locks, and are
  audited. Hidden/removed moderated content and internal staff notes are
  invisible to customers. No automatic content deletion or retention purge is
  implemented.

### 4.4 Reports

- Customer report endpoints (`/reports/customer/{orders,payments,invoices,quotes,files,deliveries}/`)
  expose only the owner's records and customer-visible fields; internal costs,
  staff notes, provider/gateway errors, other customers' data and raw storage
  keys are excluded.
- Fourteen management report definitions are registered with permission checks
  at API and service layers (base `reports.view_report` plus domain permission):

| Report code | Additional domain permission | Notes |
| --- | --- | --- |
| `sales_daily`, `sales_monthly` | `finance.view_finance` | Issued invoice totals and confirmed collections separately |
| `orders_overview` | none | Order counts/totals; overdue section explicitly unavailable |
| `order_profitability` | `finance.view_finance` | Invoice total minus recorded actual cost; flags incomplete cost data |
| `production_costs` | `finance.view_finance` | Recorded actual costs and missing cost entries |
| `sales_breakdown` | `finance.view_finance` | Invoice item totals by product/category |
| `frequent_customers` | `customers.view_customer` | Ranked by order count/value |
| `operator_performance` | `production.view_productionjob` | Recorded stage assignments/quantities |
| `machine_productivity` | `machines.view_machine` | Recorded logs/run time |
| `material_waste` | `inventory.view_material` | Recorded production waste |
| `low_stock_alerts` | `inventory.view_material` | Balances at/below recorded minimum |
| `customer_debts` | `finance.view_finance` | Open receivables/payables |
| `supplier_performance` | `purchasing.view_supplier` | POs/receipts/accepted quantities/ratings |
| `delivery_time` | `delivery.view_shipment` | Dispatch-to-delivered elapsed time |

- Reports return bounded JSON aggregations with integer Toman amounts (no
  floats), default range 30 days and configurable max range 366 days. Missing
  cost/overdue policy is reported as unavailable/incomplete rather than
  invented.
- CSV export creation requires `Idempotency-Key` and `reports.export_report`
  plus the report's domain permission; a Celery task writes a private file
  under `reports/exports/` with checksum/size/status and audit, and only the
  requester can download it; downloads record `DataAccessLog`
  (`report_export.download`). `xlsx`/`pdf` are rejected fail-closed with
  `400 export_format_unavailable`; no XLSX/PDF library or fake file is added.

### 4.5 Audit and security events

- `SecurityEvent` records auth/OTP successes/failures/rate limits and
  role/group/permission/staff-status admin changes; `DataAccessLog` records
  private file grant/download events, staff support ticket/conversation and
  attachment access, and report export downloads. Sensitive audit writes are
  same-transaction where appropriate; auth failure hooks use safe wrappers so
  the original auth error is preserved.
- Payload sanitizer rejects floats, forbidden secret/token/password/card/OTP
  keys, excessive depth/items/bytes and unsafe values; text is bounded. No
  OTP codes, passwords or tokens are logged or stored in audit payloads.
- Audit query APIs (`/api/v1/admin/audit-logs/`, `security-events/`,
  `data-access-logs/` and detail routes) are read-only, staff-only and gated by
  `audit.view_auditlog`, `audit.view_securityevent` and
  `audit.view_dataaccesslog`; filters, search, ordering and pagination are
  verified. Admin registrations for audit/CRM/support/reports are read-only.

## 5. API, permissions, throttles and OpenAPI

Sprint 8 adds **75 paths / 117 operations** across seven route prefixes
(tag operation counts: customers 36, customer-groups 5, organizations 13,
notifications 20, support 25, reports 12, audit 6). Exact method/path contract
is enforced by `tests/test_sprint8_openapi.py`.

| Prefix | Main capabilities |
| --- | --- |
| `/api/v1/customers/me/...` | Own profile/addresses/contacts CRUD, own organizations and members read-only |
| `/api/v1/customers/` and `/customers/{id}/...` | Staff list/detail/profile+group update, contacts, notes, tags, discounts, activities, credit account (fail-closed) |
| `/api/v1/customer-groups/...` | Existing group setup preserved |
| `/api/v1/organizations/...` | Staff organization CRUD, roles catalog, members list/add/update; self read-only `/organizations/me/...` |
| `/api/v1/notifications/...` | Own inbox, read/read-all, unread count, preferences; staff templates/providers CRUD and deliveries list/detail/retry |
| `/api/v1/support/...` | Own tickets/messages/attachments/conversations/reports; staff ticket/conversation/message/moderation admin and shared attachment download |
| `/api/v1/reports/...` | Customer own six reports; staff catalog/detail, export create/list/detail/download |
| `/api/v1/admin/...` | Staff-only read-only audit-logs, security-events, data-access-logs lists/details |

- No role-to-permission mapping or automatic grants are added. Exact custom
  permissions include `customers` model permissions plus
  `notifications.manage_notificationprovider`,
  `notifications.retry_notificationdelivery`, `support.moderate_content`,
  `support.access_private_conversation`, `reports.view_report` and
  `reports.export_report`; audit queries use `audit.view_auditlog`,
  `audit.view_securityevent`, `audit.view_dataaccesslog`.
- Strict serializers reject unknown/read-only/system fields (ids, actors,
  storage keys, checksums, hashes, timestamps, statuses, amounts/balances
  where server-controlled); sensitive response fields are never serialized.
- Fifteen scoped throttle rates are configured (defaults shown) with
  env overrides and structured `429 throttled` + `Retry-After`:
  `customers_read` 120/min, `customers_write` 60/min,
  `organizations_read` 120/min, `organizations_write` 60/min,
  `notifications_read` 120/min, `notifications_write` 60/min,
  `notifications_retry` 20/min, `support_read` 120/min,
  `support_write` 60/min, `support_upload` 30/min,
  `support_moderation` 30/min, `reports_read` 120/min,
  `reports_export` 20/min, `reports_download` 60/min and
  `audit_read` 120/min. Tests verify all 15 scopes and per-user bucket
  isolation.
- Report export creation is the Sprint 8 `POST` route requiring
  `Idempotency-Key` (8-128 chars); same actor/key/payload replays the result,
  changed payload returns `409 report_conflict`. Missing key returns
  `400 invalid_report_input`. Other Sprint 8 sensitive writes use strict
  validation, request IDs, transactional services and locks; no extra
  `Idempotency-Key` contract was added beyond the documented export route.
- OpenAPI final schema validates cleanly with 317 total paths / 481 operations;
  all Sprint 8 paths declare `jwtAuth`/`cookieAuth` security (except auth
  routes) and path parameters, and sensitive fields/tokens are absent. Custom
  enum names and request/response components are explicit.

## 6. Security, concurrency and integrity verification

- Backend authorization is enforced at view and service layers; customer
  endpoints are owner-scoped and cross-owner/missing records return generic
  404s. Staff endpoints require active staff plus exact permissions; direct
  customer access to staff routes returns 403.
- Concurrency tests (15, threaded with independent connections/barriers) verify
  PostgreSQL row/advisory locks and constraints for: notification dispatch
  idempotency/payload conflict; single default provider; single preference row
  + one audit; delivery claim-once; retry serialization; export creation
  idempotency/conflict; export claim-once; ticket close/message serialization;
  single ticket-close winner; single moderation hide effect; concurrent ticket
  attachment creation; conversation message/close locking; single organization
  membership creation; last-owner invariant under concurrent demotions; credit
  account single-row creation.
- Append-only triggers and check constraints are verified directly on
  PostgreSQL (including invalid direct-row inserts and blocked updates/deletes).
- Files/support attachments use private storage with server-generated keys,
  sniffed allow-listed formats, size bounds, authenticated downloads and
  data-access logging; no public URL or raw storage key is exposed.
- Notification/report/template/provider failures do not leak stack traces or
  sensitive payloads; audit sanitizer rejects floats and unsafe keys/size.
- No real SMS/email/payment/refund transaction was performed or simulated;
  guest ordering remains disabled; existing payment gateway remains disabled.

## 7. Verification results

All commands were run from `C:\path\to\project\Chapino\backend` with
`.\.venv\Scripts\python.exe`; PostgreSQL 17.12 was the acceptance database
(`POSTGRES_TEST_DB=test_chapino`), SQLite was not used.

| Check | Exact result |
| --- | --- |
| Sprint 8 tests | **144 new tests** across 10 files: audit 31, customers 32, concurrency 15, hooks 8, migrations 6, notifications 25, openapi 2, rate_limit 6, reports 8, support 11 |
| Full PostgreSQL suite at Sprint 8 completion (`pytest -q --create-db`) | **898 passed in 919.07s (15:19)**, no failures (Sprint 0-7 baseline of 754 preserved + 144 Sprint 8 tests) |
| `test_sprint8_migrations.py` targeted rerun after setup fix | **6 passed in 179.08s (2:59)** (apply/rollback/reapply, seeds, triggers, constraints) |
| `manage.py check` | `System check identified no issues (0 silenced).` (also re-run clean on the final Sprint 8-9 tree) |
| `manage.py makemigrations --check --dry-run` | `No changes detected` (final Sprint 8-9 tree) |
| `pip check` | `No broken requirements found.` |
| `compileall -q apps config` | Exit 0 |
| `manage.py spectacular --file ... --validate --fail-on-warn` | Valid with no warnings/errors; final schema 317 paths / 481 operations; Sprint 8 contract 75 paths / 117 operations |
| Production deploy check (`check --deploy --fail-level WARNING`, temporary check-only production env) | `System check identified no issues (0 silenced).` (settings check only; not deployment) |
| Development database | No Sprint 8 migrations/data applied; intentionally untouched |

Notes on defects found and fixed during Sprint 8 verification:

- An initial migration-test run failed in
  `test_notifications_sprint8_database_constraints_reject_invalid_rows` because
  the test setup did not account for the default in-app provider created by
  `notifications.0002_seed_notifications`; the test setup was corrected to use
  the migrated default when present. No assertion was removed or weakened; the
  migration suite then passed 6/6 and the full suite passed 898.
- Coverage percentage was not measured for the Sprint 8 full run; no coverage
  claim is made here.
- Sprint 9 later adds the final combined-tree checks (full regression including
  Sprint 9 tests, live bounded smoke, backup/restore drill and staging tests);
  see `docs/sprint-9-report.md`.

## 8. Technical debt register

| ID | Item | Severity | Status / mitigation |
| --- | --- | --- | --- |
| S8-D01 | Customer discounts are CRM records only and are not applied to pricing rules/quotes/orders; mapping, stacking, rounding, caps and approval policy unresolved | Medium/High if discounts required | Deliberately not applied; immutable priced snapshots unchanged; owner decision required |
| S8-D02 | Customer credit account path is fail-closed (`CUSTOMER_CREDIT_ENABLED=false`, production rejects enabling); no ceiling approval workflow, charging, settlement or aging | High if credit offered | Create endpoint returns `credit_unavailable`; no balance mutation; owner decision required |
| S8-D03 | Real SMS/email providers, sender identities, credentials, bounce/opt-out/quiet-hours and transactional policy are not integrated; flags default false and are rejected in production | Medium/High if email/SMS required | In-app notifications work; email/SMS delivery fails closed/disabled; owner decision required |
| S8-D04 | Notification retry Beat schedule and Celery tasks are verified eagerly/in tests only; no live Redis worker/beat; no notification retention/cleanup | Medium | Bounded attempts/backoff and due-retry task implemented; infrastructure verification tracked in Sprint 9 readiness |
| S8-D05 | Support ticket categories/priority set is technical, no SLA/escalation policy, moderation appeal process, organization ticket sharing, retention/deletion or attachment malware scanner | Medium | Exact permissions/access logs/private storage/size+format guards implemented; no fake scanner/retention; owner decision required |
| S8-D06 | Report KPI definitions, overdue/SLA policy, period close/cutoffs, large-report limits and official cost allocation are unresolved; XLSX/PDF exports fail closed; no export retention cleanup | Medium | Integer Toman JSON aggregations, explicit unavailable/incomplete flags, CSV-only export; owner decision required |
| S8-D07 | Audit/security/data-access logs have no retention, archival, SIEM shipping or deletion policy; read-only admin still has theoretical superuser ORM bypass | Medium | Append-only triggers, sanitizer, bounded payloads, permission-gated read APIs; owner decision required |
| S8-D08 | Organization roles are labels only and do not authorize orders, payments, credit, tickets or data sharing; no organization ownership transfer flow | Medium | Last-active-owner invariant enforced; owner decision required |
| S8-D09 | Legal-identifier field visibility matrix, staff role-to-permission mapping and operational assignees pending; no permissions auto-assigned | Medium | Current field/visibility rules documented and tested; owner decision required |
| S8-D10 | Development database migrations for Sprint 8 were not applied | Low | Intentionally untouched; migration/deployment requires explicit owner approval |
| S8-D11 | Shared Redis/cache throttle guarantees and live Celery worker/beat unverified locally; tests use locmem/eager settings and a mock SMS provider | Low for correctness / Medium for staging | Cache is defense-in-depth; PostgreSQL/database unique constraints are correctness source; Sprint 9 staging settings fail closed |
| S8-D12 | No frontend application exists; panel connectivity and UI E2E are not implemented | Medium | API contracts/OpenAPI validated; Sprint 9 adds API E2E journeys only; frontend remains owner decision/separate work |

## 9. Owner decisions

OD-S8-01..OD-S8-12 baseline recommendations are implemented as documented in
`docs/sprint-8-owner-decisions.md`, pending explicit owner confirmation or
revision:

- OD-S8-01: customer/staff CRM visibility boundaries and legal-identifier
  protection.
- OD-S8-02: organizations/membership/roles catalog with last-owner invariant
  and no permission grants from organization roles.
- OD-S8-03: customer discount records stored/audited/deactivation-only and not
  applied to pricing.
- OD-S8-04: fail-closed customer credit path.
- OD-S8-05: in-app default enabled; email/SMS disabled and production-rejected
  until approved providers exist.
- OD-S8-06: 13-event notification catalog, strict templates, preferences,
  idempotent dispatch, bounded retries and safe hooks.
- OD-S8-07: ownership-scoped support, private attachments, permission-gated
  private conversations with access logs, append-only moderation.
- OD-S8-08: 14 management reports with domain permissions, integer Toman,
  default 30-day/max 366-day range and explicit unavailable/incomplete policy
  handling.
- OD-S8-09: CSV export via Celery to private storage; XLSX/PDF rejected
  fail-closed; requester-only audited download.
- OD-S8-10: append-only expanded audit/security/data-access logs and read-only
  query APIs with exact permissions.
- OD-S8-11: customer visibility limited to own records and documented
  customer-safe fields only.
- OD-S8-12: security hardening implemented; dependency scanning, load, backup/
  restore, E2E and staging preparation deferred to Sprint 9.

Required owner decisions still open: exact CRM field visibility per role;
organization role authority/data sharing/ownership transfer; discount-to-
pricing policy; credit approval/ceiling/settlement policy; real SMS/email
providers and sender/content/retention policies; support SLA/categories/
moderation appeal/retention/malware scanning; report KPI/overdue/cost
definitions, export formats and retention; audit retention/SIEM/legal hold;
staff role-to-permission mapping and assignees; frontend implementation;
staging/production infrastructure and deployment approval. See
`docs/open-decisions-and-debt-register.md`.

## 10. Process compliance and next step

- No Git commit, push, tag, branch, stash or other repository history change
  was performed.
- No production changes, deployments, real provider transactions, real secrets,
  destructive DB operations or development DB migrations were performed.
- Existing tests were preserved; no assertion was deleted, skipped or weakened.
- PostgreSQL was the acceptance database; SQLite was not used.
- Guest ordering remains disabled; no prices, tariffs, taxes, VAT, discounts,
  credit rules or financial policies were invented; financial snapshots and
  history remain immutable.
- **Next step:** Sprint 9 (integration/E2E, bounded load smoke, backup/restore
  drill, security review and staging readiness), stopping after Sprint 9 with
  no deployment, dependency upgrades or deferred comprehensive audit without
  explicit owner authorization.
