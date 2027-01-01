# Sprint 5 (Files & Prepress) - Owner Decisions Baseline

- **Date:** 2026-12-21
- **Status:** Baseline recommendations implemented under the owner's continuous
  Sprint 4-9 authorization. Each item remains pending explicit owner
  confirmation or revision. Where policy is unresolved, behavior fails closed
  or is explicitly reported as `not_available`/deferred; no fake business rule
  is encoded.

## Binding requirements from the specification

1. Uploaded files are stored privately; no public permanent URL; access is
   controlled by the backend.
2. Content-Type and extension alone are not trusted; file type must be
   inspected.
3. Checksum of the approved version must be fixed and traceable.
4. Heavy file processing runs in Celery.
5. Every file change invalidates prior-version approval; production must be
   bound to the exact approved version.
6. No real secrets, credentials, operational file limits, final formats,
   retention policy or malware scanner is invented.

## Decisions (implemented baseline pending owner confirmation)

### OD-S5-01 - Private storage backend

- **Baseline:** Local private filesystem storage under
  `PRIVATE_MEDIA_ROOT` (outside public `MEDIA_ROOT`), with server-generated
  storage keys and an internal storage abstraction. No public URL, no static
  serving, no S3/MinIO integration in Sprint 5.
- **Consequences:** Private local files are not reachable through `/media/`;
  download only through short-lived single-use grant links. S3/MinIO, shared
  storage and multi-instance deployment remain unverified debt.
- **Reversal:** Owner selects S3-compatible/MinIO endpoint and credentials;
  storage implementation swaps behind the private storage interface.

### OD-S5-02 - Provisional technical file limits and formats

- **Baseline (provisional technical guards, env-configurable):**
  - max upload size `FILES_MAX_UPLOAD_BYTES` default 104,857,600 bytes (100 MiB);
  - chunk size `FILES_MAX_CHUNK_BYTES` default 1,048,576 bytes (1 MiB);
  - max chunks `FILES_MAX_CHUNKS` default 10,000;
  - max active files per order `FILES_MAX_ACTIVE_FILES_PER_ORDER` default 20;
  - upload session TTL `FILES_UPLOAD_SESSION_TTL_SECONDS` default 3,600;
  - download grant TTL `FILES_DOWNLOAD_GRANT_TTL_SECONDS` default 300;
  - detected format allowlist `FILES_ALLOWED_FORMATS` default
    `pdf,png,jpeg,tiff`.
- **Why provisional:** Section 25 of the specification leaves exact file size
  limits and final formats to the owner. These values are technical safety
  guards, not claimed business policy; disallowed formats fail closed with
  `file_type_not_allowed`.
- **Required owner decision:** confirm or revise limits, formats, counts and
  TTLs before production. No thresholds for bleed/resolution/color are invented.

### OD-S5-03 - Resumable upload protocol

- **Baseline:** Session creation declares total size and optional expected
  SHA-256; server computes chunk size/total chunks. Client uploads raw chunk
  bytes to `PUT .../chunks/{index}/` (`application/octet-stream` or multipart
  `chunk`), optional `X-Chunk-SHA256` verified. Incomplete sessions can resume
  by uploading missing indexes; completion verifies all chunks/sizes, computes
  authoritative SHA-256, verifies optional declared checksum, sniffs type and
  atomically stores the file. Session create and complete require
  `Idempotency-Key`; chunk PUT is idempotent by index while in progress.
- **Limits:** Chunk overwrite before completion is allowed; completion consumes
  the session; expired/failed/completed sessions reject new chunks. Orphan temp
  cleanup runs via task for expired sessions; no finalized file deletion.

### OD-S5-04 - Malware scanning

- **Baseline:** No malware scanner is available locally; scanning is **not
  performed** and never reported as clean. Processing jobs verify stored bytes,
  checksum, size and format only. `PrepressIssue`/inspection results do not
  claim antivirus results.
- **Required owner decision:** select scanner/tool and quarantine policy before
  production if required; integration must fail closed or explicitly report
  scan unavailable according to approved policy.

### OD-S5-05 - Short-lived download grants

- **Baseline:** Authenticated owner customer or staff with
  `files.download_designfile` creates a `FileAccessGrant`; response contains a
  short-lived URL with an opaque HMAC-derived token (raw token never stored;
  only SHA-256 hash stored). Download route validates constant-time hash,
  database-time expiry and single-use `used_at` atomically, streams
  `application/octet-stream` with attachment disposition and `nosniff`, and
  logs audit. Invalid/expired/used tokens return the same generic error.
- **Limitation:** Capability links are bearer credentials until expiry/use;
  anyone possessing the link can consume it once. No refresh/revoke endpoint
  in Sprint 5; owner can adjust TTL via env.

### OD-S5-06 - Retention, deletion and archival

- **Baseline:** Deferred. No delete/archive endpoint or automatic deletion of
  finalized files/checksums/approvals/events; PostgreSQL triggers block hard
  deletion. Temporary upload chunks are cleaned on completion/failure/expiry.
- **Required owner decision:** retention period, deletion/archival procedure,
  legal hold and how historical order/approval records remain intact after
  archival.

### OD-S5-07 - Prepress checks and profiles

- **Baseline:** Automatic baseline inspection always verifies stored bytes
  checksum/size/format integrity and extracts basic metadata where reliable
  (PNG/JPEG dimensions, basic PDF page count). `PrepressProfile` +
  `PrepressChecklist` are staff-configurable checklists (no seeded data).
  Checks requiring owner thresholds or unavailable parsers (bleed, safe margin,
  embedded fonts, color profile, out-of-bounds, image quality, blank pages,
  TIFF dimensions) are recorded `not_available` with safe detail and never
  fabricated as passed. Blocking/warning failed checks create issues.
- **Severities:** `info`, `warning`, `blocking`; only open `blocking` issues or
  `requires_revision` block production readiness. Staff can record manual
  inspection/issues and request a revised file with mandatory reason.
- **Limitation:** Baseline inspection is not a PDF/X preflight engine; deep
  preflight is deferred until approved parser/tooling and thresholds exist.

### OD-S5-08 - Customer approval and revocation

- **Baseline:** Only the authenticated customer owning the order can approve a
  `FileVersion`; staff cannot approve on the customer's behalf. Approval
  requires mandatory approval text, the exact current version of the
  `DesignFile`, an existing latest inspection that is not `requires_revision`
  and has no open blocking issues. At most one active approval per version.
  Every new version revokes all active approvals for prior versions (service
  and PostgreSQL trigger backstop) and appends `ApprovalEvent` rows with actor/
  system actor, timestamp, version and reason; revoked approval content is
  immutable. Approval is bound to exact version/checksum; production readiness
  requires active approval of each current version.
- **Required owner decision:** whether approval can ever be granted with
  warnings, whether staff may approve on behalf of offline customers, and
  exact approval text legal wording.

### OD-S5-09 - Permissions and admin

- **Baseline:** No role-to-permission auto mapping. Files staff codenames:
  `files.view_designfile` (default view), `files.upload_designfile`,
  `files.download_designfile`. Prepress codenames:
  `prepress.view_prepressinspection`, `prepress.inspect_file`,
  `prepress.manage_prepressissue`, `prepress.request_file_revision`,
  `prepress.view_prepressprofile`, `prepress.manage_prepressprofile`.
  Customers use owner-scoped authentication only. Django admin registrations
  are read-only/disabled for writes. Services repeat permission/ownership
  checks as defence in depth.
- **Required owner decision:** assign codenames to operational roles and
  assignees.

### OD-S5-10 - Throttles

- **Baseline:** Cache-backed DRF scoped throttles with env-configurable rates:
  `files_read` 120/min, `files_upload` 30/min, `files_download` 60/min,
  `prepress_read` 120/min, `prepress_mutation` 60/min, `prepress_approval`
  20/min (`DRF_THROTTLE_FILES_*` / `DRF_THROTTLE_PREPRESS_*`), documented in
  `.env.example`; structured 429 envelope with `Retry-After`. Redis/shared
  cache remains unverified; throttles are defense-in-depth only.
- **Required owner decision:** production cache infrastructure and rate tuning.

### OD-S5-11 - Production readiness guard and Sprint 6 integration

- **Baseline:** Sprint 5 does not enable order production transitions (they
  remain reserved/fail-closed from Sprint 4). A fail-closed readiness guard and
  staff readiness endpoint are implemented: order must have at least one
  `DesignFile`; each current version must have succeeded processing, a latest
  inspection that is not `requires_revision`, no open blocking issues and an
  active approval bound to that exact version; cancelled/terminal orders block.
  Sprint 6 production-start service must call this guard before starting
  production and reference exact approved `FileVersion` ids.
- **Required owner decision:** whether some orders/services require no design
  file and how that exemption is configured/approved (baseline is fail-closed
  requiring at least one file).

### OD-S5-12 - Idempotency and strict inputs

- **Baseline:** All state-changing files/prepress `POST` routes require
  `Idempotency-Key` (session create/complete, download grant create, approval
  create, inspection create, issue create/resolve, request revision, profile
  create/update). Replays with same actor/operation/key/payload return the
  original result; changed payload returns `409 idempotency_conflict`.
  Request hashes include `request_id` consistent with Sprint 3/4. Chunk `PUT`
  is idempotent by index without a key. Strict serializers reject unknown/
  read-only fields and client-supplied storage keys/checksums/statuses.
- **Required owner decision:** whether any future bulk/archive operation needs
  idempotency replay.

### OD-S5-13 - Background processing and cleanup

- **Baseline:** File processing (`process_file_version`) runs via Celery,
  creates/updates `FileProcessingJob` idempotently, verifies stored bytes/
  checksum/format and triggers automatic prepress inspection. Expired upload
  session cleanup is a Celery task. Tests use eager Celery and locmem cache;
  live Redis/worker/beat remain unverified debt. Bounded retries/backoff apply
  to transient errors; failures are observable via job status/error code and
  audit.
- **Required owner decision:** production worker/beat/Redis topology and
  monitoring/alerting.

## Unresolved technical debt introduced or carried by Sprint 5

- No malware scanner integration/quarantine.
- No S3/MinIO or shared private storage verification.
- No deep PDF preflight/color/font/bleed engine; unsupported checks are
  `not_available` until tooling/thresholds are approved.
- Retention/archival/deletion policy deferred; no hard delete.
- Capability download links are bearer tokens until single use/expiry.
- Live Redis/Celery/Docker/Linux/Nginx/TLS/CI/load/backup/E2E remain
  unverified.
- Development database migrations are not applied automatically; deployment/
  migration requires owner approval.
