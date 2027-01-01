# Chapino Backend - Sprint 9 Staging Readiness

- **Date:** 2026-12-25
- **Status:** Staging configuration and readiness documentation prepared and
  locally verified. **No staging or production environment was provisioned or
  deployed.** Deployment requires explicit owner authorization (OD-S9-07).
- **Scope:** fail-closed staging settings module, environment template,
  prerequisite checklist, local verification evidence and the separate
  production deployment gate. Actual hostnames, domains, TLS certificates,
  infrastructure topology, secrets and deployment are intentionally not
  invented here.

## 1. Staging settings guard

`backend/config/settings/staging.py` inherits
`config.settings.production` and refuses to import unless staging-sensitive
values are explicit and safe. Select it only via
`DJANGO_SETTINGS_MODULE=config.settings.staging` at process start.

| Guard | Fail-closed rule |
| --- | --- |
| Debug | `DEBUG = False` |
| Hosts | Non-empty `DJANGO_ALLOWED_HOSTS`; every host exact, no `*`, leading dot, scheme, path or whitespace |
| Browser origins | Non-empty `CORS_ALLOWED_ORIGINS` and `DJANGO_CSRF_TRUSTED_ORIGINS`; each explicit `https://` origin, no `*` or `null` |
| Database | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_HOST`, `POSTGRES_PORT` explicitly set; database name must not be `chapino`, `chapino_dev`, `postgres`, `template0`, `template1`, `test_*` or `*_test` |
| Private media | `PRIVATE_MEDIA_ROOT` explicitly set to an absolute path resolved outside public `MEDIA_ROOT` |
| Redis cache | `REDIS_URL` explicit `redis://`/`rediss://` URL with hostname; cache backend must be `django.core.cache.backends.redis.RedisCache`; cache `LOCATION` must be a valid Redis URL; `HEALTH_CHECK_CACHE=True` |
| Celery | `CELERY_BROKER_URL` and `CELERY_RESULT_BACKEND` explicit valid `redis://`/`rediss://` URLs; `CELERY_TASK_ALWAYS_EAGER=False`; `CELERY_BEAT_SCHEDULE` non-empty (keeps periodic notification retry task) |
| Providers | `SMS_PROVIDER=apps.notifications.sms.disabled.DisabledSMSProvider`; `FINANCE_PAYMENT_GATEWAY=apps.finance.gateway.disabled.DisabledPaymentGateway`; `EMAIL_BACKEND=django.core.mail.backends.dummy.EmailBackend` |
| Feature flags | `CUSTOMER_CREDIT_ENABLED=False`, `NOTIFICATIONS_EMAIL_ENABLED=False`, `NOTIFICATIONS_SMS_ENABLED=False` |
| Transport | `DJANGO_SECURE_SSL_REDIRECT=true`; secure session/CSRF cookies; HSTS seconds non-negative and consistent with include-subdomains/preload (HSTS stays `0` until staging TLS is verified) |

Production-inherited checks also enforce a long non-placeholder
`DJANGO_SECRET_KEY`, non-placeholder `POSTGRES_PASSWORD`, explicit HTTPS
origins and no wildcard hosts. `.env.staging.example` documents safe
placeholders only and contains no real credentials.

The guard is verified by **57 tests** in
`backend/tests/test_sprint9_staging.py` (isolated-subprocess imports covering
the safe configuration and each rejection category).

## 2. Required staging environment (owner-provided values)

| Variable group | Required before staging startup | Owner action |
| --- | --- | --- |
| Django | `DJANGO_SECRET_KEY` (long random secret from a secret manager), `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | Provide real staging domain/hosts, DNS, TLS certificates and origin list |
| Database | `POSTGRES_DB` (dedicated staging DB, e.g. `chapino_staging`), `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | Provision dedicated PostgreSQL 17 instance/role; never reuse development/test database |
| Private media | `PRIVATE_MEDIA_ROOT` (absolute persistent path outside public media) | Provision persistent private volume; shared storage (S3/MinIO) remains an open integration decision |
| Redis / cache | `REDIS_URL`, `CACHE_BACKEND=django.core.cache.backends.redis.RedisCache`, `HEALTH_CHECK_CACHE=true` | Provision Redis 7 (TLS `rediss://` recommended) and verify connectivity |
| Celery | `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_TASK_ALWAYS_EAGER=false`, `CELERY_BEAT_SCHEDULE` non-empty | Run Celery worker and beat with `DJANGO_SETTINGS_MODULE=config.settings.staging`; monitor task failures/beat |
| Providers | `SMS_PROVIDER=DisabledSMSProvider`, `FINANCE_PAYMENT_GATEWAY=DisabledPaymentGateway`, `EMAIL_BACKEND=dummy` | Keep disabled until owner-approved real providers exist; no real SMS/email/payment/refund calls |
| Feature flags | `CUSTOMER_CREDIT_ENABLED=false`, `NOTIFICATIONS_EMAIL_ENABLED=false`, `NOTIFICATIONS_SMS_ENABLED=false` | Keep false until policies/providers are approved |
| Transport | `DJANGO_SECURE_SSL_REDIRECT=true`, `DJANGO_SECURE_HSTS_SECONDS=0` (initially), secure cookies | Terminate TLS at reverse proxy; configure `X-Forwarded-Proto`; raise HSTS only after TLS verification |
| Tuning (optional) | `NOTIFICATION_MAX_ATTEMPTS=3`, `NOTIFICATION_RETRY_BACKOFF_SECONDS=300`, `NOTIFICATION_DUE_RETRY_LIMIT=100`, `REPORTS_DEFAULT_RANGE_DAYS=30`, `REPORTS_MAX_RANGE_DAYS=366`, `SUPPORT_ATTACHMENT_MAX_BYTES=104857600`, `SUPPORT_ATTACHMENT_FORMATS=pdf,png,jpeg,tiff`, Sprint 8 throttle variables | Keep documented defaults unless owner approves tuning |

Operational prerequisites not provided by code:

- Reverse proxy (Nginx/gunicorn topology) forwarding `X-Forwarded-Proto`,
  request ID and proxy headers; only trust those headers behind the proxy.
- Dedicated OS/service accounts, process supervision, log aggregation and
  alerting/monitoring (health live/ready, Celery queues, Redis, disk for
  private media, database).
- Secrets management and rotation; no secrets in repository files.
- Backup/restore procedure and retention for the staging database and private
  media (see Section 5 and OD-S9-04).
- Staging-only synthetic or approved data policy; no real personal or
  financial data in staging. No default staff accounts/role mappings exist and
  none are auto-provisioned.
- Security acceptance of residual risks in
  `docs/sprint-9-security-review.md` and resolution of blocking owner
  decisions before any shared/staging exposure.

## 3. Local verification evidence

All checks were run locally on PostgreSQL 17.12 (no SQLite, no deployment, no
live Redis/Celery service, no real providers):

| Evidence | Result |
| --- | --- |
| Sprint 9 targeted tests (`test_sprint9_e2e.py`, `test_sprint9_staging.py`, `test_sprint9_load_tool.py`, `test_sprint9_backup_tool.py`, `--create-db`) | **124 passed in 205.20s (3:25)** — E2E 4, staging 57, load tool 37, backup tool 26 |
| Full Sprint 0-9 PostgreSQL regression (`pytest -q --create-db`) | **1022 passed in 1526.33s (0:25:26)** via `--create-db` (Sprint 0-8 baseline of 898 preserved + 124 Sprint 9 tests); log `%TEMP%\opencode_sprint9_full_regression.log` |
| Static/config/schema checks | `manage.py check`, `makemigrations --check --dry-run` (`No changes detected`), `pip check`, `compileall -q apps config`, `spectacular --validate --fail-on-warn` (317 paths / 481 operations) all clean |
| Production deploy check (check-only) | `check --deploy --fail-level WARNING --settings=config.settings.production` with a temporary safe env: `System check identified no issues (0 silenced).` |
| Backup/restore drill | Passed on PostgreSQL 17.12 between disposable `chapino_drill_src_sprint9` and `chapino_drill_restore_sprint9`; dump 1,084,614 bytes SHA-256 `8f3e951ce2fed318352450b9cb5941e09e22cf679a77c3c21057735e58a227a3`; 156 tables, 912 rows across 8 tables, 1,207 constraints, 100 triggers, 94 functions; 72 migration rows verified; dump removed, target dropped, both drill DBs removed |
| Load smoke | Bounded read-only local run: 60 GET requests, concurrency 4, 3 paths, all HTTP 200, 0 errors, 3.0179s, 19.88 req/s, mean 197.3 ms, p95 340.6 ms, max 408.8 ms; disposable live DB dropped afterwards |
| Dependency review | OSV read-only snapshot: 47 pinned packages, 0 known vulnerabilities; `pip list --outdated`: 10 newer releases available, none upgraded |
| Sprint 8 verification | Full PostgreSQL suite at Sprint 8 completion: 898 passed in 919.07s (15:19); final combined-tree schema/checks clean |

## 4. Fail-closed boundaries until owner approval

- Guest ordering remains disabled; no real payment gateway, refund, SMS,
  email, shipping carrier, tax/VAT, discount-to-pricing or credit policy is
  active. No real provider credentials exist.
- No dependency upgrade, new package, `pip-audit`/`safety` installation,
  extension (`btree_gist`) or infrastructure change was performed.
- No staging or production host, DNS record, TLS certificate, Redis/Celery
  service, private media volume or database was created.
- No Git commit, push, tag, branch, stash or deployment.

## 5. Deployment gate (owner decision required)

Staging deployment requires explicit owner authorization covering (at minimum):

1. Staging hostnames/domain, DNS, TLS certificates and proxy topology
   (Nginx/gunicorn or approved alternative) — OD-S9-02/OD-S9-07.
2. Dedicated PostgreSQL/Redis/Celery hosting, sizing and persistence,
   including live Redis/Celery worker + beat verification — OD-S9-02.
3. Secrets management, monitoring/alerting, SIEM/log shipping requirements —
   OD-S9-06.
4. Staging backup/restore procedure and retention; production backup policy,
   encryption/key custody, offsite copies, PITR, RPO/RTO and restore drills —
   OD-S9-04.
5. Acceptance of security-review residual risks and any external testing,
   malware-scanning or dependency-scanning tooling — OD-S9-05/OD-S9-06.
6. Frontend/panel technology and browser E2E scope — OD-S9-01.
7. Staging load/capacity profile and SLO thresholds — OD-S9-03.

After staging verification and resolution of the open decisions in
`docs/open-decisions-and-debt-register.md`, a **separate, explicit owner
decision** is required for production deployment. Until then, all environments
remain undeployed and policy-dependent behavior remains fail-closed.
