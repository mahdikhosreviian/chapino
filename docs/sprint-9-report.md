# Chapino Backend - Sprint 9 (Integration, E2E, Load Smoke, Backup/Restore Drill, Security Review & Staging Readiness) Final Report

- **Date:** 2026-12-25
- **Status:** Implemented, locally verified and documented. Awaiting explicit
  project-owner acceptance and separate deployment decisions. No commit, push,
  tag, branch, stash, deployment, production/staging change, dependency upgrade
  or development-database migration was performed.
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt`
  Section 24 (Sprint 9), Section 20 (security/audit), Section 21 (API),
  Section 22 (background processing), Section 23 (tests) and Section 25 (open
  policies), read with `docs/sprint-9-plan.md` and
  `docs/sprint-9-owner-decisions.md`.
- **Scope:** connect customer/management panels at the API/OpenAPI contract
  level (no frontend repository exists), full-stack API E2E journeys, a bounded
  read-only load smoke tool with a real local smoke run, a disposable-database
  PostgreSQL backup/restore drill tool with a real drill, a local
  security/dependency review with a read-only OSV snapshot, fail-closed staging
  settings with isolated-subprocess tests, staging readiness documentation and
  a consolidated open-decisions/debt register.
- **Process:** Synthetic fixtures only. No real payment/refund/SMS/email/
  carrier transaction, provider credentials, new dependency, dependency
  upgrade, PostgreSQL extension, destructive database action, production
  access or secret was introduced. No existing test was deleted, skipped,
  xfailed or weakened. SQLite was not used for acceptance.

## 1. Scope delivered

| Requirement | Deliverable | Status |
| --- | --- | --- |
| Connect customer and management panels | Full-stack API E2E journeys for customer and staff panels plus an OpenAPI contract test for connected panel routes/security; no frontend code exists and none was invented | Implemented / API-contract level |
| End-to-End testing | 4 E2E tests in `backend/tests/test_sprint9_e2e.py`: customer OTP/JWT journey through profile/addresses/contacts/support ticket+private attachment/conversation/inbox/read/preferences/customer reports/cross-customer isolation/health; staff OTP/JWT panel journey through templates/providers, CRM, support moderation, private conversation access log, delivery retry, 14-report catalog/orders-overview/CSV export idempotency+download, audit/security/data-access queries; permission/validation/fail-closed boundaries; OpenAPI panel contract | Implemented (synthetic fixtures, mock SMS in test settings only) |
| Usage-appropriate load testing | `scripts/load_test.py`: bounded GET-only allow-listed tool with loopback default, explicit exact `--allow-host` + HTTPS for non-loopback targets, no redirects/proxies, no response bodies printed, optional token only from `CHAPINO_LOAD_AUTH_TOKEN`; 37 tests; real local smoke run against disposable DB | Implemented / bounded local smoke only |
| Backup/restore drill | `scripts/backup_restore_drill.py`: fail-closed disposable DB name guards, `--confirm-drill`, libpq-only password with redaction, temp dump removed, target dropped by default, table row/schema object/`django_migrations` comparison; 26 tests; real drill on PostgreSQL 17.12, both disposable DBs removed | Implemented / local disposable drill only |
| Security review | `docs/sprint-9-security-review.md` (controls verified + residual risks S9-SR-01..12); `docs/sprint-9-dependency-scan.json` (OSV read-only snapshot: 47 pinned packages, 0 vulnerable; 10 outdated packages, no upgrades) | Implemented (local review, not external pentest/SAST/DAST) |
| Staging preparation | `backend/config/settings/staging.py` (production-hardened fail-closed checks), 57 isolated-subprocess tests in `backend/tests/test_sprint9_staging.py`, `.env.staging.example` placeholders, `docs/sprint-9-staging-readiness.md` | Implemented / **not deployed** |
| Separate production deployment decision | No deployment, no server/DNS/TLS/Redis/Celery provisioning, no staging/production DB, no commit/push/tag/branch/stash | Respected; pending owner decision |

## 2. Files created or changed

### 2.1 Production code, settings and tools

- `backend/config/settings/staging.py` (new): inherits
  `config.settings.production` and fails closed on `DEBUG`, wildcard/non-exact
  hosts, empty/wildcard/non-HTTPS CORS and CSRF origins, missing explicit
  `POSTGRES_DB`/`USER`/`HOST`/`PORT` or development/default/test DB names,
  missing/relative/inside-public `PRIVATE_MEDIA_ROOT`, missing/invalid
  `redis://`/`rediss://` `REDIS_URL` or non-`RedisCache` cache backend,
  `HEALTH_CHECK_CACHE=false`, eager Celery, missing/invalid Celery broker/result
  URLs, empty `CELERY_BEAT_SCHEDULE`, non-disabled SMS/payment providers,
  non-dummy email backend, any enabled credit/email/SMS notification flag,
  inconsistent/negative HSTS, disabled SSL redirect or insecure cookies.
- `scripts/load_test.py` (new): bounded read-only load smoke tool.
- `scripts/backup_restore_drill.py` (new): disposable PostgreSQL
  backup/restore drill tool.
- `.env.staging.example` (new): staging placeholders only (explicit hosts,
  HTTPS origins, dedicated `chapino_staging` DB, absolute private media path,
  `rediss://` Redis/Celery URLs, `RedisCache`, `HEALTH_CHECK_CACHE=true`,
  disabled SMS/payment/dummy email, feature flags false, HSTS 0 initially).
  `.gitignore` (updated): added `!.env.staging.example` so this safe example
  is trackable while real `.env`/`.env.*` secrets remain ignored.
- `.env.example` (updated): Sprint 8 feature flags/notification/report/support
  settings and all 15 Sprint 8 throttle defaults, plus staging reference note.
- No change to `backend/requirements/lock.txt` or any pinned dependency; no new
  package, framework or extension was added. Sprint 8's settings/tests/apps
  remain as reported in `docs/sprint-8-report.md`.

### 2.2 Tests (new; 124 tests)

- `backend/tests/test_sprint9_e2e.py` (4 tests)
- `backend/tests/test_sprint9_staging.py` (57 tests)
- `backend/tests/test_sprint9_load_tool.py` (37 tests)
- `backend/tests/test_sprint9_backup_tool.py` (26 tests)
- `backend/tests/sprint9_helpers.py` (helper for isolated subprocess/tool
  loading)

No existing test was removed, skipped, xfailed or weakened. The Sprint 0-8
baseline of 898 tests remained part of the full regression.

### 2.3 Documentation

- `docs/sprint-9-plan.md`
- `docs/sprint-9-owner-decisions.md` (OD-S9-01..OD-S9-08)
- `docs/sprint-9-security-review.md`
- `docs/sprint-9-dependency-scan.json`
- `docs/sprint-9-staging-readiness.md`
- `docs/sprint-9-report.md` (this file)
- `docs/open-decisions-and-debt-register.md` (consolidated Sprints 4-9)
- `docs/sprint-8-plan.md`, `docs/sprint-8-owner-decisions.md` (appended
  verification status), `docs/sprint-8-report.md` (final Sprint 8 report)
- `README.md`, `docs/architecture.md` updated for Sprint 8 and Sprint 9.

## 3. Verification details

### 3.1 Panel API E2E journeys (`tests/test_sprint9_e2e.py`, 4 tests)

- **Customer journey:** OTP request/verify (test-only mock SMS provider), JWT
  login/refresh, own profile/address/contact CRUD, own organizations (empty
  read-only), support ticket creation + customer message + private PDF
  attachment upload and authenticated download headers (`nosniff`/`no-store`),
  conversation lifecycle, inbox/unread/read/preferences, six own customer
  report endpoints, cross-customer 404/empty isolation and schema health.
- **Staff panel journey:** failed login 401 then staff login/OTP/JWT, refresh,
  notification template/provider CRUD, customer list/detail/patch with legal
  fields gated, contacts/notes/tags/discounts/group update, organization roles
  + organization + member creation, credit account creation returning `503
  credit_unavailable` (fail-closed), support ticket reply/internal note/
  moderation hide/restore, private conversation access requiring permissions
  and writing `DataAccessLog` reason `staff_private_conversation_access`,
  notification delivery retry, report catalog/`orders_overview`
  (`overdue.available=false`), export create with `Idempotency-Key` replay and
  `409 report_conflict`, CSV download, audit logs filtered by action/entity/
  request ID, security events for login failure/success and OTP success, and
  data-access logs for export download and support ticket access.
- **Permission/validation/fail-closed boundaries:** 401/403 matrix; viewer
  cannot mutate; support conversation view-only is denied without
  `support.access_private_conversation`; `frequent_customers` requires
  `customers.view_customer` (403 `report_permission_denied`); missing export key
  → `400 invalid_report_input`; `xlsx` → `400 export_format_unavailable`;
  malformed/unknown UUID → 404; staff denied customer self-service route;
  customer denied staff routes; no `CustomerProfile` 403.
- **OpenAPI panel contract:** exact connected panel route/method/operationId
  presence, security declarations `[{"jwtAuth": []}, {"cookieAuth": []}]` and
  absence of forbidden path tokens (`public`, `guest`, `signed-url`,
  `storage-key`, `password`, `token`).

### 3.2 Staging settings guard (`tests/test_sprint9_staging.py`, 57 tests)

Isolated-subprocess imports verify safe staging resolution and fail-closed
rejection for unsafe hosts/origins, missing or unsafe database configuration,
invalid private media paths, missing/non-Redis cache/Celery/readiness/eager
Celery/empty Beat schedule, real or unapproved SMS/payment/email providers and
unapproved credit/notification flags, and unsafe transport security values.
Importing settings does not start any service or deploy anything.

### 3.3 Load tool and local bounded smoke

- Tool tests (37): base URL and exact allow-host guards, allow-listed paths and
  token requirement, hard bounds, CLI rejection without network, bounded GET
  execution, env-only token never printed, no redirects, non-2xx handling and
  allowed error rate, connection failure without traceback, delayed-response
  timeout.
- Real local smoke output (saved as `%TEMP%\opencode_load_smoke.json`):

| Field | Value |
| --- | --- |
| Target | `http://127.0.0.1:8017` (local `runserver`, `DEBUG=false`, disposable DB `chapino_drill_live_sprint9`) |
| Paths | `/api/v1/`, `/api/v1/health/live/`, `/api/v1/health/ready/` |
| Authenticated | `false` |
| Requests / concurrency / timeout | 60 / 4 / 10.0s |
| Status counts | `{"200": 60}` (60 HTTP 200), error count 0, error rate 0.0 |
| Duration / throughput | 3.0179s, 19.88 req/s |
| Latency ms | min 88.622, mean 197.329, median 199.831, p95 340.614, max 408.805 |
| Result | `passed: true` |
| Cleanup | Disposable live DB dropped; no `chapino_drill_%` database remains |

Local smoke used development settings with
`CACHE_BACKEND=django.core.cache.backends.locmem.LocMemCache` and
`HEALTH_CHECK_CACHE=true` because no local Redis is running on port 6379.
Staging hardening still requires Redis and is covered by the staging tests.
This is a bounded smoke, not a capacity benchmark.

### 3.4 Backup/restore tool and real drill

- Tool tests (26): source DB guard allows only `test_*`/`chapino_drill_*` and
  rejects reserved/development/production/unsafe names; target must be
  `chapino_drill_*` and differ; connection/timeout validation; `PG_BIN_DIR`
  tool discovery; `PGPASSWORD` redaction in errors; `--confirm-drill` required;
  unsafe DBs rejected before tool lookup; schema queries target only public
  schema objects.
- Real drill output (saved as `%TEMP%\opencode_drill_result.json`, run on local
  PostgreSQL 17.12 at 127.0.0.1:55432):

| Field | Value |
| --- | --- |
| Source / target | `chapino_drill_src_sprint9` / `chapino_drill_restore_sprint9` |
| Tool versions | `pg_dump`, `pg_restore`, `psql` 17.12 |
| Dump | 1,084,614 bytes, SHA-256 `8f3e951ce2fed318352450b9cb5941e09e22cf679a77c3c21057735e58a227a3`, 1,892 archive TOC entries |
| Timing | dump 0.9253s, restore 5.3513s |
| Schema objects compared | 156 tables, 1,207 constraints, 100 triggers, 94 functions, 0 sequences |
| Data verified | 912 rows total across 8 tables; 72 `django_migrations` rows verified |
| Cleanup | dump removed (`dump_removed: true`), target dropped (`target_kept: false`), both disposable drill DBs removed; no `chapino_drill_%` database remains |
| Result | `status: passed` |

The drill validates the drill methodology and local restore integrity only;
production backup policy, encryption, offsite/PITR and RPO/RTO remain owner
decisions.

### 3.5 Security review and dependency state

- `docs/sprint-9-security-review.md` records verified controls for
  authentication/OTP/JWT, panel authorization/ownership, strict inputs, private
  files/support attachments, notification/report/audit handling, staging and
  production settings, script safety and dependency posture, plus residual
  risks S9-SR-01..12 (no malware scanner, read-only admin/superuser bypass,
  cooperative locks without exclusion extension, unverified shared Redis/live
  Celery, no external pentest/SAST/DAST, no retention/SIEM, point-in-time
  dependency monitoring, unprovisioned environments, bounded load smoke only,
  proxy-unaware IP throttles, disabled real providers, local-only private
  storage).
- `docs/sprint-9-dependency-scan.json`: read-only OSV `querybatch` snapshot for
  all **47** packages pinned in `backend/requirements/lock.txt` (SHA-256
  `9f93ba832ab8cfe8d65baacfeb0d51f23b2320b09acfed5dacab1cfd2de8aee1`):
  **0 vulnerable**. `pip list --outdated` found 10 newer versions (asgiref,
  Django 5.2.20→6.1.4, django-filter, psycopg, psycopg-binary, Pygments,
  python-dateutil, PyYAML, redis, rpds-py); **no upgrade/install/removal was
  performed**. `pip-audit`/`safety` are not installed.

### 3.6 Static, schema and deploy checks

Run from `backend` with `.\.venv\Scripts\python.exe`:

| Check | Result |
| --- | --- |
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py check --deploy --fail-level WARNING --settings=config.settings.production` (temporary safe check-only env) | `System check identified no issues (0 silenced).` (settings check only; not deployment) |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `pip check` | `No broken requirements found.` |
| `compileall -q apps config` | Exit 0 |
| `manage.py spectacular --file ... --validate --fail-on-warn` | Exit 0; schema 317 paths / 481 operations; 117 operations carry `Idempotency-Key`; Sprint 8 prefixes 75 paths / 117 operations; `securitySchemes` present |
| Sprint 8 contract | `tests/test_sprint8_openapi.py` verifies the exact 75-path/117-operation Sprint 8 contract and forbidden/sensitive fields |

## 4. Verification results

All test commands were run from `C:\path\to\project\Chapino\backend` against
PostgreSQL 17.12 (`POSTGRES_TEST_DB=test_chapino`); SQLite was not used.

| Check | Exact result |
| --- | --- |
| Sprint 9 targeted suite (`tests/test_sprint9_e2e.py`, `test_sprint9_staging.py`, `test_sprint9_load_tool.py`, `test_sprint9_backup_tool.py` with `--create-db`) | **124 passed in 205.20s (0:03:25)**; log `%TEMP%\opencode_sprint9_targeted.log` |
| Sprint 8 full PostgreSQL regression (at Sprint 8 completion) | **898 passed in 919.07s (15:19)** via `--create-db`; log `%TEMP%\opencode_sprint8_full_regression.log` |
| Full Sprint 0-9 PostgreSQL regression (`pytest -q --create-db`) | **1022 passed in 1526.33s (0:25:26)** via `--create-db`; log `%TEMP%\opencode_sprint9_full_regression.log` |
| Backup/restore drill | Passed (Section 3.4); disposable DBs removed |
| Live bounded load smoke | Passed (Section 3.3); disposable DB dropped |
| Dependency scan | 47 packages, 0 vulnerable; 10 outdated (no upgrade) |
| Static/schema/deploy checks | Clean (Section 3.6) |

Notes and limitations:

- No defect was found in the reviewed Sprint 9 code paths during final
  verification; no test was removed/skipped/weakened.
- Live local smoke used LocMemCache/development settings as noted because no
  local Redis server is running; staging tests require Redis/Celery and fail
  closed otherwise.
- No coverage percentage was measured for the Sprint 9 run; no coverage claim
  is made.
- Development database (`chapino_dev`) was not migrated or modified.
- Temporary evidence and logs live in `%TEMP%` (`opencode_*`) and are not part
  of the repository; committed documentation embeds the exact results.

## 5. Technical debt and open decisions

The consolidated register is `docs/open-decisions-and-debt-register.md`. Open
owner decisions include OD-S9-01..08 plus the still-pending OD-01..14,
OD-S5-01..13, OD-S6-01..12, OD-S7-01..14 and OD-S8-01..12 baselines from
earlier sprints. Key unresolved items relevant to release:

- Frontend technology/repository and browser E2E tooling (OD-S9-01).
- Staging/production infrastructure, hosts/DNS/TLS/proxy, Redis/Celery,
  persistent private media, secrets management (OD-S9-02/07).
- Capacity/SLO/load profile and authenticated load testing (OD-S9-03).
- Production backup/restore policy, encryption/offsite/PITR/RPO/RTO (OD-S9-04).
- Dependency upgrade cadence and scanning tooling adoption (OD-S9-05).
- Acceptance of security residual risks and external testing/tooling
  (OD-S9-06).
- Deferred comprehensive Sprint 3/4 audit authorization (OD-S9-08).
- All policy-dependent features remain fail-closed: customer credit,
  email/SMS notification delivery, payment gateway/refunds, tax/VAT, discounts
  to pricing, shipping rates/carrier integration, retention/SIEM,
  role-to-permission mapping and real operational master data.

## 6. Process compliance and stop point

- No Git commit, push, tag, branch, stash or repository-history change was
  performed.
- No production or staging deployment, provisioning, DNS/TLS change, real
  provider transaction, secret, destructive DB action, dependency upgrade,
  new dependency or development DB migration was performed.
- Existing tests were preserved; no assertion was deleted, skipped or
  weakened. PostgreSQL was the acceptance database; SQLite was not used.
- Guest ordering remains disabled; no prices, tariffs, taxes, VAT, discounts,
  credit rules, SLAs or financial policies were invented; immutable financial
  snapshots and append-only history remain intact.
- **Stop point:** Sprint 9 is complete. Work stops here. The deferred
  comprehensive Sprint 3/4 audit, dependency upgrades, provider activation,
  staging deployment and any production deployment require explicit separate
  owner authorization.
