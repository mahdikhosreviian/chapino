# Sprint 9 (Integration, Verification & Staging Readiness) - Owner Decisions Baseline

- **Date:** 2026-12-25
- **Status:** Baseline decisions implemented/verified locally under the owner's
  continuous Sprint 4-9 authorization. Each item remains pending explicit owner
  confirmation or revision. Policy-dependent behavior remains fail-closed; no
  deployment, provider activation, dependency upgrade, commit/push or
  production/staging change was performed.

## Binding requirements from the specification and earlier decisions

1. Sprint 4-8 binding decisions remain in force: guest ordering disabled;
   integer Toman (`TOM`); no tax/VAT, invented tariffs/discounts/credit rules
   or unapproved shipping/payment/refund/provider policies; immutable financial
   snapshots/history; backend authorization and ownership isolation; no
   simulated real transactions.
2. Documentation in English; status replies in Finglish. PostgreSQL 17 is the
   acceptance database; SQLite is not acceptable. No test may be deleted,
   skipped, xfailed or weakened.
3. No commit, push, tag, branch, stash, destructive database operation,
   deployment, production/staging change, dependency upgrade or deferred
   comprehensive audit without explicit owner authorization.
4. Sprint 9 ends at verification/staging readiness; production deployment is a
   separate explicit owner decision.

## Decisions (implemented baseline pending owner confirmation)

### OD-S9-01 - Panel connectivity and E2E scope without a frontend repository

- **Baseline:** No frontend application exists in this repository. Panel
  connectivity is verified by API E2E journeys over the full Django stack
  (`tests/test_sprint9_e2e.py`) for the customer and staff panels plus an
  OpenAPI route/security contract test. No frontend code, browser test
  framework or fake UI is implemented. The four E2E tests use real URL routing,
  DRF views/serializers, OTP/JWT authentication via the test-only mock SMS
  provider, permissions, services, private storage, Celery tasks (eager test
  settings) and audit logging; all fixtures are synthetic.
- **Required owner decision:** select frontend technology/scope and repository
  strategy; approve browser E2E tooling and environments; confirm whether
  additional panel workflows or UI permissions need dedicated API contract
  changes.

### OD-S9-02 - Staging settings and fail-closed staging prerequisites

- **Baseline:** `config.settings.staging` inherits production settings and
  fails closed unless all staging-sensitive values are explicit and safe:
  `DEBUG=False`; exact non-wildcard hostnames; explicit `https://` CORS and CSRF
  origins; dedicated non-development/non-test PostgreSQL database with explicit
  host/port/user/DB; absolute `PRIVATE_MEDIA_ROOT` outside public media;
  explicit valid `redis://`/`rediss://` URLs for `REDIS_URL`, Redis cache
  backend location and Celery broker/result backend; `HEALTH_CHECK_CACHE=True`;
  non-eager Celery with the Beat retry schedule; disabled SMS/payment providers
  and dummy email backend; `CUSTOMER_CREDIT_ENABLED`,
  `NOTIFICATIONS_EMAIL_ENABLED` and `NOTIFICATIONS_SMS_ENABLED` false; secure
  cookies, SSL redirect and sane HSTS values. `.env.staging.example` documents
  placeholders only. No staging environment was provisioned or deployed.
- **Required owner decision:** actual staging hostnames/domains, DNS and TLS
  certificates, proxy/topology (Nginx/gunicorn), PostgreSQL/Redis/Celery
  service hosting and sizing, persistent private media volume, secrets
  management, staging data policy and deployment/release ownership.

### OD-S9-03 - Load testing scope and limits

- **Baseline:** `scripts/load_test.py` performs only bounded read-only GET
  requests against a fixed allow-list (public paths `/api/v1/`,
  `/api/v1/health/live/`, `/api/v1/health/ready/`; authenticated paths
  user/customer/inbox/support/reports/audit read endpoints). Loopback targets
  are the default; non-loopback targets must use HTTPS and be explicitly
  allow-listed with exact `--allow-host`; redirects are not followed, proxies
  are disabled, response bodies are not printed/stored, and an optional bearer
  token is read only from `CHAPINO_LOAD_AUTH_TOKEN`. Hard bounds: 1-500
  requests, 1-20 concurrency (and <= requests), max 8 paths, timeout <=30s,
  default max error rate 0. The real local smoke used 60 requests / 4
  concurrency against the three public paths on a disposable local DB with
  development settings, `DEBUG=false`, LocMemCache and
  `HEALTH_CHECK_CACHE=true` (no local Redis running). It is a bounded smoke,
  not a capacity benchmark or staging load test.
- **Required owner decision:** expected concurrency/volume/traffic profile,
  target staging environment and test window, acceptable latency/error SLOs,
  authenticated load-test credential issuance, monitoring during tests and
  whether production-like soak/capacity testing is required.

### OD-S9-04 - Backup/restore drill and production backup policy

- **Baseline:** `scripts/backup_restore_drill.py` is a disposable-database
  drill tool with fail-closed safeguards: refuses reserved development/default
  names; source must be `test_*` or `chapino_drill_*`; target must be
  `chapino_drill_*` and differ; `--confirm-drill` required; passwords only via
  libpq environment/`.pgpass` and redacted from errors; dump written only to a
  temporary directory and removed; target dropped unless `--keep-target`;
  compares table row inventories, PostgreSQL schema object counts (tables,
  triggers, constraints, sequences, functions) and `django_migrations` rows. A
  real local drill passed on PostgreSQL 17.12 between disposable databases and
  both databases were removed; see `docs/sprint-9-report.md` for exact
  evidence. This validates the drill methodology and local restore integrity
  only.
- **Required owner decision:** production backup frequency/retention,
  encryption/key custody, offsite or secondary copies, PITR/WAL archiving,
  RPO/RTO targets, restore drills schedule and operator authorization, and
  whether the production database may ever be a drill source (the tool
  intentionally excludes it).

### OD-S9-05 - Dependency security scanning and upgrade policy

- **Baseline:** A read-only OSV `querybatch` snapshot queried all 47 packages
  pinned in `backend/requirements/lock.txt` for ecosystem PyPI; **0 vulnerable**
  packages were found (details and package versions in
  `docs/sprint-9-dependency-scan.json`). `pip list --outdated` identified 10
  packages with newer releases (asgiref, Django, django-filter, psycopg,
  psycopg-binary, Pygments, python-dateutil, PyYAML, redis, rpds-py); no
  upgrade was applied. `pip-audit` and `safety` are not installed and were not
  added. This is a point-in-time local snapshot, not continuous monitoring or
  a guarantee. Django remains pinned at 5.2.20; a major Django 6.x upgrade is
  not part of Sprint 9.
- **Required owner decision:** dependency upgrade cadence and approval policy,
  whether to adopt CI dependency scanning/SBOM/automated update tooling, how to
  evaluate major upgrades (e.g. Django 5.2 LTS to 6.x), security patch SLAs,
  and whether to install approved scanning tools.

### OD-S9-06 - Security review acceptance and residual risk

- **Baseline:** `docs/sprint-9-security-review.md` records the local review
  scope, verified controls, residual risks and production/staging
  prerequisites. Verified controls include backend permission/ownership checks,
  strict serializers, private storage and attachment handling, fail-closed
  providers/feature flags, append-only audit/data-access logs, throttles,
  sanitized errors/logging and safe tooling guards. The review is a local
  code/config/dependency review, not an external penetration test, DAST/SAST,
  WAF test, malware scan, secret scan or formal certification. Known residual
  gaps include no malware scanner, no S3/shared storage verification, no live
  Redis/Celery worker/beat test, read-only admin's theoretical superuser ORM
  bypass, cooperative-only advisory locks without exclusion extension, no
  external SIEM/log shipping and no frontend browser security testing.
- **Required owner decision:** accept residual risks for staging/pre-production;
  approve external penetration testing/security assessment, SAST/DAST/WAF and
  secret-scanning tooling, malware scanning strategy, monitoring/SIEM
  requirements and production security sign-off criteria.

### OD-S9-07 - Staging deployment and production deployment gate

- **Baseline:** No staging or production deployment, provisioning, migration,
  server/DNS/TLS change, external monitoring setup, commit, push, tag or branch
  was performed. Staging readiness is documented in
  `docs/sprint-9-staging-readiness.md`. The specification explicitly requires
  a separate decision for production deployment after Sprint 9 verification.
- **Required owner decision:** authorize staging deployment (and its
  infrastructure/operations owner) if desired; after staging verification and
  resolution of blocking owner decisions, make a separate explicit decision on
  production deployment. Until then, all environments remain undeployed and
  policy-dependent features remain fail-closed.

### OD-S9-08 - Scope stop and deferred comprehensive audit

- **Baseline:** Work stops after Sprint 9 implementation/verification and
  documentation. The deferred comprehensive Sprint 3/4 audit is not started,
  no additional feature sprint is started and no remediation beyond Sprint 9
  scope is undertaken.
- **Required owner decision:** confirm acceptance of Sprints 8-9 deliverables,
  decide on any follow-up fixes/revisions, explicitly authorize the deferred
  comprehensive Sprint 3/4 audit when appropriate, and approve or revise each
  open owner decision in `docs/open-decisions-and-debt-register.md`.
