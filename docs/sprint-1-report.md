# Chapino Backend — Sprint 1 Report

- **Date:** 2026-12-15 (Sprint 1 implementation, verification and report)
- **Status:** Sprint 1 implemented, tested and verified locally against
  PostgreSQL; awaiting explicit owner approval.
- **Scope:** Sprint 1 only — Accounts & Customers. Sprint 2 was not started.
  No commit, push, tag or deployment was performed. No real payment or SMS
  integration was added.

## 1. Scope delivered

Sprint 1 implements:

- Customer authentication with phone number + OTP (auto-registration after
  successful verification; no mandatory customer password).
- Staff authentication with username/password **and** OTP; tokens are issued
  only after both factors succeed.
- JWT access/refresh tokens with rotation, blacklisting, logout and logout-all.
- Provider-independent SMS interface with console, mock and fail-closed
  disabled providers.
- OTP expiry, resend cooldown, failed-attempt limit, one-time consumption,
  per-phone and per-IP DB-backed limits, cache-backed scoped throttles, and
  enumeration-resistant responses.
- Customer profile self-service, customer addresses, and seeded customer
  groups.
- Read-only staff customer API and staff customer-group CRUD, gated by Django
  model permissions (including view permission for reads).
- Staff role-group seeding command without automatic permission assignment.
- Comprehensive tests for authentication, permissions, profile, addresses and
  security-sensitive OTP flows.
- Documentation updates: `README.md`, `docs/architecture.md`, `.env.example`,
  this report, and a new `requirements` lock entry for the JWT library.

Deliberately **not** implemented: customer group assignment/audit, staff
customer write APIs, CRM, catalog, pricing, orders, files, finance, real SMS or
payment providers, and Sprint 2+ modules.

## 2. Environment and dependencies

| Item | Verified value |
| --- | --- |
| OS | Windows 10 (10.0.19045) |
| Python | 3.13.9 (`backend/.venv`) |
| Django | 5.2.20 |
| Django REST Framework | 3.18.3 |
| djangorestframework-simplejwt | 5.5.1 (added in Sprint 1) |
| PyJWT | 2.15.1 (transitive, pinned in `lock.txt`) |
| drf-spectacular | 0.30.0 |
| django-cors-headers | 4.9.0 |
| django-filter | 25.2 |
| psycopg | 3.3.10 (`psycopg[binary]`) |
| redis-py | 7.4.1 |
| Celery | 5.7.0 |
| python-dotenv | 1.2.4 |
| tzdata | 2026.6 |
| pytest / pytest-django / pytest-cov | 9.2.0 / 4.14.0 / 7.1.0 |
| gunicorn | 27.0.1 (production pin; not run on Windows) |
| PostgreSQL | 17.12 |
| Redis server | Not available locally |
| Docker | Not installed in this workspace |

Local PostgreSQL details:

- Workspace-local PostgreSQL 17.12 cluster in `C:\path\to\project\Chapino\.pgdata`
  (git-ignored), listening on `127.0.0.1:55432`.
- Development database: `chapino_dev`; role `chapino`; SCRAM-SHA-256 host
  authentication.
- pytest created and destroyed the separate `test_chapino` database.
- No SQLite database was used for migrations, tests or acceptance.

Direct dependencies remain pinned in `backend/requirements/base.txt`
(`djangorestframework-simplejwt==5.5.1` added) and the full resolved set in
`backend/requirements/lock.txt` (`djangorestframework-simplejwt==5.5.1`,
`PyJWT==2.15.1`).

## 3. Files created or changed

### Accounts

- `backend/apps/accounts/phone.py` — canonical phone normalization.
- `backend/apps/accounts/models.py` — `User.save()` normalization; added
  `VerificationChallenge`, `VerificationPurpose`, `EmployeeProfile`.
- `backend/apps/accounts/services.py` — OTP generation, hashing, delivery,
  cooldown/rate limits, verification, customer provisioning.
- `backend/apps/accounts/api/__init__.py`
- `backend/apps/accounts/api/exceptions.py` — controlled OTP/auth API errors.
- `backend/apps/accounts/api/permissions.py` — `IsStaffUser`,
  `HasCustomerProfile`, `DjangoModelPermissionsWithView`.
- `backend/apps/accounts/api/serializers.py` — phone field, auth payloads,
  challenge/token/user serializers.
- `backend/apps/accounts/api/views.py` — customer/staff auth, refresh, logout,
  logout-all, `/users/me/`.
- `backend/apps/accounts/api/auth_urls.py`
- `backend/apps/accounts/api/user_urls.py`
- `backend/apps/accounts/admin.py` — registered challenge and employee profile
  admins; challenge admin is read-only for evidence.
- `backend/apps/accounts/management/commands/seed_roles.py` — idempotent staff
  role-group seeding.
- `backend/apps/accounts/migrations/0002_employeeprofile_verificationchallenge.py`

### Customers

- `backend/apps/customers/models.py` — `CustomerGroup`, `Customer`,
  `CustomerAddress`, database constraints.
- `backend/apps/customers/validators.py` — 10-digit postal-code normalization.
- `backend/apps/customers/api/serializers.py` — profile/address/group/staff
  serializers.
- `backend/apps/customers/api/views.py` — self-service profile/addresses,
  read-only staff customers, staff group CRUD.
- `backend/apps/customers/api/urls.py`
- `backend/apps/customers/api/group_urls.py`
- `backend/apps/customers/api/exceptions.py` — `409 group_in_use`.
- `backend/apps/customers/admin.py`
- `backend/apps/customers/migrations/0001_initial.py`
- `backend/apps/customers/migrations/0002_seed_customer_groups.py`

### Notifications

- `backend/apps/notifications/` app configuration.
- `backend/apps/notifications/sms/base.py` — `BaseSMSProvider`,
  `SMSMessage`, `SMSProviderError`, `SMSProviderNotConfigured`.
- `backend/apps/notifications/sms/console.py`
- `backend/apps/notifications/sms/mock.py`
- `backend/apps/notifications/sms/disabled.py`
- `backend/apps/notifications/sms/factory.py` — lazy dotted-path resolution.
- `backend/apps/notifications/sms/service.py` — normalized send boundary.

### Settings and routing

- `backend/config/settings/base.py` — SimpleJWT, scoped throttles, SMS/OTP
  settings, new apps, JWT authentication default, schema description.
- `backend/config/settings/production.py` — explicit SMS provider and rejection
  of console/mock providers.
- `backend/config/settings/test.py` — mock SMS provider and high scoped
  throttle rates.
- `backend/config/api_urls.py` — auth, users, customers, customer-groups routes.
- `backend/requirements/base.txt`, `backend/requirements/lock.txt`.
- `.env.example` — JWT, SMS/OTP and scoped throttle variables.
- `README.md`, `docs/architecture.md`.

### Tests

- `backend/tests/conftest.py` — cache/SMS cleanup and deterministic OTP limits.
- `backend/tests/support.py` — failing/exploding/not-a-provider fixtures.
- `backend/tests/utils.py` — OTP extraction, customer/staff factories, JWT auth.
- `backend/tests/test_phone.py` (16)
- `backend/tests/test_otp_security.py` (18)
- `backend/tests/test_staff_auth.py` (13)
- `backend/tests/test_jwt.py` (7)
- `backend/tests/test_customer_profile.py` (7)
- `backend/tests/test_customer_addresses.py` (7)
- `backend/tests/test_customer_admin_permissions.py` (8)
- `backend/tests/test_sms_provider.py` (8)
- Updated `test_settings.py` (13), `test_openapi.py` (3),
  `test_production_settings.py` (11).

## 4. Authentication and security model

### Customer flow

1. `POST /api/v1/auth/customer/otp/request/` normalizes the phone number,
   creates a hashed challenge and sends the code through the configured
   provider. The response is identical for known and unknown numbers and
   returns `202` with `challenge_id`, `expires_in` and `resend_after`.
2. `POST /api/v1/auth/customer/otp/verify/` consumes the challenge exactly once.
   Successful verification auto-registers an unknown phone as a customer user
   with an unusable password, assigns the seeded `normal` group, and returns
   JWT access/refresh tokens plus a user summary.
3. Customer OTP verification rejects staff accounts (they must use staff login)
   and inactive accounts.

### Staff flow

1. `POST /api/v1/auth/staff/login/` validates username/password first. Failure
   returns the same `401` message for unknown users and wrong passwords, and
   sends no SMS.
2. On success, an OTP is sent to the staff user's phone. A staff account with no
   phone receives a controlled `400 otp_unavailable`.
3. `POST /api/v1/auth/staff/otp/verify/` re-checks that the user still exists,
   is active and is staff before issuing tokens. Privilege removal between the
   two steps is denied.

### OTP controls

- 6-digit codes from `secrets.randbelow`, hashed with Django's password hasher;
  plaintext is never stored, logged or returned.
- One live code per phone number: requesting a new code invalidates previous
  unused challenges.
- Expiry (default 300 s), resend cooldown (60 s), max attempts (5), per-phone
  limit (5/hour), per-IP limit (20/hour), plus cache-backed scoped DRF
  throttles.
- Failed attempt counters and invalidation are committed even though the caller
  receives an error; this was a bug found and fixed in Sprint 1.
- PostgreSQL advisory locks serialize concurrent requests for the same phone
  number so cooldown/rate checks are effective.
- Generic `invalid_otp` responses do not distinguish unknown, expired,
  consumed, invalidated or wrong codes.
- Provider failure returns a controlled `503 sms_unavailable`; the challenge
  transaction is rolled back, leaving no usable code.
- Production rejects console/mock providers and requires an explicit provider.
  `DisabledSMSProvider` keeps non-OTP functionality available while OTP
  endpoints fail closed.

### Authorization

- JWT is the primary API authentication; session authentication remains for
  Django admin.
- Staff customer/group APIs require `is_staff` and
  `DjangoModelPermissionsWithView`; GET/HEAD require the model `view_*`
  permission. This closes DRF's default GET behavior, which otherwise allows any
  authenticated user.
- Customer profile/address endpoints require a customer profile. QuerySets are
  filtered by `customer__user=request.user`, so cross-customer IDs return `404`
  instead of leaking existence.
- Profile serializers make phone number and group read-only; staff flags and
  superuser flags cannot be mass-assigned. Legal customers require a company
  name in both serializer and DB constraint.
- Only one default address per customer is enforced; first address becomes
  default, and switching the default is transactional.

### Token behavior

- Access tokens: 15 minutes. Refresh tokens: 7 days.
- Refresh rotation is enabled; rotated and logged-out refresh tokens are
  blacklisted.
- `logout-all` blacklists every outstanding refresh token for the current user.
  Already-issued access tokens remain valid until expiry; this is documented and
  intentional for the MVP.
- Inactive users cannot use an existing access token.

## 5. Endpoints

| Method | Path | Access |
| --- | --- | --- |
| POST | `/api/v1/auth/customer/otp/request/` | Public, scoped throttle |
| POST | `/api/v1/auth/customer/otp/verify/` | Public, scoped throttle |
| POST | `/api/v1/auth/staff/login/` | Public, scoped throttle |
| POST | `/api/v1/auth/staff/otp/verify/` | Public, scoped throttle |
| POST | `/api/v1/auth/token/refresh/` | Public, scoped throttle |
| POST | `/api/v1/auth/logout/` | Public, scoped throttle (refresh token required) |
| POST | `/api/v1/auth/logout-all/` | Bearer JWT |
| GET | `/api/v1/users/me/` | Bearer JWT |
| GET/PATCH | `/api/v1/customers/me/` | Customer JWT |
| GET/POST | `/api/v1/customers/me/addresses/` | Customer JWT |
| GET/PATCH/DELETE | `/api/v1/customers/me/addresses/{id}/` | Customer JWT |
| GET | `/api/v1/customers/` | Staff JWT + `view_customer` |
| GET | `/api/v1/customers/{id}/` | Staff JWT + `view_customer` |
| GET/POST | `/api/v1/customer-groups/` | Staff JWT + model permissions |
| GET/PATCH/DELETE | `/api/v1/customer-groups/{id}/` | Staff JWT + model permissions |

Sprint 0 meta/health/schema/docs endpoints are unchanged and preserved.

## 6. Migrations

Applied successfully to the development PostgreSQL database:

```text
accounts.0002_employeeprofile_verificationchallenge
customers.0001_initial
customers.0002_seed_customer_groups
token_blacklist.0001_initial ... token_blacklist.0013_alter_blacklistedtoken_options_and_more
```

- `customers.0002_seed_customer_groups` seeds exactly five groups: `normal`,
  `permanent`, `partner`, `wholesale`, `organizational`.
- `manage.py makemigrations --check --dry-run` reports `No changes detected`.
- The test database is created from migrations for every pytest run.

## 7. Verification results

Final suite:

```text
146 passed in 29.12s
coverage: 88% statements/branches
```

Breakdown:

| Test file | Tests |
| --- | ---: |
| `test_accounts.py` | 5 |
| `test_celery.py` | 2 |
| `test_customer_addresses.py` | 7 |
| `test_customer_admin_permissions.py` | 8 |
| `test_customer_profile.py` | 7 |
| `test_errors.py` | 15 |
| `test_health.py` | 9 |
| `test_jwt.py` | 7 |
| `test_logging.py` | 3 |
| `test_migrations.py` | 1 |
| `test_openapi.py` | 3 |
| `test_otp_security.py` | 18 |
| `test_phone.py` | 16 |
| `test_production_settings.py` | 11 |
| `test_settings.py` | 13 |
| `test_sms_provider.py` | 8 |
| `test_staff_auth.py` | 13 |
| **Total** | **146** |

Other checks:

- `manage.py check`: no issues (0 silenced).
- `manage.py makemigrations --check --dry-run`: no changes detected.
- `pip check`: no broken requirements.
- `compileall` over `apps`, `config`, `tests`: clean.
- OpenAPI: valid 3.0.3 schema, **18 paths**, `jwtAuth` and `cookieAuth` security
  schemes, **no warnings or errors**.
- `manage.py check --deploy` with production settings, explicit hosts, strong
  secret, TLS redirect, secure cookies, HSTS
  seconds/include-subdomains/preload and
  `SMS_PROVIDER=apps.notifications.sms.disabled.DisabledSMSProvider`:
  **0 issues**.
- Live HTTP smoke test against a temporary `runserver` on `127.0.0.1:8011`:
  - live, ready, schema, docs, redoc → `200`
  - unknown API path → `404` JSON `not_found`
  - bad Host header → `400` JSON `bad_request`
  - anonymous `/users/me/` and `/customers/` → `401` `not_authenticated`
  - customer OTP request → `202` with challenge ID
  - every response carried `X-Request-ID`.

## 8. Bugs found and fixed during Sprint 1 verification

1. **GET permissions:** DRF's `DjangoModelPermissions` intentionally allows GET
   without a view permission. Added `DjangoModelPermissionsWithView` so staff
   reads require `view_*`; covered by tests.
2. **OTP attempt rollback:** raising `OTPInvalidError` inside
   `transaction.atomic()` rolled back failed-attempt counters, allowing
   unlimited guesses. `verify_otp` now records failure state inside the
   transaction and raises after commit; covered by tests.
3. **Group create response:** a freshly created group lacked the queryset
   annotation, so `customer_count` was missing. Switched to a serializer method
   that falls back to `customers.count()`.
4. **Staff login status:** credential failure returned `403` instead of `401`
   because the view had no authentication classes. Added JWT authentication to
   preserve the Bearer challenge and return `401`.
5. **OpenAPI noise:** `logout-all` lacked a request serializer and address views
   queried `request.user` during schema generation. Added `request=None` and a
   `swagger_fake_view` guard; schema validation is now clean.

## 9. Honest limitations and unverified items

The following remain **unverified or not implemented** and must not be treated
as production-ready:

- **Docker:** not installed here. Compose and the Dockerfile were not built or
  run; the Sprint 0 build fix remains unverified in an actual image.
- **Redis:** no live Redis server. DRF scoped throttles use LocMem in tests;
  live Redis throttle behavior, key prefixes and failure modes were not tested.
  Celery broker/result backend behavior was not exercised.
- **Celery worker/beat:** not run. Celery is configured and eager tests pass, but
  worker/beat startup, retries and scheduling are unverified. OTP SMS sending is
  synchronous, not a Celery task.
- **Linux production execution:** not run. Gunicorn/WSGI/ASGI and the production
  container were not started on Linux.
- **Nginx/TLS:** the Nginx config remains an untested HTTP reverse-proxy sample;
  TLS termination, certificates, real domain and static/media serving were not
  verified. HSTS is disabled by default and must only be enabled after TLS is
  proven.
- **CI:** no CI pipeline exists. All results are local.
- **Load/concurrency:** no load or concurrency test was run. OTP advisory-lock
  logic is unit-tested but not stress-tested; race behavior under real parallel
  traffic is unverified.
- **Backup/restore:** no backup/restore drill was performed.
- **Browser E2E:** no browser end-to-end test exists; API tests use DRF's test
  client.
- **Real SMS provider:** none selected or integrated. Production OTP returns
  `503` until the owner approves a provider and a real integration is tested.
  SMS content, delivery receipts, retries and provider-side rate limits are
  unverified.
- **IP handling:** per-IP limits use `REMOTE_ADDR`. Proxy-aware client IP
  extraction (e.g. trusted `X-Forwarded-For` behind Nginx) is deferred until the
  deployment topology is verified.
- **Token revocation:** access tokens remain valid until expiry after
  `logout-all`; refresh tokens are blacklisted. Immediate access revocation
  would require a denylist/version check and was not implemented.
- **Customer group assignment/audit:** group assignment API and group-change
  audit trail are not implemented; group changes must be audited before being
  exposed.
- **Staff customer writes:** staff customer API is read-only. No staff-side
  customer editing/deactivation API exists.
- **Role permissions:** `seed_roles` creates groups only; no default permission
  mapping was invented. The owner must define role permissions.
- **Permissions in `/users/me/`:** staff role groups have no permissions by
  default, so the permission list is intentionally empty until mapped.
- **Customer passwords:** optional and not implemented as a login factor;
  auto-created customers have unusable passwords. Password reset/change for
  customers does not exist.
- **Admin/session security:** Django admin remains session-authenticated with
  the standard admin login; staff OTP is only enforced on the API staff login,
  not on Django admin. This gap must be addressed before production hardening.
- **Local PostgreSQL:** the workspace cluster is a convenience, not a supported
  production service.
- **Coverage scope:** 88% excludes migrations, test settings and production
  settings lines executed only in subprocesses; production validation is
  covered by isolated subprocess tests but is not a deployment test.
- **No dependency vulnerability scanner** was run in this sprint.

Additionally, the following Sprint 0 limitations remain tracked exactly as
before: Docker, Redis, Celery worker/beat, Linux production execution,
Nginx/TLS, CI, load testing, backup/restore and browser E2E.

## 10. Decisions applied and decisions still needed

Applied Sprint 1 decisions:

- Customer auth = phone + OTP; customer passwords optional/non-mandatory.
- Admin/staff auth = password + OTP on the API.
- Provider-independent SMS interface; console/mock only in development/tests.
- OTP expiry, cooldown, attempt limits, rate limiting, one-time consumption and
  enumeration protection.
- PostgreSQL remains the primary/reference database.
- Comprehensive auth, permission, profile, address and security tests.

Still needed from the owner:

1. Select and approve a real SMS provider (and its credentials/contract).
2. Confirm the exact printing-house timezone (currently `Asia/Tehran`).
3. Provide a Redis and CI environment so live throttling, Celery and automated
   pipelines can be verified.
4. Define the staff role-to-permission mapping (groups exist; permissions do
   not).
5. Decide whether Django admin should also enforce staff OTP before production.
6. Approve customer group assignment/audit requirements before exposing group
   changes.

## 11. Next step

Sprint 2 has **not** been started. Per the execution restrictions, work stops
here and waits for explicit owner approval of Sprint 1. After approval, the next
sprint should begin with Catalog only, after resolving or explicitly accepting
the limitations above.
