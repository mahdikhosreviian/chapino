# Chapino — سامانه چاپ حرفه‌ای تک‌شعبه

**Chapino** یک پلتفرم کامل برای مدیریت یک کسب‌وکار چاپ حرفه‌ای است: از دریافت استعلام و قیمت‌گذاری سفارش چاپ تا پیش‌ازچاپ، تولید، انبار، مالی، ارسال و پشتیبانی مشتری.

## معرفی کلی

این مخزن شامل بک‌اند و سه فرانت‌اند مستقل است:

| بخش | توضیح |
|---|---|
| `backend/` | بک‌اند Django REST Framework با معماری ماژولار و API نسخه‌دار |
| `studio/` | استودیو مشتری و کارکنان با Vite + React (فارسی و RTL) — شامل ابزار طراحی/پیش‌نمایش محصولات چاپی |
| `webapp/` | وب‌اپ مدیریتی با Vite + React + TypeScript |
| `frontend/` | فرانت‌اند Next.js |
| `docs/` | مستندات اسپرینت‌ها، معماری، تصمیمات مالک و گزارش‌ها |
| `infrastructure/` | فایل‌های زیرساخت و استقرار |

### امکانات اصلی بک‌اند

- **حساب‌ها و مشتریان:** کاربران، نقش‌ها، مشتریان حقیقی/حقوقی و سازمان‌ها
- **کاتالوگ محصولات:** محصولات چاپی، دسته‌بندی و ویژگی‌ها (شامل دستور seed کاتالوگ با ۴۶ محصول منتخب)
- **موتور قیمت‌گذاری نسخه‌دار:** محاسبه قیمت بر اساس مشخصات سفارش و نسخه‌های قیمت
- **سفارش‌ها:** ثبت، پیگیری وضعیت و تاریخچه سفارش
- **فایل و پیش‌ازچاپ:** مدیریت فایل‌های طراحی، آرت‌ورک استودیو و بررسی پیش‌ازچاپ
- **تولید:** ماشین‌آلات، کارهای تولیدی و برنامه‌ریزی
- **انبار و خرید:** موجودی مواد، تأمین‌کنندگان و سفارش خرید
- **مالی و ارسال:** فاکتور، پرداخت، هزینه‌ها و تحویل
- **CRM و پشتیبانی:** مخاطبان، یادداشت‌ها، فعالیت‌ها، تیکت‌ها و گفتگوها
- **اعلان‌ها و گزارش‌ها:** قالب‌های اعلان، گزارش‌های مدیریتی و خروجی CSV
- **امنیت و حسابرسی:** لاگ‌های Append-Only رویدادهای امنیتی و دسترسی به داده، OpenAPI
- **تست و کیفیت:** مجموعه بزرگ تست‌های pytest شامل تست‌های E2E، بار، پشتیبان‌گیری/بازیابی PostgreSQL و بررسی امنیتی

## اجرا (خلاصه)

```powershell
cd Chapino
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements\development.txt
cd backend
..\.venv\Scripts\python.exe manage.py migrate
..\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

فرانت‌اندها هر کدام README مستقل خود را دارند (`studio/README.md`، `webapp/README.md`، `frontend/README.md`).

> وضعیت: اسپرینت ۹ پیاده‌سازی و به‌صورت محلی تأیید شده است؛ استقرار روی staging/production و تصمیم‌های مربوط به ارائه‌دهنده‌های واقعی بر عهده مالک پروژه است.

---

## English — Backend details

Backend for **Chapino**, a single-branch professional printing business.

This repository currently contains **Sprint 9**: the Sprint 0 skeleton,
Sprint 1 accounts/customers, Sprint 2 catalog, the Sprint 3 versioned pricing
engine with its API and minimal append-only audit trail, Sprint 4 Orders,
Sprint 5 Files & Prepress, Sprint 6 Production, Machines & Inventory,
Sprint 7 Purchasing, Finance & Delivery, Sprint 8 CRM/Organizations, Support,
Notifications, Reports and expanded Audit/Security/Data-Access logs, and
Sprint 9 integration/E2E verification, bounded load smoke, disposable
PostgreSQL backup/restore drill, security/dependency review and fail-closed
staging preparation.

Sprint 8 extends customers with CRM contacts/tags/internal notes/discounts
(records only, not applied to pricing)/append-only activities,
organizations/memberships/seeded roles and fail-closed customer credit, adds
13-event notification templates/providers/preferences/deliveries with Celery
retry, adds the support app (tickets, messages, private attachments,
conversations and moderation), adds the reports app (14 management reports
with domain permissions, 6 own-customer reports, CSV-only permissioned celery
exports) and expands audit with append-only `SecurityEvent`/`DataAccessLog`
query APIs. Sprint 9 adds full-stack API E2E journeys for customer and staff
panels, an OpenAPI panel contract test, a bounded read-only load tool with a
real local smoke, a disposable PostgreSQL backup/restore drill tool with a
real local drill, a local security/dependency review (OSV snapshot: 47 pinned
packages, 0 known vulnerable; 10 outdated packages, none upgraded), fail-closed
staging settings and staging readiness documentation.

After the Sprint 9 baseline, the workspace also contains standalone frontend
implementations under `studio/` (Vite + React Persian RTL customer and staff
UI, the latest workspace addition), `frontend/` (Next.js) and `webapp/`
(Vite + React TypeScript). Backend additions since Sprint 9 include the seeded
catalog command (`seed_catalog_products`, 46 curated quote-required products),
public catalog pagination/filtering updates and private quote-request artwork
(`design_mode` studio/upload, `QuoteArtwork`, migration
`pricing.0004_quote_artwork`) that is copied into order files after conversion.
See `studio/README.md` and the other frontend READMEs for their scope and
verification steps.

> Status: Sprint 9 is implemented, locally verified and awaiting explicit
> project-owner acceptance and separate deployment decisions. No commit, push,
> tag, branch, stash or deployment has been performed. Staging/production
> infrastructure, dependency upgrades, real providers, the deferred
> comprehensive Sprint 3/4 audit and all policy-dependent behavior remain
> owner decisions and fail closed.

## Verified environment

| Component | Version |
| --- | --- |
| OS | Windows 10 (10.0.19045) |
| Python | 3.13.9 (virtual environment in `backend/.venv`) |
| Django | 5.2.20 (5.2 LTS) |
| Django REST Framework | 3.18.3 |
| djangorestframework-simplejwt | 5.5.1 |
| PyJWT | 2.15.1 |
| drf-spectacular | 0.30.0 |
| django-cors-headers | 4.9.0 |
| django-filter | 25.2 |
| psycopg | 3.3.10 |
| redis-py | 7.4.1 |
| Celery | 5.7.0 |
| tzdata | 2026.6 |
| PostgreSQL | 17.12 |
| pytest / pytest-django | 9.2.0 / 4.14.0 |
| gunicorn (production only) | 27.0.1 |

Redis 7 is declared in `docker-compose.yml`. A live Redis server and Docker
were not available in this workspace, so cache-backed throttles and Celery were
verified with local test infrastructure; Celery used eager execution in tests.
The Sprint 9 bounded load smoke also ran locally with LocMemCache because no
local Redis is running on port 6379; staging settings fail closed unless
Redis/Celery and readiness checks are explicit. See
`docs/sprint-0-report.md`, `docs/sprint-1-report.md`,
`docs/sprint-3-report.md`, `docs/sprint-9-staging-readiness.md` and
`docs/sprint-9-security-review.md` for precise, tracked limitations. Sprint 9
completed a read-only dependency review: 47 pinned packages queried against
OSV, 0 vulnerable; 10 packages have newer releases (no upgrade performed).

## Repository layout

```text
Chapino/
├── backend/
│   ├── apps/
│   │   ├── accounts/          # User, OTP challenges, staff profiles, auth/JWT API, security hooks
│   │   ├── audit/             # Append-only audit/security/data-access logs, triggers, query APIs, read-only admin
│   │   ├── catalog/           # Categories, products, attributes, options, variants, public/staff APIs
│   │   ├── common/            # BaseModel, health API, logging, middleware, Celery tasks
│   │   ├── customers/         # Customer, addresses, groups, CRM contacts/notes/tags/discounts/activities, organizations/roles/members, fail-closed credit
│   │   ├── files/             # Private storage, resumable uploads, versions, grants
│   │   ├── inventory/         # Materials, warehouses/locations/lots, stock ledger, reservations, counts
│   │   ├── machines/          # Machines, capabilities, compatibility, maintenance, downtime, operators, logs
│   │   ├── delivery/          # Shipping providers/rates, shipments, snapshots, dispatch, confirmations
│   │   ├── finance/           # Cash accounts, ledger, payments, invoices, receivables, refunds, gateway
│   │   ├── notifications/     # SMS abstraction, providers/templates/preferences/notifications/deliveries, Celery retry
│   │   ├── orders/            # Orders: conversion, revisions, cancellation, notes, APIs
│   │   ├── prepress/          # Profiles, inspections, issues, approvals, readiness
│   │   ├── pricing/           # Decimal/DSL/inputs, models, migrations/triggers, services, API
│   │   ├── production/        # Stage templates, production jobs/stages, assignments, QC, outsourcing, cost
│   │   ├── purchasing/        # Suppliers/contacts/products, inquiries, POs, receipts, supplier invoices/payments
│   │   ├── reports/           # 14 management reports + 6 customer reports, CSV Celery exports
│   │   └── support/           # Tickets, messages, private attachments, conversations, append-only moderation
│   ├── config/
│   │   ├── settings/          # base / development / test / production / staging
│   │   ├── api_urls.py        # /api/v1/ routes, schema and docs
│   │   ├── celery.py
│   │   ├── urls.py
│   │   ├── views.py           # JSON API error handlers (400/403/404/500)
│   │   ├── asgi.py
│   │   └── wsgi.py
│   ├── requirements/          # pinned direct dependencies + lock.txt (unchanged in Sprint 9)
│   ├── tests/                 # Sprint 0-9 pytest suite incl. E2E/staging/load/backup tests
│   ├── Dockerfile
│   ├── manage.py
│   └── pyproject.toml
├── scripts/
│   ├── load_test.py           # Bounded read-only load smoke tool
│   └── backup_restore_drill.py # Disposable PostgreSQL backup/restore drill tool
├── docs/
│   ├── architecture.md
│   ├── sprint-0-report.md
│   ├── sprint-1-report.md
│   ├── sprint-2-report.md
│   ├── sprint-3-plan.md
│   ├── sprint-3-report.md     # Final Sprint 3 report (Phases 1–6)
│   ├── sprint-3-phase-4-report.md
│   ├── sprint-3-phase-5-report.md
│   ├── sprint-3-phase-6-report.md
│   ├── sprint-4-plan.md
│   ├── sprint-4-owner-decisions.md
│   ├── sprint-4-report.md     # Final Sprint 4 report
│   ├── sprint-5-plan.md
│   ├── sprint-5-owner-decisions.md
│   ├── sprint-5-report.md     # Final Sprint 5 report
│   ├── sprint-6-plan.md
│   ├── sprint-6-owner-decisions.md
│   ├── sprint-6-report.md     # Final Sprint 6 report
│   ├── sprint-7-plan.md
│   ├── sprint-7-owner-decisions.md
│   ├── sprint-7-report.md     # Final Sprint 7 report
│   ├── sprint-8-plan.md
│   ├── sprint-8-owner-decisions.md
│   ├── sprint-8-report.md     # Final Sprint 8 report
│   ├── sprint-9-plan.md
│   ├── sprint-9-owner-decisions.md
│   ├── sprint-9-security-review.md
│   ├── sprint-9-dependency-scan.json
│   ├── sprint-9-staging-readiness.md
│   ├── sprint-9-report.md     # Final Sprint 9 report
│   └── open-decisions-and-debt-register.md
├── infrastructure/nginx/nginx.conf
├── docker-compose.yml
├── .env.example
├── .env.staging.example
└── .gitignore
```

## Quick start with Docker Compose

Docker Compose is the intended development topology (PostgreSQL, Redis,
backend, Celery worker and beat).

```powershell
Copy-Item .env.example .env
# Edit .env: set a long DJANGO_SECRET_KEY and a non-empty POSTGRES_PASSWORD.
docker compose up --build
```

Then open:

- API root: <http://localhost:8000/api/v1/>
- Swagger UI: <http://localhost:8000/api/v1/docs/>
- Health live/ready: <http://localhost:8000/api/v1/health/live/> and
  <http://localhost:8000/api/v1/health/ready/>

The Compose backend service runs migrations before starting the development
server. This is a development configuration only. Development uses the console
SMS provider by default; OTP codes are printed to the backend console and are
never sent by a real provider.

## Local setup without Docker (Windows)

Prerequisites: Python 3.13, PostgreSQL 17 and (for Celery workers) Redis 7.
SQLite is not accepted as the reference database for tests or acceptance.

```powershell
# 1. Environment file
Copy-Item .env.example .env
# Edit .env and set DJANGO_SECRET_KEY, POSTGRES_* and REDIS_URL.

# 2. Virtual environment
C:\ProgramData\anaconda3\python.exe -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements\development.txt

# 3. PostgreSQL database and role (example; replace the password)
#    CREATE USER chapino WITH PASSWORD '<dev-password>';
#    ALTER USER chapino CREATEDB;
#    CREATE DATABASE chapino_dev OWNER chapino;

# 4. Migrate and run
cd backend
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000

# 5. Optional: create the staff role groups (no permissions are assigned).
.venv\Scripts\python.exe manage.py seed_roles

# 6. Optional: seed curated quote-required catalog products (idempotent;
#    existing seeded products are skipped unless --refresh is passed).
.venv\Scripts\python.exe manage.py seed_catalog_products

# 7. Optional: local Celery (requires Redis). Celery does not load .env,
#    so select the settings module explicitly before starting it.
$env:DJANGO_SETTINGS_MODULE = "config.settings.development"
.venv\Scripts\python.exe -m celery -A config worker -l info
# in another terminal, for scheduled tasks:
.venv\Scripts\python.exe -m celery -A config beat -l info
```

The test runner creates and destroys a separate PostgreSQL test database
(`test_chapino` by default, configurable with `POSTGRES_TEST_DB`). The role must
have `CREATEDB` for this.

## Tests

```powershell
cd backend
.venv\Scripts\python.exe -m coverage run --branch -m pytest -q
.venv\Scripts\python.exe -m coverage report --include="apps/pricing/*" --sort=cover
.venv\Scripts\python.exe -m coverage report --sort=cover
```

Sprint 7 result: **754 passed** on PostgreSQL with **91% overall branch
coverage** (Sprint 0–6 baseline of 693 tests preserved, plus 61 Sprint 7 tests
across 9 files: APIs, purchasing/finance/delivery services, true-concurrency,
PostgreSQL migration/trigger, OpenAPI, rate-limit and cross-domain
integration). No test was deleted, skipped, xfailed or weakened; SQLite was not
used. Test settings use locmem cache, eager Celery, a mock SMS
provider and an isolated temporary `PRIVATE_MEDIA_ROOT` per test so the suite
does not require Redis, a real SMS provider or shared file storage; that is a
deliberate unit/integration trade-off, not a replacement for live Redis,
worker/beat or storage integration tests. The suite includes direct production
settings validation in isolated subprocesses.

Sprint 8 result: **898 passed in 919.07s (15:19)** on PostgreSQL via
`pytest -q --create-db`, preserving the 754 Sprint 0-7 tests plus **144 new
tests** across 10 files (`test_sprint8_audit.py` 31,
`test_sprint8_customers.py` 32, `test_sprint8_concurrency.py` 15,
`test_sprint8_hooks.py` 8, `test_sprint8_migrations.py` 6,
`test_sprint8_notifications.py` 25, `test_sprint8_openapi.py` 2,
`test_sprint8_rate_limit.py` 6, `test_sprint8_reports.py` 8,
`test_sprint8_support.py` 11). No coverage percentage was measured for
Sprint 8.

Sprint 9 targeted result: **124 passed in 205.20s (3:25)** on PostgreSQL via
`pytest -q tests/test_sprint9_e2e.py tests/test_sprint9_staging.py
tests/test_sprint9_load_tool.py tests/test_sprint9_backup_tool.py --create-db`
(E2E 4, staging settings 57, load tool 37, backup tool 26). Sprint 9 final full
PostgreSQL suite: **1022 passed in 1526.33s (0:25:26)** via
`pytest -q --create-db` on PostgreSQL (Sprint 0-8 baseline of 898 preserved
plus 124 Sprint 9 tests; log `%TEMP%\opencode_sprint9_full_regression.log`).
No test was deleted, skipped, xfailed or weakened; SQLite was not used.

Useful checks:

```powershell
.venv\Scripts\python.exe manage.py check
.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m compileall -q apps config
.venv\Scripts\python.exe manage.py spectacular --validate --file schema.yaml
```

Final static/schema checks were clean (`manage.py check` no issues,
`makemigrations --check --dry-run` no changes, `pip check` no broken
requirements, `compileall` exit 0, `spectacular --validate --fail-on-warn`
valid schema with 317 paths / 481 operations; 117 operations carry
`Idempotency-Key`). A temporary check-only
`check --deploy --fail-level WARNING --settings=config.settings.production`
reported no issues; it is a settings-system check, not a deployment or
production verification. Sprint 9 also ran a real disposable PostgreSQL
backup/restore drill and a bounded local read-only load smoke (60 requests, 3
paths, 4 concurrency, 60 HTTP 200, 0 errors); exact results are in
`docs/sprint-9-report.md` and `docs/sprint-9-staging-readiness.md`.

## API endpoints in Sprint 1

Authentication and JWT:

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/customer/otp/request/` | Public (throttled) | Request a customer login/registration code |
| POST | `/api/v1/auth/customer/otp/verify/` | Public (throttled) | Consume the code; register unknown phones; issue JWT |
| POST | `/api/v1/auth/staff/login/` | Public (throttled) | Validate staff username/password and send OTP |
| POST | `/api/v1/auth/staff/otp/verify/` | Public (throttled) | Consume the staff OTP and issue JWT |
| POST | `/api/v1/auth/token/refresh/` | Public (throttled) | Rotate a refresh token |
| POST | `/api/v1/auth/logout/` | Public (throttled) | Blacklist one refresh token |
| POST | `/api/v1/auth/logout-all/` | Bearer JWT | Blacklist every outstanding refresh token |
| GET | `/api/v1/users/me/` | Bearer JWT | Current user summary and permissions |

Customer self-service:

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/customers/me/` | Customer JWT | Read own customer profile |
| PATCH | `/api/v1/customers/me/` | Customer JWT | Update own profile (phone and group are read-only) |
| GET | `/api/v1/customers/me/addresses/` | Customer JWT | List own addresses |
| POST | `/api/v1/customers/me/addresses/` | Customer JWT | Create an address; the first becomes default |
| GET | `/api/v1/customers/me/addresses/{id}/` | Customer JWT | Read one own address |
| PATCH | `/api/v1/customers/me/addresses/{id}/` | Customer JWT | Update one own address |
| DELETE | `/api/v1/customers/me/addresses/{id}/` | Customer JWT | Delete one own address |

Staff-only (requires the matching Django model permission):

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/customers/` | Staff JWT + `view_customer` | List/search/filter customers |
| GET | `/api/v1/customers/{id}/` | Staff JWT + `view_customer` | Customer detail with addresses |
| GET/POST | `/api/v1/customer-groups/` | Staff JWT + view/add permission | List/create customer groups |
| GET/PATCH/DELETE | `/api/v1/customer-groups/{id}/` | Staff JWT + view/change/delete permission | Retrieve/update/delete a group |

Meta and health endpoints are unchanged:

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/api/v1/` | Public | API name/version/status |
| GET | `/api/v1/health/live/` | Public | Liveness (no dependency check) |
| GET | `/api/v1/health/ready/` | Public | Readiness (PostgreSQL; cache optional) |
| GET | `/api/v1/schema/` | Public | OpenAPI 3 schema |
| GET | `/api/v1/docs/` | Public | Swagger UI |
| GET | `/api/v1/redoc/` | Public | ReDoc |
| — | `/admin/` | Django admin | Staff only |

`/admin/` and session authentication remain available for Django admin. All
business APIs authenticate with Bearer JWT by default, except the explicitly
public read-only catalog endpoints.

## Catalog API endpoints in Sprint 2

Public catalog (anonymous read-only, active/published records only):

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/v1/catalog/categories/` | List active categories (search/order) |
| GET | `/api/v1/catalog/categories/{id}/` | Active category detail |
| GET | `/api/v1/catalog/production-methods/` | List active production methods |
| GET | `/api/v1/catalog/production-methods/{id}/` | Active method detail |
| GET | `/api/v1/catalog/products/` | Published active products; filter by `category`, `category_code`, `availability_status`, `production_method`; search/order |
| GET | `/api/v1/catalog/products/{id}/` | Published product detail (attributes schema/presets, options, variants, images, public documents) |

Out-of-stock products remain publicly discoverable while active, published and
in an active category. Public responses never expose `supplier_source`,
`supplier_lead_time_days`, unpublished products, inactive child records or
non-public documents.

Staff catalog management (staff JWT + matching model permission; reads require
`view_*`, create `add_*`, update `change_*`, delete `delete_*`; all writes use
`POST`/`PATCH`/`DELETE`, no `PUT`):

| Endpoint under `/api/v1/catalog/admin/` | Model permission prefix | Notes |
| --- | --- | --- |
| `categories/`, `categories/{id}/` | `productcategory` | Cycle prevention; delete in use → `409 category_in_use` |
| `production-methods/`, `production-methods/{id}/` | `productionmethod` | Delete linked → `409 production_method_in_use` |
| `products/`, `products/{id}/` | `product` | All six availability statuses; `DELETE` archives (`is_active=False`, `is_published=False`) |
| `product-production-methods/`, `.../{id}/` | `productproductionmethod` | Unique product/method link |
| `attributes/`, `attributes/{id}/` | `productattribute` | Dynamic attribute schema definition |
| `attribute-values/`, `attribute-values/{id}/` | `productattributevalue` | Product-level preset/default only |
| `option-groups/`, `option-groups/{id}/` | `productoptiongroup` | Delete referenced by variant → `409 catalog_item_in_use` |
| `options/`, `options/{id}/` | `productoption` | Same delete protection |
| `option-values/`, `option-values/{id}/` | `productoptionvalue` | Symmetric same-product incompatibility rules |
| `variants/`, `variants/{id}/` | `productvariant` | Unique option-value combination per product |
| `images/`, `images/{id}/` | `productimage` | URL metadata only; backend never fetches it |
| `documents/`, `documents/{id}/` | `productdocument` | URL metadata only; `is_public=False` by default |

Sprint 2 migrations seed 15 suggested categories and 9 production methods. See
`docs/sprint-2-report.md` for the full permission matrix, validation behavior and
verification evidence.

## Pricing API endpoints in Sprint 3

From `backend`, run `python manage.py check_catalog_prices` to list public
products with missing or overlapping general tariffs by SKU and name. Add
`--strict` to return a nonzero exit code for gaps, overlaps or an empty catalog.
This read-only check uses database time. Group-specific rates do not count as
general coverage. Test price calculations separately with representative inputs.

When issuing a quote from a request, omit `quantity` to use the customer's
requested quantity (otherwise 1). An explicit quantity must match an integer
quantity supplied in the product specifications. Retries must preserve the
decision reason and effective quantity.

All routes live under `/api/v1/pricing/` (33 paths / 62 operations in the
OpenAPI schema). Every pricing endpoint requires authentication: an active
customer profile for customer routes or active staff with the exact Django /
pricing permissions for staff routes. There are no anonymous/guest quotes, no
public estimate endpoint and no customer direct quote-creation endpoint; quote
issuance is staff-only or through staff review of a customer quote request.
Calculations run only in backend services using `Decimal` and integer Toman
totals; snapshots and audit rows are immutable and redacted per audience.

Customer routes (customer JWT, own records only; cross-customer or missing IDs
return generic 404):

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `quotes/` | List own quotes (redacted summary) |
| `GET` | `quotes/{id}/` | Own quote detail with visible breakdown only; no raw snapshot/hash/internal breakdown/notes |
| `POST` | `quotes/{id}/accept/` | Accept own issued, unexpired quote; mandatory `Idempotency-Key`; no client amount accepted |
| `GET`, `POST` | `quote-requests/` | List own requests / submit a review request for a product or service code; mandatory `Idempotency-Key` on `POST` |
| `GET` | `quote-requests/{id}/` | Own request detail |

Staff configuration routes (active staff + per-model `pricing.view_*`,
`add_*`, `change_*`/`delete_*` model permissions; detail routes use `PATCH`, no
`PUT`):
`admin/service-codes/`, `admin/rules/`, `admin/versions/` (plus
`admin/versions/{id}/publish/` and `.../retire/` with exact
`pricing.publish_pricingruleversion` / `pricing.retire_pricingruleversion`),
`admin/formulas/`, `admin/components/`, `admin/tiers/`, `admin/discounts/`,
`admin/surcharges/`, `admin/conditions/` (each with list/create and detail
GET/PATCH/DELETE, except versions have no delete and support draft-only PATCH).
Configuration/version/tier writes are transactional, audited and service-backed;
they do **not** take an `Idempotency-Key`. Published/retired version content and
frozen quote rows are protected by PostgreSQL triggers. Django admin pricing and
audit registrations are read-only/disabled for writes.

Staff quote and quote-request routes (active staff + exact permission; all
`POST` actions require `Idempotency-Key`):

| Method | Path | Permission |
| --- | --- | --- |
| `GET`, `POST` | `admin/quotes/` | `pricing.view_pricequote` / `pricing.add_pricequote` (issue quote) |
| `GET` | `admin/quotes/{id}/` | `pricing.view_pricequote` |
| `POST` | `admin/quotes/{id}/accept/` | `pricing.change_pricequote` (accept on behalf of customer) |
| `POST` | `admin/quotes/{id}/override/` | `pricing.manual_override_pricequote`; mandatory non-blank reason and request ID, 64-hex expected snapshot hash, integer Toman target >= minimum floor |
| `GET`, `POST` | `admin/quote-requests/` | `pricing.view_pricequoterequest` / `pricing.change_pricequote` (staff submit) |
| `GET` | `admin/quote-requests/{id}/` | `pricing.view_pricequoterequest` |
| `POST` | `admin/quote-requests/{id}/reject/` | `pricing.change_pricequoterequest` |
| `POST` | `admin/quote-requests/{id}/issue/` | `pricing.change_pricequoterequest` |

The 8 mandatory-`Idempotency-Key` actions are: customer quote accept, customer
quote-request create, staff quote create, staff quote accept, staff override,
staff quote-request create, staff quote-request reject and staff quote-request
issue. Replaying the same actor/operation/key/payload returns the original
result; a changed payload returns `409 idempotency_conflict`. Services also
enforce exact permissions and ownership as defence in depth.

Pricing throttle scopes (defaults in `config/settings/base.py`; optional
`DRF_THROTTLE_PRICING_*` environment overrides exist there, while
`.env.example` was intentionally left unchanged; test settings raise all scopes
to `10000/min`):
`pricing_read` 120/min, `pricing_request` 20/min, `pricing_accept` 20/min,
`pricing_config` 120/min, `pricing_config_write` 30/min, `pricing_override`
10/min, `pricing_request_review` 30/min. Exceeded limits return the structured
`429 throttled` envelope with `Retry-After`. Throttles are cache-backed and
require Redis for multi-instance production guarantees; Redis was not verified
locally.

Configuration/manual pricing errors are mapped to safe structured codes (no SQL,
stack traces or internal costs) and actions are written to the append-only
`AuditLog` in the same transaction. No real tariff, price, discount, formula,
minimum, validity policy or service-code allow-list data is seeded; all tests
use synthetic fixtures. No staff role is automatically assigned pricing
permissions. See `docs/sprint-3-report.md` for the complete permission matrix,
contracts, migrations, security findings and limitations.

## Orders API endpoints in Sprint 4

All routes live under `/api/v1/orders/` (15 paths in the OpenAPI schema). Every
order endpoint requires authentication: an active customer profile for customer
routes or active staff with the exact Django order permissions for staff
routes. There are no guest/anonymous order routes; guest ordering remains
disabled. Customer routes are owner-scoped and return generic 404s for
cross-owner/missing IDs.

Customer routes (customer JWT, own orders only):

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `orders/` | List own orders (filters/search/ordering/pagination, redacted) |
| `POST` | `orders/from-quote/` | Convert own accepted unexpired quote; mandatory `Idempotency-Key`; no client prices/totals |
| `GET` | `orders/{id}/` | Own order detail with current revision/snapshots/notes/history |
| `GET` | `orders/{id}/cancellation-requests/` | Own cancellation request history |
| `POST` | `orders/{id}/cancellation-requests/` | Request pre-production cancellation; mandatory reason; `Idempotency-Key` |
| `POST` | `orders/{id}/cancellation-requests/{request_id}/withdraw/` | Withdraw own pending request; `Idempotency-Key` |

Staff routes (active staff + exact codenames, admin read-only):

| Method | Path | Permission |
| --- | --- | --- |
| `GET` | `admin/` | `orders.view_order` |
| `POST` | `admin/from-quote/` | `orders.convert_pricequote` (explicit `in_person`/`admin_created` + fulfillment mode) |
| `GET` | `admin/{id}/` | `orders.view_order` |
| `POST` | `admin/{id}/transition/` | `orders.change_orderstatus` (active hold/resume only; other transitions fail closed) |
| `POST` | `admin/{id}/revisions/` | `orders.revise_order` (metadata or new accepted-quote priced revision) |
| `POST` | `admin/{id}/notes/` | `orders.add_ordernote` (explicit `internal`/`customer_visible`) |
| `GET` | `admin/{order_id}/cancellation-requests/` | `orders.view_order` |
| `POST` | `admin/{id}/cancellation-requests/{request_id}/approve/` | `orders.review_order_cancellation` |
| `POST` | `admin/{id}/cancellation-requests/{request_id}/reject/` | `orders.review_order_cancellation` |
| `POST` | `admin/{id}/cancellation-requests/{request_id}/withdraw/` | `orders.request_order_cancellation` (own staff-created request only) |

Exact permission codenames: `orders.view_order`,
`orders.convert_pricequote`, `orders.change_orderstatus`,
`orders.revise_order`, `orders.add_ordernote`,
`orders.request_order_cancellation`, `orders.review_order_cancellation`. No
permission is auto-assigned; admin is read-only. The 11 state-changing `POST`
routes require `Idempotency-Key`; replays with the same actor/operation/key and
payload return the original result and a changed payload returns
`409 idempotency_conflict`.

Orders copy accepted immutable Sprint 3 quote snapshots/hashes/totals exactly
(no recalculation, no client prices), store immutable revisions with canonical
contact/address snapshots, and preserve historical data across later catalog or
pricing changes. Active Sprint 4 statuses are `awaiting_payment`, `on_hold`,
`cancellation_requested` and `cancelled`; other statuses/transitions are
reserved and fail closed. Pre-production cancellation supports request,
withdraw, approve and reject with mandatory reasons, one pending request per
order, no staff self-approval and a post-production fail-closed guard; no refund
is executed or simulated. Order throttle scopes: `orders_read` 120/min,
`orders_convert` 20/min, `orders_mutation` 60/min, `orders_cancel_request`
20/min, `orders_cancel_review` 30/min, with optional
`DRF_THROTTLE_ORDERS_*` environment overrides documented in `.env.example`;
exceeded limits return the structured `429 throttled` envelope with
`Retry-After`. No `orders_reorder` scope exists. Reorder, multi-destination
orders, custom/out-of-catalog order workflow, tax/VAT, shipping-rate calculation
and refund execution remain out of scope. See `docs/sprint-4-report.md` and
`docs/sprint-4-owner-decisions.md`.

## Files & Prepress API endpoints in Sprint 5

All routes live under `/api/v1/files/` (16 paths) and `/api/v1/prepress/`
(11 paths). Customer routes require an active customer profile and are
owner-scoped with generic 404s for cross-owner/missing IDs; staff routes
require active staff with exact codenames and no automatic permission grants.
Admin registrations are read-only/disabled for writes.

Files customer routes (customer JWT, own records only):

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `files/` | List own design files |
| `GET` | `files/{id}/` | Own design file detail with versions |
| `GET` | `files/{id}/versions/compare/` | Compare version metadata/checksum/size/format |
| `POST` | `files/upload-sessions/` | Create resumable upload session; `Idempotency-Key` |
| `GET` | `files/upload-sessions/{id}/` | Upload session progress |
| `PUT` | `files/upload-sessions/{id}/chunks/{index}/` | Upload raw chunk; optional `X-Chunk-SHA256` |
| `POST` | `files/upload-sessions/{id}/complete/` | Assemble/verify/store file; `Idempotency-Key` |
| `POST` | `files/versions/{id}/download-grants/` | Create short-lived single-use download grant; `Idempotency-Key` |

Files capability and staff routes:

| Method | Path | Auth / permission |
| --- | --- | --- |
| `GET` | `files/download-grants/{id}/?token=...` | Public opaque single-use capability (throttled) |
| `GET` | `files/admin/files/`, `files/admin/files/{id}/` | `files.view_designfile` |
| `POST` | `files/admin/upload-sessions/` | `files.upload_designfile`; `Idempotency-Key` |
| `GET` | `files/admin/upload-sessions/{id}/` | `files.upload_designfile` |
| `PUT` | `files/admin/upload-sessions/{id}/chunks/{index}/` | `files.upload_designfile` |
| `POST` | `files/admin/upload-sessions/{id}/complete/` | `files.upload_designfile`; `Idempotency-Key` |
| `POST` | `files/admin/versions/{id}/download-grants/` | `files.download_designfile`; `Idempotency-Key` |

Prepress customer routes (customer JWT, own order only):

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `prepress/orders/{order_id}/inspections/` | List own order inspections |
| `GET` | `prepress/orders/{order_id}/inspections/{id}/` | Own inspection detail |
| `GET` | `prepress/orders/{order_id}/file-approvals/` | Own approval history |
| `POST` | `prepress/orders/{order_id}/file-approvals/` | Approve exact current version; `Idempotency-Key` |

Prepress staff routes under `/api/v1/prepress/admin/` (exact codenames):

| Method | Path | Permission |
| --- | --- | --- |
| `GET` | `orders/{order_id}/inspections/`, `inspections/{id}/` | `prepress.view_prepressinspection` |
| `POST` | `orders/{order_id}/inspections/` | `prepress.inspect_file`; `Idempotency-Key` |
| `POST` | `inspections/{id}/issues/` | `prepress.inspect_file`; `Idempotency-Key` |
| `POST` | `issues/{id}/resolve/` | `prepress.manage_prepressissue`; `Idempotency-Key` |
| `POST` | `orders/{order_id}/request-revision/` | `prepress.request_file_revision`; `Idempotency-Key` |
| `GET` | `orders/{order_id}/production-readiness/` | `prepress.view_prepressinspection` |
| `GET`, `POST` | `profiles/` | `prepress.view_prepressprofile` / `prepress.manage_prepressprofile` |
| `GET`, `PATCH` | `profiles/{id}/` | `prepress.view_prepressprofile` / `prepress.manage_prepressprofile` |

Files are stored privately under `PRIVATE_MEDIA_ROOT` with server-generated
keys; no public permanent URL exists. Uploaded content is type-sniffed (magic
bytes), not trusted by extension/Content-Type, and finalized versions/checksums
are immutable. Checksums and stored bytes are verified during Celery processing;
no malware scanner is available, so scanning is explicitly not performed and
never claimed clean. Download grants store only an HMAC-derived token hash,
expire using database time and are consumed atomically once. New file versions
revoke active approvals for prior versions (service plus PostgreSQL trigger
backstop). Customer approval requires the owner, mandatory approval text, the
exact current version, a non-revision latest inspection and no open blocking
issues. The staff production-readiness endpoint fails closed until every current
version is processed, inspected and actively approved; Sprint 6 production job
creation/start calls this guard and references exact approved version IDs.

All state-changing files/prepress `POST` routes require `Idempotency-Key`;
replays with the same actor/operation/key/payload return the original result
and changed payloads return `409 idempotency_conflict`. Six throttle scopes:
`files_read` 120/min, `files_upload` 30/min, `files_download` 60/min,
`prepress_read` 120/min, `prepress_mutation` 60/min, `prepress_approval`
20/min, with optional `DRF_THROTTLE_FILES_*`/`DRF_THROTTLE_PREPRESS_*`
environment overrides documented in `.env.example`. Malware scanning, S3/MinIO,
retention/deletion/archival, deep preflight engines and production transitions
remain out of scope. See `docs/sprint-5-report.md` and
`docs/sprint-5-owner-decisions.md`.

## Production, Machines & Inventory API endpoints in Sprint 6

All 68 routes live under `/api/v1/inventory/admin/` (25),
`/api/v1/machines/admin/` (18) and `/api/v1/production/admin/` (25), with 96
operations (51 mutations, 45 reads). Every Sprint 6 endpoint is staff-only and
requires active staff plus exact codenames; there are no customer/anonymous
Sprint 6 routes. Admin registrations are read-only/disabled for writes. All 51
state-changing `POST`/`PATCH` routes require `Idempotency-Key`; strict
serializers reject unknown/read-only fields and client-supplied balances,
statuses, actor fields or totals.

Inventory routes under `/api/v1/inventory/admin/`:

| Method | Path | Permission / notes |
| --- | --- | --- |
| `GET`, `POST` | `material-categories/`, `material-categories/{id}/` | `inventory.view_inventory` / `inventory.manage_inventory_setup` |
| `GET`, `POST` | `warehouses/`, `warehouses/{id}/` | Same setup/read permissions |
| `GET`, `POST` | `locations/`, `locations/{id}/` | Same; location belongs to warehouse |
| `GET`, `POST` | `materials/`, `materials/{id}/` | Same; free-text unit, optional minimum stock and lot tracking |
| `GET`, `POST` | `lots/`, `lots/{id}/` | Same; unique lot code per material |
| `GET` | `balances/` | `inventory.view_inventory`; plain list with physical/reserved/available/low-stock |
| `GET` | `movements/`, `movements/{id}/` | `inventory.view_inventory`; append-only ledger read |
| `POST` | `movements/receipt/`, `movements/transfer/` | `inventory.move_stock`; `Idempotency-Key` |
| `GET`, `POST` | `adjustments/`, `adjustments/{id}/` | `inventory.view_inventory` / `inventory.adjust_stock` |
| `GET`, `POST` | `reservations/`, `reservations/{id}/` | `inventory.view_inventory` / `inventory.reserve_stock` |
| `POST` | `reservations/{id}/release/` | `inventory.reserve_stock`; `Idempotency-Key` |
| `GET`, `POST` | `stock-counts/`, `stock-counts/{id}/` | `inventory.view_inventory` / `inventory.move_stock` |
| `POST` | `stock-counts/{id}/confirm/` | `inventory.adjust_stock`; `Idempotency-Key` |
| `GET` | `usages/`, `usages/{id}/` | `inventory.view_inventory`; append-only read |

Machines routes under `/api/v1/machines/admin/`:

| Method | Path | Permission / notes |
| --- | --- | --- |
| `GET`, `POST` | `machines/`, `machines/{id}/` | `machines.view_machine` / `machines.manage_machine` |
| `GET`, `POST` | `capabilities/`, `capabilities/{id}/` | Same; method/dimension capability |
| `GET`, `POST` | `compatibilities/`, `compatibilities/{id}/` | Same; machine/material compatibility |
| `GET`, `POST` | `operator-assignments/`, `operator-assignments/{id}/` | Same; active operator authorization |
| `POST` | `operator-assignments/{id}/deactivate/` | `machines.manage_machine`; `Idempotency-Key` |
| `GET`, `POST` | `maintenances/`, `maintenances/{id}/` | Same; scheduled maintenance |
| `POST` | `maintenances/{id}/start/`, `maintenances/{id}/complete/` | `machines.manage_machine`; `Idempotency-Key` |
| `GET`, `POST` | `downtimes/`, `downtimes/{id}/` | `machines.view_machine` / `machines.log_downtime` |
| `POST` | `downtimes/{id}/end/` | `machines.log_downtime`; `Idempotency-Key` |
| `GET` | `production-logs/`, `production-logs/{id}/` | `machines.view_machine`; read-only logs opened/closed by production |

Production routes under `/api/v1/production/admin/`:

| Method | Path | Permission / notes |
| --- | --- | --- |
| `GET`, `POST` | `stage-templates/`, `stage-templates/{id}/` | `production.view_productionjob` / `production.manage_stagetemplate` |
| `GET`, `POST` | `jobs/`, `jobs/{id}/` | `production.view_productionjob` / `production.manage_productionjob` |
| `POST` | `jobs/{id}/start/`, `jobs/{id}/pause/`, `jobs/{id}/resume/`, `jobs/{id}/complete/` | `production.execute_production` / `production.manage_productionjob`; `Idempotency-Key` |
| `GET` | `jobs/{id}/estimate/` | `production.view_productionjob`; fails closed when planned durations missing |
| `POST` | `jobs/{id}/actual-cost/` | `production.record_cost`; mandatory reason; `Idempotency-Key` |
| `POST` | `jobs/{job_id}/stages/{stage_id}/assign-machine/` | `production.manage_productionjob`; `Idempotency-Key` |
| `POST` | `jobs/{job_id}/stages/{stage_id}/assign-operator/` | `production.manage_productionjob`; authorized operator; `Idempotency-Key` |
| `POST` | `stages/{id}/start/`, `stages/{id}/pause/`, `stages/{id}/resume/`, `stages/{id}/complete/` | `production.execute_production`; `Idempotency-Key` |
| `GET`, `POST` | `stages/{id}/material-usages/`, `stages/{id}/waste/` | `production.record_materialusage` + `inventory.consume_stock`; `Idempotency-Key` |
| `GET`, `POST` | `jobs/{id}/issues/` | `production.view_productionjob` / `production.manage_productionjob` |
| `POST` | `issues/{id}/resolve/` | `production.manage_productionjob`; `Idempotency-Key` |
| `GET`, `POST` | `jobs/{id}/quality-checks/` | `production.view_productionjob` / `production.manage_qualitycheck` |
| `POST` | `quality-checks/{id}/decide/` | `production.manage_qualitycheck`; status passed/failed; `Idempotency-Key` |
| `GET`, `POST` | `jobs/{id}/outsourcing/` | `production.view_productionjob` / `production.manage_outsourcing` |
| `POST` | `outsourcing/{id}/start/`, `outsourcing/{id}/complete/` | `production.manage_outsourcing`; `Idempotency-Key` |

Exact permission codenames: Inventory `inventory.view_inventory`,
`inventory.manage_inventory_setup`, `inventory.move_stock`,
`inventory.adjust_stock`, `inventory.reserve_stock`, `inventory.consume_stock`;
Machines default `machines.view_machine` plus `machines.manage_machine`,
`machines.log_downtime`; Production default `production.view_productionjob` plus
`production.manage_productionjob`, `production.execute_production`,
`production.record_materialusage`, `production.manage_qualitycheck`,
`production.manage_outsourcing`, `production.manage_stagetemplate`,
`production.record_cost`. No permission is auto-assigned; services repeat
sensitive checks.

Inventory uses an append-only signed Decimal stock ledger with per-material/
location sequence and nonnegative `balance_after` (PostgreSQL trigger enforces
continuity/no update/no delete); reservations are distinct from consumption and
reduce available quantity, not physical balance. Production job creation/start
calls the prepress readiness guard, snapshots exact approved version
ids/checksums, re-verifies at start and does not mutate `Order.status`. Stage
start requires a ready machine with no active downtime/in-progress maintenance,
an active machine assignment, an authorized active operator, no other
in-progress stage on the same machine, compatible production method where
configured and no open blocking issue; start opens a machine production log and
completion closes it. Job completion requires all stages completed, no open
blocking issues and required stage QC passed. Recording production material
usage/waste requires both `production.record_materialusage` and
`inventory.consume_stock`; outsourcing uses free-text supplier name until the
Sprint 7 supplier master and has no supplier payment side effect. Completion
estimate fails closed (`available=false` with reason) when planned durations are
missing; no machine capacity/speed is invented.

Twelve throttle scopes: `inventory_read` 120/min, `inventory_mutation` 60/min,
`inventory_adjustment` 20/min, `inventory_reservation` 30/min,
`machines_read` 120/min, `machines_mutation` 60/min, `machines_downtime`
30/min, `production_read` 120/min, `production_mutation` 60/min,
`production_execution` 60/min, `production_quality` 30/min, `production_cost`
20/min, with optional `DRF_THROTTLE_INVENTORY_*`/`DRF_THROTTLE_MACHINES_*`/
`DRF_THROTTLE_PRODUCTION_*` environment overrides documented in `.env.example`.
Purchasing/finance/delivery integration, production stop/cancel/cost workflow,
inventory valuation, automatic reservation expiry, low-stock notifications,
seeded machine/material data and ETA optimization remain out of scope or fail
closed. See `docs/sprint-6-report.md` and `docs/sprint-6-owner-decisions.md`.

## Purchasing, Finance & Delivery API endpoints in Sprint 7

All 58 routes live under `/api/v1/purchasing/admin/` (21),
`/api/v1/finance/admin/` (22) and `/api/v1/delivery/admin/` (15), plus the
provider callback at `/api/v1/finance/gateway/callback/`, with 82 operations
(33 mutations, 49 reads). Every Sprint 7 admin endpoint is staff-only and
requires active staff plus exact codenames; there are no customer/anonymous
Sprint 7 admin routes. Admin registrations are read-only/disabled for writes.
All 33 state-changing `POST`/`PATCH` routes require `Idempotency-Key`; strict
serializers reject unknown/read-only fields and client-supplied amounts,
statuses, actors, snapshots or totals.

Purchasing routes under `/api/v1/purchasing/admin/`:

| Method | Path | Permission / notes |
| --- | --- | --- |
| `GET`, `POST` | `suppliers/` | `purchasing.view_supplier` / `purchasing.manage_supplier_setup` |
| `GET`, `PATCH` | `suppliers/{id}/` | Read / setup permission |
| `GET` | `suppliers/{id}/performance/` | `purchasing.view_supplier`; recorded aggregates only |
| `GET`, `POST` | `supplier-contacts/` | Read / setup permission |
| `GET`, `PATCH` | `supplier-contacts/{id}/` | Read / setup permission |
| `GET`, `POST` | `supplier-products/` | Read / setup permission |
| `GET`, `PATCH` | `supplier-products/{id}/` | Read / setup permission |
| `GET`, `POST` | `price-inquiries/` | `purchasing.view_supplier` / `purchasing.manage_priceinquiry` |
| `GET` | `price-inquiries/{id}/` | Read permission |
| `POST` | `price-inquiries/{id}/respond/`, `price-inquiries/{id}/close/` | `purchasing.manage_priceinquiry` |
| `GET`, `POST` | `purchase-orders/` | `purchasing.view_supplier` / `purchasing.manage_purchaseorder` |
| `GET` | `purchase-orders/{id}/` | Read permission |
| `POST` | `purchase-orders/{id}/cancel/` | `purchasing.manage_purchaseorder` |
| `GET`, `POST` | `goods-receipts/` | `purchasing.view_supplier` / `purchasing.receive_goods` |
| `GET` | `goods-receipts/{id}/` | Read permission |
| `GET`, `POST` | `supplier-invoices/` | `purchasing.view_supplier` / `purchasing.manage_supplierinvoice` |
| `GET` | `supplier-invoices/{id}/` | Read permission |
| `GET`, `POST` | `supplier-payments/` | `purchasing.view_supplier` / `purchasing.record_supplierpayment` |
| `GET` | `supplier-payments/{id}/` | Read permission |
| `GET` | `sourcing-comparison/?order=` | `purchasing.view_supplier`; explicit order query required |

Finance routes under `/api/v1/finance/admin/` (plus callback):

| Method | Path | Permission / notes |
| --- | --- | --- |
| `GET`, `POST` | `cash-accounts/` | `finance.view_finance` / `finance.manage_cashaccount` |
| `GET`, `PATCH` | `cash-accounts/{id}/` | Read / manage permission |
| `GET` | `cash-accounts/{id}/balance/` | Read permission; derived balance |
| `GET` | `financial-transactions/`, `financial-transactions/{id}/` | `finance.view_finance`; append-only ledger read |
| `GET`, `POST` | `expenses/` | `finance.view_finance` / `finance.record_expense` |
| `GET` | `expenses/{id}/` | Read permission |
| `GET`, `POST` | `payments/` | `finance.view_finance` / `finance.record_payment` |
| `GET` | `payments/{id}/` | Read permission |
| `GET`, `POST` | `payments/{id}/allocations/` | Read / `finance.allocate_payment` |
| `POST` | `payments/{id}/reconcile/` | `finance.reconcile_payment` |
| `GET`, `POST` | `refunds/` | `finance.view_finance` / `finance.record_refund` |
| `GET` | `refunds/{id}/` | Read permission |
| `GET`, `POST` | `invoices/` | `finance.view_finance` / `finance.manage_invoice` |
| `GET` | `invoices/{id}/` | Read permission |
| `GET` | `customer-receivables/`, `customer-receivables/{id}/` | `finance.view_finance` |
| `GET` | `supplier-payables/`, `supplier-payables/{id}/` | `finance.view_finance` |
| `GET`, `POST` | `credit-ledger/` | `finance.view_finance` / `finance.manage_credit` |
| `GET` | `credit-ledger/{id}/` | Read permission |
| `POST` | `/api/v1/finance/gateway/callback/` | Provider-verified callback; POST-only, no auth/idempotency header; fails closed with `DisabledPaymentGateway` |

Delivery routes under `/api/v1/delivery/admin/`:

| Method | Path | Permission / notes |
| --- | --- | --- |
| `GET`, `POST` | `shipping-providers/` | `delivery.view_shipment` / `delivery.manage_shipping_setup` |
| `GET`, `PATCH` | `shipping-providers/{id}/` | Read / setup permission |
| `GET`, `POST` | `shipping-rates/` | Read / setup permission |
| `GET`, `PATCH` | `shipping-rates/{id}/` | Read / setup permission |
| `GET`, `POST` | `shipments/` | `delivery.view_shipment` / `delivery.manage_shipment` |
| `GET` | `shipments/{id}/` | Read permission |
| `POST` | `shipments/{id}/cancel/` | `delivery.manage_shipment`; mandatory reason |
| `POST` | `shipments/{id}/dispatch/` | `delivery.execute_delivery`; production/QC readiness guard |
| `POST` | `shipments/{id}/in-transit/` | `delivery.execute_delivery` |
| `POST` | `shipments/{id}/fail/` | `delivery.execute_delivery`; mandatory reason |
| `POST` | `shipments/{id}/confirm/` | `delivery.confirm_delivery`; discrepancy/damage notes when flagged |
| `GET` | `deliveries/`, `deliveries/{id}/` | `delivery.view_shipment` |
| `GET` | `delivery-confirmations/`, `delivery-confirmations/{id}/` | `delivery.view_shipment` |

Exact permission codenames: Purchasing `purchasing.view_supplier` (default
Django view codename), `purchasing.manage_supplier_setup`,
`purchasing.manage_priceinquiry`, `purchasing.manage_purchaseorder`,
`purchasing.receive_goods`, `purchasing.manage_supplierinvoice`,
`purchasing.record_supplierpayment`; Finance `finance.view_finance`,
`finance.manage_cashaccount`, `finance.record_payment`,
`finance.allocate_payment`, `finance.reconcile_payment`,
`finance.manage_invoice`, `finance.record_refund`, `finance.record_expense`,
`finance.manage_credit`; Delivery `delivery.view_shipment` (default view
codename), `delivery.manage_shipping_setup`, `delivery.manage_shipment`,
`delivery.execute_delivery`, `delivery.confirm_delivery`. No permission is
auto-assigned; services repeat sensitive checks.

Money is integer Toman (`TOM`); financial transactions, supplier payments/
invoices, purchase orders/receipts, invoice snapshots, refunds, allocations,
credit entries and shipment items/snapshots are immutable/append-only with
PostgreSQL triggers and controlled-status updates. Goods receipts enforce
cumulative accepted quantity up to ordered quantity with no over-receipt
tolerance; accepted stock posts to the inventory ledger atomically. The
payment gateway abstraction defaults to `DisabledPaymentGateway` (fail closed);
production rejects any non-disabled gateway; callback amounts must be exact
integer Toman and currency `TOM`; no card data or simulated payment/refund is
accepted. Shipment dispatch requires the production/QC delivery readiness
guard; no carrier integration, tracking callback or customer notification is
implemented.

Twelve throttle scopes: `purchasing_read` 120/min, `purchasing_mutation`
60/min, `purchasing_receipt` 30/min, `purchasing_payment` 20/min,
`finance_read` 120/min, `finance_mutation` 60/min, `finance_payment` 30/min,
`finance_refund` 20/min, `finance_gateway_callback` 120/min, `delivery_read`
120/min, `delivery_mutation` 60/min, `delivery_execution` 30/min, with optional
`DRF_THROTTLE_PURCHASING_*`/`DRF_THROTTLE_FINANCE_*`/`DRF_THROTTLE_DELIVERY_*`
environment overrides documented in `.env.example`. Payment/refund/carrier
integrations, tax/VAT, credit/deposit/installment policy, refund/cancellation
policy, shipping tariffs/formulas, multi-destination shipments and real master
data remain out of scope or fail closed. See `docs/sprint-7-report.md` and
`docs/sprint-7-owner-decisions.md`.

## CRM, Support, Notifications, Reports & Audit API endpoints in Sprint 8

Sprint 8 adds **75 paths / 117 operations** across these prefixes (validated
OpenAPI schema total: 317 paths / 481 operations):

- **Customers / CRM** (`/api/v1/customers/...`, `/api/v1/customer-groups/...`,
  `/api/v1/organizations/...`):
  - Customer self-service: `/api/v1/customers/me/` profile read/patch,
    `/addresses/` CRUD and `/contacts/` CRUD; read-only own organizations at
    `/api/v1/organizations/me/`.
  - Staff CRM under `/api/v1/customers/` and `/customers/{id}/`: list/detail,
    profile/group update, contacts, internal notes, tags, customer discounts
    (create/list/detail/update, deactivation-only, no delete), append-only
    activities and fail-closed credit-account creation (`503
    credit_unavailable` while `CUSTOMER_CREDIT_ENABLED=false`). Legal
    identifiers (`national_id`, `economic_code`) are visible only to the owning
    customer or staff with `customers.view_customer`.
  - Staff organizations: `/api/v1/organizations/` CRUD, role catalog and
    members; organization roles (`owner`, `orderer`, `approver`) are seeded
    labels and grant no Django permissions or order/payment/credit authority.
- **Notifications** (`/api/v1/notifications/...`): own inbox list/detail,
  mark read/read-all, unread count and preferences; staff provider/template
  CRUD and delivery list/detail/retry (`notifications.manage_notificationprovider`,
  `notifications.retry_notificationdelivery` and model permissions). In-app is
  enabled by default; email/SMS flags default false and no real provider is
  integrated.
- **Support** (`/api/v1/support/...`): customers create/read own tickets
  (`TKT-...`), messages, private attachments and conversations (`CNV-...`) and
  report content; staff ticket/conversation/message/moderation endpoints and
  shared private-attachment download. Private conversations require both
  `support.view_conversation` and `support.access_private_conversation`;
  moderation requires `support.moderate_content`; staff access is recorded in
  `DataAccessLog`.
- **Reports** (`/api/v1/reports/...`): customer six own-record reports under
  `/reports/customer/{orders,payments,invoices,quotes,files,deliveries}/`;
  staff report catalog/detail for 14 management reports gated by
  `reports.view_report` plus per-report domain permissions; CSV export
  creation/list/detail/download gated by `reports.export_report`.
  `POST /api/v1/reports/admin/exports/` is the only Sprint 8 route requiring
  `Idempotency-Key`; same key + payload replays, changed payload returns
  `409 report_conflict`. `xlsx`/`pdf` fail closed with
  `400 export_format_unavailable`; downloads are requester-only and logged.
- **Audit** (`/api/v1/admin/`): read-only list/detail for `audit-logs/`,
  `security-events/` and `data-access-logs/` requiring
  `audit.view_auditlog`, `audit.view_securityevent` and
  `audit.view_dataaccesslog` respectively.

Exact staff permission codenames are defined in the models/custom
`Meta.permissions` and listed in `docs/sprint-8-owner-decisions.md` and
`docs/sprint-8-report.md` (CRM model permissions, notification provider/retry,
support conversation/moderation, report view/export, audit view permissions).
No role-to-permission mapping is auto-assigned. Strict serializers reject
unknown/read-only/system fields and response payloads omit storage keys,
internal costs, other customers' data and secrets. Fifteen cache-backed
throttle scopes return structured `429 throttled` with `Retry-After`
(`customers_read` 120/min, `customers_write` 60/min, `organizations_read`
120/min, `organizations_write` 60/min, `notifications_read` 120/min,
`notifications_write` 60/min, `notifications_retry` 20/min, `support_read`
120/min, `support_write` 60/min, `support_upload` 30/min,
`support_moderation` 30/min, `reports_read` 120/min, `reports_export` 20/min,
`reports_download` 60/min, `audit_read` 120/min). See
`docs/sprint-8-report.md` and `docs/sprint-8-owner-decisions.md`.

## Sprint 9 integration, load, backup and staging verification

Sprint 9 adds no new API routes and no frontend application. Verification
assets:

- **Panel API E2E** (`backend/tests/test_sprint9_e2e.py`, 4 tests): customer
  OTP/JWT journey (profile, addresses, contacts, own organizations, ticket +
  message + private PDF attachment, conversation, inbox/read/preferences, six
  customer reports, cross-customer 404 isolation, schema health), staff panel
  journey (login/OTP/JWT, templates/providers, CRM, organizations, fail-closed
  credit, support/moderation, private conversation access logging, delivery
  retry, report catalog/`orders_overview`/CSV export idempotency/download,
  audit/security/data-access queries), permission/validation/fail-closed
  boundaries, and an OpenAPI panel contract test. These verify API contracts
  only; browser/UI E2E requires a frontend.
- **Staging settings guard** (`backend/config/settings/staging.py`, 57 tests):
  production-hardened fail-closed checks for explicit hosts/HTTPS origins,
  dedicated PostgreSQL DB, absolute private media outside public media,
  explicit `redis://`/`rediss://` cache/Celery URLs, `RedisCache`,
  `HEALTH_CHECK_CACHE=true`, non-eager Celery with Beat schedule, disabled
  SMS/payment providers and dummy email, disabled credit/email/SMS flags,
  secure cookies/SSL redirect/HSTS sanity. `.env.staging.example` documents
  placeholders only; no staging environment is deployed.
- **Bounded load tool** (`scripts/load_test.py`, 37 tests): GET-only fixed
  allow-list, loopback default, exact `--allow-host` + HTTPS for non-loopback
  targets, no redirects/proxies/body output, optional env-only bearer token
  (`CHAPINO_LOAD_AUTH_TOKEN`), hard bounds (1-500 requests, 1-20 concurrency,
  max 8 paths, timeout ≤30s, default max error rate 0). Local smoke: 60
  requests, 4 concurrency, 3 public paths, all HTTP 200, 0 errors, 3.0179s,
  19.88 req/s, mean 197.3 ms, p95 340.6 ms, max 408.8 ms.
- **Backup/restore drill tool** (`scripts/backup_restore_drill.py`, 26 tests):
  refuses reserved/development DBs, source only `test_*`/`chapino_drill_*`,
  target only `chapino_drill_*` and different, requires `--confirm-drill`,
  libpq-only password with redaction, temporary dump removed, target dropped
  unless `--keep-target`, compares table row inventories, schema object counts
  and `django_migrations`. Real drill passed on PostgreSQL 17.12 (156 tables,
  912 rows across 8 tables, 72 migration rows verified, dump removed, both
  disposable DBs removed).
- **Security/dependency review**: `docs/sprint-9-security-review.md` (controls
  and residual risks S9-SR-01..12); `docs/sprint-9-dependency-scan.json` (OSV
  read-only snapshot: 47 pinned packages, 0 vulnerable; 10 outdated packages,
  none upgraded). See `docs/sprint-9-report.md` and
  `docs/sprint-9-staging-readiness.md`.

## Authentication model in Sprint 1

- **Customers** authenticate with a phone number and a one-time code. A phone
  number that does not exist yet is registered automatically after successful
  verification. Customer passwords are not required in the MVP; auto-created
  customer users have an unusable password.
- **Staff** authenticate with username/password first and then an OTP sent to
  the phone number on their user account. Tokens are issued only after both
  steps succeed. Customer OTP challenges cannot be used on staff endpoints, and
  customer OTP verification cannot log in a staff account.
- OTP codes are six digits by default, generated with a cryptographic RNG,
  hashed before storage, never logged and never returned by the API. Only one
  live challenge exists per phone number; resending invalidates the previous
  code.
- OTPs expire (5 minutes by default), enforce a resend cooldown (60 seconds),
  limit attempts (5), rate-limit per phone and per IP per hour, and are
  single-use. Failed-attempt counters are persisted.
- Request responses are intentionally generic for known and unknown phone
  numbers to reduce enumeration. Staff credential failures return the same
  message for unknown users and wrong passwords.
- JWT access tokens last 15 minutes; refresh tokens last 7 days. Refresh
  rotation is enabled and rotated/revoked tokens are blacklisted. Access tokens
  remain valid until expiry even after `logout-all`; only refresh tokens can be
  revoked immediately.
- The SMS provider is resolved from a dotted class path
  (`SMS_PROVIDER`). Development defaults to the console provider; tests use the
  mock provider. Production **rejects** console/mock providers and requires an
  explicit provider. `DisabledSMSProvider` is allowed for fail-closed
  production operation until the owner selects a real provider; OTP endpoints
  then return `503`.
- Customer groups (`normal`, `permanent`, `partner`, `wholesale`,
  `organizational`) are seeded by migration. Staff role groups (`owner`,
  `order_manager`, `prepress`, `production_operator`, `warehouse`,
  `accountant`, `support`, `viewer`) can be created with `seed_roles`; no
  permissions are assigned automatically.

All API responses carry an `X-Request-ID` header (client value is accepted only
if it matches `[A-Za-z0-9._-]{1,64}`, otherwise a UUID is generated). JSON logs
include the same request ID, and CORS exposes the header to allowed frontends.
DRF errors and Django-level API errors (400/403/404/500) use this envelope:

```json
{
  "error": {
    "code": "not_found",
    "message": "Not found.",
    "details": {"detail": "Not found."},
    "request_id": "..."
  }
}
```

OTP cooldown and rate-limit responses include a `Retry-After` header. The
messages are localized according to the active language (`fa-ir` by default,
with `Accept-Language` negotiated by Django's `LocaleMiddleware`).

## Configuration

All values come from environment variables. A local `.env` at the repository
root is loaded for convenience; it is git-ignored. `.env.example` documents the
names and safe placeholder values.

Authentication and OTP settings (defaults shown):

| Variable | Default | Meaning |
| --- | --- | --- |
| `JWT_ACCESS_MINUTES` | `15` | Access-token lifetime in minutes |
| `JWT_REFRESH_DAYS` | `7` | Refresh-token lifetime in days |
| `SMS_PROVIDER` | console provider | Dotted path to the SMS provider class |
| `SMS_OTP_CODE_LENGTH` | `6` | OTP length (4–10) |
| `SMS_OTP_TTL_SECONDS` | `300` | OTP expiry |
| `SMS_OTP_RESEND_COOLDOWN_SECONDS` | `60` | Resend cooldown per phone/purpose |
| `SMS_OTP_MAX_ATTEMPTS` | `5` | Wrong-code attempts before invalidation |
| `SMS_OTP_MAX_REQUESTS_PER_HOUR` | `5` | DB-backed requests per phone per hour |
| `SMS_OTP_MAX_REQUESTS_PER_IP_PER_HOUR` | `20` | DB-backed requests per IP per hour |
| `DRF_THROTTLE_OTP_REQUEST` | `10/min` | Cache-backed request throttle |
| `DRF_THROTTLE_OTP_VERIFY` | `20/min` | Cache-backed verify throttle |
| `DRF_THROTTLE_STAFF_LOGIN` | `10/min` | Cache-backed staff login throttle |
| `DRF_THROTTLE_TOKEN` | `30/min` | Refresh/logout throttle |
| `DRF_THROTTLE_ORDERS_READ` | `120/min` | Order read throttle |
| `DRF_THROTTLE_ORDERS_CONVERT` | `20/min` | Order quote-conversion throttle |
| `DRF_THROTTLE_ORDERS_MUTATION` | `60/min` | Order staff mutation throttle |
| `DRF_THROTTLE_ORDERS_CANCEL_REQUEST` | `20/min` | Cancellation request/withdraw throttle |
| `DRF_THROTTLE_ORDERS_CANCEL_REVIEW` | `30/min` | Cancellation approve/reject throttle |
| `DRF_THROTTLE_FILES_READ` | `120/min` | File read/comparison throttle |
| `DRF_THROTTLE_FILES_UPLOAD` | `30/min` | Upload session/chunk/completion throttle |
| `DRF_THROTTLE_FILES_DOWNLOAD` | `60/min` | Download grant creation/consumption throttle |
| `DRF_THROTTLE_PREPRESS_READ` | `120/min` | Prepress read/readiness throttle |
| `DRF_THROTTLE_PREPRESS_MUTATION` | `60/min` | Prepress inspection/issue/revision/profile mutation throttle |
| `DRF_THROTTLE_PREPRESS_APPROVAL` | `20/min` | Customer file approval throttle |
| `DRF_THROTTLE_INVENTORY_READ` | `120/min` | Inventory read/balance/ledger throttle |
| `DRF_THROTTLE_INVENTORY_MUTATION` | `60/min` | Inventory setup/movement/receipt/transfer throttle |
| `DRF_THROTTLE_INVENTORY_ADJUSTMENT` | `20/min` | Inventory adjustment/stock-count confirm throttle |
| `DRF_THROTTLE_INVENTORY_RESERVATION` | `30/min` | Inventory reservation/create/release throttle |
| `DRF_THROTTLE_MACHINES_READ` | `120/min` | Machine read/log throttle |
| `DRF_THROTTLE_MACHINES_MUTATION` | `60/min` | Machine setup/maintenance/operator mutation throttle |
| `DRF_THROTTLE_MACHINES_DOWNTIME` | `30/min` | Machine downtime create/end throttle |
| `DRF_THROTTLE_PRODUCTION_READ` | `120/min` | Production read/estimate throttle |
| `DRF_THROTTLE_PRODUCTION_MUTATION` | `60/min` | Production setup/job/issue/outsourcing mutation throttle |
| `DRF_THROTTLE_PRODUCTION_EXECUTION` | `60/min` | Production job/stage execution and assignment throttle |
| `DRF_THROTTLE_PRODUCTION_QUALITY` | `30/min` | Production quality-check create/decide throttle |
| `DRF_THROTTLE_PRODUCTION_COST` | `20/min` | Production actual-cost throttle |
| `FINANCE_PAYMENT_GATEWAY` | disabled gateway | Must remain disabled in production until an approved provider exists |
| `DRF_THROTTLE_PURCHASING_READ` | `120/min` | Purchasing read/performance/sourcing throttle |
| `DRF_THROTTLE_PURCHASING_MUTATION` | `60/min` | Purchasing setup/inquiry/PO/invoice mutation throttle |
| `DRF_THROTTLE_PURCHASING_RECEIPT` | `30/min` | Goods receipt throttle |
| `DRF_THROTTLE_PURCHASING_PAYMENT` | `20/min` | Supplier payment throttle |
| `DRF_THROTTLE_FINANCE_READ` | `120/min` | Finance read/balance/ledger throttle |
| `DRF_THROTTLE_FINANCE_MUTATION` | `60/min` | Finance setup/expense/invoice/credit mutation throttle |
| `DRF_THROTTLE_FINANCE_PAYMENT` | `30/min` | Customer payment/allocation/reconcile throttle |
| `DRF_THROTTLE_FINANCE_REFUND` | `20/min` | Refund throttle |
| `DRF_THROTTLE_FINANCE_GATEWAY_CALLBACK` | `120/min` | Gateway callback per-IP throttle |
| `DRF_THROTTLE_DELIVERY_READ` | `120/min` | Delivery read/detail/confirmation throttle |
| `DRF_THROTTLE_DELIVERY_MUTATION` | `60/min` | Delivery setup/shipment create/cancel throttle |
| `DRF_THROTTLE_DELIVERY_EXECUTION` | `30/min` | Dispatch/in-transit/fail/confirm throttle |

Sprint 5 file/prepress settings (provisional technical guards pending owner
confirmation of final policy): `PRIVATE_MEDIA_ROOT` (default
`backend/private_media`, must stay outside public media), `FILES_MAX_UPLOAD_BYTES`
104857600, `FILES_MAX_CHUNK_BYTES` 1048576, `FILES_MAX_CHUNKS` 10000,
`FILES_MAX_ACTIVE_FILES_PER_ORDER` 20, `FILES_UPLOAD_SESSION_TTL_SECONDS` 3600,
`FILES_DOWNLOAD_GRANT_TTL_SECONDS` 300 and `FILES_ALLOWED_FORMATS`
`pdf,png,jpeg,tiff`.

Sprint 8 settings (defaults shown; policy-dependent features fail closed):

| Variable | Default | Meaning |
| --- | --- | --- |
| `CUSTOMER_CREDIT_ENABLED` | `false` | Fail-closed customer credit; production rejects enabling |
| `NOTIFICATIONS_EMAIL_ENABLED` | `false` | Enables email notification delivery; production rejects enabling |
| `NOTIFICATIONS_SMS_ENABLED` | `false` | Enables SMS notification delivery; production rejects enabling |
| `NOTIFICATION_MAX_ATTEMPTS` | `3` | Maximum delivery attempts |
| `NOTIFICATION_RETRY_BACKOFF_SECONDS` | `300` | Retry backoff base |
| `NOTIFICATION_DUE_RETRY_LIMIT` | `100` | Due-delivery batch limit for Beat task |
| `REPORTS_DEFAULT_RANGE_DAYS` | `30` | Default report period |
| `REPORTS_MAX_RANGE_DAYS` | `366` | Maximum report period |
| `SUPPORT_ATTACHMENT_MAX_BYTES` | `104857600` | Support attachment size limit |
| `SUPPORT_ATTACHMENT_FORMATS` | `pdf,png,jpeg,tiff` | Allowed support attachment formats |

Sprint 8 throttle variables (15 scopes; defaults shown in the API section
above and in `.env.example`): `DRF_THROTTLE_CUSTOMERS_READ`,
`DRF_THROTTLE_CUSTOMERS_WRITE`, `DRF_THROTTLE_ORGANIZATIONS_READ`,
`DRF_THROTTLE_ORGANIZATIONS_WRITE`, `DRF_THROTTLE_NOTIFICATIONS_READ`,
`DRF_THROTTLE_NOTIFICATIONS_WRITE`, `DRF_THROTTLE_NOTIFICATIONS_RETRY`,
`DRF_THROTTLE_SUPPORT_READ`, `DRF_THROTTLE_SUPPORT_WRITE`,
`DRF_THROTTLE_SUPPORT_UPLOAD`, `DRF_THROTTLE_SUPPORT_MODERATION`,
`DRF_THROTTLE_REPORTS_READ`, `DRF_THROTTLE_REPORTS_EXPORT`,
`DRF_THROTTLE_REPORTS_DOWNLOAD`, `DRF_THROTTLE_AUDIT_READ`.

Production requires:

- `DJANGO_SECRET_KEY` of at least 50 random characters, with no placeholder or
  weak test value
- an explicit `DJANGO_ALLOWED_HOSTS` list (no wildcard host); include
  `127.0.0.1` if the image/Compose healthcheck calls the container over
  loopback
- a real PostgreSQL password (not empty, whitespace, `change-me` or `password`)
- `DJANGO_SECURE_SSL_REDIRECT=true` behind TLS
- `DJANGO_CSRF_TRUSTED_ORIGINS` and `CORS_ALLOWED_ORIGINS` only as explicit
  `https://` origins when needed
- HSTS only after TLS is verified (`DJANGO_SECURE_HSTS_SECONDS=0` by default)
- an explicit `SMS_PROVIDER`; console/mock providers are rejected. Use
  `apps.notifications.sms.disabled.DisabledSMSProvider` until a real provider
  is approved; OTP then fails closed with `503`.
- `FINANCE_PAYMENT_GATEWAY` must remain
  `apps.finance.gateway.disabled.DisabledPaymentGateway`; production rejects any
  other value until an approved, verified payment gateway is configured.
- `CUSTOMER_CREDIT_ENABLED`, `NOTIFICATIONS_EMAIL_ENABLED` and
  `NOTIFICATIONS_SMS_ENABLED` must remain `false`; production settings reject
  enabling them until owner-approved credit/notification policies and real
  providers exist. Email/SMS notification delivery fails closed/skips while
  disabled and notification providers are seeded internal in-app + disabled
  email/SMS.

`TIME_ZONE` defaults to `Asia/Tehran` and `LANGUAGE_CODE` to `fa-ir`; the exact
printing-house timezone is an open product decision.

## Staging settings (Sprint 9)

`config.settings.staging` inherits production and fails closed unless
`DJANGO_ALLOWED_HOSTS` and CORS/CSRF origins are explicit (`https://` origins,
exact hostnames without wildcard/leading dot/scheme/path), `POSTGRES_DB`,
`POSTGRES_USER`, `POSTGRES_HOST` and `POSTGRES_PORT` name a dedicated
non-development/non-test database (rejects `chapino`, `chapino_dev`, `postgres`,
`template0`, `template1`, `test_*`, `*_test`), `PRIVATE_MEDIA_ROOT` is an
absolute path outside public media, `REDIS_URL`/cache `LOCATION`/
`CELERY_BROKER_URL`/`CELERY_RESULT_BACKEND` are valid `redis://`/`rediss://`
URLs with the Django `RedisCache` backend, `HEALTH_CHECK_CACHE=true`,
`CELERY_TASK_ALWAYS_EAGER=false` with a non-empty `CELERY_BEAT_SCHEDULE`,
`SMS_PROVIDER` is `DisabledSMSProvider`, `FINANCE_PAYMENT_GATEWAY` is
`DisabledPaymentGateway`, `EMAIL_BACKEND` is the dummy backend, the three
Sprint 8 feature flags are false, and SSL redirect/secure cookies/HSTS sanity
hold. `.env.staging.example` documents safe placeholders only. No staging or
production environment was provisioned or deployed; see
`docs/sprint-9-staging-readiness.md` and `docs/sprint-9-owner-decisions.md`.

## Security baseline (Sprints 1-9)

- Environment-based secrets; no secret is committed.
- `DEBUG=False` in base/test/production; development enables it explicitly.
- Explicit allowed hosts, CSRF trusted origins, CORS and secure cookies.
- HTTPS redirect, secure cookies and HSTS support for production; HSTS is
  disabled by default until TLS is proven.
- JWT is the primary business-API authentication; Django admin keeps session
  authentication.
- OTP codes are hashed, one-time, expiring, attempt-limited, resend-cooldown
  limited and rate-limited per phone and per IP. Codes never appear in logs or
  API responses.
- OTP request and staff credential errors are generic to reduce enumeration.
- Staff APIs require both `is_staff` and the relevant model permission (view
  permission is required for reads).
- Customer profile and address endpoints are scoped to the authenticated
  customer, preventing IDOR. Phone number and customer group cannot be changed
  through the self-service profile.
- Mass-assignment protection: role, staff flags, phone number and group are
  read-only or absent on customer serializers.
- Password validators enabled for staff accounts.
- Request ID validation, structured JSON logging, no body/query-string logging;
  server errors are logged at error level.
- Django-level 400/403/404/500 responses on API paths use the same JSON error
  envelope as DRF and never expose stack traces in production.
- DRF throttling rates configured globally and per auth scope; health/docs
  views are explicitly unthrottled.
- Default API permission is authenticated; only explicitly declared read-only
  public endpoints (meta, health, docs, public catalog) opt out.
- Staff catalog APIs require `is_staff` plus model-level view/add/change/delete
  permissions; having a staff account or permissions in another app grants no
  catalog access.
- Public catalog serializers exclude internal supplier fields, unpublished
  records and non-public documents; public querysets filter inactive records.
- Catalog metadata URLs accept only absolute `http://`/`https://` values without
  credentials and are never fetched or proxied by the backend.
- Dynamic attribute rules are declarative whitelists; user-supplied regex,
  expressions or code are rejected and never evaluated.
- Variant option combinations are unique per product via service validation and
  a SHA-256 canonical fingerprint with a database unique constraint.
- Private media is not served through a public URL.
- Production fails closed if no usable SMS provider is configured.
- Sprint 3 pricing rules/versions, quotes, items, adjustments, rule links,
  idempotency records and audit rows are immutable after their allowed
  transitions, enforced by PostgreSQL constraints/triggers; published version
  and tier overlap is serialized by transactional advisory locks (no
  `btree_gist`/extension enabled).
- Pricing APIs enforce exact granular permissions (`pricing.publish_pricingruleversion`,
  `pricing.retire_pricingruleversion`, `pricing.manual_override_pricequote`,
  `pricing.change_pricequote`, `pricing.add_pricequote`,
  `pricing.change_pricequoterequest` plus per-model configuration permissions)
  at both view and service layers; no role-to-permission mapping is assigned
  automatically.
- Customer pricing routes are owner-scoped and return generic 404s for
  cross-customer/missing IDs. Customer/staff responses and error/throttle
  payloads omit raw snapshots, internal breakdowns, internal notes, other
  customers' data and secrets; strict serializers reject unknown/read-only
  keys, floats and booleans for numeric inputs.
- Pricing money is integer Toman with `ROUND_HALF_UP`; all calculations use
  bounded `Decimal` contexts. Quote snapshots are canonical SHA-256-hashed and
  re-verified on read; manual overrides require a dedicated permission,
  reason, expected snapshot hash, minimum floor, row lock, audit and a new
  superseding revision.
- The eight quote/quote-request submission actions are idempotent via a
  mandatory `Idempotency-Key`; configuration/publish/retire/tier writes are not
  idempotency-key replayable. Pricing throttles have documented scopes/rates and
  return `429 throttled` with `Retry-After`; configuration database failures are
  masked.
- Pricing and audit Django Admin registrations are read-only; audit rows are
  append-only at database and API level.
- Fixed backend configuration for Sprint 3 added no real operational data.
  Development pricing/audit tables remain empty; no seed of tariffs, discounts,
  formulas, minimums or service codes exists.
- Sprint 4 orders enforce owner-scoped customer access, exact staff permissions
  and read-only admin; strict input serializers and redacted outputs prevent
  client price/status manipulation and cross-customer leakage. Accepted quote
  snapshots are copied without recalculation; immutable revisions, contact and
  address snapshots, status history, events, notes, cancellation decisions,
  idempotency records and audit rows are protected by PostgreSQL
  constraints/triggers. Pre-production cancellation requires reasons, allows
  one pending request per order, blocks staff self-approval and fails closed
  after production starts; no refund is executed or simulated. All 11
  state-changing order `POST` actions require `Idempotency-Key` and five
  cache-backed throttle scopes return structured 429 responses with
  `Retry-After`. Order migrations `orders.0001_initial` through
  `orders.0004_pickup_address_consistency` are reversible; no extension is
  enabled and no order data is seeded. Development order tables remain
  uncreated/empty.
- Sprint 5 files/prepress enforce private storage outside public media,
  server-generated keys, magic-byte type sniffing, immutable finalized
  versions/checksums/events and no hard delete via PostgreSQL
  constraints/triggers. Uploads are resumable in chunks with server-computed
  SHA-256 verification; malware scanning is explicitly not performed and never
  reported clean. Download grants store only a token hash, expire by database
  time and are single-use atomic; no public permanent file URL exists.
  Customer approvals are owner-only, bound to the exact current version and
  inspection state, and are revoked on any new version (service + trigger).
  Production readiness fails closed without active approval of every current
  version. Exact file/prepress permissions, read-only admin, strict serializers,
  redacted responses, mandatory idempotency keys on state-changing POST actions
  and six cache-backed throttle scopes are enforced. Files/prepress migrations
  are reversible and no operational profiles/thresholds/data are seeded;
  development file/prepress tables remain uncreated.
- Sprint 6 inventory/machines/production are staff-only with exact codenames,
  no automatic grants, read-only admin, strict serializers and structured
  redacted errors. The stock ledger is append-only with continuous per-material/
  location sequence, nonnegative `balance_after`, no update/delete and
  reservation bounds enforced by PostgreSQL triggers/constraints; no negative
  stock is allowed. Production jobs snapshot exact approved version
  ids/checksums after the prepress readiness guard, re-verify at start and never
  mutate `Order.status`; stage/job transitions, machine exclusivity, operator
  authorization, downtime/maintenance blocking, QC requirements, append-only
  usage/waste/quality records and idempotency immutability are protected by
  triggers/constraints. All 51 state-changing POST/PATCH routes require
  `Idempotency-Key` and 12 cache-backed throttle scopes return structured 429
  with `Retry-After`. Inventory/machines/production migrations are reversible
  and no real machine/material/master data or thresholds are seeded;
  development Sprint 6 tables remain uncreated.
- Sprint 7 purchasing/finance/delivery are staff-only with exact codenames, no
  automatic grants, read-only admin, strict serializers and structured redacted
  errors. Thirty PostgreSQL triggers/constraints back immutable/append-only
  records, quantity/allocation/payable/receivable bounds, controlled
  lifecycles, cross-domain membership and idempotency immutability. All 33
  state-changing POST/PATCH routes require `Idempotency-Key` and 12
  cache-backed throttle scopes return structured 429 with `Retry-After`.
  Payment/refund operations never mutate order status; the online gateway
  defaults to fail-closed `DisabledPaymentGateway` and production rejects any
  non-disabled gateway; callback amounts require exact non-boolean/non-float
  integer Toman and `TOM`; no card data is accepted/stored. Goods receipts post
  accepted stock atomically to inventory with no over-receipt tolerance; the
  delivery dispatch guard requires completed production jobs/QC with no open
  blocking issue. Sprint 7 migrations are reversible and no real suppliers,
  rates, cash accounts or operational data are seeded; development Sprint 7
  tables remain uncreated.

- Sprint 8 CRM/organizations/support/notifications/reports/audit APIs enforce
  exact codenames at view and service layers, no automatic grants, read-only
  admin, strict serializers and structured redacted errors. Customer
  self-service is owner-scoped (cross-customer generic 404s); legal identifiers
  (`national_id`, `economic_code`) are visible only to the owner or staff with
  `customers.view_customer` and excluded from organization self-service,
  reports and support serializers. Organization roles are seeded labels and
  grant no Django permissions/order/payment/credit/data authority; every
  active organization keeps at least one active owner under locks. Customer
  discounts are audited CRM records (deactivation-only, no delete) and are
  **not** applied by pricing or orders. `CustomerCreditAccount` is fail-closed
  (`CUSTOMER_CREDIT_ENABLED=false`, production rejects enabling; create returns
  `503 credit_unavailable`).
- Notification templates use strict scalar `{{ name }}` placeholders from
  per-event allow-lists and reject sensitive key names; in-app notifications
  are enabled by default while email/SMS flags default false and are
  production-rejected (no real provider/credentials). Dispatch is idempotent
  by recipient + key with payload-hash conflict detection, one delivery per
  notification+channel, bounded attempts/backoff, a Beat due-retry task and a
  permissioned manual retry; failures never roll back the originating business
  transaction. Support tickets/messages/attachments/conversations are
  ownership-scoped; attachments live under private storage
  (`support/attachments/`) with magic-byte allow-list sniffing, size/checksum
  checks and authenticated `nosniff`/`no-store` downloads; private conversations
  require `support.view_conversation` **and**
  `support.access_private_conversation`, and staff ticket/conversation/
  attachment access writes `DataAccessLog`. Moderation events are append-only,
  require reasons and are audited; no malware scanner is claimed.
- Reports enforce `reports.view_report` plus per-report domain permissions at
  API and service layers; customer report endpoints expose only own records
  and exclude internal costs, staff notes, provider errors, storage keys and
  other customers. Report money is integer Toman; default range 30 days/max
  366 days; overdue orders are explicitly unavailable and profitability flags
  incomplete cost data rather than inventing values. CSV export creation
  requires `Idempotency-Key` + `reports.export_report`, generates a private file
  under `reports/exports/` via Celery and is downloadable only by the requester
  with `DataAccessLog`; `xlsx`/`pdf` fail closed with
  `export_format_unavailable`.
- `AuditLog`, `CustomerActivity`, `ModerationEvent`, `SecurityEvent` and
  `DataAccessLog` are append-only with PostgreSQL triggers and read-only admin
  registrations. `SecurityEvent` records auth/OTP and Django-admin role/group/
  permission/staff-status changes; `DataAccessLog` records private file grant
  use, staff private support access and report export downloads. Audit payloads
  reject floats, secret/token/password/card/OTP keys and excessive depth/size;
  query APIs require `audit.view_auditlog`, `audit.view_securityevent` or
  `audit.view_dataaccesslog`. Fifteen Sprint 8 cache-backed throttle scopes
  return structured `429 throttled` with `Retry-After`; PostgreSQL constraints
  and 15 threaded concurrency tests verify idempotency/default/claim/locking
  invariants. No real SMS/email/payment/refund transaction is simulated or
  performed; no frontend exists.
- Sprint 9 adds a fail-closed `config.settings.staging` (57 isolated-subprocess
  tests) and a clean check-only production `check --deploy --fail-level
  WARNING`; no staging/production deployment, provisioning, DNS/TLS change,
  real Redis/Celery service, secret or dependency upgrade occurred. Panel API
  E2E tests (4, synthetic fixtures, mock SMS only in tests) verify OTP/JWT
  journeys, cross-customer isolation, 401/403/viewer-mutation boundaries,
  view-only conversation denial without `support.access_private_conversation`,
  report domain-permission denial, export idempotency/conflict, unsupported
  format fail-closed and OpenAPI connected-panel security/path contracts.
  `scripts/load_test.py` is GET-only against a fixed allow-list, defaults to
  loopback, requires exact `--allow-host` + HTTPS for non-loopback, refuses
  redirects/proxies, never prints bodies, reads an optional bearer token only
  from `CHAPINO_LOAD_AUTH_TOKEN` and enforces hard bounds; the local smoke
  passed 60/60 HTTP 200 with 0 errors (not a capacity benchmark; LocMemCache
  used because no local Redis was running). `scripts/backup_restore_drill.py`
  refuses reserved/development DBs, accepts only disposable source/target
  names, requires `--confirm-drill`, keeps passwords in libpq environment with
  redaction, removes the temporary dump and drops the target by default; a real
  PostgreSQL 17.12 drill passed and both disposable DBs were removed. The
  read-only OSV snapshot found 0 vulnerable packages among 47 pinned
  dependencies; 10 outdated packages remain (no upgrade). Security review
  residual risks S9-SR-01..12 are recorded in
  `docs/sprint-9-security-review.md`; external pentest/SAST/DAST, malware
  scanning, SIEM, retention, backup policy, dependency tooling and deployment
  remain owner decisions.

## Sprint 1-9 non-goals / open decisions

Not implemented at the Sprint 9 baseline: real frontend/UI, real email or SMS
notification providers, real payment gateway/online refunds, tax/VAT/legal
invoice policy, approved shipping rates or carrier integration, customer
discounts applied to pricing, customer purchase credit (fail-closed), customer
direct quote issuance, anonymous persisted quotes, guest ordering (disabled),
public non-persisted estimates, malware scanning, S3/MinIO shared storage,
retention deletion/archival/legal hold, deep PDF preflight, organization role
authority/ownership transfer, XLSX/PDF report exports, notification/export/
audit retention or SIEM shipping, real operational master data and staff
role-to-permission mapping. Orders are implemented for
authenticated customers and staff only; reorder, multi-destination orders,
custom/out-of-catalog order workflow, shipping-rate calculation, tax/VAT,
post-production cancellation and refund execution are out of scope. Files &
Prepress implement private resumable uploads, checksums/versions, download
grants, inspections/issues, version-bound customer approvals and a fail-closed
readiness guard. Sprint 6 implements Production, Machines & Inventory: material/
warehouse/lot setup, immutable stock ledger, reservations/transfers/adjustments/
stock counts/usage, machine setup/capability/compatibility/maintenance/
downtime/operators/logs, stage templates, production jobs/stages bound to
approved versions, assignments/execution, usage/waste, issues, QC, outsourcing,
actual cost and fail-closed completion estimate. Sprint 7 implements
Purchasing, Finance & Delivery: supplier master/contacts/products, price
inquiries, purchase orders/items, goods receipts with inventory integration,
supplier invoices/payments, supplier performance/sourcing comparison, cash
accounts, immutable financial ledger, customer payments/allocations, invoices/
receivables, manual refunds, expenses, credit ledger, supplier payables,
fail-closed gateway abstraction, shipping providers/rates, shipments/items/
address snapshots, delivery dispatch detail/confirmations and the production/QC
readiness guard. Sprint 8 implements CRM/organizations (contacts, notes, tags,
audited deactivation-only discounts not applied to pricing, append-only
activities, seeded organization roles/members with last-owner invariant,
fail-closed credit), support tickets/messages/private attachments/conversations/
append-only moderation, notification providers/templates/preferences/
deliveries with Celery retry, customer and management reports with CSV-only
exports, and append-only `SecurityEvent`/`DataAccessLog` query APIs. Sprint 9
adds panel API E2E/OpenAPI contract tests, a bounded local load smoke, a
disposable PostgreSQL backup/restore drill, a local security/dependency review
and fail-closed staging preparation without any deployment. Production
stop/cancel/cost workflow, inventory valuation, automatic reservation expiry/
low-stock notification, real payment/refund/shipping/tax/credit policies,
real provider integrations and post-production workflows remain owner
decisions. Catalog leaves `ProductWorkflow`, `ProductServiceAvailability`, full
`Supplier`/`ProductSupplier` and `ProductTemplate` for later sprints; interim
supplier fields are staff-only. Customer-selected order/quote attribute values
are stored in pricing quote snapshots, not as catalog records; `ProductAttribute`
is the schema definition and `ProductAttributeValue` is a product-level
preset/default only. Catalog URLs are metadata only and never fetched; binary
upload/storage for product media is not implemented. Django admin catalog forms
are basic and do not route every write through the catalog service validations;
the API is the authoritative management surface. Pricing/audit/orders/files/
prepress/inventory/machines/production Django admin pages are read-only. Real
payment and SMS providers are not integrated. Point-of-sale and unapproved business rules are not invented.
Pricing supports the approved general/group-specific versioned upgrade model;
the operational tariffs, formulas, discounts, minimums and service-code
allow-list values are deliberately unseeded and remain owner-provided.

Known unverified infrastructure and limitations are tracked in
`docs/sprint-0-report.md`, `docs/sprint-1-report.md`,
`docs/sprint-2-report.md`, `docs/sprint-3-report.md`,
`docs/sprint-4-report.md`, `docs/sprint-5-report.md`,
`docs/sprint-6-report.md`, `docs/sprint-7-report.md`,
`docs/sprint-8-report.md`, `docs/sprint-9-report.md`,
`docs/sprint-9-staging-readiness.md`, `docs/sprint-9-security-review.md` and
the Phase 4–6 reports: Docker build/run, live Redis, Celery worker/beat, Linux
production execution, Nginx/TLS, CI, load/concurrency infrastructure beyond
the local PostgreSQL threaded tests and bounded local smoke, production
backup/restore beyond the local disposable drill, shared private storage and
browser E2E (Sprint 9 covers API-level E2E only; no frontend exists). The SMS
send path is synchronous, not Celery. IP limits currently use
`REMOTE_ADDR`; proxy-aware client-IP handling is deferred. Pricing technical
debt includes cooperative service-path advisory locks (no true database
exclusion without an approved extension), no `Idempotency-Key` on configuration
writes, public unthrottled schema/docs endpoints, configuration write mixins
without explicit row lock/refetch, residual uncovered defensive branches, and
single-database lock scope. `SimpleConfigWriteMixin`/`DraftChildWriteMixin`
were audited in Phase 5 and recorded as residual limitations rather than
changed in Phase 6. Orders technical debt includes cooperative service-path
locking without an exclusion extension, service-level state machine with
reserved/fail-closed transitions, no production-stop/cost workflow, read-only
admin with residual superuser bypass, unverified shared cache for throttles,
and unapplied development database migrations. Files/prepress technical debt
includes no malware scanner/quarantine, local-only private storage without
S3/MinIO/shared-storage verification, provisional file limits/formats/TTLs,
no deep preflight engine, deferred retention/archival/deletion policy, bearer
capability download links until single use/expiry, file-less service exemption
pending owner decision, unverified live Redis/Celery worker/beat, and
unapplied development database migrations (see `docs/sprint-5-report.md`
Section 8). Sprint 6 technical debt includes unseeded real machine/material/
unit/threshold data, no production stop/cancel/cost workflow, no purchasing
receipt/supplier integration, no inventory valuation or automatic reorder/
low-stock notification, no reservation expiry task, no ETA optimizer
(fail-closed estimate), cooperative advisory locks without an exclusion
extension, read-only admin with residual superuser bypass, unverified shared
cache/Redis/Celery worker/beat, and unapplied development database migrations
(see `docs/sprint-6-report.md` Section 8). Sprint 7 technical debt includes no
real payment gateway/callback/online refund, no deposit/installment/credit/
supplier-prepayment or stage-based refund policy, no tax/VAT/legal invoice
policy, no purchase returns/over-receipt/rounding rule, no carrier integration/
tracking callback/tariff formula/notification, unseeded real master data,
unverified shared-cache/Redis and live worker topology, and unapplied
development database migrations (see `docs/sprint-7-report.md` Section 8).
Sprint 8 technical debt includes CRM discounts not applied to pricing,
fail-closed credit, absent real SMS/email/notification-retention policies,
unverified live Celery retry tasks, no scanner/SLA/retention for support
attachments/tickets, unresolved report KPI/overdue/export formats/retention,
unresolved audit retention/SIEM, organization roles granting no authority,
legal-identifier/role visibility matrix, no frontend and unapplied development
migrations (see `docs/sprint-8-report.md` Section 8). Sprint 9 technical debt
and residual risks include no malware scanner, read-only admin/superuser
bypass, cooperative locks without an exclusion extension, unverified shared
Redis/live Celery, no external penetration/SAST/DAST testing, no retention/
SIEM, point-in-time dependency monitoring with 10 outdated packages, local-only
smoke/load/drill infrastructure, proxy-unaware IP throttles and local-only
private storage (see `docs/sprint-9-report.md`,
`docs/sprint-9-security-review.md` and the consolidated
`docs/open-decisions-and-debt-register.md`).

The open decisions in section 25 of the specification remain open; interfaces
and environment-driven settings are used instead of hard-coded providers or
business rules. Owner decisions still needed include: the real SMS provider,
the exact printing-house timezone, a Redis/CI integration environment, the
staff role-to-permission mapping and operational assignees, real tariffs and
approved service-code allow-list values, quote validity/override/second-person
and staff-on-behalf policies, whether configuration writes need
`Idempotency-Key` replay, customer direct quote issuance vs request-review
workflow, `btree_gist`/alternative exclusion mechanism, final API currency
string (`TOM`) and whether schema/docs stay public, configuration-write
locking hardening, and any wider infrastructure verification. Sprint 4
implements the OD-01..OD-14 baseline recommendations pending explicit owner
confirmation or revision: active status/transition set, initial
`awaiting_payment`, quote-conversion rules, revision/cancellation/notes policy,
contact/address snapshot rules, server-generated order numbers, exact permission
codenames, throttle settings and `.env.example` entries. Sprint 5 implements
the OD-S5-01..13 baseline recommendations pending explicit owner confirmation
or revision: private local storage, provisional file limits/formats/TTLs,
resumable upload protocol, no malware scanner (explicitly not performed),
short-lived single-use download grants, deferred retention/archival/deletion,
baseline prepress checks/profiles, version-bound customer approval and
revocation, exact permission codenames, six throttle scopes, fail-closed
production readiness guard, mandatory idempotency keys and Celery
processing/cleanup tasks. Sprint 6 implements the OD-S6-01..12 baseline
recommendations pending explicit owner confirmation or revision: staff-only
APIs, production readiness/version snapshots without order-status mutation,
job/stage lifecycles, machine assignment/scheduling fail-closed baseline,
append-only inventory ledger/no negative stock/reservation separation,
free-text units/optional lot tracking, unseeded machine setup/maintenance/
downtime, free-text outsourcing and staff-entered actual cost, exact
permission codenames, 12 throttle scopes, mandatory idempotency keys and
synchronous transactional services. Staff role-to-permission mapping/
operational assignees, file policy/scanner/retention/preflight decisions,
file-less service exemption, production-stop/cost and refund policies, real
machine/material/unit/threshold data, order-status/payment production gating
and later-sprint lifecycles remain owner decisions. Sprint 7 implements the
OD-S7-01..14 baseline recommendations pending explicit owner confirmation or
revision: staff-only modules, fail-closed payment gateway, confirmed manual
payments/allocations, manual refunds without order-status mutation, immutable
invoice snapshots/receivables, manual credit ledger/expenses/derived cash
balances, configured supplier master, inquiries/POs/goods receipts with exact
cumulative accepted quantity/no over-receipt, supplier invoices/payments,
recorded supplier performance/sourcing comparison, shipping setup with explicit
cost/rate snapshot, shipment lifecycle with production/QC guard and immutable
confirmation, exact permissions, 12 throttle scopes, mandatory idempotency keys
and synchronous transactional writes. Payment/refund/credit/cancellation/tax/
shipping/carrier/notification policies, real master data, staff role-to-
permission mapping and infrastructure verification remain owner decisions.
Sprint 8 implements the OD-S8-01..12 baseline recommendations pending explicit
owner confirmation or revision: owner-scoped CRM/organization visibility with
legal-identifier protection, seeded organization roles with last-owner
invariant and no authority grants, audited CRM discounts not applied to
pricing, fail-closed customer credit, in-app-first notifications with disabled/
production-rejected email/SMS until approved providers exist, 13-event strict
templates/idempotent dispatch/bounded retries, ownership-scoped support with
private attachments, logged private conversation access and append-only
moderation, 14 domain-permissioned reports with integer Toman and explicit
unavailable/incomplete flags, CSV-only private Celery exports with
`Idempotency-Key`, append-only security/data-access logs with read-only query
APIs and customer visibility limited to own safe fields. Sprint 9 implements
the OD-S9-01..08 baseline recommendations pending explicit owner confirmation
or revision: panel connectivity verified by API E2E/OpenAPI contract without a
frontend repository, fail-closed staging settings and readiness documentation,
bounded read-only load smoke tooling, disposable-database backup/restore drill
tooling, read-only OSV dependency review (47 packages/0 vulnerable, 10
outdated, no upgrades), local security review with recorded residual risks,
no staging/production deployment and a stop point after Sprint 9. Frontend
implementation, real providers/payment/refunds/tax/shipping/credit policies,
staging/production infrastructure, dependency upgrades, backup/retention/SIEM/
retention policies, external security testing, staff role-to-permission
mapping and the deferred comprehensive Sprint 3/4 audit remain owner
decisions. The consolidated register is
`docs/open-decisions-and-debt-register.md`.

## Further documentation

- `docs/architecture.md` — architecture, boundaries and conventions
- `docs/sprint-0-report.md` — Sprint 0 environment, files, commands,
  migration/test results, security checks and limitations
- `docs/sprint-1-report.md` — Sprint 1 scope, endpoints, security model,
  migrations, test results, limitations and next step
- `docs/sprint-2-report.md` — Sprint 2 catalog scope, API/permission matrix,
  security findings, migrations, test results, limitations and next step
- `docs/sprint-3-plan.md` — approved Sprint 3 plan, decisions and phase gates
- `docs/sprint-3-report.md` — final Sprint 3 report (Phases 1–6): scope, data
  model/migrations, API/permission matrix, security, exact verification,
  defects, limitations, owner decisions and Git/process compliance
- `docs/sprint-3-phase-4-report.md` — Phase 4 API & permissions report
- `docs/sprint-3-phase-5-report.md` — Phase 5 tests & hardening report
- `docs/sprint-3-phase-6-report.md` — Phase 6 documentation & final-report
  verification report
- `docs/sprint-4-plan.md` — Sprint 4 plan, invariants and decision record
- `docs/sprint-4-owner-decisions.md` — Sprint 4 owner decision baseline
  (binding decisions 1–10 and OD-01..OD-14)
- `docs/sprint-4-report.md` — final Sprint 4 report: scope, model/migrations,
  services, API/permissions, security/concurrency, verification evidence, debt
  register and owner decisions
- `docs/sprint-5-plan.md` — Sprint 5 plan, requirements mapping, domain/API
  design and verification plan
- `docs/sprint-5-owner-decisions.md` — Sprint 5 owner decision baseline
  (OD-S5-01..OD-S5-13) and unresolved decisions/debt
- `docs/sprint-5-report.md` — final Sprint 5 report: scope, models/migrations,
  services, API/permissions, security/concurrency, verification evidence, debt
  register and owner decisions
- `docs/sprint-6-plan.md` — Sprint 6 plan, requirements mapping, domain/API
  design and verification plan
- `docs/sprint-6-owner-decisions.md` — Sprint 6 owner decision baseline
  (OD-S6-01..OD-S6-12) and unresolved decisions/debt
- `docs/sprint-6-report.md` — final Sprint 6 report: scope, models/migrations,
  services, API/permissions, security/concurrency, verification evidence, debt
  register and owner decisions
- `docs/sprint-7-plan.md` — Sprint 7 plan, requirements mapping, domain/API
  design and verification plan
- `docs/sprint-7-owner-decisions.md` — Sprint 7 owner decision baseline
  (OD-S7-01..OD-S7-14) and unresolved decisions/debt
- `docs/sprint-7-report.md` — final Sprint 7 report: scope, models/migrations,
  services, API/permissions, security/concurrency, verification evidence, debt
  register and owner decisions
- `docs/sprint-8-plan.md` — Sprint 8 plan, requirements mapping, scope and
  verification baseline
- `docs/sprint-8-owner-decisions.md` — Sprint 8 owner decision baseline
  (OD-S8-01..OD-S8-12), appended verification status and unresolved
  decisions/debt
- `docs/sprint-8-report.md` — final Sprint 8 report: scope,
  models/migrations/triggers, services, API/permissions/throttles/OpenAPI,
  security/concurrency, verification evidence, debt register and owner decisions
- `docs/sprint-9-plan.md` — Sprint 9 plan, requirements mapping, deliverables
  and verification plan
- `docs/sprint-9-owner-decisions.md` — Sprint 9 owner decision baseline
  (OD-S9-01..OD-S9-08) and required owner decisions
- `docs/sprint-9-security-review.md` — local security review: verified
  controls, dependency posture and residual risks S9-SR-01..12
- `docs/sprint-9-dependency-scan.json` — read-only OSV snapshot (47 pinned
  packages, 0 vulnerable), outdated package inventory and policy note
- `docs/sprint-9-staging-readiness.md` — fail-closed staging settings guard,
  required environment, verification evidence and deployment gate
- `docs/sprint-9-report.md` — final Sprint 9 report: API E2E, load smoke,
  backup/restore drill, security review, staging readiness, verification
  results and stop point
- `docs/open-decisions-and-debt-register.md` — consolidated Sprints 4-9 owner
  decisions and technical debt register
