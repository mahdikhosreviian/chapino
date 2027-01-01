# Sprint 8 (CRM, Support, Notifications, Reports & Audit) - Owner Decisions Baseline

- **Date:** 2026-12-23
- **Status:** Baseline recommendations implemented under the owner's continuous
  Sprint 4-9 authorization. Each item remains pending explicit owner
  confirmation or revision. Where policy is unresolved, behavior fails closed,
  remains unavailable, or is explicitly reported as unavailable; no fake
  provider, credit rule, discount application, SLA or export dependency is
  encoded.

## Binding requirements from the specification and earlier decisions

1. Sprint 4-7 binding decisions remain in force: guest ordering disabled,
   integer Toman (`TOM`) only, no tax/VAT, no unapproved shipping rates/payment
   gateways/refunds, no automatic financial/order status mutation from payments
   or notifications, immutable financial/history records, backend authorization
   and object-level isolation.
2. No real prices, tariffs, discounts, credit limits, taxes, VAT, provider
   credentials, staff role mappings or seeded transactional/master data are
   invented. No real payment/refund/SMS/email transaction is performed.
3. No floating-point money arithmetic; no transaction is silently mutated by
   another module; all sensitive operations are audited and all sensitive
   private access is logged and permission-gated.

## Decisions (implemented baseline pending owner confirmation)

### OD-S8-01 - CRM visibility and customer data protection

- **Baseline:** Customers can read/update their own individual/legal profile,
  addresses and contacts, and can read their own organization memberships.
  Staff customer data requires explicit Django model permissions
  (`customers.view_customer`, contact/note/tag/discount/activity model
  permissions, `customers.change_customer` for group/profile changes).
  `national_id`/`economic_code` are returned only to the owning customer or
  staff with `customers.view_customer`; they are excluded from organization
  self-service, customer reports and support serializers. Cross-customer object
  access returns a generic 404. Staff group/profile changes and discount
  changes require audit before/after values; all CRM mutations record
  `CustomerActivity` where applicable.
- **Required owner decision:** exact field-level visibility matrix for legal
  identifiers, contact phone/email and customer history for each staff role;
  whether customers may self-manage contacts/org membership beyond the
  implemented own-contact and read-only org view.

### OD-S8-02 - Organizations, memberships and organization roles

- **Baseline:** `Organization`, `OrganizationRole` (`owner`, `orderer`,
  `approver` seeded catalog) and `OrganizationMember` are implemented.
  Memberships and roles are staff-managed with explicit model permissions.
  Every active organization must retain at least one active `owner`; attempts to
  remove/demote the last owner fail with a conflict under an organization lock.
  Organization roles do **not** grant Django permissions, order approval,
  payment authority, credit or customer-data access in Sprint 8. Organization
  members can read their own organization and member display names/roles
  through `/api/v1/organizations/me/`; legal identifiers are not exposed there.
  Support tickets remain bound to the owning customer rather than the
  organization.
- **Required owner decision:** whether organization roles should authorize
  order placement/approval, payment/credit actions, support ticket sharing or
  organization-wide order visibility; how multiple users share addresses/files
  and how organization ownership is transferred.

### OD-S8-03 - Customer-specific discounts and tariffs

- **Baseline:** Staff with customer-discount permissions may create/list/view/
  update `CustomerDiscount` records containing percentage or fixed-Toman amount,
  validity interval and active flag. The database enforces positive/bounded
  values, mutually exclusive amount/percentage and valid date ordering. Records
  are never deleted through the API; they are deactivated via `is_active`, and
  create/update are audited with before/after snapshots. These records are
  **not** automatically applied by the pricing engine, quote calculation or
  order creation in Sprint 8, because the policy linking CRM discounts to
  pricing rules/stacking/priority is not approved. Pricing continues to use
  versioned pricing rules only.
- **Required owner decision:** how customer discounts/tariffs map to pricing
  rule versions and customer groups, stacking/priority with existing discount
  rules, approval workflow, rounding/floor/cap rules and customer visibility.

### OD-S8-04 - Customer purchase credit

- **Baseline:** `CustomerCreditAccount` exists for the approved-credit path but
  is fail-closed: `CUSTOMER_CREDIT_ENABLED` defaults to `False`; production
  settings reject enabling it. The create endpoint requires customer credit
  permission but returns `credit_unavailable` (HTTP 503) while disabled and
  persists nothing. When later enabled by an explicit owner-approved release,
  creation requires a positive ceiling, approving staff actor and audit; no
  automatic charging, settlement or order-status/payment mutation is performed.
  Credit remains separate from cash/payments and uses the existing Finance
  ledger/credit records.
- **Required owner decision:** whether credit is offered, approval workflow,
  per-customer ceilings, periodic settlement/aging rules, automatic order
  eligibility/blocking, reconciliation with `finance.CreditLedger`, and
  accounting treatment.

### OD-S8-05 - Notification channels and providers

- **Baseline:** Channels are `in_app`, `email`, `sms`. In-app notifications are
  internal and enabled by default. `NOTIFICATIONS_EMAIL_ENABLED` and
  `NOTIFICATIONS_SMS_ENABLED` default to `False` and production settings reject
  enabling them until an owner-approved provider is integrated. Providers are
  represented by `NotificationProvider` records seeded with an active in-app
  internal provider and disabled default email/SMS providers; staff can manage
  provider metadata with explicit permission and audit. Email uses Django's
  configured email backend only when its flag is enabled; SMS uses the existing
  provider-neutral SMS interface only when its flag is enabled. Console/mock
  SMS providers remain development/test-only per existing production rules.
  No provider credentials or real messages are shipped.
- **Required owner decision:** SMS and email providers, sender identities,
  credentials, delivery contracts, production enabling, retry/escalation
  operations, bounce/complaint handling and notification retention.

### OD-S8-06 - Notification events, templates, preferences and retries

- **Baseline:** The event catalog mirrors the specification: order registered,
  quote sent, payment succeeded/failed, file revision requested, file approved,
  production started, ready for delivery, shipment dispatched, delivery
  confirmed, support request, payment reminder and approval reminder. Default
  preferences are in-app enabled, email/SMS disabled; users may store explicit
  preferences. Templates are staff-managed and audited, use strict `{{ name }}`
  scalar placeholders (no arbitrary template tags/SSTI), validate allowed
  placeholders per event and reject sensitive variable names for SMS. Sensitive
  keys (secrets, OTP, card, national/economic IDs, phone/address) are never
  allowed in notification context; logs contain IDs/error types only. Dispatch
  is idempotent by recipient + key with payload hash conflict detection; one
  delivery row per notification+channel. Delivery is executed by Celery with
  bounded attempts (default 3), configurable backoff, recorded provider errors,
  a permission-gated manual retry endpoint and a periodic due-retry task. A
  notification failure never rolls back the originating business transaction.
- **Required owner decision:** approved template wording per channel/event,
  sender identities, quiet hours, opt-out rules for transactional messages,
  retry limits/backoff schedule and retention.

### OD-S8-07 - Support access, attachments, moderation and retention

- **Baseline:** Tickets support categories, priorities, optional own-order link,
  assignment, controlled `open`/`in_progress`/`closed` transitions, messages,
  internal notes and private attachments. Customer endpoints are ownership
  scoped. Staff endpoints require explicit permissions; private conversations
  require `support.view_conversation` **and**
  `support.access_private_conversation`, and staff access to tickets,
  conversations and attachment downloads is recorded in `DataAccessLog`.
  Hidden/removed moderated messages and internal notes are invisible to
  customers. Attachments reuse the private file storage root and existing
  size/format sniffing/path-traversal protections; no public URL exists.
  `ModerationEvent` is append-only; reporting and moderation actions require a
  reason, moderation updates target moderation status atomically and is
  audited. No automatic content deletion or retention purge is implemented.
- **Required owner decision:** support ticket categories/priorities/SLA,
  permitted staff conversation/access roles, attachment size/format/retention
  limits, moderation appeal policy, data retention and deletion (including
  legal holds) and whether organizations share tickets.

### OD-S8-08 - Report definitions, financial consistency and permissions

- **Baseline:** Customer reports expose only the authenticated customer's own
  orders, payments, invoices, quotes, design-file metadata and delivery
  status/timestamps (no internal costs, production notes, provider errors or
  other customers). Management reports require `reports.view_report` plus
  domain permissions: Finance (`finance.view_finance`) for sales,
  profitability, production cost, sales breakdown and debts; Customers
  (`customers.view_customer`) for frequent customers; Purchasing
  (`purchasing.view_supplier`) for supplier performance; Production
  (`production.view_productionjob`) for operator performance; Machines
  (`machines.view_machine`) for machine productivity; Inventory
  (`inventory.view_material`) for material waste and low-stock alerts; Delivery
  (`delivery.view_shipment`) for delivery time. Sales reports show issued
  invoice totals and confirmed customer payments/collections separately by
  period, derived from Finance records with integer Toman. Profitability reports
  recorded invoice total minus recorded production actual cost and explicitly
  flags incomplete cost data rather than inventing zero-cost profit. Overdue
  orders are explicitly unavailable because no approved order due-date/SLA
  policy exists. Debts use Finance receivables/payables; delivery time uses
  shipment dispatch-to-delivered timestamps; low-stock uses the recorded
  `Material.minimum_stock_quantity`. Reports default to the last 30 days and
  cap the configurable range at `REPORTS_MAX_RANGE_DAYS` (default 366).
- **Required owner decision:** official KPI definitions (revenue recognition,
  cost components, gross profit formula, overdue/SLA definition, period
  close/timezone cutoffs, report access per role, large-report limits).

### OD-S8-09 - Report export formats and background generation

- **Baseline:** Synchronous report APIs return bounded JSON aggregations and do
  not run export generation. Export creation requires an `Idempotency-Key` and
  `reports.export_report`; jobs are stored and CSV generation runs in Celery,
  writing a private file under `reports/exports/` with checksum/size/status and
  audit, then downloadable only by the requester with `DataAccessLog`.
  XLSX and PDF are rejected fail-closed with `export_format_unavailable` because
  no approved library/dependency or template policy exists; no fake files are
  generated. Export retention/cleanup is not automated.
- **Required owner decision:** required export formats/templates, approved
  XLSX/PDF dependencies, export retention/cleanup and sharing permissions.

### OD-S8-10 - Audit/security logs, retention and query access

- **Baseline:** `AuditLog`, `SecurityEvent` and `DataAccessLog` are append-only
  (PostgreSQL triggers). `SecurityEvent` records login failures/success and OTP
  failures/success, and role/group/permission/staff-status changes made through
  Django admin; `DataAccessLog` records file download grant create/use/open,
  staff private support access/downloads and report export downloads. Payloads
  reject floats and forbidden secret/token/password/card/OTP keys and are
  bounded. Query APIs are staff-only, read-only, paginated/filterable, require
  `audit.view_auditlog`, `audit.view_securityevent` or
  `audit.view_dataaccesslog`, and admin registrations are read-only. No
  automatic retention deletion/archival/SIEM shipping is implemented.
- **Required owner decision:** retention/archival periods, access to audit data
  per role, IP/user-agent retention/privacy policy, external log shipping and
  legal hold requirements.

### OD-S8-11 - Customer visibility of finance/delivery details (resolves part of OD-S7-01)

- **Baseline:** Sprint 8 customer report endpoints expose the owner's own
  order status/totals, payment method/status/amount/timestamps, invoice
  totals/receivable status, quote totals/validity, design-file metadata and
  delivery status/tracking/timestamps. Internal costs, production notes,
  provider/gateway error details, staff notes, other customers' data and raw
  storage keys are excluded. No customer mutation of finance/delivery records is
  added.
- **Required owner decision:** confirm the exact customer-visible field set and
  whether tracking codes/address snapshots should be included or further
  restricted.

### OD-S8-12 - Security hardening and infrastructure boundaries

- **Baseline:** New endpoints implement explicit permissions, object-level
  ownership checks, input validation, mass-assignment protection, private file
  handling, rate-limit scopes, structured error mapping, OpenAPI schema and
  audit/access logs. Production settings continue to fail closed for SMS/mock
  providers, payment gateway, HTTPS/secure cookies, CORS/CSRF origins and
  credit/notification feature flags. Dependency scanning, backup/restore drills,
  load testing, E2E frontend tests, live Redis/Celery workers/beat, staging
  deployment and external malware scanning remain infrastructure/Sprint 9 work;
  no deployment or production change is performed.
- **Required owner decision:** production topology, staging environment, backup
  and restore acceptance, dependency scanning/patch policy and operational
  monitoring/SIEM setup.

## Verification status (2026-12-25)

The OD-S8-01..OD-S8-12 baseline above was implemented and locally verified on
PostgreSQL 17.12 (no SQLite, no real provider transaction or deployment):

- Sprint 8 tests: **144** new tests across 10 files (`test_sprint8_audit.py`
  31, `test_sprint8_customers.py` 32, `test_sprint8_concurrency.py` 15,
  `test_sprint8_hooks.py` 8, `test_sprint8_migrations.py` 6,
  `test_sprint8_notifications.py` 25, `test_sprint8_openapi.py` 2,
  `test_sprint8_rate_limit.py` 6, `test_sprint8_reports.py` 8,
  `test_sprint8_support.py` 11).
- Full PostgreSQL suite at Sprint 8 verification: **898 passed in 919.07s
  (15:19)** via `pytest -q --create-db`, preserving the Sprint 0-7 baseline of
  754 tests. No test was deleted, skipped, xfailed or weakened. Migration
  tests (`test_sprint8_migrations.py`) passed 6/6 in a targeted rerun after a
  test-setup correction for the seeded default in-app provider.
- Final static/schema/deploy checks on the combined Sprint 8-9 tree were
  clean: `manage.py check`, `makemigrations --check --dry-run`, `pip check`,
  `compileall`, `spectacular --validate --fail-on-warn` (317 paths / 481
  operations; Sprint 8 contract 75 paths / 117 operations) and a temporary
  check-only production `check --deploy --fail-level WARNING`.
- No commit/push/tag/branch/stash, deployment, production change, development
  DB migration, real payment/refund/SMS/email provider call or secret was
  performed. Credit and email/SMS notification flags remain fail-closed.
- Sprint 9 later added API E2E, bounded load smoke, backup/restore drill,
  dependency/security review and staging readiness verification; see
  `docs/sprint-8-report.md` and `docs/sprint-9-report.md`.
