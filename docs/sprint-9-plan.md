# Chapino Backend - Sprint 9 (Integration, Verification & Staging Readiness) Plan

- **Date:** 2026-12-25
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt`
  Section 24 (Sprint 9: connect customer/management panels, End-to-End tests,
  usage-appropriate load testing, backup/restore drill, security review,
  staging preparation, then a separate production deployment decision),
  Section 20 (security/audit), Section 21 (API), Section 22 (background
  processing), Section 23 (tests) and Section 25 (open policies).
- **Status:** Executed and verified locally under the owner's continuous
  Sprint 4-9 authorization. Production/staging deployment, dependency upgrades,
  provider activation and the deferred comprehensive Sprint 3/4 audit were not
  started and require explicit owner authorization.
- **Scope:** no new domain app, no frontend implementation and no production
  change. Sprint 9 delivers: full-stack API E2E journeys and OpenAPI panel
  contract tests, a bounded read-only load smoke tool with a real local smoke
  run, a disposable-database PostgreSQL backup/restore drill tool with a real
  drill run, a local security/config/dependency review (OSV snapshot), a
  fail-closed staging settings module with isolated-subprocess tests, staging
  readiness documentation and consolidated open-decision/debt register.

## 1. Requirements mapped from the specification

| Requirement | Deliverable | Boundary / notes |
| --- | --- | --- |
| Connect customer and management panels | `backend/tests/test_sprint9_e2e.py` exercises customer and staff panel journeys end to end through real URL routing, DRF views, OTP/JWT auth, permissions, services, storage, Celery tasks and audit over the full Django stack; OpenAPI contract test asserts the connected panel paths/methods/security | No frontend code exists in the repository; no fake frontend or browser UI is invented. Panel "connection" is verified at the API contract level. Browser E2E and frontend implementation remain separate owner work |
| End-to-End testing | 4 E2E tests: customer OTP+JWT journey (profile, addresses, contacts, ticket/messages/private attachment download, conversation, inbox/read/preferences, customer reports, cross-customer 404 isolation, schema health); staff credential+OTP+JWT panel journey (templates/providers, CRM contacts/notes/tags/discounts/organization membership, fail-closed credit, support ticket/messages/moderation, private conversation access logging, notifications delivery retry, 14-report catalog/detail, CSV export idempotency/download, audit/security/data-access queries); permission/validation/fail-closed boundaries; OpenAPI panel contract | Synthetic fixtures only; mock SMS provider in tests; no real provider/SMS/email/payment transaction; no real personal data |
| Usage-appropriate load testing | `scripts/load_test.py`: bounded, read-only GET allow-list tool (public + authenticated paths, loopback default, non-loopback exact `--allow-host` + HTTPS only, no redirects/proxies, no response bodies printed, bearer token only from `CHAPINO_LOAD_AUTH_TOKEN`, bounds: 1-500 requests, 1-20 concurrency, max 8 paths, timeout <=30s, default max error rate 0). Live local smoke against disposable `chapino_drill_live_sprint9` (60 requests, 4 concurrency, 3 public paths) | Not a capacity benchmark. The local smoke used development settings with LocMemCache and `HEALTH_CHECK_CACHE=true` because no local Redis was running; staging requires Redis. Production-like load testing on staging requires an owner decision |
| Backup/restore drill | `scripts/backup_restore_drill.py`: refuses reserved/dev/prod DB names; source must be `test_*` or `chapino_drill_*`; target must be `chapino_drill_*` and differ; requires `--confirm-drill`; passwords only via libpq environment/`.pgpass` and redacted in errors; custom-format dump in a temporary directory (always removed); recreate target, restore with `pg_restore --exit-on-error`, compare table row inventories, schema object counts and `django_migrations` rows; drop target unless `--keep-target`. Real drill on disposable local PostgreSQL source/target | Drill proves local restore integrity only. Production backup retention, offsite/encryption/PITR, RPO/RTO, backup custody and restore authority remain owner decisions |
| Security review | `docs/sprint-9-security-review.md`: local review of auth/OTP/JWT, panel authorization/ownership, support/private files, notifications/report exports, audit logs, staging/production config, scripts and residual risks; `docs/sprint-9-dependency-scan.json`: read-only OSV querybatch for all 47 pinned lock packages (0 vulnerable) and outdated-package inventory | Local code/config/dependency review only; not an external penetration test, SAST/DAST, malware scan, secret scan or production certification. `pip-audit`/`safety` are not installed. No dependency upgrade or new dependency is performed; 10 outdated packages are listed for owner decision |
| Staging preparation | `backend/config/settings/staging.py`: inherits production and fails closed on missing/unsafe hosts or origins, wrong database, non-absolute/non-private private media, non-Redis cache/Celery, disabled cache readiness, eager Celery, missing Beat schedule, real SMS/email/payment providers, enabled credit/notification flags and unsafe transport settings; 57 staging tests in `tests/test_sprint9_staging.py`; `.env.staging.example`; `docs/sprint-9-staging-readiness.md` | Importing settings/checks is not deployment. Staging domain/TLS/DNS/topology, dedicated hosts, Redis/Celery services, persistent private volume, monitoring/SIEM and deployment approval remain owner decisions |
| Separate production deployment decision | No deployment, no server/DNS/TLS change, no provider credentials, no staging/production DB creation, no commit/push/tag/branch/stash | Requires explicit separate owner authorization after reviewing readiness and open decisions |

## 2. Deliverables

- `backend/config/settings/staging.py`
- `backend/tests/test_sprint9_e2e.py` (4 tests)
- `backend/tests/test_sprint9_staging.py` (57 collected tests)
- `backend/tests/test_sprint9_load_tool.py` (37 collected tests)
- `backend/tests/test_sprint9_backup_tool.py` (26 collected tests)
- `backend/tests/sprint9_helpers.py`
- `scripts/load_test.py`, `scripts/backup_restore_drill.py`
- `.env.staging.example`; `.env.example` updated for Sprint 8 settings
- `docs/sprint-9-plan.md`, `docs/sprint-9-owner-decisions.md`,
  `docs/sprint-9-security-review.md`, `docs/sprint-9-dependency-scan.json`,
  `docs/sprint-9-staging-readiness.md`, `docs/sprint-9-report.md`,
  `docs/open-decisions-and-debt-register.md`
- `README.md` and `docs/architecture.md` updated for Sprint 8 and Sprint 9.

## 3. Verification plan

- Run Sprint 9 targeted suite on PostgreSQL with `--create-db`:
  `pytest -q tests/test_sprint9_e2e.py tests/test_sprint9_staging.py tests/test_sprint9_load_tool.py tests/test_sprint9_backup_tool.py --create-db`.
- Run the full Sprint 0-9 PostgreSQL regression with `--create-db` and preserve
  all existing tests (no deletion/skip/xfail/weakening; SQLite not used).
- Run static/schema checks from `backend`: `manage.py check`,
  `manage.py makemigrations --check --dry-run`, `pip check`,
  `compileall -q apps config`,
  `manage.py spectacular --file ... --validate --fail-on-warn`.
- Run a temporary check-only production `check --deploy --fail-level WARNING`
  with explicit safe environment values; no deployment.
- Run a real disposable PostgreSQL backup/restore drill and a bounded local
  read-only load smoke, saving JSON evidence, then verify no disposable
  `chapino_drill_*` databases remain.
- Record dependency scan evidence (read-only OSV querybatch + outdated list)
  without upgrading or installing packages.
- Verify documentation counts, dates, statuses and open decisions for
  consistency; keep everything fail-closed and stop after Sprint 9 without
  starting deployment, provider activation, dependency upgrades, commit/push
  or the deferred comprehensive audit.

## 4. Out of scope / explicit non-actions

- No frontend implementation, browser automation dependency or UI code.
- No real SMS/email/payment/refund provider, credentials, callback traffic or
  money movement; guest ordering stays disabled; existing disabled gateway and
  dummy/disabled SMS behavior remain fail-closed.
- No production or staging deployment, server provisioning, DNS/TLS changes,
  Redis/Celery live service changes or development database migrations.
- No dependency upgrade, pip-audit/safety installation or new package.
- No Git commit, push, tag, branch, stash or destructive database operation.
- No deferred comprehensive Sprint 3/4 audit until explicitly authorized.
