# Chapino Backend - Sprint 5 (Files & Prepress) Implementation Plan

- **Date:** 2026-12-21
- **Authoritative sources:** `Chapino_Backend_Full_Specification_v1.0.txt` Section 24
  Sprint 5, Section 9 (Files), Section 10 (Prepress), Section 20 (security/audit),
  Section 21 (API), Section 22 (background processing) and Section 23 (tests).
- **Status:** Implementation authorized by the owner's continuous Sprint 4-9
  instruction. Remaining policy recommendations in
  `docs/sprint-5-owner-decisions.md` are the implementation baseline pending
  explicit owner revision; unresolved policy fails closed.
- **Scope:** `apps.files` (private storage, resumable upload, checksums,
  versioning, processing jobs, short-lived single-use download grants) and
  `apps.prepress` (profiles/checklists, inspections, issues, version-bound
  customer approvals, approval revocation, production readiness guard).
  No production module, payment/refund, malware scanner, S3/MinIO integration,
  retention deletion policy or public permanent file URL is implemented.

## 1. Requirements mapped from the specification

| Requirement | Implementation |
| --- | --- |
| Multiple files per order/item | `DesignFile` belongs to `Order` and optional `OrderItem` of the same order; customer/staff upload routes |
| Large file + multipart/resumable upload | `FileUploadSession` with chunk PUT by index, progress, resume after incomplete upload, complete assembly |
| Checksum and integrity | Server computes SHA-256; optional client expected checksum verified; immutable `FileChecksum` record; processing re-verifies stored bytes |
| Size/count/type limits | Env-configurable provisional technical limits; content sniffing (magic bytes) for PDF/PNG/JPEG/TIFF; original filename never used as path |
| Safe naming / no path traversal | Server-generated storage keys; sanitized display filename only; storage path guard |
| Private storage / no public permanent URL | Private filesystem root outside `MEDIA_ROOT`; no public URL; authenticated download-grant creation and short-lived single-use capability link |
| File versioning | Immutable `FileVersion` per `DesignFile`; sequential version numbers; new version invalidates prior approvals |
| Heavy processing in Celery | `FileProcessingJob` + Celery task verifies stored bytes/checksum and triggers automatic prepress inspection; bounded retry; eager in tests |
| Malware scanning if available | No scanner is available locally; explicitly not performed and recorded as limitation; never claimed clean |
| Prepress inspection/issues | Automatic baseline checks + staff manual inspections/issues; `PrepressProfile`/`PrepressChecklist` configurable; severities info/warning/blocking |
| Customer approval with user/time/version/text | `FileApproval` + append-only `ApprovalEvent`; customer owner only; exact current version; mandatory approval text |
| Approval invalidation on file change | Service revokes active approvals and records event; PostgreSQL trigger backstop on `DesignFile.current_version_number` increase |
| Production blocked without approved version | `ensure_order_ready_for_production`/readiness service fails closed unless each current version has an active approval, passed/non-revision inspection and no open blocking issues; exposed as staff readiness check; Sprint 6 must call the guard |
| Version difference where possible | Metadata/checksum/size/format comparison endpoint (no false claim of binary diff) |

## 2. Domain model

### 2.1 `apps.files`

- `DesignFile`: order, optional order_item, owner customer (derived from order),
  sanitized display name, current_version_number, uploader/request id. No delete;
  no archive/delete policy in Sprint 5.
- `FileVersion`: design_file, version_number, uploader, original filename
  (display only), server-generated unique storage key, detected format, size,
  SHA-256 checksum. Immutable/append-only.
- `FileChecksum`: one-to-one version, algorithm `sha256`, value, size. Immutable.
- `FileUploadSession`: order, optional order_item/design_file, creator, sanitized
  filename, total size, server chunk size/total chunks, optional expected
  checksum, expiry, status (`in_progress`/`completed`/`failed`/`cancelled`),
  completed_version, request id. Content fields immutable; status transitions
  guarded by trigger.
- `FileAccessGrant`: file_version, recipient user, token hash, expiry, used_at,
  creator, request id. Immutable except one-way `used_at`; no delete.
- `FileProcessingJob`: version, job type, status, attempts, safe result/error,
  timestamps. Unique per version/job type; no delete.
- `FileIdempotencyRecord`: append-only actor/scope/operation/key request/response
  hashes for idempotent POST actions.

### 2.2 `apps.prepress`

- `PrepressProfile` + `PrepressChecklist`: configurable named checklist items
  with code, label, check_type, severity_on_fail, is_required, sequence. No
  seeded profiles; no invented thresholds.
- `PrepressInspection`: order, file_version, optional profile, source
  (`automatic`/`manual`), status (`passed`/`issues_found`/`requires_revision`),
  inspector, summary, bounded safe checks JSON, request id. Immutable/no delete.
- `PrepressIssue`: inspection, file_version, code, severity
  (`info`/`warning`/`blocking`), title, description, status
  (`open`/`resolved`/`waived`), resolver/resolution note/time. Content
  immutable; only open -> resolved/waived allowed; no delete.
- `FileApproval`: order, design_file, file_version, approving customer user,
  approval_text, approved_at, status (`active`/`revoked`), revocation fields.
  Content immutable; only active -> revoked; at most one active approval per
  version; no delete.
- `ApprovalEvent`: append-only history of approval and revocation events.
- `PrepressIdempotencyRecord`: append-only idempotency records.

## 3. Services and invariants

- All writes in transactional services (`apps.files.services`,
  `apps.prepress.services`), deterministic advisory locks and row locks.
- Upload session creation validates ownership, order state, limits, item/file
  membership, computes total chunks; idempotent by actor/key/request hash.
- Chunk upload validates session owner/staff permission, active/expired state,
  index bounds, exact expected chunk length, optional chunk SHA-256 header,
  atomic write; idempotent by index overwrite while in progress.
- Completion locks the session, validates all chunks and sizes, assembles
  bytes while computing SHA-256, verifies optional expected checksum, sniffs
  magic bytes, enforces allowed formats, writes to private storage atomically,
  creates DesignFile/FileVersion/FileChecksum/FileProcessingJob, updates
  session, audits; existing DesignFile gets next version and revokes active
  approvals (service + trigger backstop); enqueues processing task after commit.
- Download grants are created only by owner customer or staff with
  `files.download_designfile`; token is HMAC-derived, only its hash is stored,
  expires via database time, single-use; download endpoint streams
  `application/octet-stream` with attachment disposition and nosniff; invalid,
  expired, used and cross-owner cases are indistinguishable generic 404/403.
- Prepress automatic inspection runs safe baseline checks (stored bytes
  checksum/size/format, basic PNG/JPEG/PDF metadata where reliable) and
  profile checklist items; unsupported checks are recorded `not_available`, not
  invented; blocking failures create blocking issues.
- Staff manual inspection/issues require exact permissions and mandatory
  reasons/notes; request-revision creates a `requires_revision` inspection with
  a blocking issue.
- Customer approval: owner only, current version only, mandatory approval text,
  requires latest inspection for the version with no open blocking issues and
  no `requires_revision`; duplicate active approval conflicts (or replays with
  same idempotency key); records approval event and audit.
- Production readiness guard fails closed if order has no files, any design
  file current version is unapproved/revoked, processing failed/incomplete,
  inspection missing/requires_revision, or open blocking issue exists; order
  cancelled/terminal also blocks. Readiness API returns structured blockers.

## 4. API routes and permissions

Customer routes (`/api/v1/files/`, active customer profile, owner-scoped,
generic 404 for other customers):

- `GET files/`, `GET files/{id}/`, `GET files/{id}/versions/compare/`
- `POST files/upload-sessions/` (`Idempotency-Key`), `GET files/upload-sessions/{id}/`,
  `PUT files/upload-sessions/{id}/chunks/{index}/`, `POST files/upload-sessions/{id}/complete/`
  (`Idempotency-Key`)
- `POST files/versions/{id}/download-grants/` (`Idempotency-Key`)

Download capability route: `GET /api/v1/files/download-grants/{id}/?token=...`
(AllowAny capability, throttled, short-lived/single-use).

Staff routes (`/api/v1/files/admin/`, exact codenames; no auto grants;
read-only admin):

- `GET admin/files/`, `GET admin/files/{id}/` (`files.view_designfile`)
- `POST admin/upload-sessions/`, `GET admin/upload-sessions/{id}/`,
  `PUT admin/upload-sessions/{id}/chunks/{index}/`,
  `POST admin/upload-sessions/{id}/complete/` (`files.upload_designfile`)
- `POST admin/versions/{id}/download-grants/` (`files.download_designfile`)

Customer prepress routes (`/api/v1/prepress/`, active customer profile, own
order only):

- `GET orders/{order_id}/inspections/`, `GET orders/{order_id}/inspections/{id}/`
- `GET orders/{order_id}/file-approvals/`
- `POST orders/{order_id}/file-approvals/` (`Idempotency-Key`)

Staff prepress routes (`/api/v1/prepress/admin/`, exact codenames):

- `GET orders/{order_id}/inspections/`, `GET inspections/{id}/` (`prepress.view_prepressinspection`)
- `POST orders/{order_id}/inspections/` (`prepress.inspect_file`, `Idempotency-Key`)
- `POST inspections/{id}/issues/` (`prepress.inspect_file`, `Idempotency-Key`)
- `POST issues/{id}/resolve/` (`prepress.manage_prepressissue`, `Idempotency-Key`)
- `POST orders/{order_id}/request-revision/` (`prepress.request_file_revision`, `Idempotency-Key`)
- `GET orders/{order_id}/production-readiness/` (`prepress.view_prepressinspection`)
- `GET/POST admin/profiles/`, `GET/PATCH admin/profiles/{id}/`
  (`prepress.view_prepressprofile` / `prepress.manage_prepressprofile`)

Exact custom codenames:

- Files: `files.upload_designfile`, `files.download_designfile` plus default
  `files.view_designfile` (no automatic role mapping).
- Prepress: `prepress.inspect_file`, `prepress.manage_prepressissue`,
  `prepress.request_file_revision`, `prepress.manage_prepressprofile` plus
  default `prepress.view_prepressinspection`, `prepress.view_prepressprofile`.

Throttle scopes (env-configurable, test overrides 10000/min, documented in
`.env.example`): `files_read` 120/min, `files_upload` 30/min,
`files_download` 60/min, `prepress_read` 120/min, `prepress_mutation` 60/min,
`prepress_approval` 20/min.

## 5. Security and failure rules

- No public/permanent URL; no static serving of private media; path traversal
  rejected; original filename only sanitized display metadata.
- Content sniffing by magic bytes; extension/content-type never trusted.
- File/approval/checksum/event immutability and no-hard-delete enforced by
  PostgreSQL triggers; approval revocation one-way and cross-table consistency
  triggers for order/version/inspection membership.
- Download tokens stored hashed; constant-time comparison; expiry via database
  time; single-use atomic update; no storage key/path in responses.
- Customer IDOR prevention via owner-filtered querysets and generic 404s;
  staff exact permissions at view and service layers; strict serializers reject
  unknown/read-only fields and client storage paths/checksums/status.
- No malware scan is claimed; no external execution/preview of uploaded bytes.
- No real data or seeded operational profiles/formats/thresholds.

## 6. Verification plan (PostgreSQL only)

- Unit: filename sanitization, format sniffing, path safety, checksum/stream
  helpers, prepress check evaluators, serializer strictness, exception mapping,
  permission checks.
- DB/migration: tables/constraints/triggers apply/rollback/reapply; immutability
  and revocation triggers; approval invalidation trigger backstop; cross-table
  membership guards.
- Services: upload session lifecycle, resumable incomplete/resume, checksum
  mismatch, format rejection, size/count limits, version increment and approval
  revocation, download grant single-use/expiry, processing job/idempotent
  inspection, manual inspection/issues/resolve/request revision, approval
  rules, production readiness blockers.
- API: customer ownership/IDOR, strict inputs, redaction, idempotent replays and
  conflicts, staff exact permissions, throttles 429/Retry-After, OpenAPI paths
  and required Idempotency-Key parameters, download capability behavior.
- Concurrency: same-key completion/approval replay, concurrent new version vs
  approval, concurrent download grant use (single-use), concurrent issue
  resolution/approval duplicate guard.
- Full PostgreSQL regression with coverage, static checks, OpenAPI validation,
  deploy check and live smoke; report exact results and debt.

## 7. Deliverables

Production apps `apps/files` and `apps/prepress`, migrations/triggers, APIs,
settings/throttles/`.env.example`, tests, updated `README.md`,
`docs/architecture.md`, and `docs/sprint-5-report.md` (with debt/owner
decisions and verification evidence).
