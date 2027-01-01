# Chapino Backend - Sprint 8 (CRM, Support, Notifications, Reports & Audit) Implementation Plan

- **Date:** 2026-12-23
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt` Section 24
  (Sprint 8), Section 5 (customers/CRM), Section 17 (notifications), Section 18
  (support), Section 19 (reports), Section 20 (audit/security), Section 21 (API),
  Section 22 (background processing), Section 23 (tests) and Section 25 (open
  policies).
- **Status:** Implementation authorized by the owner's continuous Sprint 4-9
  instruction. Baseline recommendations in `docs/sprint-8-owner-decisions.md`
  remain pending explicit owner confirmation or revision. Policy-dependent
  behavior fails closed.
- **Scope:** extend `apps.customers` (CRM contacts, tags, internal notes,
  discounts, activities, organizations/members/roles and fail-closed customer
  credit), extend `apps.notifications` (templates, providers, preferences,
  notifications, deliveries, Celery dispatch/retry, event hooks), add
  `apps.support` (tickets, messages, private attachments, conversations,
  moderation), add `apps.reports` (customer + management reports, permission
  matrix, asynchronous CSV export and fail-closed XLSX/PDF), and extend
  `apps.audit` (SecurityEvent, DataAccessLog, query APIs and security-event
  hooks).
- **Not invented:** no real SMS/email provider credentials, no real provider
  transactions, no automatic customer credit or credit ceiling, no automatic
  application of customer discounts/tariffs to pricing quotes, no organization
  permission grants, no unapproved due-date/SLA policy for overdue orders, no
  XLSX/PDF generation library or fake export content, no production retention
  deletion, no production deployment/commit/push.

## 1. Requirements mapped from the specification

| Requirement | Implementation |
| --- | --- |
| Customer individual/legal profile, multiple addresses/contacts | Existing `Customer`/`CustomerAddress` preserved; add `CustomerContact` with staff CRUD and customer self-service CRUD; contact primary flag serialized under a customer lock |
| Customer groups | Existing seeded `CustomerGroup`; staff customer group/profile update API enforces `customers.change_customer`, records audit and activity on group change |
| Customer-specific discount/tariff with validity | `CustomerDiscount` (percentage or fixed amount, positive bounds, validity interval, active flag); staff create/update only, immutable history via no delete endpoint, audited before/after; pricing engine remains unchanged until owner approval |
| Internal staff notes | `CustomerNote` (staff-only, audited create/update, no customer access, no delete endpoint) |
| Customer tags / search & filter | `CustomerTag` per customer with unique normalized label; staff CRUD; staff customer list supports tag and organization filters plus existing search |
| Customer order/payment/interaction history | `CustomerActivity` append-only interaction history plus customer/staff report/history selectors over existing Orders/Finance/Files/Delivery records; activity hooks for CRM/support/order/payment events |
| Organization account with multiple users and roles | `Organization`, seeded `OrganizationRole` (`owner`, `orderer`, `approver`), `OrganizationMember`; staff management APIs, at-least-one-active-owner invariant under transaction lock, audit for every membership/role change; customer self read-only membership endpoints |
| Legal identifier protection | `national_id`/`economic_code` remain self-visible and staff `customers.view_customer` gated; never exposed in public, report, support or organization self serializers |
| Purchase credit only if approved with explicit ceiling | `CustomerCreditAccount` model and fail-closed POST service/API; `CUSTOMER_CREDIT_ENABLED=False` by default and rejected in production; no automatic balance changes or credit settlement |
| Notification models and channels | `Notification`, `NotificationTemplate`, `NotificationDelivery`, `NotificationPreference`, `NotificationProvider`; channels `sms`, `email`, `in_app`; in-app default enabled, SMS/email default disabled/fail-closed |
| Notification events | `order_registered`, `quote_sent`, `payment_succeeded`, `payment_failed`, `file_revision_requested`, `file_approved`, `production_started`, `ready_for_delivery`, `shipment_dispatched`, `delivery_confirmed`, `support_request`, `payment_reminder`, `approval_reminder`; deterministic idempotency keys from event hooks |
| Celery dispatch, provider errors and controlled retry | Delivery rows created in the caller transaction; Celery task sends; provider/disabled errors stored with attempt count/backoff; bounded max attempts; permission-gated explicit retry endpoint and periodic due-retry task; no duplicate sends under locks |
| Manageable template text and SMS data safety | Staff template CRUD with placeholder validation, channel-aware forbidden keys, strict scalar interpolation, audit; SMS templates reject sensitive variable names; no message body/OTP/address logged |
| Support ticket categories, priority, order link, assignment, status, history | `SupportTicket` (`open`/`in_progress`/`closed`) with controlled transitions, customer-owned creation/detail, staff list/detail/update/assign, optional own-order link, message history, audit |
| Ticket text/file messages and attachment security | `TicketMessage` (customer/staff/internal note), `TicketAttachment` private storage under `support/attachments/`, server-generated keys, size/format sniffing via existing private file helpers, authenticated download, ownership/permission checks and DataAccessLog |
| Private conversation access and audit | `Conversation`, `ConversationParticipant`, `ConversationMessage`; customer own conversations/messages; staff require both `support.view_conversation` and `support.access_private_conversation`; every staff private access logged in `DataAccessLog`; moderation hides/removes content for customers |
| Abuse reporting and moderation | `ModerationEvent` append-only report/action history; authenticated report endpoint for accessible content; staff `support.moderate_content` endpoint with mandatory reason, audit and target moderation state update |
| Customer reports | Own orders, payments, invoices, quotes, stored design files and delivery status list endpoints under `/api/v1/reports/customer/`, paginated, customer-profile scoped, no internal cost/notes/provider data |
| Management reports | Permission-gated report registry: sales daily/monthly, order overview with fail-closed overdue section, order profitability, production costs, sales by product/category, frequent customers, operator performance, machine productivity, material waste, inventory/low-stock alerts, customer/supplier debts, supplier performance, average delivery time; integer Toman, no floats, finance-ledger consistency |
| Report background export | `ReportExportJob` + Celery task writes CSV to private storage and records checksum/size/status/audit; XLSX/PDF rejected with `export_format_unavailable`; synchronous JSON reports use bounded ORM aggregation and configurable date range |
| Audit trail expansion | Append-only `SecurityEvent` and `DataAccessLog` with PostgreSQL triggers, sanitizer and same-transaction/committed-failure recording; login success/failure and OTP failures, role/permission changes, file grants/downloads, private support access, report export download, audit CRUD hooks already present remain |
| Audit query APIs and security hardening | Staff-only read-only `/api/v1/admin/audit-logs/`, `security-events/`, `data-access-logs/` with exact permissions, filters/search/ordering/pagination; read-only admin for append-only logs; new throttle scopes; error mapping; IDOR/validation/mass-assignment tests; no stack traces; existing production security settings preserved |

## 2. Data model summary

### `apps.customers` (migration `0003` + seed `0004` + triggers `0005`)

- `CustomerContact`: customer, full_name, role_title, phone, email, is_primary,
  notes, is_active; partial unique primary contact per customer.
- `CustomerTag`: customer, label (normalized), created_by; unique per
  customer+label.
- `CustomerNote`: customer, author, body, request_id; staff-only append/update.
- `CustomerDiscount`: customer, code, name, description, discount_type
  (`percentage`/`fixed_amount`), percentage, amount_toman, valid_from,
  valid_until, is_active, created_by, updated_by, request_id; database checks for
  positive/bounded values, mutually exclusive amount/percentage and validity
  interval.
- `CustomerActivity`: customer, activity_type, summary, description, actor or
  system_actor, metadata, request_id; PostgreSQL append-only trigger.
- `Organization`: name, legal_name, national_id, economic_code, phone, email,
  address, notes, is_active, created_by, updated_by.
- `OrganizationRole`: seeded catalog (`owner`, `orderer`, `approver`).
- `OrganizationMember`: organization, customer, role, is_active, added_by,
  deactivated_at, request_id; unique organization+customer.
- `CustomerCreditAccount`: customer one-to-one, currency `TOM`,
  credit_limit_toman, outstanding_balance_toman, is_active, approved_by,
  approved_at, notes; checks enforcing non-negative/bounded balances.

### `apps.notifications` (initial migration `0001` + seed `0002`)

- `NotificationProvider`: channel, code, name, provider_kind
  (`in_app_internal`, `django_email`, `configured_sms`, `disabled`),
  is_active, is_default, notes; partial unique default per channel; seeded
  in-app default and disabled email/SMS defaults.
- `NotificationTemplate`: code, event_type, channel, name, subject_template,
  body_template, is_active, created_by, updated_by; unique event_type+channel.
- `NotificationPreference`: user, channel, event_type (blank = channel default),
  is_enabled; unique user+channel+event_type.
- `Notification`: recipient, customer, event_type, title, body, template,
  payload (sanitized), source_type/source_id, idempotency_key, request_hash,
  read_at; unique recipient+idempotency_key.
- `NotificationDelivery`: notification, channel, provider, status
  (`pending`/`processing`/`sent`/`failed`/`skipped`), attempt_count,
  max_attempts, next_retry_at, error code/message, rendered subject/body,
  provider_message_id, task_id, sent_at; unique notification+channel.

### `apps.support` (migration `0001` + triggers `0002`)

- `SupportTicket` (`TKT-<32hex>`): customer, order (optional), created_by,
  category, priority, status, subject, description, assigned_to, closed fields,
  resolution summary, request_id.
- `TicketMessage`: ticket, author, body, is_internal_note, moderation_status,
  request_id.
- `TicketAttachment`: message, uploaded_by, original_filename, storage_key,
  detected_format, size_bytes, checksum_sha256, request_id.
- `Conversation` (`CNV-<32hex>`): customer, order (optional), subject, status,
  created_by, assigned_to, closed fields, request_id.
- `ConversationParticipant`: conversation, user, participant_type, is_active,
  added_by, added_at, left_at; unique conversation+user.
- `ConversationMessage`: conversation, sender, body, moderation_status,
  request_id.
- `ModerationEvent`: target_type, target_id, action
  (`reported`/`hidden`/`removed`/`dismissed`/`restored`), reporter, moderator,
  reason, metadata, request_id; PostgreSQL append-only trigger.

### `apps.reports` (migration `0001`)

- `ReportExportJob`: requested_by, report_code, export_format, parameters,
  status (`pending`/`processing`/`completed`/`failed`), idempotency_key,
  request_hash, result_filename, storage_key, size_bytes, checksum_sha256,
  error code/message, timestamps, request_id; unique requester+idempotency_key.

### `apps.audit` (migration `0003`)

- Existing `AuditLog` unchanged.
- `SecurityEvent`: event_type, outcome, actor (nullable), identifier (bounded,
  no secrets), ip_address, request_id, path, metadata safe JSON.
- `DataAccessLog`: actor/system_actor, access_type, entity_type, entity_id,
  reason, ip_address, request_id, metadata safe JSON.
- PostgreSQL append-only triggers for both new tables.

## 3. API surface

### Customers / CRM

- Existing preserved: `/api/v1/customers/me/`, `/customers/me/addresses/...`,
  `/customers/`, `/customers/<uuid>/`, `/customer-groups/...`.
- Customer self: `/customers/me/contacts/`, `/customers/me/contacts/<uuid>/`,
  `/customers/me/organizations/`, `/customers/me/organizations/<uuid>/members/`.
- Staff CRM: `/customers/<uuid>/` GET+PATCH (group/profile update),
  `/customers/<uuid>/contacts/...`, `/customers/<uuid>/notes/...`,
  `/customers/<uuid>/tags/...`, `/customers/<uuid>/discounts/...`,
  `/customers/<uuid>/activities/`, `/customers/<uuid>/credit-account/`.
- Organizations: `/api/v1/organizations/`, `/organizations/<uuid>/`,
  `/organizations/<uuid>/members/`, `/organizations/<uuid>/members/<uuid>/`,
  `/organizations/roles/`, `/organizations/me/...`.

### Notifications

- Own: `/api/v1/notifications/`, `/notifications/<uuid>/`,
  `/notifications/<uuid>/read/`, `/notifications/read-all/`,
  `/notifications/unread-count/`, `/notifications/preferences/`.
- Staff admin: `/notifications/admin/templates/`,
  `/notifications/admin/templates/<uuid>/`, `/notifications/admin/providers/`,
  `/notifications/admin/providers/<uuid>/`, `/notifications/admin/deliveries/`,
  `/notifications/admin/deliveries/<uuid>/`,
  `/notifications/admin/deliveries/<uuid>/retry/`.

### Support

- Customer: `/support/tickets/`, `/support/tickets/<uuid>/`,
  `/support/tickets/<uuid>/messages/`, `/support/conversations/`,
  `/support/conversations/<uuid>/`,
  `/support/conversations/<uuid>/messages/`, `/support/messages/<uuid>/attachments/`
  (multipart), `/support/attachments/<uuid>/download/`,
  `/support/moderation/reports/`.
- Staff admin: `/support/admin/tickets/`,
  `/support/admin/tickets/<uuid>/`,
  `/support/admin/tickets/<uuid>/messages/`,
  `/support/admin/conversations/`,
  `/support/admin/conversations/<uuid>/`,
  `/support/admin/conversations/<uuid>/messages/`,
  `/support/admin/moderation/`, `/support/admin/moderation/actions/`.
  Shared attachment upload/download routes are permission/ownership-aware.

### Reports

- Customer: `/reports/customer/orders/`, `payments/`, `invoices/`, `quotes/`,
  `files/`, `deliveries/`.
- Staff: `/reports/admin/` (catalog with required permissions),
  `/reports/admin/<report_code>/`, `/reports/admin/exports/`,
  `/reports/admin/exports/<uuid>/`,
  `/reports/admin/exports/<uuid>/download/`.

### Audit query APIs

- `/api/v1/admin/audit-logs/`, `/admin/audit-logs/<uuid>/`,
  `/admin/security-events/`, `/admin/security-events/<uuid>/`,
  `/admin/data-access-logs/`, `/admin/data-access-logs/<uuid>/`.

## 4. Permissions, throttles and idempotency

- No role-to-permission mapping is added; all staff endpoints require explicit
  Django permissions (view/add/change/delete model permissions or declared
  custom permissions: `notifications.retry_notificationdelivery`,
  `notifications.manage_notificationprovider`, `support.moderate_content`,
  `support.access_private_conversation`, `reports.view_report`,
  `reports.export_report`).
- Customer endpoints always scope querysets to the authenticated customer/user;
  cross-owner access returns the same 404 as missing resources.
- New throttles: `customers_read`, `customers_write`, `organizations_read`,
  `organizations_write`, `notifications_read`, `notifications_write`,
  `notifications_retry`, `support_read`, `support_write`, `support_upload`,
  `support_moderation`, `reports_read`, `reports_export`, `reports_download`,
  `audit_read`; configured in base defaults and test high limits.
- `Idempotency-Key` (8-128 chars) required on report export creation; optional
  deterministic keys accepted by notification dispatch; notification delivery
  uniqueness is database enforced; sensitive state transitions use PostgreSQL
  row/advisory locks.
- Error envelope/mapping extends the shared handler for customer, notification,
  support and report typed errors (400/403/404/409/503).

## 5. Event hooks and audit/data-access logging

- Notifications: order conversion/payment confirmation or failure/quote
  issuance/revision request/file approval/production start/readiness/delivery
  dispatch/confirmation/support ticket creation. Hooks are wrapped so a
  notification/template failure never rolls back the originating business
  transaction; failures are logged without sensitive data.
- SecurityEvent: staff login failure/credential pass, OTP request/cooldown/rate
  limit/invalid/consume success, customer OTP verify success/failure; role,
  group, permission or staff-status changes performed in Django admin; no
  password/OTP/token values.
- DataAccessLog: file download grant creation/use/open, staff private support
  conversation/ticket access, ticket attachment downloads and report export
  downloads. AuditLog continues to cover existing and new sensitive writes.
- New admin registrations are read-only for append-only/audit/CRM/support/report
  job models where writes could bypass services; existing customer admin group
  changes are audited.

## 6. Migrations and PostgreSQL integrity

- Generate Django migrations with `makemigrations`, add explicit PostgreSQL
  trigger migrations (`audit.0003_audit_triggers`, `customers.0005_customer_triggers`,
  `support.0002_support_triggers`) and seed migrations
  (`customers.0004_seed_organization_roles`, `notifications.0002_seed_notifications`).
- PostgreSQL is the acceptance database; constraints, triggers, concurrent
  idempotency and append-only behavior are tested on PostgreSQL only.
- No destructive migration on the development database; no commit/push/tag.

## 7. Tests and verification

- New Sprint 8 PostgreSQL tests for CRM/organization permissions/IDOR/audit,
  credit fail-closed, notification templates/providers/preferences/events/
  Celery/retry/idempotency/concurrency, support ticket/attachment/conversation/
  moderation/access logs, report definitions/permission matrix/export/fail-closed
  formats/downloads, audit query APIs/security events/append-only triggers,
  OpenAPI paths, rate limits and concurrency.
- Full Sprint 0-7 regression retained unchanged; `pytest` on PostgreSQL;
  `manage.py check`, `makemigrations --check --dry-run`, `pip check`,
  `compileall`, `spectacular --validate --fail-on-warn`, production deploy check
  and live smoke on a local runserver once implementation is complete.
- Documentation updates: `README.md`, `docs/architecture.md`,
  `docs/sprint-8-report.md`, plus this plan and owner decisions. Sprint 9
  follows after Sprint 8 verification; the deferred independent audit is not
  started.
