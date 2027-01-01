# Chapino Backend — Sprint 0 Report

- **Date:** 2026-12-15 (Sprint 0 implementation and audit)
- **Status:** Sprint 0 implemented, audited and verified locally; awaiting
  owner review.
- **Scope:** Sprint 0 only. No business module was implemented. No commit, push
  or deployment was performed.

## 1. Exact environment and dependency versions

| Item | Verified value |
| --- | --- |
| OS | Windows 10 (10.0.19045) |
| Python | 3.13.9 |
| Virtual environment | `backend/.venv` (created from `C:\ProgramData\anaconda3\python.exe`) |
| Django | 5.2.20 (5.2 LTS) |
| Django REST Framework | 3.18.3 |
| drf-spectacular | 0.30.0 |
| django-cors-headers | 4.9.0 |
| django-filter | 25.2 |
| psycopg | 3.3.10 (`psycopg[binary]`) |
| redis-py | 7.4.1 |
| Celery | 5.7.0 |
| python-dotenv | 1.2.4 |
| tzdata | 2026.6 (explicit pin for Linux timezone data) |
| pytest | 9.2.0 |
| pytest-django | 4.14.0 |
| pytest-cov | 7.1.0 |
| gunicorn | 27.0.1 (production pin; not run on Windows) |
| PostgreSQL | 17.12 |
| Redis server | Not available locally; Compose declares `redis:7-alpine` |
| Docker | Not installed in this workspace; Compose/Dockerfile not built |

Local PostgreSQL verification details:

- A workspace-local PostgreSQL 17.12 cluster was initialized in
  `C:\path\to\project\Chapino\.pgdata` (git-ignored) and listened on
  `127.0.0.1:55432`.
- Development database: `chapino_dev`; role: `chapino`; host authentication:
  SCRAM-SHA-256.
- The pytest run created and destroyed the separate `test_chapino` database.
- No SQLite database was used for migrations, tests or acceptance.

The full tested dependency set is recorded in
`backend/requirements/lock.txt`; direct pins are in
`backend/requirements/base.txt`, `development.txt` and `production.txt`.

## 2. Changed and created files

The specification file `Chapino_Backend_Full_Specification_v1.0.txt` was
pre-existing and was **not modified**. Every other file below was created in
this Sprint.

### Repository root

- `.dockerignore`
- `.env.example`
- `.gitignore`
- `README.md`
- `docker-compose.yml`
- `docs/architecture.md`
- `docs/sprint-0-report.md`
- `infrastructure/nginx/nginx.conf`

### Backend project and settings

- `backend/Dockerfile`
- `backend/manage.py`
- `backend/pyproject.toml`
- `backend/config/__init__.py`
- `backend/config/api_urls.py`
- `backend/config/asgi.py`
- `backend/config/celery.py`
- `backend/config/urls.py`
- `backend/config/views.py` (Django-level JSON API error handlers)
- `backend/config/wsgi.py`
- `backend/config/settings/__init__.py`
- `backend/config/settings/base.py`
- `backend/config/settings/development.py`
- `backend/config/settings/test.py`
- `backend/config/settings/production.py`

### Common app

- `backend/apps/__init__.py`
- `backend/apps/common/__init__.py`
- `backend/apps/common/apps.py`
- `backend/apps/common/models.py` (`BaseModel`, `UserTrackedModel`)
- `backend/apps/common/context.py` (request-ID context variable)
- `backend/apps/common/logging.py` (JSON formatter, request-ID filter)
- `backend/apps/common/middleware.py` (request ID and request logging)
- `backend/apps/common/tasks.py` (`common.ping`)
- `backend/apps/common/api/__init__.py`
- `backend/apps/common/api/exceptions.py` (structured DRF error envelope)
- `backend/apps/common/api/health.py` (live/ready endpoints)
- `backend/apps/common/api/root.py` (API root)
- `backend/apps/common/api/serializers.py`
- `backend/apps/common/api/urls.py`

### Accounts app

- `backend/apps/accounts/__init__.py`
- `backend/apps/accounts/apps.py`
- `backend/apps/accounts/models.py` (custom UUID `User`)
- `backend/apps/accounts/admin.py`
- `backend/apps/accounts/migrations/__init__.py`
- `backend/apps/accounts/migrations/0001_initial.py`

### Requirements

- `backend/requirements/base.txt`
- `backend/requirements/development.txt`
- `backend/requirements/production.txt`
- `backend/requirements/lock.txt`

### Tests

- `backend/tests/__init__.py`
- `backend/tests/conftest.py`
- `backend/tests/test_accounts.py`
- `backend/tests/test_celery.py`
- `backend/tests/test_errors.py`
- `backend/tests/test_health.py`
- `backend/tests/test_logging.py`
- `backend/tests/test_migrations.py`
- `backend/tests/test_openapi.py`
- `backend/tests/test_production_settings.py`
- `backend/tests/test_settings.py`

### Post-implementation audit fixes

A second full audit was performed after the initial Sprint 0 verification. It
found and fixed the following issues:

1. `config/celery.py` set a development settings default at import time. Because
   `config/__init__.py` imports the Celery app before `config.wsgi`/`asgi` run,
   this could override their production default. The Celery module no longer
   sets a default; Docker Compose, the production image and local commands must
   supply `DJANGO_SETTINGS_MODULE`.
2. The Dockerfile collected static files after dropping to the unprivileged
   `app` user, but the `/app` directory was root-owned. The static target is now
   created with `app` ownership before `USER app`.
3. Blank phone numbers submitted by HTML forms were stored as `""`, causing
   spurious uniqueness conflicts. `User.save()` now normalises blank values to
   `NULL`.
4. Django-level API errors (400/403/404/500) bypassed DRF and could return HTML
   or expose stack traces. API paths now use the same JSON error envelope, and
   `handler403` was added.
5. Error messages were not negotiated by request language. `LocaleMiddleware`
   was added and API error text follows `LANGUAGE_CODE`/`Accept-Language`.
6. Production settings validation was strengthened: placeholder/weak secrets,
   wildcard hosts, weak database passwords, non-HTTPS origins and
   `DJANGO_SECURE_SSL_REDIRECT=false` are rejected. `env_bool`/`env_int` reject
   malformed values.
7. The test database name is now checked against the development database name
   to reduce the risk of destroying development data.
8. `X-Request-ID` is exposed through CORS, 5xx access logs use error level, and
   validation-error messages are extracted from nested DRF details.
9. Pinned `tzdata` explicitly so Linux containers can resolve the configured
   `Asia/Tehran` timezone without relying on the base image.
10. Documentation and tests were updated for all of the above; test count rose
    from 30 to 56 and coverage was re-measured.

### Local, git-ignored artifacts (not deliverables)

`backend/.venv/`, `.env`, `.pgdata/`, `.pg-server.log`, `.pytest_cache/`,
`backend/.coverage`, and `__pycache__/` directories are ignored by Git. The
local `.env` contains the random development secret and local database
password; it is not part of the repository and is not reproduced here.

## 3. Commands executed

Environment and dependencies:

```text
C:\ProgramData\anaconda3\python.exe -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install --upgrade pip
backend\.venv\Scripts\python.exe -m pip install "Django>=5.2,<5.3" \
  "djangorestframework>=3.15,<4" "drf-spectacular>=0.27,<1" \
  "django-cors-headers>=4.4,<5" "django-filter>=24,<26" \
  "psycopg[binary]>=3.2,<4" "redis>=5,<8" "celery>=5.4,<6" \
  "python-dotenv>=1,<2" "pytest>=8,<10" "pytest-django>=4.9,<5" \
  "pytest-cov>=5,<8"
backend\.venv\Scripts\python.exe -m pip install gunicorn==27.0.1
backend\.venv\Scripts\python.exe -m pip freeze > backend\requirements\lock.txt
```

Local PostgreSQL (workspace-only, no real secret shown):

```text
initdb -D C:\path\to\project\Chapino\.pgdata -U chapino \
  --auth-host=scram-sha-256 --auth-local=trust --encoding=UTF8 --locale=C
pg_ctl start -D C:\path\to\project\Chapino\.pgdata \
  -l C:\path\to\project\Chapino\.pg-server.log
psql -h 127.0.0.1 -p 55432 -U chapino -d postgres \
  -c "ALTER USER chapino CREATEDB;"
createdb -h 127.0.0.1 -p 55432 -U chapino chapino_dev
```

Django and verification:

```text
cd backend
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py makemigrations accounts
.venv\Scripts\python.exe manage.py migrate --noinput
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.venv\Scripts\python.exe -m pytest -ra --cov --cov-report=term-missing
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe manage.py spectacular --file <temp>\chapino-schema.yaml
.venv\Scripts\python.exe manage.py check --deploy
  (with production settings, explicit hosts, random 64+ character secret,
   TLS redirect, secure cookies and HSTS seconds/include-subdomains/preload
   enabled for the check)
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8010 --noreload
  (temporary HTTP smoke test; stopped afterwards)
```

Final audit verification commands:

```text
cd backend
.venv\Scripts\python.exe -m pytest -q --cov --cov-report=term-missing
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m compileall -q apps config tests
.venv\Scripts\python.exe manage.py spectacular --file <temp>\chapino-schema-audit.yaml
.venv\Scripts\python.exe manage.py check --deploy
  (same production environment as above; also checked with only HSTS seconds
   enabled, which reports the expected W005/W021 warnings)
```

Additional read-only audit checks:

```text
python -c "... yaml.safe_load(docker-compose.yml) ..."
python -c "... scan non-ignored files for secret patterns/private keys ..."
python -c "... verify .env secret values do not occur outside .env ..."
git status --short
git check-ignore -v .env .pgdata backend/.venv backend/.coverage
```

Repository state:

```text
git init -b main C:\path\to\project\Chapino
git status --short
git check-ignore -v .env .pgdata backend/.venv
```

`git init` was run; **no commit, push or deployment was performed**. `HEAD`
does not exist because there are zero commits.

## 4. Migration result

- `manage.py makemigrations accounts` generated
  `apps/accounts/migrations/0001_initial.py`.
- The custom `accounts.User` model was defined and `AUTH_USER_MODEL` configured
  **before** the first migration.
- `manage.py migrate --noinput` applied 19 migrations successfully:
  contenttypes (2), auth (12), accounts (1), admin (3), sessions (1).
- `accounts.0001_initial` creates the user table with a UUID primary key.
- PostgreSQL verification:
  - `django_migrations` contains **19** rows.
  - `information_schema.columns` reports `accounts_user.id` as `uuid`.
  - `django_migrations` contains `accounts|0001_initial`.
  - `makemigrations --check --dry-run` reports `No changes detected`; the audit
    changed no model schema fields (only `User.save()` normalization).
- pytest created and dropped the `test_chapino` PostgreSQL test database. The
  development database `chapino_dev` remains available locally.

## 5. Test results

Final audit run:

```text
56 passed in 22.82s
0 failed, 0 errors
coverage: 82% statements/branches
```

Breakdown by file:

| Test file | Tests |
| --- | ---: |
| `test_accounts.py` | 5 |
| `test_health.py` | 9 |
| `test_openapi.py` | 3 |
| `test_settings.py` | 10 |
| `test_celery.py` | 2 |
| `test_errors.py` | 15 |
| `test_logging.py` | 3 |
| `test_migrations.py` | 1 |
| `test_production_settings.py` | 8 |
| **Total** | **56** |

The suite covers the original 30 Sprint 0 tests plus audit regressions:
production settings rejection cases, API error handlers and localization,
malformed environment values, blank phone normalization, request logging
failure path and related error-message branches.

Coverage highlights:

- `apps/common/api/health.py`: 98%
- `config/views.py`: 96%
- `config/settings/base.py`: 95%
- `apps/common/logging.py`: 92%
- `apps/common/middleware.py`: 90%
- `apps/common/api/exceptions.py`: 89%
- Overall: 82% statements/branches

Test configuration notes:

- Tests run against PostgreSQL (the test settings do not fall back to SQLite).
- LocMem cache and eager Celery are used so the unit/integration suite does not
  require a live Redis or worker.
- MD5 password hasher is used only in tests to keep the suite fast.
- `test_production_settings.py` runs isolated subprocess imports of
  `config.settings.production`; those subprocess lines are not included in the
  in-process coverage percentage, so coverage is reported honestly at 82%.
- Test settings refuse a `POSTGRES_TEST_DB` value equal to the development
  database name.

## 6. Security checks

- `manage.py check --deploy` with production settings reported **no issues**
  (0 silenced) when run with an explicit host, a random 64+ character secret,
  TLS redirect, secure cookies and HSTS seconds/include-subdomains/preload
  enabled for the check. With only HSTS seconds enabled, Django reports the
  expected W005/W021 warnings because subdomain/preload HSTS were deliberately
  left opt-in.
- `pip check` reported `No broken requirements found`; `compileall` succeeded
  and OpenAPI generation produced a valid 2 KB schema without warnings.
- Secret-pattern scan across non-ignored project files found no development
  password, private key, AWS key, Stripe live key or Slack token. A separate
  check confirmed that `.env` secret values do not occur in any other file.
- `git check-ignore` confirmed `.env`, `.pgdata/`, `backend/.venv/` and
  `backend/.coverage` are ignored.
- `DEBUG` is `False` in base/test/production; development enables it explicitly.
- Production refuses a missing/short/placeholder/weak secret, empty or
  wildcard `ALLOWED_HOSTS`, empty/whitespace/placeholder database passwords,
  `http://`/`*`/`null` CORS or CSRF origins, and
  `DJANGO_SECURE_SSL_REDIRECT=false`. These cases are covered by eight
  isolated production-settings subprocess tests.
- `env_bool` and `env_int` reject malformed values instead of silently using a
  default.
- Secure cookies, HTTPS redirect, proxy SSL header, CSRF trusted origins,
  explicit CORS origins, `X-Frame-Options: DENY`, nosniff and same-origin
  referrer policy are configured. `CORS_EXPOSE_HEADERS` exposes
  `X-Request-ID` to allowed frontends.
- Django-level 400/403/404/500 responses on `/api/` paths use the structured
  JSON error envelope and request ID; non-API/admin responses remain HTML.
  Error messages are translated and `Accept-Language` is negotiated.
- Default DRF permission is `IsAuthenticated`; only meta, health, schema and
  docs views are explicitly public.
- Request IDs are validated against `[A-Za-z0-9._-]{1,64}`; invalid values are
  replaced. Tests cover generation, echo, rejection and error responses.
- JSON logging emits only an allow-list of fields; tests verify arbitrary
  record attributes (e.g. a fake secret token) are not emitted. 5xx request
  completions are logged at error level.
- Health responses expose only `{"status": "ok"}` or
  `{"status": "unavailable"}`.
- Password validators are enabled.
- Blank phone numbers are normalised to `NULL`, so the optional unique
  constraint does not create spurious conflicts.
- Test settings refuse a `POSTGRES_TEST_DB` equal to the development database.
- Health/docs endpoints are explicitly unthrottled; DRF anon/user throttling
  rates are configured for future scoped use.

Important caveat: HSTS is **disabled by default** (the repository `.env.example`
sets `DJANGO_SECURE_HSTS_SECONDS=0`) and must only be enabled after TLS is
verified on the real domain. The deploy check used non-zero HSTS values to
verify the production configuration path; enabling include-subdomains/preload
must be a deliberate deployment decision.

## 7. Known limitations

- Docker is not installed in this workspace. `docker-compose.yml` and
  `backend/Dockerfile` were written and the Compose YAML was parsed
  successfully, but the stack was **not built or run**. The Dockerfile's
  collectstatic ownership issue found in the audit is fixed in source, but the
  fixed image was not built here.
- A Redis server was not available locally. Celery is configured and its task
  was tested eagerly; worker, beat, broker retry and live Redis readiness were
  **not** exercised. Celery no longer supplies a settings default; local
  workers need `DJANGO_SETTINGS_MODULE` (Compose and the image set it).
- Gunicorn is pinned for production but was not run on Windows.
- `infrastructure/nginx/nginx.conf` is an HTTP reverse-proxy sample, not an
  active or tested Nginx deployment; TLS termination, certificates, the real
  domain and static-file mounting still need deployment work.
- Authentication is a temporary DRF `SessionAuthentication` default. JWT
  access/refresh rotation, OTP, registration, login throttling and session
  revocation belong to Sprint 1.
- No business modules, business APIs, pricing engine, file handling, payment,
  SMS, shipping or audit models exist yet.
- Timezone (`Asia/Tehran`) and language (`fa-ir`) are configurable defaults;
  the exact printing-house timezone and final authentication policy remain
  owner decisions.
- The default DRF throttle classes apply globally, but no business endpoints
  exist yet; scoped throttles for auth/OTP must be added with those endpoints.
- There is no CI pipeline, backup/restore drill or production deployment in
  Sprint 0.
- The local PostgreSQL cluster is a workspace convenience, not a supported
  production service.
- The Django `django.server` duplicate access logger is intentionally set to
  WARNING so that `RequestLoggingMiddleware` is the structured, request-ID-aware
  access log.
- The 82% coverage figure excludes production/asgi/wsgi/development settings
  lines executed only in subprocesses; production validation is covered by
  subprocess tests but is not a full deployment test.
- No dependency vulnerability scanner, load test, concurrency test, Redis
  integration test or browser E2E test was run in Sprint 0.

## 8. Next Sprint recommendation

Proceed to **Sprint 1 — Accounts and Customers**, and only after owner review of
this Sprint 0 report:

1. Implement mobile/email registration and verification, login/logout, JWT
   access/refresh with rotation and revocation, and OTP challenge storage.
2. Define the SMS/email provider interface and keep it **fail-closed** until a
   real provider is selected; do not invent credentials or providers.
3. Add role/permission management for staff and security tests for role
   matrices, IDOR, login/OTP throttling and token invalidation.
4. Add customer profile, addresses, contact data, customer groups and
   discount/price-group foundations, with audit hooks where required.
5. Update the OpenAPI schema and document the Sprint 1 API contract.

Owner decisions needed before or during Sprint 1: final login policy
(mobile-first, email-first or both), SMS provider, exact printing-house
timezone, Redis/CI availability for integration tests, and confirmation that
guest checkout is out of scope for now.

**Sprint 0 is stopped here; waiting for review.**
