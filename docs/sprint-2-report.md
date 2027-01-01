# Chapino Backend — Sprint 2 Report

- **Date:** 2026-12-15 (Sprint 2 implementation, verification and report)
- **Status:** Sprint 2 implemented, tested and verified locally against
  PostgreSQL; awaiting explicit owner approval.
- **Scope:** Sprint 2 only — Catalog. Sprint 3 was not started. No commit, push,
  tag or deployment was performed. No paid external service or production
  change was added.

## 1. Scope delivered

Sprint 2 adds the `apps.catalog` app and its public and staff APIs:

- Product categories with seeded Persian-named defaults, hierarchy and cycle
  prevention.
- Production methods with seeded defaults and product associations.
- Products with all six availability statuses, publication flags, archival
  deletion, and staff-only interim supplier metadata.
- Dynamic product attribute **schema definitions** (`ProductAttribute`) with
  nine data types, ordering, required flags and safe declarative validation
  rules, plus product-level preset/default values (`ProductAttributeValue`).
- Product option hierarchy (`ProductOptionGroup → ProductOption →
  ProductOptionValue`) with symmetric same-product incompatibility rules.
- Product variants with service validation and a canonical SHA-256 option
  fingerprint that guarantees unique option-value combinations per product.
- Image and document URL **metadata** with strict absolute HTTP(S) validation;
  the backend never fetches these URLs. Binary upload/storage remains deferred
  to Sprint 5.
- Public anonymous read-only catalog API with visibility filtering and internal
  field exclusion.
- Granular staff management API under `/api/v1/catalog/admin/`, gated by
  `IsStaffUser` plus per-model Django model permissions (including `view_*` for
  reads).
- 29 new catalog integration/permission/regression/OpenAPI tests; all 146
  Sprint 0/1 tests were preserved.
- Documentation updates: `README.md`, `docs/architecture.md`, this report.
  `.env.example` required no changes because Sprint 2 introduced no new
  environment variables.

Deliberately **not** implemented: `ProductWorkflow`,
`ProductServiceAvailability`, full `Supplier`/`ProductSupplier`/`ProductTemplate`
models, customer-submitted order/quote attribute values, binary file storage,
pricing, orders, payments, production, inventory, finance, and Sprint 3+ work.

### Owner approval conditions mapping

| # | Condition | Implementation / evidence |
| --- | --- | --- |
| 1 | Clarify `ProductAttribute` schema vs customer values | `ProductAttribute` is documented and tested as the product attribute definition; `ProductAttributeValue` is explicitly documented as a product-level preset/default only. Customer-selected order/quote values are deferred to future order/quote snapshots. |
| 2 | Unique variant option combinations | Service validation rejects duplicates in any order and the DB enforces `UniqueConstraint(product, option_fingerprint)` with canonical SHA-256 fingerprint. Covered by API, service and raw-DB regression tests. |
| 3 | URL metadata only, never fetched, upload deferred | `validate_metadata_url` allows only absolute `http(s)` without credentials/whitespace; no outbound fetch exists. Test patches `urllib.request.urlopen` and `http.client.HTTPConnection.request` during image/document writes and asserts they are not called. |
| 4 | All six availability statuses; out-of-stock discoverable | Exact statuses `available`, `out_of_stock`, `quote_required`, `supplier_sourced`, `temporarily_unavailable`, `discontinued`; public list/detail/filter tests verify all six and out-of-stock discovery. |
| 5 | Granular least-privilege staff permissions | Every staff catalog endpoint requires `IsStaffUser` + `DjangoModelPermissionsWithView`; per-model/per-action tests cover denial for permissionless staff, view-only staff, non-staff customers and cross-app permissions. |
| 6 | Public API excludes internal/private/unpublished data | Separate public serializers/selectors exclude supplier fields, unpublished/inactive products, inactive categories/methods/children, non-public documents; tests assert forbidden fields/values are absent from response bodies. |
| 7 | Required regression tests | Category cycle prevention (API/service/model/DB), cross-product reference validation, option incompatibility, and variant validation are covered in `test_catalog_regressions.py` (9 tests). |
| 8 | Preserve Sprint 0/1 behavior/tests | All previous test files untouched; full suite is 175 passed (146 previous + 29 new). |

## 2. Environment and dependencies

| Item | Verified value |
| --- | --- |
| OS | Windows 10 (10.0.19045) |
| Python | 3.13.9 (`backend/.venv`) |
| Django | 5.2.20 (5.2 LTS) |
| Django REST Framework | 3.18.3 |
| djangorestframework-simplejwt | 5.5.1 |
| PyJWT | 2.15.1 |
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
- Development database: `chapino_dev`; pytest uses the separate `test_chapino`
  database created/destroyed by pytest.
- No SQLite database was used for migrations, tests or acceptance.
- No new third-party dependency was added in Sprint 2; `django-filter` was
  already pinned in Sprint 0/1.

## 3. Files created or changed

### Catalog app

- `backend/apps/catalog/__init__.py`
- `backend/apps/catalog/apps.py` — `CatalogConfig`.
- `backend/apps/catalog/models.py` — all catalog models, constraints,
  `ProductAttribute` schema and `ProductAttributeValue` preset-only docstrings.
- `backend/apps/catalog/validators.py` — metadata URL validation, declarative
  attribute schema/rule/value validation.
- `backend/apps/catalog/services.py` — transactional write/use-case services,
  cycle/cross-product/incompatibility/variant validation, deletion protections.
- `backend/apps/catalog/selectors.py` — public/staff querysets, visibility and
  active-child prefetch filters.
- `backend/apps/catalog/admin.py` — Django admin registrations.
- `backend/apps/catalog/migrations/__init__.py`
- `backend/apps/catalog/migrations/0001_initial.py` — schema, indexes and
  constraints.
- `backend/apps/catalog/migrations/0002_seed_catalog_defaults.py` — 15
  categories with Persian names and 9 production methods.

### Catalog API

- `backend/apps/catalog/api/__init__.py`
- `backend/apps/catalog/api/exceptions.py` — `409` error classes
  (`category_in_use`, `production_method_in_use`, `catalog_item_in_use`).
- `backend/apps/catalog/api/filters.py` — public product filter set.
- `backend/apps/catalog/api/serializers.py` — separate public/staff serializers
  and `ServiceWriteMixin`.
- `backend/apps/catalog/api/public_views.py`
- `backend/apps/catalog/api/public_urls.py`
- `backend/apps/catalog/api/staff_views.py`
- `backend/apps/catalog/api/staff_urls.py`

### Tests

- `backend/tests/catalog_helpers.py`
- `backend/tests/test_catalog_public_api.py` (6 tests)
- `backend/tests/test_catalog_staff_api.py` (7 tests)
- `backend/tests/test_catalog_permissions.py` (6 tests)
- `backend/tests/test_catalog_regressions.py` (9 tests)
- `backend/tests/test_catalog_openapi.py` (1 test)

Existing Sprint 0/1 test files were not modified.

### Configuration and documentation

- `backend/config/settings/base.py` — registered `apps.catalog.apps.CatalogConfig`
  and updated schema description; no new env settings.
- `backend/config/api_urls.py` — mounted `catalog/admin/` before `catalog/`.
- `README.md` — Sprint 2 scope, endpoints, permissions, security and limitations.
- `docs/architecture.md` — Sprint 2 baseline, catalog conventions and boundaries.
- `docs/sprint-2-report.md` — this report.
- `.env.example` — confirmed unchanged.

## 4. Data model and design decisions

Models in `apps.catalog`:

- `ProductCategory` — code/name/description/parent/sort_order/is_active; parent
  `PROTECT`; self-parent DB check; cycle validation in `clean()` and services.
- `ProductionMethod` — code/name/description/sort_order/is_active.
- `Product` — category, unique SKU/slug, descriptions, availability status,
  staff-only supplier fields, `is_active`, `is_published`; indexes for public
  visibility and category/status; supplier check constraints.
- `ProductProductionMethod` — unique product/method link with `is_available`.
- `ProductAttribute` — **schema definition**: code/label/data_type/unit/
  is_required/options/validation_rules/sort_order/is_active; unique code per
  product. Nine types: `text`, `integer`, `decimal`, `single_choice`,
  `multi_choice`, `boolean`, `dimension`, `file`, `color`.
- `ProductAttributeValue` — one-to-one **product-level preset/default** for an
  attribute schema; validated against the schema. This is explicitly not a
  customer-submitted order or quote value; customer-selected values will be
  snapshotted in later order/quote work so schema changes cannot rewrite
  history.
- `ProductOptionGroup → ProductOption → ProductOptionValue` — codes unique
  within parent; values have symmetric `incompatible_values` M2M.
- `ProductVariant` — product, unique SKU, name, is_active, unique option-values
  M2M, canonical SHA-256 `option_fingerprint`, unique per product.
- `ProductImage` — URL metadata, alt text, sort order.
- `ProductDocument` — URL metadata, title, `is_public=False` default, sort order.

Key business rules:

- **Availability:** exactly six values: `available`, `out_of_stock`,
  `quote_required`, `supplier_sourced`, `temporarily_unavailable`,
  `discontinued`. Public visibility requires `is_active=True`,
  `is_published=True`, and active category; out-of-stock products remain
  discoverable.
- **Supplier interim metadata:** `supplier_source` (non-empty text) and
  `supplier_lead_time_days` (positive integer) are staff-only; `supplier_sourced`
  requires both via model validation and PostgreSQL `CheckConstraint`s. Public
  serializers omit both fields.
- **Variant validation:** at most one value per option, no duplicate values, all
  values must belong to the variant's product, incompatibility checks, canonical
  fingerprint sorted by option-value ID. Uniqueness is enforced in services
  (including update to an existing combination) and by a database unique
  constraint.
- **Option incompatibility:** symmetric storage; rejects self-incompatibility,
  duplicates, cross-product values and values from the same option. Incompatible
  variant selections are rejected on create and update.
- **Cross-product references:** child `product` references and option-value
  `option` references are immutable after creation through the API; option-value
  incompatible references and variant option values are checked against the
  product.
- **Deletion behavior:**
  - Category with children/products → `409 category_in_use`.
  - Production method linked to products → `409 production_method_in_use`.
  - Option group/option/value referenced by a variant → `409 catalog_item_in_use`.
  - Product `DELETE` archives (`is_active=False`, `is_published=False`) and
    returns `204`; variants/images/documents/links are not hard-deleted.
- **Metadata URLs:** absolute `http://` or `https://` only, max 500 characters,
  no whitespace/control characters, no embedded credentials; no backend fetch.
- **Attribute rules safety:** declarative whitelist only — e.g. `min_length` /
  `max_length`, `min_value` / `max_value`, `min_items` / `max_items`,
  `allowed_extensions` / `max_size_bytes`; unsupported keys such as `pattern` or
  `eval` are rejected. No user regex/expression/code is evaluated. Preset
  values are validated per type (including dimension object keys, hex color,
  file metadata keys/size/extension).
- **Default seed data:** migration seeds 15 specification categories with
  Persian names and 9 production methods; both are editable/deactivatable.

## 5. PostgreSQL migration verification

Development PostgreSQL 17.12 database `chapino_dev`:

```text
$ .venv\Scripts\python.exe manage.py migrate --noinput
Applying catalog.0001_initial... OK
Applying catalog.0002_seed_catalog_defaults... OK

$ .venv\Scripts\python.exe manage.py showmigrations catalog
catalog
 [X] 0001_initial
 [X] 0002_seed_catalog_defaults
```

Verified seeded data on `chapino_dev`:

- `ProductCategory.objects.count()` = **15**
- `ProductionMethod.objects.count()` = **9**
- Seeded category codes: `paper_office`, `book_publishing`,
  `wide_format_advertising`, `packaging_box`, `mug_tableware`,
  `promotional_gifts`, `textile_apparel`, `uv_uv_dtf`, `glow_reflective`,
  `carpet_rug`, `lanyard_bracelet`, `digital_accessories`,
  `engraving_industrial`, `decorative_products`,
  `design_specialized_services` (Persian names in migration).
- Seeded production method codes: `digital`, `offset`, `eco_solvent`, `uv`,
  `uv_dtf`, `sublimation`, `silkscreen`, `thermal`, `laser`.

Additional checks:

- `manage.py makemigrations --check --dry-run` → `No changes detected`.
- `manage.py check` → `System check identified no issues (0 silenced).`
- Test database was PostgreSQL (`test_chapino`); SQLite was not used.

## 6. API and permission matrix

### Public catalog API (anonymous, read-only)

| Method | Path | Permission | Visibility / behavior |
| --- | --- | --- | --- |
| GET | `/api/v1/catalog/categories/` | `AllowAny` | Active categories; search (`code`, `name`), ordering; active parent summary only |
| GET | `/api/v1/catalog/categories/{id}/` | `AllowAny` | Active category or `404`; inactive parent shown as `null` |
| GET | `/api/v1/catalog/production-methods/` | `AllowAny` | Active methods; search/order |
| GET | `/api/v1/catalog/production-methods/{id}/` | `AllowAny` | Active method or `404` |
| GET | `/api/v1/catalog/products/` | `AllowAny` | Active + published + active category; filters `category`, `category_code`, `availability_status`, `production_method`; visible method filters require active method and `is_available=True`; search/order |
| GET | `/api/v1/catalog/products/{id}/` | `AllowAny` | Same visibility; detail includes description, public attribute schema/presets, active option hierarchy, active variants, images, public documents only |

Public responses intentionally omit `supplier_source`, `supplier_lead_time_days`,
`is_active`, `is_published`, unpublished/inactive catalog records, inactive
child records, inactive incompatible option values and non-public documents.
`GET` is the only public CRUD method; write methods are not routed (`405`).
Public views remain subject to the global DRF anon throttle.

### Staff catalog API (staff JWT + Django model permissions)

Base path: `/api/v1/catalog/admin/`. All staff endpoints require
`IsStaffUser` (`is_active` + `is_staff`) **and**
`DjangoModelPermissionsWithView`. Reads require `view_*`; create requires
`add_*`; update requires `change_*`; delete requires `delete_*`. Permissions are
app-scoped `catalog.*`. List endpoints support `GET`/`POST`; detail endpoints
support `GET`/`PATCH`/`DELETE`; `PUT` is not exposed (`405`). `OPTIONS` is
allowed for staff by DRF's permission map but grants no data access.

| Endpoint (`/api/v1/catalog/admin/...`) | GET list/detail | POST list | PATCH detail | DELETE detail | Notes |
| --- | --- | --- | --- | --- | --- |
| `categories/`, `categories/{id}/` | `view_productcategory` | `add_productcategory` | `change_productcategory` | `delete_productcategory` | Cycle prevention; delete in use → `409 category_in_use` |
| `production-methods/`, `.../{id}/` | `view_productionmethod` | `add_productionmethod` | `change_productionmethod` | `delete_productionmethod` | Delete linked → `409 production_method_in_use` |
| `products/`, `products/{id}/` | `view_product` | `add_product` | `change_product` | `delete_product` | `DELETE` archives; supplier validation; all six statuses |
| `product-production-methods/`, `.../{id}/` | `view_productproductionmethod` | `add_productproductionmethod` | `change_productproductionmethod` | `delete_productproductionmethod` | Unique link; `product` immutable |
| `attributes/`, `attributes/{id}/` | `view_productattribute` | `add_productattribute` | `change_productattribute` | `delete_productattribute` | Schema definition; rules validated |
| `attribute-values/`, `attribute-values/{id}/` | `view_productattributevalue` | `add_productattributevalue` | `change_productattributevalue` | `delete_productattributevalue` | Product-level preset/default only; one per attribute |
| `option-groups/`, `option-groups/{id}/` | `view_productoptiongroup` | `add_productoptiongroup` | `change_productoptiongroup` | `delete_productoptiongroup` | Referenced by variant → `409 catalog_item_in_use` |
| `options/`, `options/{id}/` | `view_productoption` | `add_productoption` | `change_productoption` | `delete_productoption` | Referenced by variant → `409 catalog_item_in_use` |
| `option-values/`, `option-values/{id}/` | `view_productoptionvalue` | `add_productoptionvalue` | `change_productoptionvalue` | `delete_productoptionvalue` | Symmetric incompatibility validation; delete protection |
| `variants/`, `variants/{id}/` | `view_productvariant` | `add_productvariant` | `change_productvariant` | `delete_productvariant` | Unique option combination/fingerprint validation |
| `images/`, `images/{id}/` | `view_productimage` | `add_productimage` | `change_productimage` | `delete_productimage` | URL metadata only; no fetch |
| `documents/`, `documents/{id}/` | `view_productdocument` | `add_productdocument` | `change_productdocument` | `delete_productdocument` | URL metadata only; `is_public` default false |

All codenames in the table belong to the `catalog` app (for example,
`catalog.view_product`). Staff endpoints also support standard list
filtering/search/ordering as declared in their views.

Permission behavior verified by tests:

- Anonymous staff endpoint request → `401`.
- Staff account with no catalog permissions → `403` on every staff list/detail
  method across all 12 endpoint groups.
- `view_<model>` only → list `200`, missing detail `404`, POST/PATCH/DELETE
  `403`.
- Permission scoped to one model/action does not authorize another model/action
  (e.g. category viewer gets `403` on products/methods; add-only user gets `403`
  on list).
- Non-staff customer, even if a group grants all `catalog` permissions → `403`;
  public catalog remains readable (`200`).
- Staff with another app's view permission (e.g. `customers.view_customer`) does
  not gain catalog access.
- Full catalog-permission staff can read all 12 admin list endpoints.
- Standard error envelope is preserved for catalog `400` validation errors and
  `409` conflict errors.

## 7. Security findings and controls

Verified controls:

- **Least privilege / privilege separation:** staff alone, customer accounts
  and other-app permissions never grant catalog admin access; model permission
  checks cover reads and writes separately; public read access is explicitly
  `AllowAny` and read-only.
- **Public data minimization:** public and staff serializers/selectors are
  separate. Tests assert supplier fields/values, unpublished products, inactive
  categories/methods/children, inactive option values and non-public
  documents are absent from public responses or return `404`.
- **No SSRF from metadata URLs during writes:** URLs are validated to absolute
  HTTP(S) without credentials/control characters and are never requested by the
  backend; a regression test confirms no HTTP/urllib request occurs during
  image/document create.
- **Safe dynamic attribute rules:** only declarative JSON whitelist keys are
  accepted per data type; user-supplied regex/expression/code keys (`pattern`,
  `eval`) are rejected; preset values are type/rule checked; no evaluation or
  dynamic import occurs.
- **Integrity:** category cycle prevention (service/model/API; self-parent DB
  check), variant uniqueness service + DB fingerprint constraint, supplier
  requirements service + model + DB check constraints, unique product/method
  links and scoped unique codes.
- **Cross-product reference checks:** service validation rejects variant option
  values and incompatibility links from another product, same-option
  incompatibility and self-incompatibility; update paths keep product/option
  references immutable.
- **Deletion safety:** in-use categories/production methods/option hierarchy
  return `409` and are preserved; products archive instead of hard-delete.
- **OpenAPI/security schema:** schema validates with security schemes
  `cookieAuth` and `jwtAuth`.

Residual risks / explicitly documented limits:

- **Django admin bypass:** catalog admin forms are basic and do not route all
  writes through service validation (e.g., cross-product/incompatibility checks,
  variant service guarantees, deletion protections). Direct admin usage could
  create inconsistent data or cascade option values leaving stale fingerprints;
  the staff API is the authoritative management surface and owner-defined groups
  should avoid granting catalog admin changes without need. This is tracked as
  technical debt.
- **Service-layer cross-table rules:** cross-product compatibility and full
  recursive category-cycle prevention are enforced by service/model validation
  for API writes; only self-parenting, uniqueness and supplier rules have DB
  check/unique constraints. Raw SQL/ORM/admin can bypass service rules.
- **Attribute schema edits:** updating an existing attribute's schema does not
  automatically revalidate an existing preset value against the new rules;
  staff should update/delete the preset when changing its schema. No customer
  attribute submission endpoint exists yet, so customer value validation will be
  added with order/quote values in a later sprint.
- **Metadata URLs:** URLs are trusted metadata; the backend never fetches them,
  but clients should treat externally hosted URLs as untrusted. No binary
  validation, antivirus scanning or storage exists until Sprint 5.

## 8. Exact verification results

### Full PostgreSQL regression suite

Command (from `backend`, test settings, PostgreSQL `test_chapino`):

```text
.venv\Scripts\python.exe -m pytest -ra --cov --cov-report=term-missing
```

Final result:

- **175 passed in 92.80s (0:01:32)**
- **Total coverage: 89%** (statement/branch)
- Test breakdown: 146 preserved Sprint 0/1 tests + 29 new catalog tests
  - `test_catalog_public_api.py`: 6
  - `test_catalog_staff_api.py`: 7
  - `test_catalog_permissions.py`: 6
  - `test_catalog_regressions.py`: 9
  - `test_catalog_openapi.py`: 1
- No failures, errors, skips reported; SQLite was not used.

### Static / configuration checks

```text
.venv\Scripts\python.exe manage.py check
System check identified no issues (0 silenced).

.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
No changes detected

.venv\Scripts\python.exe -m pip check
No broken requirements found.

.venv\Scripts\python.exe -m compileall -q apps config tests
compileall: clean
```

### OpenAPI schema validation

```text
.venv\Scripts\python.exe manage.py spectacular --validate --file <temp schema path>
exit=0
```

Result: OpenAPI **3.0.3**, **48 paths**, security schemes `cookieAuth` and
`jwtAuth`, no validation errors or warnings. New catalog paths are covered by
`test_catalog_openapi.py`.

### Production settings deploy check

Run with `config.settings.production` and temporary check-only environment
values (no production secrets used or printed; explicit hosts, check-only secret,
placeholder DB password, SSL redirect, HSTS, `DisabledSMSProvider`, and
`https://example.com` CORS/CSRF origins because the local `.env` contains
localhost/HTTP origins):

```text
.venv\Scripts\python.exe manage.py check --deploy
System check identified no issues (0 silenced).
exit=0
```

This is a local settings-system check, not a deployment or production
environment verification.

### Live HTTP smoke test

Temporary `manage.py runserver 127.0.0.1:8123 --noreload` with process
`CACHE_BACKEND=django.core.cache.backends.locmem.LocMemCache` (local Redis is not
running; see section 10) verified:

| Check | Result |
| --- | --- |
| `GET /api/v1/health/live/` | `200` |
| `GET /api/v1/health/ready/` | `200` |
| `GET /api/v1/catalog/categories/` | `200`, count `15` |
| `GET /api/v1/catalog/products/` | `200` |
| `GET /api/v1/catalog/production-methods/` | `200` |
| `GET /api/v1/catalog/admin/products/` anonymous | `401` |
| `GET /api/v1/schema/` | `200` (134,270 bytes) |
| `X-Request-ID` echo | Matched client request ID on every response above |

Note: the first live smoke attempt with unmodified development cache settings
returned `500 ConnectionError` on a DRF endpoint because local Redis is not
running; rerunning with the temporary locmem cache override passed all checks.
Redis-backed live throttling/cache behavior remains unverified in this workspace.
Authenticated staff catalog flows are verified by the pytest API/permission
suite with JWT clients; the live smoke test covered public/health/schema/anonymous
staff-auth behavior.

## 9. Bugs and defects fixed during Sprint 2

Product/API fixes:

- Public product `production_method` filtering could match an unavailable
  product-method link or inactive production method. Fixed `PublicProductFilter`
  to require an active method and `is_available=True`; regression assertions
  added for both cases.
- Public category serialization could include an inactive parent summary for an
  active child. Fixed `PublicCategorySerializer` to return `parent: null` when
  the parent is inactive; test assertion added.
- Public product detail's `incompatible_values` prefetch was not initially
  filtered to active option/group/value records. Fixed the selector prefetch so
  inactive values cannot appear in public `incompatible_value_ids`; confirmed by
  public detail tests.
- `OptionValueBriefSerializer.option_id` had a redundant DRF `source` argument
  that caused serializer assertion failure; corrected.
- OpenAPI generation emitted serializer method-field warnings for preset values,
  primary image, production methods and incompatible IDs; fixed with
  `@extend_schema_field` and return type hints; schema validation is now
  warning-free.

Test/verification fixes (not API behavior defects):

- Cleaned up catalog test helper usage and assertions (category count helper,
  staff parent response shape, duplicate test kwargs, placeholder lines) so the
  final suite accurately exercises the API.

## 10. Limitations and technical debt

- Catalog entities deferred to later sprints: `ProductWorkflow`,
  `ProductServiceAvailability`, full `Supplier`/`ProductSupplier` and
  `ProductTemplate`. Supplier sourcing currently uses staff-only interim fields
  on `Product`; no supplier domain/pricing/lead-time workflow exists yet.
- `ProductAttribute` is only a schema definition in Sprint 2;
  `ProductAttributeValue` is a product-level preset/default. Customer-selected
  values for future orders/quotes are not implemented yet and will need
  order/quote snapshot design and validation against the schema at that time.
- Binary upload/storage and media serving are deferred to Sprint 5. Image and
  document URLs are metadata only, never fetched; no file type/content
  inspection, image processing or virus scanning is performed.
- Django admin catalog forms are basic and bypass service-layer guarantees for
  some rules (cross-product references, incompatibility, variant uniqueness
  validation, deletion conflict mapping); API is the authoritative management
  surface. Staff role groups still receive no automatic permission assignment;
  owner must define role-to-permission mapping, including catalog read/write
  boundaries.
- Service-layer validation is not duplicated by database constraints for all
  cross-table rules (cross-product references, option incompatibility, longer
  category cycles). The API/service path enforces them; raw ORM/admin can bypass.
- Updating an attribute schema does not automatically revalidate an existing
  preset `ProductAttributeValue` against the new schema.
- Live Redis-backed throttles/cache were not exercised in this workspace; local
  smoke used locmem override. The same limitation exists for Celery
  worker/beat and Docker topology.
- Product deletion archives rather than hard-deletes; archived products and
  their child rows remain in the database (intended for reference stability but
  is data retention behavior to consider for future cleanup/privacy policy).
- Public API includes all six availability statuses on active/published
  products (including `discontinued`) as required for status modeling; frontend
  should decide presentation/ordering as product UX requires.

## 11. Unverified infrastructure

Still unverified in this workspace (unchanged from Sprint 0/1 baseline):

- Docker Compose build/run and container healthchecks.
- Live Redis server connectivity, Redis-backed cache/throttle behavior, and
  Redis-backed Celery broker/result backend.
- Celery worker/beat execution outside eager test mode.
- Linux production execution, Gunicorn runtime, Nginx/TLS termination, real
  domain/certificate configuration.
- CI pipeline, load/concurrency testing, backup/restore procedures.
- Browser end-to-end testing against a real frontend.
- Real SMS provider integration (production OTP remains fail-closed until an
  approved provider is configured); real payment provider integration.
- Any deployment/staging/production environment check (only local development
  PostgreSQL and local settings checks were performed).

## 12. Open decisions and deferred items

Still open / deferred (not guessed in Sprint 2):

- Owner-defined staff role-to-permission mapping (catalog least-privilege groups
  are supported by Django permissions but not auto-assigned).
- Whether Django admin catalog editing should be restricted or routed through
  the same service validation as the API.
- Supplier domain design (Sprint 7 or as approved), including lead-time and
  sourcing workflows.
- Customer-selected attribute value storage/validation for order/quote lines.
- File upload/storage limits, formats, retention and delivery strategy (Sprint
  5) and whether metadata URLs require domain allow-listing.
- Management of archived products/child retention policy.
- Existing open decisions from the specification section 25 and Sprint 1: real
  SMS/email provider, exact printing-house timezone, Redis/CI integration
  environment, payment/refund/shipping rules, file retention and production
  infrastructure.

## 13. Final Git status and process compliance

Final `git status` on branch `main`:

```text
On branch main

No commits yet

Untracked files:
	.dockerignore
	.env.example
	.gitignore
	Chapino_Backend_Full_Specification_v1.0.txt
	README.md
	backend/
	docker-compose.yml
	docs/
	infrastructure/

nothing added to commit but untracked files present
```

- Repository still has no commits; no commit, push, tag or deployment was
  performed.
- `.env`, `.pgdata/`, `backend/.venv/` and coverage artifacts remain git-ignored;
  no secret values were printed, committed or included in documentation.
- Sprint 3 was not started. No production changes, paid external services or
  provider integrations were added.

## 14. Next step

Sprint 2 is complete and awaiting explicit owner approval. After approval, and
only with explicit direction, Sprint 3 scope can be planned/started; until then
no Sprint 3 work will be performed.
