# Chapino Backend - Sprint 5 (Files & Prepress) Final Report

- **Date:** 2026-12-21
- **Status:** Implemented, tested and locally verified. Awaiting explicit
  project-owner acceptance. No commit, push, tag, branch, deployment or
  production change was performed.
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt`
  Section 24 (Sprint 5 - Files & Prepress), Section 9 (Files), Section 10
  (Prepress), Section 20 (security/audit), Section 21 (API), Section 22
  (background processing) and Section 23 (tests), read with
  `docs/sprint-5-plan.md` and `docs/sprint-5-owner-decisions.md`.
- **Scope:** Sprint 5 Files & Prepress only: private storage abstraction,
  resumable chunk upload sessions, server-computed SHA-256 checksums,
  immutable file versions, Celery processing jobs, short-lived single-use
  download grants, configurable prepress profiles/checklists, automatic and
  manual inspections, issues, version-bound customer approvals with revocation,
  a fail-closed production readiness guard, customer/staff APIs, exact
  permissions, idempotency, throttling, audit, PostgreSQL integrity triggers,
  comprehensive PostgreSQL tests and documentation. Production jobs, machine
  management, inventory, payment/refund, malware scanner, S3/MinIO, retention
  deletion and public permanent file URLs remain out of scope or fail closed.
- **Process:** Synthetic fixtures only. No real business data, secrets,
  credentials, new third-party dependency, PostgreSQL extension or production
  access was introduced. No existing test was deleted, skipped, xfailed or
  weakened. SQLite was not used for acceptance.

## 1. Scope delivered

| Area | Deliverable | Status |
| --- | --- | --- |
| Planning | Requirements mapping, domain/API/security design, OD-S5-01..13 baseline and unresolved owner decisions | Implemented |
| Configuration | `apps.files` and `apps.prepress` registration, private media root, provisional file limits, six scoped throttles, `.env.example`, `.gitignore` | Implemented |
| Files domain | 7 models, resumable upload sessions/chunks/completion, versioning, checksum, private storage, processing jobs, single-use download grants, cleanup task | Implemented |
| Prepress domain | 7 models, configurable profiles/checklists, baseline/manual inspections, issues, revision requests, customer approvals/events, production readiness guard | Implemented |
| Integrity | Reversible migrations, PostgreSQL immutability/no-delete/consistency/revocation triggers, read-only admin | Implemented |
| API | 27 paths (16 Files, 11 Prepress) across customer/staff/capability routes, strict serializers, redacted outputs, exact permissions, throttles, OpenAPI | Implemented |
| Verification | 101 new PostgreSQL tests including service, DB/migration, API, throttle, OpenAPI, migration rollback/reapply and true-concurrency tests; full regression and live smoke | Implemented |
| Documentation | `README.md`, `docs/architecture.md`, `docs/sprint-5-plan.md`, `docs/sprint-5-owner-decisions.md`, this report | Implemented |

The OD-S5-01..OD-S5-13 recommendations in
`docs/sprint-5-owner-decisions.md` were treated as the implementation baseline
pending explicit owner confirmation or revision, preserving fail-closed
behavior wherever policy is unresolved (see Section 9).

## 2. Files created or changed

### 2.1 Production code

New app `backend/apps/files/`:

- `constants.py`, `errors.py`, `locking.py`, `storage.py`, `selectors.py`,
  `services.py`, `tasks.py`, `models.py`, `admin.py`, `apps.py`
- `api/chunking.py`, `api/common.py`, `api/exceptions.py`,
  `api/permissions.py`, `api/serializers.py`, `api/customer_views.py`,
  `api/staff_views.py`, `api/urls.py`
- Migrations `0001_initial.py`, `0002_file_triggers.py`

New app `backend/apps/prepress/`:

- `constants.py`, `errors.py`, `locking.py`, `selectors.py`, `services.py`,
  `models.py`, `admin.py`, `apps.py`
- `api/common.py`, `api/exceptions.py`, `api/permissions.py`,
  `api/throttling.py`, `api/serializers.py`, `api/customer_views.py`,
  `api/staff_views.py`, `api/urls.py`
- Migrations `0001_initial.py`, `0002_prepress_triggers.py`,
  `0003_prepress_custom_permissions.py`

Integration changes:

- `backend/config/settings/base.py`: registered `apps.files.apps.FilesConfig`
  and `apps.prepress.apps.PrepressConfig`; added `PRIVATE_MEDIA_ROOT`,
  `FILES_*` technical limits, `DATA_UPLOAD_MAX_MEMORY_SIZE`, six file/prepress
  throttle scopes, and the additive `SeverityOnFailEnum` Spectacular override.
- `backend/config/settings/test.py`: file/prepress throttle scopes raised to
  `10000/min` for deterministic tests.
- `backend/config/api_urls.py`: mounted `/api/v1/files/` and
  `/api/v1/prepress/`.
- `backend/apps/common/api/exceptions.py`: additive mapping for Files and
  Prepress domain errors.
- `backend/tests/conftest.py`: autouse fixture isolates `PRIVATE_MEDIA_ROOT`
  under pytest `tmp_path` per test.
- `.env.example`: documented private media root, provisional file limits and
  six non-secret file/prepress throttle defaults.
- `.gitignore`: ignores `private_media/` and `test_private_media/`.

### 2.2 Tests (new)

- `backend/tests/files_helpers.py` - synthetic customer/staff/order/file
  fixtures, chunk upload, binary payload and redaction helpers.
- `backend/tests/test_files_storage_unit.py` (40 tests)
- `backend/tests/test_files_services.py` (17 tests)
- `backend/tests/test_files_api_customer.py` (7 tests)
- `backend/tests/test_files_api_staff.py` (3 tests)
- `backend/tests/test_prepress_services.py` (8 tests)
- `backend/tests/test_prepress_api_customer.py` (3 tests)
- `backend/tests/test_prepress_api_staff.py` (4 tests)
- `backend/tests/test_files_prepress_rate_limit.py` (5 tests)
- `backend/tests/test_files_prepress_migrations.py` (5 tests)
- `backend/tests/test_files_prepress_concurrency.py` (8 tests)
- `backend/tests/test_files_prepress_openapi.py` (1 test)

Total: **101 new tests**.

### 2.3 Documentation

- `docs/sprint-5-plan.md` and `docs/sprint-5-owner-decisions.md` (planning and
  decision records, created before implementation).
- `docs/sprint-5-report.md` (this report).
- `README.md` and `docs/architecture.md` updated for Sprint 5.

## 3. Data model, migrations and database integrity

Fourteen models with UUID primary keys and UTC timestamps:

`apps.files`:

- `DesignFile` - order/optional order-item ownership, sanitized display name,
  current version number; no delete.
- `FileVersion` - immutable version with display-only original filename,
  server-generated unique storage key, detected format, size and SHA-256
  checksum.
- `FileChecksum` - immutable one-to-one version checksum record.
- `FileUploadSession` - resumable upload session with server-computed chunk
  size/count, expiry, status, optional expected checksum and completed version.
- `FileAccessGrant` - hashed single-use short-lived download capability.
- `FileProcessingJob` - idempotent processing job state/attempts/safe result.
- `FileIdempotencyRecord` - append-only idempotency record for state-changing
  files POST actions.

`apps.prepress`:

- `PrepressProfile` and `PrepressChecklist` - staff-configurable named
  checklist items without seeded operational thresholds.
- `PrepressInspection` - immutable automatic/manual inspection with bounded safe
  checks JSON and status.
- `PrepressIssue` - info/warning/blocking issue with one-way resolution and
  append-only content.
- `FileApproval` - version-bound customer approval with immutable content and
  one-way revocation; at most one active approval per version.
- `ApprovalEvent` - append-only approval/revocation history.
- `PrepressIdempotencyRecord` - append-only idempotency record for prepress
  mutations.

Key invariants enforced by services, constraints and PostgreSQL triggers:

- Finalized file versions, checksums, checks, approval content/events and
  audit rows are immutable/append-only and cannot be hard-deleted through
  normal ORM paths.
- Upload session content fields are immutable; status transitions are guarded
  and completed/failed/cancelled sessions reject further chunks.
- A `DesignFile.current_version_number` increase revokes active approvals for
  prior versions (service plus PostgreSQL trigger backstop) and appends
  `ApprovalEvent` rows; approval is bound to the exact current version and
  checksum.
- Cross-table triggers guard order/item/design-file/version membership and
  consistency between approvals, inspections, versions and orders.
- Download grants are one-way single-use (`used_at` only) with hashed tokens;
  raw tokens are never stored.
- Prepress custom permissions are declared by migration
  `0003_prepress_custom_permissions` on the inspection/issue models.
- Django admin registrations for Files and Prepress are read-only/disabled for
  writes; direct superuser/ORM bypass of triggers remains a documented residual
  limitation.

Migrations are reversible and verified on PostgreSQL by
`test_files_prepress_migrations.py`: all `files` and `prepress` migrations
roll back to zero (tables removed), re-apply cleanly and recreate the expected
tables, permissions and triggers, including trigger backstop tests for
immutability, no-delete and approval revocation.

## 4. Services and business behavior

All writes are transactional service calls (`apps.files.services` and
`apps.prepress.services`) with deterministic advisory/row locks, idempotency,
audit and PostgreSQL backstops.

### 4.1 Files

- **Upload sessions:** creation validates customer ownership or staff
  permission, order/item membership, order state, active-file count, total size
  and allowed format expectations; the server computes chunk size/count and
  expiry. Session creation and completion require `Idempotency-Key`.
- **Chunks and resume:** raw chunk `PUT` validates session ownership/active
  state, expiry, index bounds, exact expected length and optional
  `X-Chunk-SHA256`; writes are atomic and idempotent by index while the session
  is in progress. Incomplete sessions can resume by uploading missing indexes;
  completed/expired/failed sessions reject new chunks.
- **Completion:** locks the session, verifies every chunk/size, assembles bytes
  while computing authoritative SHA-256, verifies optional declared checksum,
  sniffs magic bytes for PDF/PNG/JPEG/TIFF, enforces the configured allowlist,
  atomically stores the file under a server-generated private storage key,
  creates `DesignFile`/`FileVersion`/`FileChecksum`/`FileProcessingJob`, updates
  the session, audits and enqueues processing after commit. A new version
  increments the version number and revokes active prior approvals.
- **Private storage:** local filesystem under `PRIVATE_MEDIA_ROOT` outside
  public media; path traversal and unsafe keys are rejected; original
  filenames are sanitized display metadata only and never used as paths.
- **Processing:** Celery task verifies stored bytes/checksum/size/format,
  updates `FileProcessingJob` idempotently and triggers baseline automatic
  prepress inspection; bounded retries/backoff and observable error codes.
  Expired upload session cleanup runs via Celery. No malware scanner is
  available; scanning is explicitly not performed and never reported clean.
- **Download grants:** owner customer or staff with
  `files.download_designfile` creates a grant; response contains a short-lived
  URL with an HMAC-derived opaque token while only its SHA-256 hash is stored.
  Download validates constant-time hash, database-time expiry and single-use
  `used_at` atomically, streams `application/octet-stream` with attachment
  disposition and `nosniff`, and audits. Invalid/expired/used/cross-owner cases
  return indistinguishable safe errors.
- **Version comparison:** metadata/checksum/size/format comparison endpoint
  without false claims of binary diff or preview generation.

### 4.2 Prepress

- **Profiles/checklists:** staff-configurable profiles and checklist items
  (code, label, check type, severity on fail, required flag, sequence); no
  operational thresholds or profiles are seeded.
- **Automatic baseline inspection:** always verifies stored bytes, checksum,
  size and format integrity and extracts reliable basic metadata (PNG/JPEG
  dimensions, basic PDF page count). Unsupported/deep checks (bleed, safe
  margin, embedded fonts, color profile, out-of-bounds, image quality, blank
  pages, TIFF dimensions) are recorded `not_available` with safe detail and
  never fabricated as passed; required unavailable checks fail closed.
- **Manual inspections/issues:** staff with exact permissions record manual
  inspections/issues with mandatory inputs; blocking/warning failures can
  create issues; issue resolution is one-way (`open` -> `resolved`/`waived`)
  with mandatory resolution note and audit.
- **Revision requests:** staff with `prepress.request_file_revision` request a
  revised file with mandatory reason, creating a `requires_revision` inspection
  and blocking issue.
- **Customer approval:** only the authenticated owner customer may approve;
  approval requires mandatory approval text, the exact current version, an
  existing latest inspection that is not `requires_revision` and no open
  blocking issues. At most one active approval per version; staff cannot approve
  on the customer's behalf. Every new version revokes active prior approvals
  and records append-only approval events. Approval is bound to exact
  version/checksum.
- **Production readiness guard:** `ensure_order_ready_for_production` /
  `evaluate_production_readiness` fail closed unless the order is non-terminal
  and has at least one `DesignFile`, and every current version has succeeded
  processing, a latest inspection that is not `requires_revision`, no open
  blocking issues and an active approval bound to that exact version. Staff
  readiness endpoint returns structured blockers. Sprint 5 does not enable
  order production transitions; Sprint 6 must call this guard and reference
  exact approved version IDs.

## 5. API, permissions, throttles and OpenAPI

27 paths under `/api/v1/files/` (16) and `/api/v1/prepress/` (11).

### 5.1 Files routes

Customer routes (active customer JWT, owner-scoped, generic 404 for
cross-owner/missing):

- `GET /api/v1/files/`, `GET /api/v1/files/{id}/`,
  `GET /api/v1/files/{id}/versions/compare/`
- `POST /api/v1/files/upload-sessions/` (`Idempotency-Key`),
  `GET /api/v1/files/upload-sessions/{id}/`,
  `PUT /api/v1/files/upload-sessions/{id}/chunks/{index}/`,
  `POST /api/v1/files/upload-sessions/{id}/complete/` (`Idempotency-Key`)
- `POST /api/v1/files/versions/{id}/download-grants/` (`Idempotency-Key`)

Capability route:

- `GET /api/v1/files/download-grants/{id}/?token=...` - public capability
  (allow-any with opaque token), throttled, short-lived and single-use.

Staff routes under `/api/v1/files/admin/` (exact codenames):

- `GET admin/files/`, `GET admin/files/{id}/` (`files.view_designfile`)
- `POST admin/upload-sessions/`, `GET admin/upload-sessions/{id}/`,
  `PUT admin/upload-sessions/{id}/chunks/{index}/`,
  `POST admin/upload-sessions/{id}/complete/` (`files.upload_designfile`)
- `POST admin/versions/{id}/download-grants/`
  (`files.download_designfile`)

### 5.2 Prepress routes

Customer routes under `/api/v1/prepress/` (active customer JWT, own order only):

- `GET orders/{order_id}/inspections/`,
  `GET orders/{order_id}/inspections/{id}/`
- `GET orders/{order_id}/file-approvals/`
- `POST orders/{order_id}/file-approvals/` (`Idempotency-Key`)

Staff routes under `/api/v1/prepress/admin/` (exact codenames):

- `GET orders/{order_id}/inspections/`, `GET inspections/{id}/`
  (`prepress.view_prepressinspection`)
- `POST orders/{order_id}/inspections/` (`prepress.inspect_file`,
  `Idempotency-Key`)
- `POST inspections/{id}/issues/` (`prepress.inspect_file`,
  `Idempotency-Key`)
- `POST issues/{id}/resolve/` (`prepress.manage_prepressissue`,
  `Idempotency-Key`)
- `POST orders/{order_id}/request-revision/`
  (`prepress.request_file_revision`, `Idempotency-Key`)
- `GET orders/{order_id}/production-readiness/`
  (`prepress.view_prepressinspection`)
- `GET/POST admin/profiles/`, `GET/PATCH admin/profiles/{id}/`
  (`prepress.view_prepressprofile` / `prepress.manage_prepressprofile`)

### 5.3 Permissions, idempotency and throttles

Exact custom codenames (OD-S5-09; no automatic role mapping, admin read-only):

- Files: `files.upload_designfile`, `files.download_designfile` plus default
  `files.view_designfile`.
- Prepress: `prepress.inspect_file`, `prepress.manage_prepressissue`,
  `prepress.request_file_revision`, `prepress.manage_prepressprofile` plus
  default `prepress.view_prepressinspection`, `prepress.view_prepressprofile`.

All state-changing files/prepress `POST` routes require `Idempotency-Key`
(OD-S5-12). Replays with the same actor/operation/key and canonical payload
(including `request_id`) return the original result; changed payloads return
`409 idempotency_conflict`. Chunk `PUT` is idempotent by index without a key.
Strict serializers reject unknown/read-only fields and client-supplied storage
keys, checksums or statuses.

Throttle scopes (OD-S5-10; env-configurable non-secret defaults in settings and
`.env.example`, test settings override to `10000/min`):

| Scope | Env var | Default |
| --- | --- | --- |
| `files_read` | `DRF_THROTTLE_FILES_READ` | `120/min` |
| `files_upload` | `DRF_THROTTLE_FILES_UPLOAD` | `30/min` |
| `files_download` | `DRF_THROTTLE_FILES_DOWNLOAD` | `60/min` |
| `prepress_read` | `DRF_THROTTLE_PREPRESS_READ` | `120/min` |
| `prepress_mutation` | `DRF_THROTTLE_PREPRESS_MUTATION` | `60/min` |
| `prepress_approval` | `DRF_THROTTLE_PREPRESS_APPROVAL` | `20/min` |

Exceeded limits return the structured `429 throttled` envelope with
`Retry-After`; buckets are per-user/scope-isolated.

OpenAPI: `manage.py spectacular --validate` produces no warnings/errors; schema
is 371,225 bytes. `test_files_prepress_openapi.py` asserts the 16 Files paths,
11 Prepress paths, methods/tags, required `Idempotency-Key` headers on
idempotent operations, safe schemas/redaction and absence of secrets,
storage keys or token hashes.

## 6. Security, concurrency and integrity verification

- Backend authorization at view and service layers; customer ownership scoping
  with generic 404s; exact staff codenames; no automatic permission grants;
  read-only admin.
- Private storage with server-generated keys; path traversal rejected;
  extension/content-type never trusted; magic-byte sniffing; allowed-format
  fail-closed rejection.
- No public permanent URL; short-lived single-use HMAC-derived capability
  tokens with only SHA-256 hash stored, constant-time comparison, database-time
  expiry and atomic consumption; download responses use
  `application/octet-stream`, attachment disposition and `nosniff`.
- No malware scan is claimed; no uploaded bytes are executed or previewed.
- Sensitive mutations write sanitized append-only audit rows in the same
  transaction; response tests scan for `storage_key`, `token_hash`,
  `PRIVATE_MEDIA_ROOT`, SQL/driver names, tracebacks and duplicate-key internals.
- PostgreSQL triggers/constraints back immutable/append-only records, no hard
  delete, upload-session transition/content rules, approval revocation on new
  version and cross-table membership/consistency.
- True threaded PostgreSQL concurrency tests (`test_files_prepress_concurrency.py`,
  8 tests) cover: same-key completion replay, distinct-key completion race,
  single-use grant consumption race, same-key and distinct-key approval races,
  concurrent issue resolution, concurrent profile creation and new-version vs
  approval race.
- Defects found and fixed during implementation/verification:
  - Missing Prepress custom permissions on `PrepressInspection` and
    `PrepressIssue` fixed with model `Meta.permissions` and migration
    `prepress.0003_prepress_custom_permissions`.
  - `CustomerUploadSessionSerializer.get_uploaded_chunks` returned stale
    progress for completed/failed sessions; corrected to return `[]` when the
    session is not in progress.
  - OpenAPI schema enum collision for prepress severity resolved by adding the
    additive `SeverityOnFailEnum` override in `SPECTACULAR_SETTINGS`; schema
    validation is now warning-free.
  - Rate-limit test resource warning fixed by consuming streaming content and
    closing response resource closers; rerun is clean.
- No real payment, refund, SMS or external integration was simulated.

## 7. Verification results

All commands run from `C:\path\to\project\Chapino\backend` with
`.\.venv\Scripts\python.exe`; PostgreSQL 17 test database used for all
acceptance tests (no SQLite).

| Check | Exact result |
| --- | --- |
| Full PostgreSQL suite `pytest -q --create-db --cov --cov-report=term-missing` | **641 passed in 396.64s** (baseline 540 preserved + 101 new Sprint 5 tests), no warnings |
| Overall branch coverage | **94%** (12,452 stmts, 597 missed, 3,348 branches, 337 partial) |
| Files/Prepress combined coverage | **92%** (3,051 stmts, 170 missed, 710 branches, 106 partial); 20 files at 100% coverage; `apps/prepress/services.py` 93%, `apps/files/storage.py` 90%, `apps/files/services.py` 82% |
| Sprint 5-specific tests | 101 collected: storage unit 40, files services 17, files customer API 7, files staff API 3, prepress services 8, prepress customer API 3, prepress staff API 4, rate limit 5, migrations 5, concurrency 8, OpenAPI 1 |
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `pip check` | `No broken requirements found.` |
| `compileall -q apps config tests` | Exit 0 (`compileall OK`) |
| `manage.py spectacular --validate` | Valid with no warnings/errors; generated schema 371,225 bytes |
| Migration rollback/reapply (`test_files_prepress_migrations.py`) | Passed on PostgreSQL: files/prepress tables removed at zero, re-applied with expected tables/permissions/triggers |
| `manage.py check --deploy` (production settings, temporary check-only env) | `System check identified no issues (0 silenced).` (local settings check only; not deployment) |
| Live local HTTP smoke (`runserver 127.0.0.1:8127 --noreload`, process-only `CACHE_BACKEND=locmem`, `DJANGO_DEBUG=false`) | `/api/v1/health/live/` 200; `/api/v1/health/ready/` 200; `/api/v1/schema/` 200 (371,225 bytes); Files/Prepress customer/staff routes 401 structured envelope; unknown route 404 structured envelope; structured request logs |
| Development DB | Files/Prepress migrations not applied to development DB; no data written by smoke; no production/real data touched |

Residual uncovered Files/Prepress branches are defensive guards/error paths
(for example malformed/expired stored state, rare storage I/O failure branches,
defensive exception fallbacks and non-reachable service guards), not
unexercised primary flows; no 100% coverage is claimed.

## 8. Technical debt register

| ID | Item | Severity | Status / mitigation |
| --- | --- | --- | --- |
| S5-D01 | No malware scanner integration/quarantine | High if required by policy | Scanning explicitly not performed; never reported clean; owner must select scanner/quarantine policy before production |
| S5-D02 | Private local storage only; no S3/MinIO/shared storage verification | Medium | Storage abstraction and private root; multi-instance/shared storage unverified debt |
| S5-D03 | Provisional file limits/formats/TTLs | Medium | Env-configurable technical guards; pending owner confirmation/revision (OD-S5-02) |
| S5-D04 | No deep PDF preflight/color/font/bleed engine | Medium | Baseline integrity/metadata checks only; unsupported/deep checks recorded `not_available`; required unavailable checks fail closed |
| S5-D05 | Retention/archival/deletion policy deferred | Medium | No delete/archive endpoint or hard delete; triggers block deletion; owner policy required |
| S5-D06 | Download capability links are bearer credentials until single use/expiry | Medium | Short TTL, hash-only storage, atomic single-use; no revoke/refresh endpoint |
| S5-D07 | Production readiness baseline requires at least one file | Medium | Fail-closed guard; exemption/configuration for file-less services requires owner decision (OD-S5-11) |
| S5-D08 | Approval policy questions open | Medium | Baseline owner-only, exact current version, no open blocking issues/requires_revision; warnings/offline approval/legal wording pending owner |
| S5-D09 | No role-to-permission auto mapping / operational assignees | Medium | Exact codenames defined; owner must assign permissions |
| S5-D10 | Throttles depend on shared cache; Redis unverified | Low for correctness | Cache is defense-in-depth; PostgreSQL remains correctness source |
| S5-D11 | Live Redis/Celery worker/beat/beat schedule unverified | Medium | Eager Celery and locmem cache in tests; processing/cleanup tasks tested in eager mode only |
| S5-D12 | Direct ORM/admin bypass risk | High | Read-only admin and PostgreSQL triggers/constraints; superuser bypass documented residual |
| S5-D13 | Advisory locks cooperative; no exclusion extension | Medium | Deterministic service locks + unique/constraint/trigger backstops; no `btree_gist` enabled |
| S5-D14 | Customer-uploaded session resume overwrite policy/cleanup TTLs pending confirmation | Low/Medium | Session TTL and chunk overwrite baseline documented; owner may revise |
| S5-D15 | Files/Prepress migrations not applied to development DB | Low | Development DB intentionally untouched; deployment/migrate requires owner approval |
| S5-D16 | Unverified infrastructure carried forward | Medium | Docker/Linux/Nginx/TLS, CI, load, backup/restore, browser E2E and authenticated live production HTTP flows remain tracked |

## 9. Owner decisions

OD-S5-01..OD-S5-13 baseline implemented as recommended in
`docs/sprint-5-owner-decisions.md`, pending explicit owner confirmation or
revision:

- OD-S5-01: private local filesystem storage under `PRIVATE_MEDIA_ROOT` with
  server-generated keys and storage abstraction; no public URL/S3 in Sprint 5.
- OD-S5-02: provisional env-configurable limits/formats/TTLs as technical
  guards; no invented thresholds for bleed/resolution/color.
- OD-S5-03: resumable chunk PUT protocol, server chunk sizing, completion
  verification and idempotent session create/complete.
- OD-S5-04: malware scanning not available and explicitly `not_performed`;
  never claimed clean.
- OD-S5-05: HMAC-derived short-lived single-use download grants with hash-only
  storage and atomic consumption.
- OD-S5-06: retention/archival/deletion deferred; no hard delete of finalized
  files/checksums/approvals/events.
- OD-S5-07: automatic baseline integrity/metadata checks; configurable
  profiles/checklists; unsupported/deep checks `not_available`; required
  unavailable checks fail closed.
- OD-S5-08: customer-owner-only version-bound approval; new version revokes
  prior active approvals (service + trigger); append-only events; staff cannot
  approve on customer's behalf.
- OD-S5-09: exact Files/Prepress permission codenames, no auto grants,
  read-only admin, service-layer re-checks.
- OD-S5-10: six env-configurable file/prepress throttle scopes documented in
  `.env.example`.
- OD-S5-11: fail-closed production readiness guard requiring at least one file,
  passed/non-revision latest inspection, no open blocking issues and active
  approval bound to each current version; Sprint 6 must call it.
- OD-S5-12: mandatory `Idempotency-Key` on all state-changing files/prepress
  POST routes with canonical request hash including `request_id`; strict
  serializers.
- OD-S5-13: Celery processing and cleanup tasks with bounded retries/backoff,
  observable job status/error codes and audit; live Redis/worker/beat topology
  pending owner.

Explicit owner confirmations still recommended: OD-S5-01..13 as implemented;
file limits/formats/TTLs, malware scanner/quarantine policy, retention/archival
policy, deep preflight tooling/thresholds, approval legal wording/warnings/
offline approval policy, file-less service exemption, staff role-to-permission
mapping and operational assignees, shared-cache/Redis and worker/beat
infrastructure, and development DB migration approval.

## 10. Process compliance and next step

- No commit, push, tag, branch, stash, deployment or production change.
- No real payment/refund/SMS/provider transaction; guest ordering remains
  disabled.
- No test weakened/deleted; no unresolved debt concealed.
- Next: Sprint 6 (Production, Machines & Inventory) per official
  roadmap/specification, planned and implemented sequentially through Sprint 9.
  Comprehensive independent audit remains deferred until after Sprint 9.
