# Chapino Backend - Sprint 9 Security Review

- **Date:** 2026-12-25
- **Review type:** Local code, configuration, script and dependency review
  performed during Sprint 9 under the owner's continuous Sprint 4-9
  authorization.
- **Status:** Review completed; findings and residual risks recorded below.
  Acceptance of residual risks and any production security sign-off remain
  explicit owner decisions (OD-S9-06). No deployment, penetration test,
  production change, dependency upgrade or secret exposure occurred.
- **Explicit limitations:** This is **not** an external penetration test, a
  formal SAST/DAST scan, a WAF assessment, a malware scan, a secret scanner, a
  compliance certification or production verification. `pip-audit` and `safety`
  are not installed in the local virtual environment. OSV was queried as a
  point-in-time snapshot only.

## 1. Review scope

| Area | Reviewed artifacts |
| --- | --- |
| Authentication / OTP / JWT | `backend/apps/accounts/` services, API views, throttles; `config/settings/base.py` JWT/OTP/password settings; `config/settings/production.py`, `config/settings/staging.py` |
| Panel authorization / ownership | `apps/customers`, `apps/notifications`, `apps/support`, `apps/reports`, `apps/audit` APIs and services; `tests/test_sprint9_e2e.py` permission/validation boundary test |
| Private files / support attachments | `apps/files/storage.py`, `apps/support/services.py`, `apps/files/services.py`, download grant/token handling |
| Notifications / reports | `apps/notifications/` templates, providers, dispatch/retry services and Celery tasks; `apps/reports/` permissions, export creation/Celery task/download |
| Audit / security logs | `apps/audit/models.py`, `services.py`, `api/`, migrations/triggers, read-only admin registrations |
| API surface / OpenAPI | `tests/test_sprint8_openapi.py`, `tests/test_sprint9_e2e.py::test_e2e_openapi_contract_covers_connected_panel_routes`, validated schema (317 paths / 481 operations) |
| Staging / production posture | `config/settings/staging.py`, `config/settings/production.py`, `tests/test_sprint9_staging.py` (57 tests), `.env.example`, `.env.staging.example` |
| Verification tooling | `scripts/load_test.py` (37 tests), `scripts/backup_restore_drill.py` (26 tests), `tests/test_sprint9_*.py` |
| Dependencies | `backend/requirements/lock.txt` (47 pinned packages), OSV querybatch snapshot, `pip list --outdated` |

## 2. Verified controls

### 2.1 Authentication, OTP and JWT

- OTP codes are hashed with Django's password hasher, single-use, expiring
  (`SMS_OTP_TTL_SECONDS`, default 300), attempt-limited (default 5),
  resend-cooldown limited (default 60s) and limited per phone/hour (default 5)
  and per IP/hour (default 20) in the database, plus cache-backed
  `otp_request`/`otp_verify` throttles. Codes are never returned in API
  responses or written to logs; OTP request and staff-login failures are
  generic to reduce enumeration (verified by earlier sprint suites and E2E).
- JWT uses `SIMPLE_JWT` with 15-minute access tokens, 7-day refresh tokens,
  refresh rotation and blacklisting after rotation. Business APIs use JWT;
  Django admin retains session authentication.
- Password validators (similarity, minimum length, common, numeric) are
  configured. Staff login is throttled (`staff_login`, default 10/min) and
  failed/successful staff logins and OTP events create `SecurityEvent` rows
  through safe hooks that do not mask the original auth outcome.
- Production settings fail closed on missing/short/placeholder/weak
  `DJANGO_SECRET_KEY`, wildcard hosts, non-`https://` CORS/CSRF origins, weak
  database passwords and non-disabled SMS/payment providers; staging adds the
  explicit Redis/Celery, dedicated DB, private media and feature-flag
  rejections described in Section 2.5.

### 2.2 Panel authorization, ownership and input handling

- Default DRF permission is `IsAuthenticated`; only explicitly declared
  public/meta/health/docs/auth views and the public catalog opt out.
- Staff endpoints require active staff plus exact Django model/custom
  permissions at both view and service layers. No role-to-permission mapping
  or automatic grants exist. Sprint 8 custom codenames include
  `notifications.manage_notificationprovider`,
  `notifications.retry_notificationdelivery`, `support.moderate_content`,
  `support.access_private_conversation`, `reports.view_report`,
  `reports.export_report`, `audit.view_auditlog`, `audit.view_securityevent`
  and `audit.view_dataaccesslog`.
- Customer endpoints are owner-scoped; cross-customer or missing identifiers
  return generic 404s (or empty collections). The E2E boundary test verifies:
  an unauthenticated caller gets 401; a customer cannot access staff routes;
  a staff viewer without mutation permissions gets 403 on mutating routes;
  `support.view_conversation` alone without
  `support.access_private_conversation` is denied; `orders_overview` is
  allowed without extra domain permission while `frequent_customers` requires
  `customers.view_customer` (403 `report_permission_denied` when missing);
  staff cannot self-access the customer self-service profile path; and no
  `CustomerProfile` object exists to leak through a serializer.
- Strict serializers reject unknown/read-only/server-controlled fields and
  sensitive values; responses exclude legal identifiers except to the owning
  customer or staff with `customers.view_customer`, and exclude storage keys,
  internal costs, provider error bodies and other customers' data.
- Report export creation requires `Idempotency-Key` and
  `reports.export_report` plus the report's domain permission; missing key is
  `400 invalid_report_input`, changed payload with the same key is
  `409 report_conflict`, and unsupported `xlsx`/`pdf` formats fail closed with
  `400 export_format_unavailable`.
- Malformed/unknown UUIDs return generic 404s; the OpenAPI contract test
  asserts no forbidden path tokens (`public`, `guest`, `signed-url`,
  `storage-key`, `password`, `token`) and exact security declarations on
  connected panel routes.

### 2.3 Private files and support attachments

- All private media lives under `PRIVATE_MEDIA_ROOT` outside public
  `MEDIA_ROOT`; staging requires an explicit absolute path outside public
  media. No public URL or raw storage key is exposed.
- Support attachments reuse the existing private storage helpers with
  server-generated keys under `support/attachments/<message_id>/<uuid>.<ext>`,
  magic-byte format sniffing, allow-listed formats (`pdf,png,jpeg,tiff` by
  default), size limit (default 104,857,600 bytes), stored checksum and
  authenticated download with `X-Content-Type-Options: nosniff` and
  `Cache-Control: no-store` headers (verified in the customer E2E journey).
- Private conversations require both `support.view_conversation` and
  `support.access_private_conversation`; staff ticket, conversation and
  attachment access is recorded in `DataAccessLog`. Hidden/removed moderated
  content and internal notes are invisible to customers.
- Download grants remain short-lived, single-use and token-hash-only from
  earlier sprints; no permanent file URL exists.

### 2.4 Notifications, reports and audit integrity

- Notification templates accept only strict scalar `{{ name }}` placeholders
  from per-event allow-lists; sensitive key names (password, token, secret,
  card, OTP, national/economic ID, phone, address, email) are rejected.
  `NOTIFICATIONS_EMAIL_ENABLED` and `NOTIFICATIONS_SMS_ENABLED` default false;
  production and staging reject enabling them. Providers are seeded as one
  active internal in-app provider plus disabled email/SMS providers. Dispatch
  is idempotent by recipient+key with payload-hash conflict detection; delivery
  attempts are bounded and failed deliveries never roll back the originating
  business transaction.
- Report management endpoints require permissions per report definition; CSV
  export jobs write private files under `reports/exports/` and only the
  requester can download them; downloads record `DataAccessLog`
  (`report_export.download`). XLSX/PDF fail closed and no fake file is
  produced.
- `AuditLog`, `CustomerActivity`, `ModerationEvent`, `SecurityEvent` and
  `DataAccessLog` are append-only via PostgreSQL triggers and have read-only
  admin registrations. The audit sanitizer rejects floats, forbidden
  secret/OTP/password keys, excessive depth/size and unsafe values; auth and
  notification hooks use safe wrappers so audit failures cannot turn into
  leaking stack traces or roll back successful auth.
- `record_data_access`/`safe_record_data_access` log private file grant use,
  staff private support access and report export downloads.

### 2.5 Staging and production configuration posture

- `config.settings.staging` inherits production and fails closed unless:
  - `ALLOWED_HOSTS` is non-empty exact hostnames without wildcard, leading dot,
    scheme, path or whitespace;
  - CORS and CSRF trusted origins are non-empty explicit `https://` origins
    without wildcards/`null`;
  - `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_HOST`, `POSTGRES_PORT` are
    explicit and the database name is not `chapino`, `chapino_dev`, `postgres`,
    `template0`, `template1`, `test_*` or `*_test`;
  - `PRIVATE_MEDIA_ROOT` is an explicit absolute path outside public
    `MEDIA_ROOT`;
  - `REDIS_URL`, the Redis cache `LOCATION` and Celery broker/result backend
    are explicit `redis://`/`rediss://` URLs, cache backend is Django
    `RedisCache`, `HEALTH_CHECK_CACHE=true`, `CELERY_TASK_ALWAYS_EAGER=false`
    and `CELERY_BEAT_SCHEDULE` is non-empty;
  - `SMS_PROVIDER` is `DisabledSMSProvider`, `FINANCE_PAYMENT_GATEWAY` is
    `DisabledPaymentGateway`, `EMAIL_BACKEND` is the dummy backend,
    `CUSTOMER_CREDIT_ENABLED=false`, `NOTIFICATIONS_EMAIL_ENABLED=false`,
    `NOTIFICATIONS_SMS_ENABLED=false`;
  - HSTS values are non-negative and consistent, `SECURE_SSL_REDIRECT=true`
    and session/CSRF cookies are secure.
- 57 isolated-subprocess staging tests cover safe import/values and each
  rejection category. `check --deploy --fail-level WARNING` was run against
  production with a temporary check-only environment and reported no issues.
- `.env.example` and `.env.staging.example` contain placeholders only; no real
  credentials, hosts or tokens are committed.

### 2.6 Verification tooling safety

- `scripts/load_test.py` issues only GET requests against a fixed allow-list,
  defaults to loopback, requires explicit exact `--allow-host` plus HTTPS for
  non-loopback targets, refuses redirects/proxies, never prints response
  bodies, reads an optional bearer token only from `CHAPINO_LOAD_AUTH_TOKEN`
  and enforces hard bounds (1-500 requests, 1-20 concurrency, max 8 paths,
  timeout ≤30s, default max error rate 0). The live smoke made 60 GET requests
  to three public paths with 60 HTTP 200 responses and no errors.
- `scripts/backup_restore_drill.py` refuses reserved/development/production DB
  names, accepts only `test_*`/`chapino_drill_*` sources and
  `chapino_drill_*` targets, requires `--confirm-drill`, passes credentials
  only through the libpq environment, redacts `PGPASSWORD` from errors, keeps
  the dump in a temporary directory and removes it, and drops the target unless
  `--keep-target`. The live drill passed on PostgreSQL 17.12 and both
  disposable databases were removed.

### 2.7 Dependency review

- OSV `querybatch` snapshot (read-only) for all **47** packages pinned in
  `backend/requirements/lock.txt` (SHA-256
  `9f93ba832ab8cfe8d65baacfeb0d51f23b2320b09acfed5dacab1cfd2de8aee1`) found
  **0 vulnerable packages**. Full list is in
  `docs/sprint-9-dependency-scan.json`.
- `pip list --outdated` found 10 packages with newer releases: `asgiref`
  3.13.0→3.14.0, `Django` 5.2.20→6.1.4, `django-filter` 25.2→26.2,
  `psycopg` 3.3.10→3.3.11, `psycopg-binary` 3.3.10→3.3.11, `Pygments`
  2.21.0→2.21.1, `python-dateutil` 2.9.0.post0→4.0.0, `PyYAML` 6.0.4→6.0.5,
  `redis` 7.4.1→8.2.1 and `rpds-py` 2026.9.1→2026.12.2. No package was
  upgraded, downgraded, installed or removed; upgrading is an owner decision
  (OD-S9-05).

## 3. Findings and residual risks

No blocking code-level defect was identified within the local review scope.
The following residual risks/gaps are explicitly recorded and not concealed:

| ID | Finding / residual risk | Severity | Mitigation / status |
| --- | --- | --- | --- |
| S9-SR-01 | No malware scanner/quarantine exists for support or other uploaded files; magic-byte sniffing and format/size allow-lists are not antivirus protection | Medium/High if untrusted uploads are served to staff | Private storage, allow-listed sniffed formats, size bounds and access logging; no "clean" claim. Scanner selection is an owner decision (S5-D04/S8-D05) |
| S9-SR-02 | Read-only Django admin still permits superuser ORM writes; PostgreSQL triggers can be bypassed by a PostgreSQL superuser | Medium | Admin registrations are read-only, append-only triggers, sanitizer and permissioned APIs reduce accidental risk; DB/ops superuser custody is an infrastructure decision |
| S9-SR-03 | Concurrency protection relies on cooperative service-path row/advisory locks; no exclusion extension (`btree_gist`) is enabled | Low/Medium | Tested with threaded PostgreSQL concurrency tests; no negative-stock, over-allocation or last-owner violation observed; extension adoption remains an owner decision |
| S9-SR-04 | Shared Redis cache throttle guarantees and live Celery worker/beat were not exercised locally; the local smoke used LocMemCache and tests use locmem/eager settings | Medium for staging | Cache throttles are defense-in-depth; database constraints are the correctness authority; staging fails closed unless Redis/Celery are explicit and `HEALTH_CHECK_CACHE=true`. Live staging verification requires provisioning approval |
| S9-SR-05 | No external penetration test, SAST/DAST, WAF test, secret scan or browser/frontend security testing was performed; no frontend exists | Medium | Local review only; owner decision OD-S9-06 on external assessment/tooling |
| S9-SR-06 | No audit/security/data-access log retention/archival, SIEM shipping or legal hold implementation; no notification/attachment/export retention or cleanup | Medium | No automatic purge; append-only logs and bounded payloads; retention/legal hold/SIEM are owner decisions (OD-S8-03/05/09/10, OD-S9-06) |
| S9-SR-07 | Dependency monitoring is point-in-time (OSV snapshot); 10 outdated packages remain and `pip-audit`/`safety` are not installed | Medium | 0 known vulnerable packages in the snapshot; pinning/lockfile and periodic review recommended; upgrade/adoption is owner decision (OD-S9-05) |
| S9-SR-08 | No staging/production environment, TLS certificates, secrets manager, backup retention/PITR/offsite copies or monitoring stack is provisioned; HSTS stays 0 until TLS is verified | High for production | Staging/production fail closed on unsafe configuration; deployment is a separate explicit owner decision (OD-S9-07). Backup drill verified disposable local restore only |
| S9-SR-09 | Load verification is a bounded local smoke (60 requests), not a capacity/latency benchmark; no authenticated load test was run | Low/Medium | Tool enforces hard bounds and read-only paths; staging load/capacity testing requires owner approval (OD-S9-03) |
| S9-SR-10 | Client IP throttles rely on `REMOTE_ADDR`; proxy header trust requires correct reverse-proxy configuration and is not verified live | Low/Medium | Production/staging assume a trusted TLS-terminating proxy; deployment must configure it explicitly. No proxy-aware IP middleware was added |
| S9-SR-11 | Email/SMS/payment/refund and carrier integrations are intentionally absent/disabled; guest ordering remains disabled; no real transaction was performed | Medium for feature completeness | Fail-closed providers and flags verified by settings/tests/E2E; activation requires owner decisions and approved providers |
| S9-SR-12 | Real file storage is local filesystem only; S3/MinIO/shared storage and multi-instance media consistency are unverified | Medium for multi-instance staging | Staging requires explicit absolute private media path; shared storage verification is an infrastructure decision |

## 4. Conclusion and required owner decisions

- Within the reviewed local scope, the implemented authorization boundaries,
  private-data handling, append-only audit controls, fail-closed provider and
  feature flags, staging configuration guards and script safety guards behave
  as documented. The read-only dependency snapshot found 0 known vulnerable
  packages among 47 pinned dependencies.
- Security acceptance for staging/pre-production, external testing/tooling,
  malware scanning, retention/SIEM, dependency patch policy and any production
  sign-off are **not** granted by this review and require explicit owner
  decisions (OD-S9-05, OD-S9-06, OD-S9-07 and the open register in
  `docs/open-decisions-and-debt-register.md`).
- No production or staging change, deployment, upgrade or secret was created
  during this review.
