# Chapino Backend — Sprint 3 Phase 5 Report (Tests and Hardening)

- **Date:** 2026-12-20
- **Status:** Phase 5 was implemented and verified locally. It now awaits
  explicit project-owner review and acceptance. **Phase 6 and later phases
  have not been started and remain blocked.**
- **Scope:** Phase 5 "Tests and Hardening" only, per `docs/sprint-3-plan.md`
  Section 10 item 5 and Sections 9.1–9.5: unit tests, PostgreSQL
  integration/API tests, true-concurrency tests, security tests,
  snapshot/regression tests, full suite with coverage, static checks, OpenAPI
  validation, production deploy check, PostgreSQL migration
  rollback/reapply verification and a live local HTTP smoke test. Defects
  found during verification were fixed and recorded honestly. No new
  production feature or business policy was introduced.
- **Process:** No commit, push, tag, branch, merge, deployment, production
  access, real business data, secrets/credentials, PostgreSQL extension or
  new third-party dependency was introduced. No test was deleted, skipped,
  xfailed or weakened, and SQLite was not substituted for PostgreSQL. All
  work remains local and uncommitted.

## 1. Scope delivered

- **39 new Phase 5 PostgreSQL tests** across four new test files, all using
  synthetic fixtures only:

| File | Tests | Focus |
| --- | --- | --- |
| `tests/test_pricing_phase5_unit_defensive.py` | 21 | Service-error mapping and wrappers, configuration DB error masking, `HasPricingPermission`, immutable-target validation, strict serializers/helper guards/visible-breakdown redaction, adjustment and tier validation, malformed/missing/mismatched idempotency result helpers, malformed `requested_attributes`, draft-version update guards and DB errors, money/unit defensive edges, input registry/definition edges, attribute schema/value normalization edges, DSL parser error/limit enforcement, snapshot/formula unsafe-value guards, exact review permission at the service layer, malformed reject replay rejection and actual previous-status audit capture. |
| `tests/test_pricing_security.py` | 5 | `X-Request-ID` sanitization, correlation and hostile-header rejection; malformed/non-finite JSON rejection without internal leakage; configuration DB error masking (`IntegrityError` → structured conflict, `DatabaseError` → structured error, `ProtectedError` → item-in-use); exact accept/override/request-review permission separation; append-only audit and internal-field/no-secret hygiene across the quote lifecycle. |
| `tests/test_pricing_phase5_concurrency.py` | 9 | Eight barrier-synchronized threaded PostgreSQL tests plus one database-clock boundary test: same idempotency key with different payload conflict; concurrent accept with distinct keys (single winner); concurrent override with distinct keys (single superseding revision); concurrent reject with distinct keys; reject-vs-issue request race (single outcome); concurrent issue-from-request with distinct keys (one quote); publish-vs-draft-edit serialization without deadlock; distinct-component tier creates without deadlock; half-open expiry at the exact `valid_until` boundary using database time. |
| `tests/test_pricing_phase5_regression.py` | 4 | Tariff A→B replacement preserves the old issued quote snapshot/hash/totals/validity/replay and new quotes use replacement version; effective windows are half-open with past/current/future versions; catalog schema drift fails closed for new quotes while old snapshots/detail/acceptance remain valid; product/production-method inactive guards; customer API quote response remains byte-stable after catalog rename/new attribute/tariff replacement; old quote acceptance preserves items, validity and snapshot. |

- **Hardening fixes in `backend/apps/pricing/services.py`** only; no
  calculation, financial model, migration, serializer contract or owner
  policy was changed (Section 5).
- **Existing service test fixtures updated:** the staff actors used by the
  reject/issue tests in `tests/test_pricing_services.py` and
  `tests/test_pricing_services_branches.py` were granted the exact
  `"change_pricequoterequest"` permission to match the corrected
  service-layer requirement. Existing assertions were not removed or
  weakened.
- **Report:** this document (`docs/sprint-3-phase-5-report.md`).
- **Explicitly not done:** no production feature was added; no Phase 6 work
  was started; `README.md`, `docs/architecture.md` and
  `docs/sprint-3-report.md` were not modified; no new migration, model,
  route, serializer, permission codename or dependency was added; no real
  pricing configuration or service-code data was seeded.

## 2. Owner decision compliance

| # | Binding owner constraint | Phase 5 evidence |
| --- | --- | --- |
| 1 | Execute Phase 5 only, no out-of-scope features | Only tests and the six hardening fixes in `services.py` plus this report were added. Phase 6+ untouched. |
| 2 | No unilateral business decisions; no changes to calculation rules, financial model or owner policy | No calculation, rounding, tariff, validity-duration, minimum, role-mapping or currency policy was changed. The expiry comparison fix enforces the already-approved half-open `[valid_from, valid_until)` rule from the Sprint 3 plan. |
| 3 | Preserve security, financial correctness, PostgreSQL behavior and regression tests | All 405 pre-existing tests remain and pass; 39 new tests pass; all runs used PostgreSQL with branch coverage; no test deleted, skipped, xfailed or weakened. |
| 4 | No SQLite substitution | Every test and migration verification ran against PostgreSQL (`test_chapino` / `chapino_dev`). SQLite was not used. |
| 5 | No new dependencies or PostgreSQL extensions | `pip check` clean; no requirements change; no extension enabled (`btree_gist` remains unused); `makemigrations --check --dry-run` shows no changes. |
| 6 | No `.env.example` change | `.env.example` is unchanged. No new configuration setting was added. |
| 7 | No real/unapproved pricing data seeded; no secrets | Tests use synthetic fixtures only. Development DB pricing (15 models) and audit (1 model) tables contained 0 rows before and after verification. No real credential was used; deploy-check values were temporary process-only check-only placeholders and were not added to repository files or reports. |
| 8 | No commit, push, tag, branch, deploy or production access | Repository remains uncommitted/untracked on `main`; no deployment or production environment was accessed. Deploy check is a local settings-system check only. |
| 9 | Stop after Phase 5 for owner review | This report ends with an explicit acceptance gate; Phase 6+ remain blocked. |
| 10 | Fix defects found and record honestly | Six production defects and test-only corrections are recorded in Section 5; no failing check or uncovered limitation is hidden. |

## 3. Environment and dependencies

| Item | Verified value |
| --- | --- |
| OS | Windows 10 (10.0.19045) |
| Python | 3.13.9 (`backend/.venv`) |
| Django | 5.2.20 |
| PostgreSQL | 17.12 at `127.0.0.1:55432` |
| Development DB | `chapino_dev` |
| Test DB | `test_chapino` (pytest-django test database) |
| Redis server | Not available locally; tests and smoke used locmem cache |
| Docker / Linux / Nginx / TLS / CI | Not used or verified locally |
| New third-party dependency | None |
| PostgreSQL extension enabled | None (`btree_gist` not enabled) |
| SQLite used for acceptance | No |
| Latest migration | `pricing.0003_alter_pricequote_options_and_more` (unchanged) |

No environment variable, `.env.example` entry, dependency or lockfile change
was required.

## 4. Files created or changed

### 4.1 Production code

- `backend/apps/pricing/services.py` — six Phase 5 hardening fixes described
  in Section 5. No other production file was changed.

### 4.2 Tests

- **New:** `backend/tests/test_pricing_phase5_unit_defensive.py` (21 tests)
- **New:** `backend/tests/test_pricing_security.py` (5 tests)
- **New:** `backend/tests/test_pricing_phase5_concurrency.py` (9 tests)
- **New:** `backend/tests/test_pricing_phase5_regression.py` (4 tests)
- **Updated fixtures only:** `backend/tests/test_pricing_services.py` and
  `backend/tests/test_pricing_services_branches.py` (grant
  `"change_pricequoterequest"` to the staff actors exercising reject/issue).

### 4.3 Documentation

- **New:** `docs/sprint-3-phase-5-report.md` (this report).

No migration, settings, URL, serializer, model, admin, architecture or
README file was changed.

## 5. Defects found and fixed during Phase 5 verification

1. **Review actions enforced only staff status at the service layer.**
   `reject_quote_request` and `issue_quote_from_request` used
   `_require_staff(actor)`, while the Phase 4 API required the exact
   `pricing.change_pricequoterequest` permission. A staff caller invoking the
   services directly (or any future internal caller) could review requests
   without that exact permission. Added
   `REVIEW_REQUEST_PERMISSION = "pricing.change_pricequoterequest"` and
   switched both services to `_require_permission(actor,
   REVIEW_REQUEST_PERMISSION)`. New tests verify customers and staff holding
   only `change_pricequote` are denied, no review idempotency record is
   created on denial, and exact-permission reviewers succeed.
2. **Malformed idempotent reject replays could bypass result validation.**
   `reject_quote_request` replay now resolves the stored result through
   `_quote_request_result(existing)` (matching the issue path), so wrong-type,
   missing or malformed stored results fail with controlled
   `QuoteIntegrityError` instead of returning an unchecked object.
3. **Quote expiry boundary was inclusive instead of half-open.**
   `accept_quote` and `override_quote` used `now > quote.valid_until`, which
   allowed acceptance/override at the exact `valid_until` instant. Both now
   use `now >= quote.valid_until`, enforcing the approved half-open validity
   window `[valid_from, valid_until)`. A database-clock boundary test covers
   acceptance at exactly `valid_until`.
4. **Review audit `before_state` was hardcoded.** `reject_quote_request` and
   `issue_quote_from_request` recorded `before={"status":
   QuoteRequestStatus.SUBMITTED}` even when the request was actually in
   `REVIEWING` (or another pending status). Both now capture
   `previous_status = quote_request.status` before mutation and write it to
   the audit row. Tests verify `REVIEWING` → `REJECTED` and `REVIEWING` →
   `ISSUED` audit before/after states.
5. **Malformed `requested_attributes` raised uncontrolled exceptions.**
   `submit_quote_request` previously passed `requested_attributes` directly
   to `dict(...)`, so non-mapping values could raise raw `TypeError`/`ValueError`.
   It now validates `None` or `collections.abc.Mapping` before conversion and
   raises controlled
   `InvalidPricingInput("Requested attributes must be a mapping.",
   field="requested_attributes")`.
6. **Malformed stored result UUIDs escaped result helpers.** `_quote_result`
   and `_quote_request_result` now catch `ValueError` and Django
   `ValidationError` from malformed stored `result_id` UUID lookups in
   addition to `DoesNotExist`, wrapping all of them in controlled
   `QuoteIntegrityError`.

**Test-only corrections (no production weakening):**

- Existing reject/issue service test actors were granted
  `"change_pricequoterequest"` after fix 1; test assertions were preserved.
- Concurrency boundary setup creates boundary quotes before patching
  `apps.pricing.services.database_now`, because quote issuance itself reads
  database time; the expiry assertion itself is unchanged.
- The initial live smoke invocation used development default `DEBUG=True`,
  so the unknown-route probe returned Django's HTML debug 404 page. The smoke
  run was repeated with temporary `DJANGO_DEBUG=false` and verified the
  structured JSON error envelope. This is expected development behavior, not
  a defect; production settings use `DEBUG=False` (verified by deploy check).

No further production defect was found after the final full-suite run. The
`override_quote` total-invariant guard (`services.py` L1044) remains a
defensive path that is not reachable through normal API/service usage without
database tampering and remains uncovered (Section 10).

## 6. Mapping to Sprint 3 plan test requirements (Sections 9.1–9.5)

| Plan section | Phase 5 / retained coverage |
| --- | --- |
| 9.1 Unit | 21 new defensive tests cover money/unit/DSL/input/attribute/snapshot/serializer/permission/exception edges plus malformed stored results, malformed requested attributes, draft-version DB/guard paths and exact review permission; existing Phase 1–4 unit suites remain green. |
| 9.2 Integration, API, database, true concurrency | 9 new tests: 8 barrier-synchronized threaded PostgreSQL races (same-key different-payload conflict, accept/accept, override/override, reject/reject, reject-vs-issue, issue/issue, publish-vs-draft-edit, distinct-component tier creates) and one DB-clock half-open expiry boundary test. Together with the 4 pre-existing service-layer threaded tests, there are 12 threaded concurrency tests plus 1 boundary test. Existing migration/constraint/trigger/API/quote-request suites remain green. No new migration was required. |
| 9.3 Security | 5 new security tests cover hostile request IDs, malformed/non-finite JSON, DB error masking at the API boundary, exact permission separation (accept vs override vs review) and lifecycle audit/redaction/no-secret hygiene; defensive tests cover strict serializer/tampering guards and redaction helpers; existing Phase 4 security/API tests remain green. |
| 9.4 Regression and immutability | 4 new regression tests cover tariff replacement with preserved old snapshots/hash/totals/validity/replay, half-open effective-window selection, catalog schema drift fail-closed behavior with old snapshot stability, product/method inactive guards and customer API response stability after later catalog/tariff updates. Existing Sprint 0–3 regression tests remain green. |
| 9.5 Expected verification | Full PostgreSQL suite with coverage, static checks, OpenAPI validation, production deploy check, migration rollback/reapply, dev DB row-count checks and live local HTTP smoke were all executed; exact results are in Section 8. |

## 7. Coverage summary (plan 9.1–9.4)

The new tests complement, rather than duplicate, existing Phase 1–4 tests.
The concurrency file uses real threads, independent PostgreSQL connections,
barriers for true overlap and PostgreSQL row/advisory locks plus constraints
as the arbiter; it does not use sequential mocked calls. Snapshot regression
tests use the stored quote snapshot and applied-rule-version links, not
recomputed values.

## 8. Verification results

All commands were run from `C:\path\to\project\Chapino\backend` using
`.\.venv\Scripts\python.exe` and PostgreSQL test settings unless stated.

### 8.1 Test suite

| Check | Exact result |
| --- | --- |
| Phase 5 targeted suites (all four new files) | **39 passed in 20.40s** |
| — `test_pricing_phase5_unit_defensive.py` | **21 passed in 6.93s** (prior isolated run after additions) |
| — `test_pricing_security.py` | **5 passed in 6.07s** (isolated run) |
| — `test_pricing_phase5_regression.py` | **4 passed in 7.93s** (isolated run) |
| — `test_pricing_phase5_concurrency.py` | **9 tests included in the final 39-passed combined run** |
| Full PostgreSQL suite with branch coverage (`coverage run --branch -m pytest -q`) | **444 passed in 81.70s (0:01:21)** |
| Baseline before Phase 5 | 405 passed (Sprint 0–2 + Sprint 3 Phases 1–4); preserved and all still pass |
| Skipped / xfailed / removed / weakened tests | None |
| SQLite substitute | Not used |

The 444 total equals the 405-test Phase 4 baseline plus 39 new Phase 5 tests.
No new API-level parallel threaded test was added; API views delegate to the
same transactional services covered by the threaded service tests.

### 8.2 Coverage

Full-suite branch coverage (`coverage run --branch -m pytest -q`):

- **Overall project: 94%** (7265 statements, 347 missed; 2074 branches,
  167 partial).
- **`apps/pricing` total: 97%** (4397 statements, 110 missed; 1560 branches,
  76 partial).

| Pricing module | Coverage |
| --- | --- |
| `apps/pricing/services.py` | **99%** |
| `apps/pricing/api/staff_views.py` | **99%** |
| `apps/pricing/api/customer_views.py` | **98%** |
| `apps/pricing/api/exceptions.py` | **98%** |
| `apps/pricing/api/serializers.py` | **97%** |
| `apps/pricing/validation.py` | **97%** |
| `apps/pricing/calculation.py` | **96%** |
| `apps/pricing/models.py` | **96%** |
| `apps/pricing/money.py` | **96%** |
| `apps/pricing/inputs.py` | **96%** |
| `apps/pricing/dsl.py` | **94%** |
| `apps/pricing/units.py` | **84%** |
| `api/common.py`, `api/permissions.py`, `api/urls.py`, `locking.py`, `selectors.py`, `snapshots.py`, `errors.py`, `constants.py`, `admin.py`, `apps.py`, `__init__.py` files | **100% complete** |

Remaining uncovered lines are defensive guard branches and rare malformed or
non-reachable error paths, not unexercised happy-path flows. Examples:
`services.py` L1044 (unreachable override total-invariant guard without DB
tampering), `api/exceptions.py` L160 (generic `PricingError` fallback),
`api/customer_views.py` L107, `api/staff_views.py` L606/L648/L796,
`units.py` `DecimalException` defensive branches, and rare DSL limit/error
branches. Coverage is not treated as a substitute for behavioral tests.

### 8.3 Static, schema, dependency and migration checks

| Check | Exact result |
| --- | --- |
| `manage.py check` | `System check identified no issues (0 silenced).` |
| `manage.py makemigrations --check --dry-run` | `No changes detected` |
| `pip check` | `No broken requirements found.` |
| `compileall -q apps config tests` | Exit 0 (`compileall: OK`) |
| `manage.py spectacular --file "$env:TEMP\chapino-schema-phase5.yaml" --validate` | Exit 0; validated **OpenAPI 3.0.3**; parsed schema: **81 paths / 154 operations** overall, **33 pricing paths / 62 pricing operations**, **8 required `Idempotency-Key` parameters**; no validation warnings/errors |
| Production deploy check `manage.py check --deploy` with `config.settings.production` and temporary check-only process environment | `System check identified no issues (0 silenced).`, `deploy_check_exit=0` |
| Migration rollback/reapply on `chapino_dev` | `migrate pricing 0002 --noinput` unapplied `0003` successfully (`rollback_exit=0`); `migrate pricing --noinput` re-applied `0003` successfully (`reapply_exit=0`); `showmigrations pricing` shows `0001`, `0002`, `0003` applied |
| Development DB pricing/audit data after checks | `pricing` 15 models, 0 rows; `audit` 1 model, 0 rows (checked before and after smoke) |
| SQLite acceptance | Not used |

**Deploy-check caveat:** this was a local settings-system check, not a
deployment or production verification. The temporary process environment
used an explicit host, a check-only long secret, a placeholder DB password,
explicit example CORS/CSRF origins, TLS redirect, HSTS values, and
`DisabledSMSProvider`; no real credential was used or stored in repository
files or this report. The
five warnings previously recorded for development-only defaults (HSTS, SSL
redirect, secure session cookie, secure CSRF cookie, `DEBUG=True`) do not
appear under production settings with the check-only environment.

### 8.4 Live local HTTP smoke test

A temporary `manage.py runserver 127.0.0.1:8124 --noreload` process was
started against local development settings with process-only
`CACHE_BACKEND=django.core.cache.backends.locmem.LocMemCache` and
`DJANGO_DEBUG=false`. It was stopped after the checks; no data was written,
no production infrastructure was touched, and Redis was not used (documented
limitation). Development pricing/audit tables remained at 0 rows afterwards.

| Probe | Result |
| --- | --- |
| `GET /api/v1/health/live/` | `200`, 15 bytes, `X-Request-ID` present |
| `GET /api/v1/health/ready/` | `200`, 15 bytes, request ID present |
| `GET /api/v1/schema/` | `200`, 254,912 bytes, 33 pricing path lines |
| `GET /api/v1/docs/` | `200`, 4,647 bytes |
| `GET /api/v1/pricing/quotes/` (anonymous) | `401` JSON envelope, code `not_authenticated`, request ID correlated |
| `GET /api/v1/pricing/admin/quotes/` (anonymous) | `401` JSON envelope |
| `GET /api/v1/pricing/quote-requests/` (anonymous) | `401` JSON envelope |
| `POST /api/v1/pricing/quote-requests/` (anonymous) | `401` JSON envelope (271 bytes) |
| `GET /api/v1/pricing/quotes/not-a-uuid/` | `404` JSON error envelope with matching `X-Request-ID` |
| `GET /api/v1/pricing/does-not-exist/` | `404` JSON error envelope with matching `X-Request-ID` |
| `GET /api/v1/health/live/` with hostile `X-Request-ID: <script>alert(1)</script>` | `200`; hostile value rejected/replaced by a server-generated valid UUID |

Valid client request IDs are echoed; hostile values are sanitized. Schema and
documentation endpoints remain public per the existing project convention and
contain no credentials or real pricing data. Authenticated live HTTP flows
were not exercised outside the Django API test suites; those flows are
covered by the 25 Phase 4 API tests and the new Phase 5 tests.

## 9. Security and regression status

- **Review permission:** service-layer reject/issue now match the API's exact
  `pricing.change_pricequoterequest` gate, closing direct-caller drift.
- **Error/DB hygiene:** configuration write database failure classes map to
  controlled structured errors (`IntegrityError` → conflict, `DatabaseError` →
  configuration error, `ProtectedError` → item-in-use), with no driver or
  internal details exposed.
- **Input hygiene:** malformed/non-finite JSON, malformed request IDs,
  malformed `requested_attributes` and malformed stored idempotency result
  UUIDs are rejected through controlled errors without leaking internals.
- **Authorization separation:** accept, override and review permissions remain
  distinct and non-interchangeable; customer/staff surfaces remain separate.
- **Audit integrity:** audit `before_state` now records the actual pending
  status for review actions; audit and response hygiene tests confirm no
  passwords, secrets, internal breakdowns or internal markers leak.
- **Concurrency/regression:** barrier-synchronized PostgreSQL tests confirm
  single outcomes for duplicate idempotency conflicts, accept/accept,
  override/override, reject/reject, reject-vs-issue, issue/issue and safe
  serialization for publish-vs-draft-edit and distinct-component tier creates;
  snapshot/tariff/catalog regression tests confirm old issued quotes remain
  stable while new quotes fail closed or use replacement versions. All 444
  tests pass; no regression test was weakened or removed.

## 10. Limitations, technical debt and open owner decisions

### 10.1 Carried-forward and Phase 5 residual limitations

- **Staff role-to-permission mapping and assignees remain unapproved and
  unencoded.** No Django group was auto-granted pricing permissions. In
  particular, operational review staff must hold the exact
  `pricing.change_pricequoterequest` permission (now enforced consistently at
  service and API layers); without owner-defined roles/assignees, staff cannot
  safely operate the pricing endpoints.
- **Throttling cache dependency:** tests and smoke use locmem cache; no Redis
  is available locally. Multi-instance production throttle guarantees require
  a shared cache and verification; financial correctness does not depend on
  the cache.
- **No Idempotency-Key on configuration/publish/retire/tier writes.**
  Idempotent replay is implemented for the eight quote/quote-request API
  submission/action endpoints only. Configuration/admin writes rely on
  locks/state/constraints/errors and audit but are not guaranteed to replay
  the original result on retry.
- **Configuration write mixins lack explicit row lock/refetch.**
  `SimpleConfigWriteMixin` and `DraftChildWriteMixin` perform writes without
  an explicit target-row lock and re-fetch; they rely on validation,
  service-layer controls and database constraints. Concurrent configuration
  edits are not serialized by these mixins. Audited and recorded here as
  residual technical debt; not changed in Phase 5 to avoid expanding
  production behavior without an owner decision.
- **Customer direct quote creation is not exposed.** The delivered customer
  surface is own quote list/detail/accept and own request submission/list/
  detail; quote issuance is staff-only and review is permission-gated.
  Confirm whether this request-review workflow is the intended policy.
- **API tests are sequential; concurrency evidence is service-layer.**
  Phase 5 adds 8 barrier-synchronized threaded service tests plus 1 DB-clock
  boundary test; with the 4 pre-existing threaded tests there are 12 threaded
  concurrency tests and 1 boundary test, but no API-level parallel threaded
  test. API views delegate directly to those services.
- **`override_quote` invariant guard remains defensive/uncovered.**
  `services.py` L1044 can only be reached through out-of-band database
  inconsistency/tampering; it is retained intentionally and reported rather
  than circumvented.
- **OpenAPI/docs endpoints remain public** (`/api/v1/schema/`,
  `/api/v1/docs/`, `/api/v1/redoc/`) and unthrottled per existing Sprint 1–4
  convention. They contain no credentials or real pricing data; gating them
  would be a separate owner decision.
- **PostgreSQL constraint/lock limits remain:** no `btree_gist`/true
  exclusion constraint is enabled; advisory locks are cooperative and only
  protect service paths; raw direct writes that bypass services do not take
  those locks; a PostgreSQL superuser can bypass triggers; advisory-lock
  serialization assumes a single shared database. No extension change was
  approved or made.
- **Pricing/business configuration remains unseeded:** real tariffs, rates,
  formulas, minimums, base prices, discounts, surcharges and service-code
  allow-list values were not invented or seeded. The 24-hour quote validity
  default is technical only and not an approved business decision.
- **Currency serialization identifier `TOM`** remains the stored Phase 3
  value; changing the client-facing currency string requires an explicit
  contract decision.
- **Unverified infrastructure:** Redis, production OTP/SMS providers,
  Docker, Linux production, Nginx/TLS, CI, load testing, backup/restore,
  browser E2E and authenticated live production HTTP flows remain unverified
  because that infrastructure is unavailable locally. The production deploy
  check and live smoke are local checks only.
- **Residual uncovered defensive paths** remain listed in Section 8.2
  (`units.py` 84%, `dsl.py` 94%, etc.); no 100% coverage is claimed.

### 10.2 Owner decisions still required

1. **Accept Phase 5 and explicitly authorize Phase 6** ("Documentation and
   mandatory report": update `README.md`, `docs/architecture.md` and write
   `docs/sprint-3-report.md`). Phase 6 remains blocked until then.
2. Approve or revise the exact staff role-to-permission mapping and
   operational assignees for configuration, publish, retire, quote issue,
   staff accept, request review (`pricing.change_pricequoterequest`) and
   side-by-side override duties.
3. Provide/authorize operational pricing data and the service-code allow-list
   values (none were seeded or invented).
4. Confirm quote validity/expiry policy, override reason length bounds,
   second-person approval (if any) and staff-on-behalf acceptance policy.
5. Confirm whether configuration/publish/retire/tier mutations also require
   mandatory `Idempotency-Key` replay contracts.
6. Confirm the request-review workflow versus a future customer direct
   quote-issuance endpoint.
7. Decide on `btree_gist`/an alternative exclusion mechanism if
   database-enforced concurrent publication/tier overlap beyond service locks
   is required.
8. Confirm the final API currency string (`TOM`) and whether schema/docs
   endpoints should remain public or be gated/throttled.
9. Decide whether `SimpleConfigWriteMixin`/`DraftChildWriteMixin` should gain
   explicit row lock/refetch hardening if concurrent configuration editing is
   an operational requirement.
10. Authorize any production/infrastructure verification (Redis, OTP/SMS,
    Linux/Nginx/TLS, CI, load, backup/restore, browser E2E) if it is desired
    before Sprint 3 final acceptance.

## 11. Git and process compliance

- No commit, amend, push, tag, branch, merge or deployment was performed.
- The repository still has no commits on `main`; all Phase 5 files remain
  local/untracked.
- No production access or modification was performed.
- No PostgreSQL extension was installed or enabled.
- No new third-party dependency was introduced.
- `.env.example` and environment configuration files were not changed.
- No real tariff, price, discount, minimum, formula, service-code or customer
  data was seeded; all tests used synthetic fixtures, and `chapino_dev`
  pricing/audit tables remain empty.
- No secret was added to the repository; deploy-check values were temporary
  process-only placeholders.
- No Phase 6 documentation work or other out-of-scope feature was started.

## 12. Next step

Phase 5 is complete and awaits owner review and acceptance. If accepted,
explicit owner authorization is required before starting Phase 6
(`README.md`, `docs/architecture.md`, `docs/sprint-3-report.md`). Until then,
**Phase 6+ and any commit, deployment or infrastructure work remain blocked.**

**STOP.**
