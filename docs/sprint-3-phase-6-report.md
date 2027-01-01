# Chapino Backend — Sprint 3 Phase 6 Report (Documentation and Mandatory Report)

- **Date:** 2026-12-20
- **Status:** Phase 6 was implemented and verified locally. It now awaits
  explicit project-owner review and acceptance. **Phase 7+/Sprint 4 and any
  independent comprehensive audit remain blocked until explicit owner
  approval.**
- **Scope:** Sprint 3 Phase 6 "Documentation and mandatory report" only, per
  `docs/sprint-3-plan.md` Section 10 item 6 and Section 12: update `README.md`
  and `docs/architecture.md` for implemented Sprint 3 behavior, consolidate
  `docs/sprint-3-report.md` into the final Sprint 3 report, and write this
  `docs/sprint-3-phase-6-report.md`. Documentation and reporting only.
- **Process:** No production code, test, calculation, financial model,
  migration, dependency, setting, URL, admin, serializer or `.env.example`
  change was made. No commit, push, tag, branch, merge, deployment, production
  access, real business data, secret or PostgreSQL extension was introduced.
  All work remains local and uncommitted. No test was deleted, skipped,
  xfailed or weakened, and SQLite was never used for verification.

## 1. Scope delivered and capabilities documented

### 1.1 Authorized sources reviewed

Before editing documentation, the plan and prior evidence were reviewed:

- `docs/sprint-3-plan.md` — Section 10 item 6, Section 12 report requirement
  and Sections 9.1–9.5 verification expectations.
- Existing `docs/sprint-3-report.md` (previous Phases 1–3 report, dated
  2026-12-16) — reviewed and preserved/extended rather than blindly
  overwritten.
- `docs/sprint-3-phase-4-report.md` (API, permissions, serializers,
  idempotency/throttling, OpenAPI, verification, defects, limitations).
- `docs/sprint-3-phase-5-report.md` (tests, hardening fixes, coverage,
  migration/deploy/smoke verification, debt and open decisions).
- `docs/sprint-2-report.md`, `docs/sprint-1-report.md` and
  `docs/sprint-0-report.md` for carried-forward debt and unverified
  infrastructure.
- Current repository state read-only: `apps/pricing` files/models/migrations,
  `apps/audit`, `apps/pricing/api/urls.py`, settings throttle/OpenAPI config,
  test file names and development DB/migration state.

No code or test was modified based on the review. The docs describe only
implemented behavior already present in the repository.

### 1.2 Capabilities documented (no new runtime capability introduced)

Phase 6 adds no runtime behavior; it documents the capabilities delivered in
Phases 1–5:

- **Foundation and DSL:** Decimal-only money/unit helpers, integer-Toman
  `ROUND_HALF_UP` quantization, restricted arithmetic DSL (no function calls,
  attributes, strings, imports or code execution; version/checksum/node/depth/
  length checks), trusted input registry and attribute schema normalization.
- **Data model and PostgreSQL integrity:** 15 pricing models, minimal
  append-only `AuditLog`, constraints/foreign keys, pricing trigger functions/
  triggers, audit append-only trigger, reversible migrations, read-only admin.
- **Engine and services:** publication/validation and retirement, effective-
  version resolution with group precedence and fail-closed ambiguity, tier
  validation, Decimal calculation engine, canonical SHA-256 snapshots and
  integrity verification, quote issuance/acceptance, manual override and
  supersession, quote-request submit/reject/issue, idempotency records,
  transaction-scoped advisory locks/`select_for_update`/database time and
  same-transaction audit.
- **API surface and permissions:** customer own quote/request/accept routes,
  staff configuration CRUD and publish/retire actions, staff quote issue/
  detail/accept/override and staff request submit/detail/reject/issue routes,
  exact permission matrix, mandatory `Idempotency-Key` on 8 quote/request POST
  actions, 7 pricing throttle scopes, strict serializers/redaction, structured
  error envelope, OpenAPI annotations and schema validation (33 pricing paths /
  62 operations; 8 required idempotency headers).
- **Hardening and verification:** six Phase 5 service fixes, 444 passing
  PostgreSQL tests, 94% overall / 97% `apps/pricing` branch coverage, 12
  threaded concurrency tests plus 1 DB-clock boundary test, static/OpenAPI/
  deploy checks, migration rollback/reapply and live local HTTP smoke.
- **Security and limitations:** permission/ownership controls, client-amount
  tampering protections, redaction, immutability/audit, error/infra hygiene,
  public schema/docs convention, cooperative advisory-lock limits, no
  `btree_gist`, unseeded business data/policies, unassigned roles and all
  unverified infrastructure.

### 1.3 Documentation deliverables

| File | Action | Content |
| --- | --- | --- |
| `README.md` | Updated | Sprint 3 Phases 1–6 status; repository tree includes pricing/audit and phase reports; Sprint 3 test/coverage results (444 passed, 94% overall / 97% `apps/pricing`; 175 baseline + 269 Sprint 3 tests); new "Pricing API endpoints in Sprint 3" section covering customer and staff routes, strict permissions, idempotency, throttles, safe errors, read-only admin, no-seed policy and audit; updated non-goals/security/open decisions/unverified infrastructure; further documentation links include final report and Phase 4–6 reports. |
| `docs/architecture.md` | Updated | Retitled Sprint 3 baseline; implemented modules table includes `apps.pricing` and `apps.audit`; planned modules adjusted; Sprint 3 data/constraint/migration conventions; new "Pricing architecture (Sprint 3)" covering foundation/DSL, publication/validation, calculation engine, quote lifecycle, transactions/locks, API/redaction/idempotency/throttles and audit; authorization and API convention updates (81/154 overall, 33/62 pricing, 8 idempotency params, error envelope, throttles); Sprint 3 endpoint groups; security baseline updates and residual database limits; open decisions updated with Sprint 3 owner items and unverified infrastructure. |
| `docs/sprint-3-report.md` | Consolidated/updated | Final Sprint 3 report (Phases 1–6) replacing the Phases 1–3-only version: scope by phase, owner decision compliance matrix, environment/dependencies, files changed, data model/migrations/PostgreSQL integrity, engine/locking/lifecycle behavior, full API/permission/throttle/OpenAPI contracts, security findings/controls, exact verification results, defects fixed, limitations/technical debt (including carried-forward Sprint 2 debt and unverified infrastructure), open owner decisions, Git/process compliance and acceptance gate. |
| `docs/sprint-3-phase-6-report.md` | Created | This report: Phase 6 scope, changed files, capabilities documented, verification, security, migrations, Phase 5 debt classification, owner decisions and process compliance. |

Existing historical phase reports (`docs/sprint-3-phase-4-report.md`,
`docs/sprint-3-phase-5-report.md`) were preserved unchanged as point-in-time
evidence. No documentation claims a commit, deployment, production
verification, clean Git state or completion of blocked phases.

## 2. Owner decision compliance (Phase 6)

| # | Binding owner instruction/constraint | Phase 6 evidence |
| --- | --- | --- |
| 1 | Execute Sprint 3 Phase 6 only; no Phase 7+ / Sprint 4 or comprehensive audit | Only the four documentation files in Section 4 were touched; Phase 7+/Sprint 4/audit not started. |
| 2 | Phase 6 is documentation/reporting only; do not change production code, tests, calculations, financial model, migrations, dependencies, settings or `.env.example` | No `backend/` file, migration, requirement, config, `.env.example` or test was edited; verification re-run only regenerated transient local run artifacts (`.coverage`). |
| 3 | No unilateral business/policy decisions | No tariff, formula, validity, role-mapping, currency, extension or workflow policy was chosen; open items remain explicitly listed as owner decisions in README/architecture/final report/Section 10. |
| 4 | Review plan and Phase 1–5 reports; extract official Phase 6 scope | Reviewed plan Sections 10/12, prior Phases 1–3 report, Phase 4/5 reports and baseline reports before updating docs (Section 1.1). |
| 5 | Classify which Phase 5 technical debts belong in Phase 6; leave out-of-scope items unchanged | Section 6 classifies every Phase 5 debt item as resolved documentation debt, documented decision-tracking item, or unchanged out-of-scope code/infra/business debt. |
| 6 | Preserve all existing PostgreSQL tests; never delete/skip/xfail/weaken | No test file was edited; full suite after doc updates is **444 passed** on PostgreSQL; no skipped/xfailed test; SQLite not used. |
| 7 | No commit, push, tag, branch, deploy, production access, real data seeding or secrets | None performed; repository remains local/uncommitted; no secrets/real data added to docs; `chapino_dev` pricing/audit tables remain 0 rows. |
| 8 | Stop for explicit owner approval after Phase 6 | Ends with explicit acceptance gate (Section 12); Phase 7+/Sprint 4 and audit remain blocked. |

## 3. Environment and dependencies

Unchanged from Phase 5; no environment or dependency change was needed.

| Item | Verified value |
| --- | --- |
| OS | Windows 10 (10.0.19045) |
| Python | 3.13.9 (`backend/.venv`) |
| Django | 5.2.20 (DRF 3.18.3 / drf-spectacular 0.30.0) |
| PostgreSQL | 17.12 at `127.0.0.1:55432` |
| Development DB | `chapino_dev` |
| Test DB | `test_chapino` (pytest-django test database) |
| Redis server | Not available locally; verification uses locmem cache settings |
| Docker / Linux / Nginx / TLS / CI | Not used or verified locally |
| New third-party dependency | None |
| PostgreSQL extension enabled | None (`btree_gist` remains disabled) |
| Latest migration | `pricing.0003_alter_pricequote_options_and_more` (unchanged) |
| `.env.example` | Unchanged |
| SQLite used | No |

All commands in Section 5 were run from `C:\path\to\project\Chapino\backend` with
`.\.venv\Scripts\python.exe`.

## 4. Files created or changed

### 4.1 Documentation only

- **Updated:** `README.md` — Sprint 3 Phases 1–6 status and complete
  implemented Sprint 3 summary/tests/endpoints/limitations/open decisions.
- **Updated:** `docs/architecture.md` — Sprint 3 architecture baseline with
  pricing/audit modules, data/concurrency/API/security conventions and open
  decisions.
- **Updated:** `docs/sprint-3-report.md` — final Sprint 3 report consolidated
  from Phases 1–3 into Phases 1–6.
- **Created:** `docs/sprint-3-phase-6-report.md` — this report.

### 4.2 Explicitly unchanged

- All `backend/apps/**` source code (including `apps/pricing/services.py`,
  API/serializers/models/validation/calculation/locking), `backend/config/**`
  settings/URLs and `backend/tests/**`.
- All migrations (`pricing.0001`–`0003`, `audit.0001`–`0002`), requirements/
  lockfiles, Docker/infrastructure files and `.env.example`.
- Historical phase reports (`docs/sprint-3-phase-4-report.md`,
  `docs/sprint-3-phase-5-report.md`).

Running `coverage run --branch -m pytest -q` during Phase 6 verification
regenerated the local `.coverage` run artifact (a transient test-run artifact
already produced by earlier verification); it is not source/documentation
content and no repository source or test was modified.

## 5. Verification results (Phase 6 re-run)

All checks were executed after the `README.md` and `docs/architecture.md`
updates; the subsequent `docs/sprint-3-report.md` consolidation and this report
are documentation-only and do not affect any executable behavior. Verification
was run without altering code, tests, settings or migrations.

| Check | Exact result |
| --- | --- |
| `coverage run --branch -m pytest -q` | **444 passed in 148.88s (0:02:28)** on PostgreSQL |
| Coverage — overall project | **94%** — 7,265 statements, 347 missed; 2,074 branches, 167 partial |
| Coverage — `apps/pricing` | **97%** — 4,397 statements, 110 missed; 1,560 branches, 76 partial |
| Pricing module spot details | `services.py` 99% (only L1044 defensive override guard); `api/staff_views.py` 99%; `api/customer_views.py` 98%; `api/exceptions.py` 98%; `api/serializers.py` 97%; `validation.py` 97%; `calculation.py` 96%; `models.py`/`money.py`/`inputs.py` 96%; `dsl.py` 94%; `units.py` 84%; remaining listed pricing modules 100% |
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `python -m pip check` | `No broken requirements found.` |
| `python -m compileall -q apps config tests` | Exit 0 (`compileall: OK`) |
| `manage.py spectacular --file <temp> --validate` | Exit 0; **OpenAPI 3.0.3**; **81 paths / 154 operations** overall; **33 pricing paths / 62 pricing operations**; **8 required `Idempotency-Key` parameters** |
| Production deploy check `check --deploy --settings=config.settings.production` with temporary check-only process env | `System check identified no issues (0 silenced).`, `deploy_check_exit=0` |
| `manage.py showmigrations pricing audit` | All applied: `pricing.0001`–`0003`, `audit.0001`–`0002` |
| Development DB (`chapino_dev`) row counts | `pricing`: 15 models, **0 rows**; `audit`: 1 model, **0 rows** |
| Skipped / xfailed / removed / weakened tests | None |
| SQLite substitute | Not used |

Phase 6 notes:

- Coverage and test totals are identical to the accepted Phase 5 result,
  confirming documentation-only changes did not alter executable behavior.
- Migration rollback/reapply was verified in Phase 5 and was not repeated in
  Phase 6 because no migration or database code changed; Phase 6 confirmed the
  final applied migration state and zero development rows.
- The production deploy check was a local settings-system check with temporary
  check-only process placeholders (explicit host, check-only secret, example
  CORS/CSRF origins, TLS/HSTS/secure cookies, `DisabledSMSProvider`), not a
  deployment or production verification. No placeholder values were written to
  repository files or reports.
- Live local HTTP smoke was performed in Phase 5 with locmem cache and
  `DJANGO_DEBUG=false`; it was not repeated in Phase 6 because no runtime code,
  routing, settings or schema changed. Phase 5 evidence remains recorded in the
  Phase 5 report and final Sprint 3 report Section 9.6.

## 6. Phase 5 technical debt classification

Phase 6 scope was documentation/reporting; it did **not** fix code,
infrastructure, data or policy debt. Classification of Phase 5 items:

| Phase 5 debt / open item | Classification for Phase 6 | Phase 6 treatment / status |
| --- | --- | --- |
| README/architecture stale at Sprint 2; final report covered only Phases 1–3 | **Belongs in Phase 6** (documentation debt) | Resolved: updated `README.md`, `docs/architecture.md`, consolidated `docs/sprint-3-report.md`, added this report. |
| Permission matrix, idempotency/throttle contracts, security posture, migration state, coverage/test evidence, carried Sprint 2 debt and unverified infra tracking | **Belongs in Phase 6** (documentation/decision tracking) | Documented in README/architecture/final report; no runtime change. |
| Staff role-to-permission mapping and operational assignees | Owner business/security decision, implementation out of scope | Documented as open in README, architecture and final report Section 12; no role permission auto-assigned; code unchanged. |
| Real operational tariffs, component rates, formulas, minimums, base prices, discounts/surcharges and service-code allow-list values | Owner data/business decision, out of scope | Documented as unseeded/open; no seed or invented values; dev DB remains 0 rows. |
| Quote validity/expiry policy, override reason bounds, second-person approval, staff-on-behalf acceptance | Owner policy decision, out of scope | Documented as open; 24-hour default remains technical only; code unchanged. |
| `Idempotency-Key` on configuration/publish/retire/tier writes | API contract/feature extension requiring owner decision, out of scope | Documented as residual limitation; only the existing 8 quote/request actions enforce idempotency; code unchanged. |
| Customer direct quote issuance vs request-review workflow | Owner policy/feature decision, out of scope | Documented as open; existing request-review workflow unchanged. |
| `SimpleConfigWriteMixin`/`DraftChildWriteMixin` explicit row lock/refetch hardening | Code hardening debt, out of Phase 6 scope | Documented as residual code debt in architecture/final report; mixins unchanged. |
| `btree_gist` / alternative database exclusion mechanism | Schema/extension decision and migration, out of Phase 6 scope | Documented as open with advisory-lock/trigger limits; no extension, migration or schema change. |
| Currency string (`TOM`) and public/unthrottled schema/docs endpoints | API contract/security policy decision, out of scope | Documented as open; existing serialization/routes unchanged. |
| Redis/shared-cache throttling guarantees, production OTP/SMS, Docker/Linux/Nginx/TLS, CI, load, backup/restore, browser E2E | Infrastructure verification/owner authorization, out of scope | Documented as unverified in README/architecture/final report; not tested or changed. |
| Residual code/test limitations (override invariant guard L1044, defensive uncovered branches, API tests sequential vs service-layer concurrency, UUID quote numbers, retirement without auto-replacement, visibility config dependency, snapshot schema evolution, restricted DSL function whitelist, no tax/VAT/shipping tariffs/individual discount/anonymous quotes) | Residual code/test/business debt, out of Phase 6 scope | Documented honestly in final report Section 11; no code/test/calculation/policy change. |
| Carried-forward Sprint 2 debt (catalog admin service validation bypass, cross-table rules service/API only, preset revalidation, supplier domain, file/storage/retention, payment/refund/shipping/timezone/SMS/deployment etc.) | Carried debt outside Phase 6 scope | Preserved and documented in final report Section 11.1/12; unchanged. |

Phase 6 therefore closed only the documentation/decision-tracking items that
belonged to Phase 6 and left all residual code, infrastructure, data and
business-policy items explicitly tracked and unchanged.

## 7. Security

- **No new attack surface or runtime change:** Phase 6 changed documentation
  only; no view, serializer, model, migration, permission, throttle, setting
  or dependency was altered. Existing security controls were re-verified by
  the full passing PostgreSQL suite.
- **No secret/real-data exposure:** no credentials, tokens, secrets, real
  customer data, real pricing/tariff values or operational service codes were
  added to docs. Deploy-check placeholders were temporary process-only values
  and are not reproduced in docs. Development DB pricing/audit tables were
  verified at 0 rows.
- **Accurate security claims:** docs explicitly state public/unthrottled
  schema/docs endpoints, exact permission requirements (no auto-assigned
  roles), redaction boundaries, immutable snapshot/audit controls, strict
  input validation, structured error masking, cache dependency for throttles,
  cooperative advisory-lock scope, absence of `btree_gist`, superuser bypass
  caveat and unverified production infrastructure. No claim of complete
  hardening, deployment or production readiness is made.
- **Permission/decision honesty:** open permission/role, idempotency, override
  and workflow decisions are recorded as open rather than decided in docs.

## 8. Migrations

- **No migration was created, edited or applied by Phase 6.** Latest migration
  remains `pricing.0003_alter_pricequote_options_and_more`.
- Migration state confirmed: `pricing.0001`–`0003` and `audit.0001`–`0002`
  applied on `chapino_dev`; `makemigrations --check --dry-run` reports no
  changes.
- No PostgreSQL extension was installed/enabled and no seed/data migration
  exists. Rollback/reapply of `pricing.0003` was verified in Phase 5 and not
  repeated because migration files did not change.

## 9. Limitations, technical debt and unverified infrastructure

- Phase 6 resolved the documentation baseline debt only. It added no new
  runtime technical debt and did not remove any residual code/infra/business
  debt.
- Residual limitations, carried-forward Sprint 2 debt, unverified
  infrastructure, coverage gaps (94% overall / 97% pricing; defensive branches
  only) and all open owner decisions remain accurately documented in
  `docs/sprint-3-report.md` Sections 11–12, `README.md`, `docs/architecture.md`
  and this report Section 10.
- No production, Redis/shared-cache, OTP/SMS, Docker/Linux/Nginx/TLS, CI,
  load/backup/restore or browser E2E verification was performed or claimed.

## 10. Owner decisions still required

Phase 6 made no unilateral business or policy decision. The following remain
open for explicit owner direction (detail in final report Section 12):

1. Accept Phase 6 and the final Sprint 3 report; authorize any next step
   (Phase 7+/Sprint 4 plan or prerequisite work). Until then Phase 7+/Sprint 4
   and the independent comprehensive audit remain blocked.
2. Approve the staff role-to-permission mapping and operational assignees.
3. Provide/authorize real operational pricing data and service-code allow-list
   values.
4. Confirm whether formula functions beyond the restricted arithmetic DSL are
   needed (and approve any expansion).
5. Confirm quote validity/expiry policy, override reason bounds, second-person
   approval (if any), staff-on-behalf acceptance and the default validity
   duration (24 hours remains technical only).
6. Confirm whether configuration/publish/retire/tier mutations require
   mandatory `Idempotency-Key` replay contracts.
7. Confirm the request-review workflow versus customer direct quote issuance.
8. Decide on `btree_gist`/an alternative exclusion mechanism.
9. Confirm the final API currency string (`TOM`) and public vs gated/throttled
   schema/docs endpoints.
10. Decide whether configuration write mixins need explicit row-lock/refetch
    hardening.
11. Authorize any production/infrastructure verification (Redis, OTP/SMS,
    Docker/Linux/Nginx/TLS, CI, load, backup/restore, browser E2E).
12. Carried-forward open items (printing-house timezone, real SMS provider,
    payment/refund/cancellation/shipping/file/retention/credit/guest/offline
    policies, supplier domain, catalog admin restriction, tax/VAT if in scope,
    individual customer discounts).

## 11. Git and process compliance

- No commit, amend, push, tag, branch, merge or deployment was performed; the
  repository still has no commits on `main`, and all files remain local/untracked.
- No production access/modification, production database change or paid
  provider activation occurred.
- No PostgreSQL extension was installed/enabled; no new third-party dependency
  or lockfile change was made; `.env.example` was not changed.
- No real pricing/audit/customer data was seeded; no secret was added to
  repository files or reports.
- No test was deleted, skipped, xfailed or weakened; the full PostgreSQL suite
  passed after documentation updates; SQLite was not used.
- Only Phase 6 documentation work was performed; Phase 7+/Sprint 4 and any
  independent comprehensive audit were not started.

## 12. Acceptance gate and next step

Phase 6 is complete locally and awaits explicit project-owner review and
acceptance.

- On acceptance, the owner must explicitly authorize the next step before any
  Phase 7+/Sprint 4 work, commit/push/deployment or independent comprehensive
  audit begins. If changes are requested, they should be issued as an explicit
  follow-up instruction.
- This report does not claim a clean Git state, a release or production
  readiness.

**STOP.** Phase 7+/Sprint 4 and all later work remain blocked until explicit
project-owner approval.
