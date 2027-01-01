# Chapino Backend - Sprint 4 (Orders) Owner Decisions and Recommendations

- **Date:** 2026-12-21
- **Status:** **RECOMMENDATIONS PENDING OWNER CONFIRMATION - NOT APPROVED.**
  Binding owner decisions 1-10 below are already applied to
  `docs/sprint-4-plan.md`. The recommendations in OD-01..OD-14 are proposed
  for owner review and are not authorized policy until the owner confirms
  them. No Sprint 4 implementation is authorized by this document.
- **Companion plan:** `docs/sprint-4-plan.md` (six-phase structure preserved;
  implementation not authorized).
- **Scope/process restrictions:** This document does not modify Sprint 3 code,
  tests, migrations, settings, dependencies or existing Sprint 3
  documentation. It creates no models, migrations, APIs, tests or data. No
  commit, push, tag, branch, deployment, production access/modification,
  secret, real provider call or PostgreSQL extension occurred. PostgreSQL
  remains the reference/acceptance database; SQLite must not be used for
  meaningful verification.

## 0. Binding owner decisions already applied

| # | Binding owner decision |
| --- | --- |
| 1 | Guest ordering remains disabled. Only authenticated customers can create orders. |
| 2 | Currency is integer Toman (`TOM`) at the payable amount boundary. Never use floating-point money. |
| 3 | Quote-to-order conversion must use the accepted immutable Sprint 3 quote snapshot without recalculating prices. |
| 4 | Tax/VAT is out of scope. |
| 5 | No default shipping rates or unapproved shipping charges. |
| 6 | Reorder is deferred. |
| 7 | Multi-destination orders are deferred. |
| 8 | Custom/out-of-catalog order workflow is deferred. |
| 9 | Any price change must go through a new quote and the required approval process. Never silently modify an accepted quote or historical order price. |
| 10 | Refund execution is outside the Orders domain and must not be simulated or implemented here. |

## 1. Recommendation summary

Each detailed recommendation below uses the same required headings: exact
proposed rule, alternative options, recommended option, security/financial/
operational consequences, required permissions, and relevant database
constraints and tests. All recommendations are **pending owner confirmation**.

| ID | Unresolved policy | Recommended option (summary) | Phase needed |
| --- | --- | --- | --- |
| OD-01 | Complete state machine and transition matrix | Active Sprint 4 workflow only (`awaiting_payment`, `on_hold`, `cancellation_requested`, `cancelled`); all other statuses/transitions reserved and fail closed. | Phase 1 |
| OD-02 | Initial status per creation path | `awaiting_payment` for `online`, `in_person` and `admin_created`; no guest/custom/draft creation path. | Phase 1 |
| OD-03 | Quote conversion eligibility and expiration | Accepted, ownership-matched, integrity-valid quote; conversion-time expiry check using database time; one conversion per quote; no recalculation. | Phase 3 |
| OD-04 | Revision permissions and customer re-approval | Staff-only revisions; metadata-only revisions allowed pre-production with reason; any priced/item change requires a new accepted quote and customer re-approval; no silent price edits. | Phase 1/3 |
| OD-05 | Cancellation rules before/after production | Pre-production request/review/withdraw with status restore; post-production ordinary cancellation forbidden/fail-closed; no refund execution/simulation. | Phase 1/3/4 |
| OD-06 | Production-stop and incurred-cost recording | Sprint 4 implements fail-closed guard only; stop approval/cost recording deferred to Sprint 6/owner-approved future scope; no automatic cost calculation. | Phase 1/3 |
| OD-07 | Contact/address snapshot requirements | Contact snapshot required for every revision; address required for `delivery`, optional only for explicit `pickup`; immutable copies, no live references. | Phase 2/3 |
| OD-08 | Order number strategy | Server-generated immutable `ORD-<32 uppercase UUID hex>`; unique constraint; no sequential counter. | Phase 2/3 |
| OD-09 | Permission codenames and role mapping | Exact active codenames and least-privilege role groups; no automatic grants; no reorder permission. | Phase 4 |
| OD-10 | Notes policy | Staff-authored append-only notes with `internal`/`customer_visible` visibility; customer notes deferred. | Phase 3/4 |
| OD-11 | Order throttle env settings and `.env.example` | Env-configurable order throttle scopes with non-secret defaults; update `.env.example` only if owner approves names/defaults. | Phase 4 |
| OD-12 | Schema/docs endpoint gating | Keep existing Sprint 3 convention unchanged in Sprint 4; track as owner decision. | Not blocking |
| OD-13 | Infrastructure verification | Remain tracked unverified debt; verify before production/staging; not required for local PostgreSQL Sprint 4 acceptance. | Before staging/prod |
| OD-14 | Approval and phase authorization model | Owner confirms/revises OD-01..OD-13 and explicitly authorizes phases; phase-by-phase recommended. | Before any work |

## 2. Detailed recommendations

### OD-01 - Complete order state machine and transition matrix

**Exact proposed rule**

- Use the specification status vocabulary without adding new statuses. Mark
  each status as Sprint 4-active or reserved for a future owning module:

| Status | Owner / availability | Meaning in proposed model |
| --- | --- | --- |
| `awaiting_payment` | **Sprint 4 active** | Initial confirmed order state after accepted-quote conversion; payment recording belongs to future Finance, not Sprint 4. |
| `on_hold` | **Sprint 4 active** | Staff operational hold on an `awaiting_payment` order; reason required; no production/payment side effect. |
| `cancellation_requested` | **Sprint 4 active** | A pending cancellation request exists; order workflow paused until decision/withdrawal. |
| `cancelled` | **Sprint 4 active terminal** | Pre-production cancellation approved. Future Finance refund statuses remain separate/reserved. |
| `draft`, `awaiting_quote`, `quote_sent`, `awaiting_customer_approval`, `rejected` | Reserved (future pre-quote/custom workflow) | Not reachable in Sprint 4; custom/out-of-catalog workflow is deferred by binding decision 8. |
| `paid`, `refund_pending`, `refunded` | Reserved (Sprint 7 Finance) | Finance-owned payment/refund lifecycle; Sprint 4 never sets them and never simulates refunds (binding decision 10). |
| `awaiting_file`, `prepress_review`, `awaiting_file_revision` | Reserved (Sprint 5 Files/Prepress) | File/prepress lifecycle; not active in Sprint 4. |
| `awaiting_production`, `in_production`, `quality_control`, `ready_for_delivery` | Reserved (Sprint 6 Production) | Production lifecycle; `in_production` is the proposed production-started boundary. |
| `shipped`, `delivered`, `completed` | Reserved (Sprint 7 Delivery) | Delivery/completion lifecycle; not active in Sprint 4. |

- Implement transitions as explicit immutable code constants in
  `apps.orders.state_machine`, not database-editable rules. Each transition
  entry declares `from_status`, `to_status`, allowed actor/domain, required
  permission, whether a reason is required, and `active_in_sprint_4`.
- **Active Sprint 4 transition matrix:**

| From | To | Trigger / actor | Permission | Reason | Rule |
| --- | --- | --- | --- | --- | --- |
| `null` (creation) | `awaiting_payment` | Accepted-quote conversion by authenticated customer (`online`) or authorized staff (`in_person`, `admin_created`) | Customer ownership (`HasCustomerProfile`) or `orders.convert_pricequote` | Not required; source quote recorded | Atomic creation writes history sequence 1, event, audit, idempotency. No other initial status. |
| `awaiting_payment` | `on_hold` | Staff transition service | `orders.change_orderstatus` | Required, nonblank bounded | No financial/production side effect. |
| `on_hold` | `awaiting_payment` | Staff transition service | `orders.change_orderstatus` | Required, nonblank bounded | Restores only to `awaiting_payment`; not a cancellation decision. |
| `awaiting_payment` | `cancellation_requested` | Customer own order or staff requester | Customer ownership or `orders.request_order_cancellation` | Required, nonblank bounded | Creates one pending `OrderCancellationRequest` with `previous_order_status=awaiting_payment`. |
| `on_hold` | `cancellation_requested` | Customer own order or staff requester | Customer ownership or `orders.request_order_cancellation` | Required, nonblank bounded | Creates one pending request with `previous_order_status=on_hold`. |
| `cancellation_requested` | `cancelled` | Staff reviewer approval | `orders.review_order_cancellation` | Required decision reason | Only if pre-production guard passes and pending request exists. |
| `cancellation_requested` | `awaiting_payment` | Reviewer rejection or requester withdrawal | `orders.review_order_cancellation` (reject) or customer ownership / `orders.request_order_cancellation` (withdraw) | Reject: required; withdraw: optional proposed | Restores recorded `previous_order_status`; updates request to `rejected`/`withdrawn`. |
| `cancellation_requested` | `on_hold` | Reviewer rejection or requester withdrawal | Same as above | Same as above | Restores recorded `previous_order_status=on_hold`. |

- **No direct transition** to `cancelled` from `awaiting_payment` or `on_hold`
  without `cancellation_requested`; no transition into any reserved status in
  Sprint 4; no transition out of terminal `cancelled`.
- **Reserved future transition candidates** (documented for completeness but
  **inactive and fail-closed in Sprint 4**; each future owning module must
  implement an explicitly owner-approved subset):

| From | To | Proposed future owner/trigger |
| --- | --- | --- |
| `draft` | `awaiting_quote` | Future custom request submission (deferred). |
| `awaiting_quote` | `quote_sent` | Future staff quote issuance (deferred). |
| `quote_sent` | `awaiting_customer_approval` | Future quote presentation/confirmation (deferred). |
| `awaiting_customer_approval` | `awaiting_payment` / `rejected` | Future acceptance/order creation or rejection (deferred). |
| `awaiting_payment` | `paid` | Sprint 7 Finance records payment; Sprint 4 must not fake this. |
| `paid` | `awaiting_file` / `awaiting_production` | Sprint 5/6 depending file requirement (future policy). |
| `awaiting_file` | `prepress_review` | Sprint 5 file submitted. |
| `prepress_review` | `awaiting_file_revision` / `awaiting_production` | Sprint 5 revision requested or prepress approved. |
| `awaiting_file_revision` | `prepress_review` | Sprint 5 revised file submitted. |
| `awaiting_production` | `in_production` | Sprint 6 production start (production-started boundary). |
| `in_production` | `quality_control` | Sprint 6 production finished. |
| `quality_control` | `in_production` / `ready_for_delivery` | Sprint 6 rework or QC passed. |
| `ready_for_delivery` | `shipped` / `delivered` | Sprint 7 dispatch or pickup/handover. |
| `shipped` | `delivered` | Sprint 7 delivery confirmation. |
| `delivered` | `completed` | Sprint 7 order completion. |
| Pre-production states (`awaiting_payment`, `paid`, `awaiting_file`, `prepress_review`, `awaiting_file_revision`, `awaiting_production`, `on_hold`) | `cancellation_requested` -> `cancelled` or previous status | Sprint 4 active only for `awaiting_payment`/`on_hold`; future paid/pre-production cancellation requires Finance refund coordination outside Orders. |
| Post-production states (`in_production`, `quality_control`, `ready_for_delivery`, `shipped`, `delivered`, `completed`) | `cancellation_requested`/`cancelled` | Ordinary cancellation forbidden; only future owner-approved production-stop process (OD-06); `delivered`/`completed` terminal. |
| `cancelled` | `refund_pending` -> `refunded` | Sprint 7 Finance-owned aggregate view only if refund required; Sprint 4 never writes. |

- Unknown transitions or forbidden pairs return a controlled error
  (`invalid_order_transition`); known-but-reserved transitions fail closed
  (`transition_not_enabled`). Invalid attempts never mutate order, history,
  events, audit or idempotency.
- Every transition locks the order, validates current status and expected
  revision, appends `OrderStatusHistory` and `OrderEvent`, updates
  `Order.status`, and writes audit and idempotency atomically. `Order.status`
  is an aggregate workflow view; independent payment, production and delivery
  lifecycles remain future domains.

**Alternative options**

1. **Recommended narrow active matrix** (only `awaiting_payment`, `on_hold`,
   `cancellation_requested`, `cancelled` active; everything else reserved).
2. Broader Sprint 4 matrix allowing staff to drive `paid`, prepress,
   production or delivery statuses manually now. Rejected because it would fake
   future-module side effects and bypass their permissions/audit.
3. No `on_hold` in Sprint 4 (only conversion and cancellation). Simpler, but
   removes an approved specification vocabulary status and forces holds outside
   the audited workflow.
4. Allow direct staff `awaiting_payment`/`on_hold` -> `cancelled` without a
   request record. Fewer steps, but loses the required cancellation-request
   evidence and separation of request/review.
5. Database-editable transition rules. Rejected: policy changes must be code
   reviewed, tested and deployed, not data-edited.

**Recommended option**

Option 1 (narrow active matrix with `on_hold` limited to
`awaiting_payment <-> on_hold`, cancellation through request/review/withdraw,
and all other statuses/transitions reserved and fail-closed). It satisfies the
specification state machine and history rules while keeping Sprint 4 within
Orders scope and avoiding fake payment/production/delivery/refund behavior.

**Security, financial and operational consequences**

- Security: explicit actor/permission checks on every transition prevent
  customers or under-privileged staff from moving orders; fail-closed reserved
  transitions prevent using Orders as a backdoor to payment/production/delivery
  states. Direct ORM/superuser bypass remains a documented residual risk
  mitigated by DB checks/triggers and read-only admin.
- Financial: no payment/refund side effects are simulated; `paid`,
  `refund_pending` and `refunded` cannot be set in Sprint 4, preventing false
  financial state. Operations must use future Finance for payment/refund.
- Operational: staff can hold/resume and process pre-production cancellation
  with a full history. Customers cannot directly cancel; they request and wait
  for review. Reserved statuses may appear in schema/enums but no active API
  transition reaches them, so future sprints must activate them explicitly.

**Required permissions**

- Active transitions: `orders.change_orderstatus` for hold/resume;
  customer ownership or `orders.request_order_cancellation` for cancellation
  request/withdraw; `orders.review_order_cancellation` for approve/reject.
- Creation: customer ownership or `orders.convert_pricequote` (OD-02/OD-09).
- Reserved future permissions (not created/exposed in Sprint 4) must be
  defined by future owning sprints; no staff transition permission grants
  reserved transitions.
- No anonymous/guest transition; no customer staff permission.

**Relevant database constraints and tests**

- Constraints: `Order.status` enum/check; `OrderStatusHistory.to_status` and
  `from_status` enum/check; unique `(order, sequence)`; `sequence >= 1`;
  `from_status IS NULL` only allowed for the single initial history row
  (partial unique constraint per order); `from_status IS NOT NULL` for
  sequence > 1; immutable/append-only trigger on `OrderStatusHistory` and
  `OrderEvent`; trigger/deferred constraint trigger verifying the latest
  history `to_status` matches `Order.status` at transaction commit where
  feasible; cancellation request status/previous-status consistency checks.
- Tests: exhaustive matrix test for every active allowed transition and every
  disallowed/reserved pair; unknown status/transition fail-closed; initial
  status/history sequence rules; actor/permission matrix; direct ORM status
  update without history rejected; concurrent transitions serialize on order
  row with exactly one winner and consistent history/audit/event; rollback on
  audit/idempotency failure; no payment/refund/production side effects; history
  and event immutability triggers; no transition into reserved statuses from
  any Sprint 4 route/service.

### OD-02 - Initial status for each order creation path

**Exact proposed rule**

| Creation path | Channel | Initial status | Preconditions | Permission |
| --- | --- | --- | --- | --- |
| Authenticated customer converts own accepted quote | `online` | `awaiting_payment` | Customer profile exists; quote belongs to customer; quote accepted, integrity-valid, unexpired per OD-03; no prior conversion; valid contact/address snapshot per OD-07. | Authenticated customer ownership (`IsAuthenticated + HasCustomerProfile`); no staff permission. |
| Authorized staff converts accepted quote for a customer (in-person entry) | `in_person` | `awaiting_payment` | Staff user; target customer exists; quote belongs to that customer; quote accepted, integrity-valid, unexpired; no prior conversion; valid contact/address per OD-07; staff uses existing pricing acceptance flow/permissions if quote is still issued. | `IsStaffUser` + `orders.convert_pricequote` (+ existing pricing acceptance permission when accepting an issued quote). |
| Authorized staff creates admin order by converting accepted quote | `admin_created` | `awaiting_payment` | Same as `in_person`; channel set server-side, never trusted from payload. | `IsStaffUser` + `orders.convert_pricequote` (+ pricing acceptance permission if applicable). |
| Guest/anonymous order | N/A | None; request denied | Guest ordering disabled by binding decision 1. | None. |
| Quote request/custom order | N/A | None; no order created | Custom workflow deferred by binding decision 8; existing pricing request flow unchanged. | None in Orders. |
| Reorder | N/A | None; no order created | Deferred by binding decision 6. | None. |
| Draft / `awaiting_quote` / `quote_sent` / `awaiting_customer_approval` / `rejected` | N/A | None in Sprint 4 | Reserved statuses only; no active creation path. | None. |

- All three Sprint 4 creation channels create revision 1, items, contact/
  address snapshots, initial status history (`from_status=null`,
  `to_status=awaiting_payment`, sequence 1), `OrderEvent`, audit and
  idempotency in one transaction. No path accepts a client-supplied initial
  status, including `paid`.

**Alternative options**

1. **Recommended unified `awaiting_payment`** for all channels.
2. Online starts `awaiting_payment`; in-person/admin-created starts `draft`
   until staff confirms. Adds a draft state/workflow not authorized in Sprint
   4 and complicates snapshots; rejected.
3. In-person/admin-created starts `paid` (assume cash/offline payment). Rejected:
   Sprint 4 has no payment recording/Finance module, so this fakes payment
   state and violates binding decision 10's boundary.
4. Online starts `awaiting_payment`, staff channels start a new `confirmed`
   status. Adds a status outside the specification vocabulary; rejected.
5. In-person/admin-created can start `awaiting_quote` before a quote exists.
   Rejected by binding decision 8 (custom workflow deferred); orders must
   originate from accepted quotes.

**Recommended option**

Option 1: `awaiting_payment` is the single initial status for `online`,
`in_person` and `admin_created`, with no guest, custom, reorder or draft
creation path. This preserves the accepted-quote requirement and avoids
simulating payment or unapproved workflows.

**Security, financial and operational consequences**

- Security: only authenticated ownership or exact staff permission can create;
  channel and initial status are server-set; client cannot forge customer,
  channel, status or prices. No anonymous attack surface.
- Financial: all orders start unpaid; staff in-person cash/offline collection
  is not recorded as `paid` until future Finance exists. This avoids false
  paid state and accidental fulfillment before payment reconciliation; owner
  should ensure operations record payment in the future Finance process.
- Operational: one predictable initial status simplifies filters, dashboards
  and support. Staff in-person orders still require an accepted quote (no
  manual price entry), which may add a pricing step but preserves price
  integrity.

**Required permissions**

- Customer path: `IsAuthenticated + HasCustomerProfile` + object ownership of
  the quote/customer; no staff permission and no ability to use staff routes.
- Staff paths: `IsStaffUser` + `orders.convert_pricequote`; channel
  `in_person`/`admin_created` chosen server-side by route, not by customer
  payload. Existing pricing permissions govern any prior quote acceptance;
  no automatic role grants.
- Guest path: none (denied). No permission grants reserved initial statuses.

**Relevant database constraints and tests**

- Constraints: `Order.status` check allows enum; creation service requires
  `OrderSource.channel` in allowed enum and `OrderSource.quote` unique/not
  null; `OrderRevision.revision_number=1` unique; initial history partial
  unique (`from_status IS NULL` once per order) and sequence 1; check
  `to_status='awaiting_payment'` for initial history in Sprint 4 if enforceable
  without blocking future approved migrations; contact/address consistency.
- Tests: each channel creates `awaiting_payment` + revision 1 + history
  sequence 1 + event + audit + idempotency atomically; guest/anonymous routes
  denied; staff without permission denied; customer cannot choose channel/
  status; no `paid`/`draft`/`awaiting_quote` creation path; failed conversion
  rolls back all rows; no fake payment record.

### OD-03 - Quote conversion eligibility and expiration

**Exact proposed rule**

- Conversion is allowed only from a persisted `PriceQuote` satisfying all of:
  1. Status is exactly `accepted`. `issued`, `cancelled`, `superseded`,
     draft or request records cannot convert directly; staff must use the
     existing Sprint 3 pricing acceptance flow and permissions if a quote is
     still `issued`.
  2. `verify_quote_integrity()` passes and stored snapshot/hash/totals are
     internally consistent; currency is `TOM`; all payable amounts are
     non-negative integer Toman; quote has at least one valid item snapshot.
  3. Quote belongs to the target customer (`quote.customer_id == customer.id`).
     Customer route requires the authenticated customer's own profile and
     quote; staff route requires an existing target customer and
     `orders.convert_pricequote`.
  4. Quote is within its validity window at conversion time using PostgreSQL
     database time: `valid_until > database_now()`. Equality or past
     `valid_until` is expired and fails closed with `quote_expired`; the
     customer must obtain/accept a new quote (binding decision 9). No grace
     period, staff override or manual extension in Orders.
  5. The quote has not already been converted by any order or used as a
     revision source quote. One quote -> at most one order/revision use.
  6. Contact/address snapshots are valid per OD-07; client supplies only
     quote identifier/contact/address selection/idempotency key (and no
     prices, totals, currency, status, customer, group or item data).
- Copy the exact accepted quote snapshot (items, adjustments, totals,
  currency, rule/version references, customer/group snapshot, snapshot hash)
  into order revision 1/items; **no recalculation** and no modification of the
  `PriceQuote` or its status. Orders do not add a `converted` status to
  `PriceQuote`.
- Staff on-behalf acceptance of an `issued` quote is allowed only through the
  existing pricing service/permissions and remains governed by Sprint 3
  policy. In-person/admin-created orders still require an accepted quote;
  Orders never accepts or creates a quote itself.
- Conversion transaction locks the quote row and idempotency scope, verifies
  all rules, creates order/source/revision/items/snapshots/history/event/audit/
  idempotency atomically, and relies on the unique quote reference as the
  final concurrency backstop. Same idempotency key + identical payload replays
  the original order; same key + different payload conflicts; different key
  on an already-converted quote returns `quote_already_converted`.
- `PriceQuoteRequest` cannot convert directly; custom/out-of-catalog workflow
  is deferred by binding decision 8. Guest conversion is disabled by binding
  decision 1.

**Alternative options**

1. **Recommended:** accepted-only + conversion-time expiry check using
   database time + ownership/integrity + one conversion per quote.
2. Accepted-only + acceptance-time expiry only (no expiry re-check at
   conversion). Simpler, but an old accepted quote could lock stale prices
   indefinitely; conflicts with the financial intent of binding decision 9.
3. Allow staff to convert an `issued` quote directly with a confirmation flag.
   Rejected: bypasses the pricing acceptance/audit flow and blurs
   customer approval.
4. Allow conversion of expired accepted quotes with staff override. Rejected:
   silent stale-price risk and unapproved override path.
5. Allow `PriceQuoteRequest` direct conversion or guest conversion. Rejected
   by binding decisions 8 and 1.
6. Recalculate/validate prices in Orders at conversion. Rejected by binding
   decision 3; Orders must consume the accepted immutable snapshot.

**Recommended option**

Option 1. It enforces the binding accepted-snapshot/no-recalculation rule,
prevents cross-customer or duplicate conversion, and fails closed on expired
quotes so any price change requires a new quote and approval.

**Security, financial and operational consequences**

- Security: ownership and exact permissions prevent cross-customer IDOR and
  unauthorized staff conversion; integrity verification and canonical hashing
  detect tampered stored snapshots; unique quote reference and row locking
  prevent duplicate orders under concurrency.
- Financial: no stale accepted quote can be converted after `valid_until`
  under the recommended rule, forcing a fresh quote for changed/expired
  pricing. No recalculation means the customer is charged exactly the accepted
  immutable Toman snapshot; no tax/VAT or shipping charges are added.
- Operational: customers/staff must convert before quote expiry or request a
  new quote. Staff in-person entry requires a quote first (pricing step), but
  preserves audit and price integrity. Acceptance-time vs conversion-time
  expiry must be clearly communicated to users if recommended option is
  approved.

**Required permissions**

- Customer online conversion: `IsAuthenticated + HasCustomerProfile` and
  ownership of the quote/customer; no staff permission.
- Staff conversion: `IsStaffUser` + `orders.convert_pricequote`; channel set
  server-side (`in_person`/`admin_created`). Existing Sprint 3 pricing
  permission is additionally required if staff must accept an issued quote;
  no automatic grant and no Orders permission can bypass pricing acceptance.
- No guest/anonymous permission; no customer/staff price override permission
  in Orders; no permission to convert another customer's quote.

**Relevant database constraints and tests**

- Constraints: `OrderSource.quote` unique, non-null, `PROTECT` FK to
  `pricing.PriceQuote`; trigger/service check that no quote is reused by
  `OrderRevision.source_quote`; check currency `TOM` and integer/non-negative/
  total-invariant money fields; snapshot hash format/length checks; check
  `OrderSource.channel` enum; one `OrderSource` per order.
- Tests: accepted quote converts exactly and unchanged quote snapshot/hash
  remains identical; `issued`/`cancelled`/`superseded`/request/unknown quote
  rejected; cross-customer IDOR returns generic 404/controlled error;
  tampered quote snapshot/integrity fails closed; `valid_until` boundary
  (past, equal, future using database time) tested; expired quote requires new
  quote and no order created; duplicate conversion sequential and threaded
  concurrent yields one order; same-key replay returns same order; different
  key on converted quote returns `quote_already_converted`; no recalculation
  after tariff/catalog change; no client price/total/currency/status accepted;
  staff permission and pricing acceptance permission checks; guest denied; no
  `PriceQuote` row/status modification by conversion.

### OD-04 - Revision permissions and customer re-approval

**Exact proposed rule**

- Revision 1 is created atomically at quote conversion. Every later revision
  creates a new immutable `OrderRevision` with:
  - `revision_number = order.current_revision_number + 1`, linear
    `previous_revision` link, same `order`; old revision/items/snapshots are
    never updated or deleted.
  - Required `expected_revision_number` optimistic-concurrency check, mandatory
    nonblank bounded change reason, actor/request ID, idempotency key and audit.
  - Full canonical snapshot/hash and bounded server-computed `diff` describing
    changed metadata, items and integer Toman totals.
- **Only staff with `orders.revise_order` may create revisions.** Customers
  cannot create/update revisions or write order items/prices/addresses.
  Customer-requested changes go through staff; customer re-approval for priced
  changes occurs by accepting a new quote in the existing pricing flow.
- Two revision types:
  1. **Metadata-only revision:** changes only contact snapshot, address
     snapshot and/or `fulfillment_mode` (and no priced item, adjustment,
     quantity, specification, currency or total change). No new quote is
     required; priced snapshot/items/totals are copied exactly from the
     previous revision. Staff `orders.revise_order` + mandatory reason +
     expected revision + audit/idempotency; no customer re-approval is
     required for this baseline (owner may require customer confirmation for
     address changes as an alternative).
  2. **Priced revision:** any change to product/service target, line items,
     quantity, production method, attributes/specifications, adjustments, line
     totals, subtotal or grand total requires a new persisted `PriceQuote` in
     the pricing domain that is:
     - `accepted` through the pricing domain and required approval process
       (including any pricing override approved under Sprint 3 pricing
       permissions/audit);
     - integrity-valid, currency `TOM`, same customer, unexpired at revision
       link time using database time;
     - not previously used by any `OrderSource` or `OrderRevision`.
     The new quote must be accepted by the customer as re-approval; staff may
     not self-approve a price change. If existing Sprint 3 pricing policy
     permits staff acceptance on behalf of a customer, the owner must
     explicitly decide whether that is acceptable for priced revisions;
     recommended baseline is **customer acceptance required for priced
     revisions** (staff may prepare/issue the new quote but not approve the
     price change on the customer's behalf).
     Orders copy the new accepted quote snapshot exactly, never recalculate,
     update `Order` current totals to the new revision totals, and preserve
     all prior revisions/items/prices. `OrderRevision.source_quote` references
     the new quote. No automatic payment collection or refund execution on any
     difference; Finance handles settlement outside Orders (binding decision
     10).
- **Allowed statuses:** pre-production, non-cancellation states. Sprint 4
  active: `awaiting_payment`, `on_hold`. Future pre-production statuses
  (`paid`, `awaiting_file`, `prepress_review`, `awaiting_file_revision`,
  `awaiting_production`) only when their owning module enables revisions with
  owner approval. Forbidden/fail-closed: `cancellation_requested`, `cancelled`,
  `in_production`, `quality_control`, `ready_for_delivery`, `shipped`,
  `delivered`, `completed`, `refund_pending`, `refunded`, `rejected`, and all
  pre-quote reserved states. Once production starts, ordinary revisions fail
  closed.
- Revision creation locks the order row, validates status/expected revision,
  and for priced revisions locks the new source quote row; it writes new
  revision/items/snapshots, diff, history/event if required, audit and
  idempotency atomically. No reorder, multi-destination or custom workflow.

**Alternative options**

1. **Recommended:** staff-only revisions; metadata-only pre-production
   revisions without a new quote; any priced/item change via new accepted
   quote and customer re-approval; no payment/refund execution.
2. Disallow all post-creation revisions in Sprint 4 (defer to later sprint).
   Simpler, but the official Sprint 4 scope includes revisions; not
   recommended unless owner narrows scope.
3. Allow staff to edit prices/totals directly or apply an Orders-side price
   override. Rejected: violates binding decision 9 and pricing integrity.
4. Allow customers to self-service revise their orders. Rejected: requires
   complex ownership/re-approval/audit and risks price tampering; staff
   workflow is safer for MVP.
5. Allow revisions after production starts. Rejected: conflicts with
   production-stop/cost controls; production module not in Sprint 4.
6. Allow staff-on-behalf acceptance of new quotes for priced revisions.
   Rejected as baseline; requires explicit owner exception because it weakens
   customer re-approval.

**Recommended option**

Option 1. It implements official revision/version/difference capability while
keeping pricing authority in Sprint 3 pricing and ensuring no silent price
change or historical price mutation.

**Security, financial and operational consequences**

- Security: only exact staff permission can revise; customer ownership and
  pricing acceptance govern re-approval; expected-revision check and row lock
  prevent lost updates; immutable old revisions preserve forensic history;
  no direct price fields prevent tampering.
- Financial: old prices never silently change; every priced change has a new
  accepted quote and customer approval; totals change only through a new
  revision; no automatic collection/refund means Finance must separately
  settle differences. A price increase may require additional payment before
  fulfillment (future Finance policy).
- Operational: metadata corrections (address/contact) are fast and audited;
  priced changes require creating and getting a new quote accepted, adding
  steps but preserving trust. Staff need training that they cannot edit prices
  in Orders.

**Required permissions**

- `orders.revise_order` for staff revision creation; `orders.view_order` for
  staff reads. No customer revision permission; customers use pricing quote
  acceptance for re-approval.
- Existing Sprint 3 pricing permissions/audit govern creating/issuing/
  accepting/overriding the new quote; no automatic order grant expands pricing
  rights.
- No permission may bypass new-quote requirement, customer re-approval (per
  approved policy), immutability, or audit.

**Relevant database constraints and tests**

- Constraints: unique `(order, revision_number)`; unique
  `previous_revision` successor; `previous_revision` belongs to same order;
  `revision_number >= 1`; `revision_type` enum (`metadata`/`priced`); priced
  revision requires non-null `source_quote`, metadata revision forbids
  `source_quote`; revision 1 requires initial `source_quote`; trigger prevents
  any quote reuse across `OrderSource.quote` and `OrderRevision.source_quote`;
  snapshot hash format check; immutable trigger on revisions/items/snapshots;
  order current revision/totals consistency with latest revision (trigger/
  service check where feasible); expected revision concurrency backstop.
- Tests: metadata revision creates new version/diff, copies priced data
  exactly, old revision unchanged; priced revision requires new accepted
  quote and customer acceptance; issued/cancelled/superseded/expired/
  cross-customer/already-used quote rejected; staff-on-behalf acceptance
  rejected under recommended policy; client/staff price fields rejected;
  totals update only via new revision; old quote/historical order price
  immutable; customer cannot revise; staff permission required; status guards
  for all forbidden statuses; concurrent revisions exactly one winner;
  idempotency replay/conflict; audit/history/event atomic; no payment/refund
  side effects; no reorder/multi-destination/custom routes.

### OD-05 - Cancellation rules before and after production starts

**Exact proposed rule**

- **Pre-production eligibility:** ordinary cancellation is allowed only before
  production starts. Sprint 4 active eligible order statuses are
  `awaiting_payment` and `on_hold`. Future pre-production statuses (`paid`,
  `awaiting_file`, `prepress_review`, `awaiting_file_revision`,
  `awaiting_production`) become eligible only when their owning module exists
  and the owner approves the integration; paid cancellation must coordinate
  with future Finance while refund execution remains outside Orders.
- **Request:** an authenticated customer may request cancellation of their own
  eligible order; staff with `orders.request_order_cancellation` may request on
  behalf (including in-person/admin-created orders). A mandatory nonblank
  bounded reason is required. At most one `pending` cancellation request per
  order. The service locks the order, verifies status/ownership/permission,
  creates `OrderCancellationRequest(status=pending,
  previous_order_status=<current>)`, transitions order to
  `cancellation_requested`, and writes history/event/audit/idempotency
  atomically. A duplicate pending request returns
  `cancellation_request_exists`/conflict.
- **Review:** staff with `orders.review_order_cancellation` approve or reject
  a pending request with a mandatory decision reason. Approval (pre-production
  guard passes) marks request `approved` and transitions order to `cancelled`.
  Rejection marks request `rejected` and restores the recorded
  `previous_order_status` (`awaiting_payment` or `on_hold`). Both write
  history/event/audit/idempotency atomically under order row lock.
- **Withdrawal:** before a decision, the customer owner or the staff requester
  (with `orders.request_order_cancellation` for own staff-created request) may
  withdraw a pending request; request becomes `withdrawn` and order restores
  `previous_order_status`. Withdrawal reason is optional proposed; decision
  reason on approve/reject is mandatory. A decided request cannot be
  withdrawn or changed; conflict returned.
- **Recommended separation of duties:** the staff actor who created a
  staff-initiated cancellation request may not approve or reject that same
  request; customer-initiated requests may be reviewed by any authorized
  reviewer. If the owner needs same-person approval for a small team, that
  requires an explicit owner exception and must remain audited; recommended
  baseline is no self-approval for staff-initiated requests.
- **Post-production:** once production has started (proposed boundary:
  `in_production` or any later production/post-production status, or a future
  production-started marker), ordinary cancellation request/approval is
  forbidden and fails closed
  (`production_started_cancellation_forbidden`). No simple cancellation, no
  hard delete, no revision. Post-production cancellation requires the approved
  production-stop/cost process in OD-06; Sprint 4 does not activate it.
  `delivered`/`completed` are terminal for cancellation.
- **No refund execution/simulation:** binding decision 10. Sprint 4 active
  orders are unpaid (`awaiting_payment`/`on_hold`), so no payment/refund record
  is created. Future paid-order cancellation must leave refund execution to
  Finance; Orders must not set `refund_pending`/`refunded` or simulate refunds.
- No direct status jump to `cancelled`; no generic DELETE/PATCH; cancellation
  requests are never hard-deleted.

**Alternative options**

1. **Recommended:** pre-production request/review/withdraw workflow with
   recorded previous status restore, separation of duties, and fail-closed
   post-production guard.
2. Allow staff direct cancel (`awaiting_payment`/`on_hold` -> `cancelled`)
   without a request record. Fewer steps, but loses the required cancellation
   request evidence and reviewer trail; rejected as baseline.
3. Auto-approve customer cancellation requests immediately. Rejected: no
   production/payment guard review, no separation, and no staff decision
   reason.
4. Allow customer direct cancel without review. Rejected for the same reasons
   and for abuse/financial risk.
5. Allow ordinary post-production cancellation. Rejected by specification and
   binding scope; requires production-stop/cost process.
6. Allow same staff actor to request and approve without restriction.
   Operationally easier for a small team, but weaker internal control;
   owner may choose explicitly as an exception.

**Recommended option**

Option 1. It preserves the specification cancellation request/reason/
production-check workflow, gives customers a clear path, keeps staff review
and audit evidence, and fails closed where production/refund responsibilities
belong to future modules.

**Security, financial and operational consequences**

- Security: ownership checks prevent cross-customer cancellation; separate
  request/review permissions and recommended no-self-approval reduce insider
  abuse; row locks and one-pending constraint prevent concurrent/duplicate
  requests; immutable decided requests preserve evidence.
- Financial: no refunds are promised or simulated in Sprint 4; unpaid orders
  can be cancelled safely. Future paid-order cancellation must coordinate with
  Finance for refund execution and accounting; owner must approve that future
  integration before enabling.
- Operational: customer cancellation requires staff review (latency/training
  needed). Withdrawal gives customers a self-service escape before decision.
  Post-production cases need an offline/future approved stop process until
  Sprint 6; staff must not promise cancellation in production.

**Required permissions**

- Customer request/withdraw: `IsAuthenticated + HasCustomerProfile` +
  ownership of the order and pending request; no staff permission.
- Staff request/withdraw on behalf: `IsStaffUser` +
  `orders.request_order_cancellation`.
- Staff approve/reject: `IsStaffUser` + `orders.review_order_cancellation`.
- Staff reads: `orders.view_order`; cancellation list under same view/review
  permission as authorized in Phase 4.
- No refund/payment permission in Orders; no permission to cancel
  production-started orders via ordinary path; no customer staff route.

**Relevant database constraints and tests**

- Constraints: partial unique constraint on `OrderCancellationRequest` for
  `status='pending'` per order; status enum check
  (`pending`/`approved`/`rejected`/`withdrawn`); nonblank bounded reason;
  `previous_order_status` enum check and consistency with eligible pre-
  production statuses; decision metadata consistency (reviewer/decision reason
  required for approved/rejected; decided rows immutable); trigger prevents
  update/delete after terminal decision and prevents hard delete; order
  history/status consistency; FK `PROTECT` to order/requester/reviewer.
- Tests: customer own request/withdraw, staff request on behalf, cross-
  customer IDOR generic 404, missing permission 403; approve/reject/withdraw
  restore exact previous status; status history/event/audit/idempotency
  atomic; duplicate pending and concurrent requests exactly one winner;
  forbidden statuses and production-started statuses fail closed; direct
  cancellation without request rejected; no payment/refund/refund status
  created; no hard delete; decided request immutable; separation-of-duties
  rule if adopted; idempotent replay/conflict.

### OD-06 - Production-stop and incurred-cost recording

**Exact proposed rule**

- **Production-started boundary:** an order is production-started when status
  enters `in_production` (proposed boundary) or any later production/
  post-production status (`quality_control`, `ready_for_delivery`, `shipped`,
  `delivered`, `completed`), or when a future production module records an
  explicit production-started marker. These statuses are reserved/unreachable
  in Sprint 4; direct writes/fixtures must still be guarded.
- **Sprint 4 baseline:** implement only the fail-closed guard. Ordinary
  cancellation request/approval, revision and hard delete are forbidden for
  production-started orders. No production-stop or incurred-cost model, API,
  service or transition is implemented/active in Sprint 4 because production
  belongs to Sprint 6 and cost/accounting policy is not yet defined. Attempting
  a post-production cancellation fails closed; no offline cost is stored in a
  free-text field or silently assumed zero.
- **Future proposed process (requires separate owner approval/scope when
  Sprint 6 exists; not implemented in Sprint 4):**
  - `OrderProductionStop` supporting record (or equivalent approved model):
    `order` (`PROTECT`), requester (`PROTECT`), mandatory reason, production
    status snapshot, proposed statuses `pending`/`approved`/`rejected`/
    `withdrawn`, reviewer/decision reason/reviewed timestamp, timestamps. At
    most one pending stop per order. Stop execution belongs to Production
    (Sprint 6), which records actual stop time/result; Orders records only the
    approval/decision evidence. Approval permission:
    `orders.approve_production_stop` (separate from ordinary cancellation
    reviewer).
  - `OrderIncurredCost` append-only supporting record (or equivalent approved
    model): `order` (`PROTECT`), optional `production_stop` (`PROTECT`),
    `amount_toman` integer `>= 0` (no floats/booleans), `currency='TOM'`,
    owner-approved `category_code` allow-list (fail closed if unconfigured),
    mandatory nonblank bounded description/reason, `recorded_by` (`PROTECT`),
    optional/required `approved_by` per owner policy, `created_at`.
    Corrections are new offsetting/adjusting rows with reason; existing rows
    are never updated/deleted. No automatic cost calculation in Orders or
    Sprint 4; Production/Finance may provide approved amounts. Costs are
    informational/accounting handoff only; no payment capture, refund
    execution, ledger posting or simulated settlement.
  - Post-production cancellation may transition to `cancelled` only after an
    approved production stop exists and incurred costs are recorded/finalized
    (or an authorized explicit zero-cost confirmation is recorded per future
    policy); cancellation reviewer still requires
    `orders.review_order_cancellation`. Finance handles refunds separately
    outside Orders (binding decision 10). Delivery return/refusal policy for
    shipped/delivered orders remains future/fail-closed.
- If the owner wants stop/cost tables included as dormant schema in Sprint 4,
  that is a separate scope change requiring explicit authorization; recommended
  baseline is not to add them yet.

**Alternative options**

1. **Recommended:** Sprint 4 fail-closed guard only; implement approved
   production-stop/cost workflow in Sprint 6/7 with owner-approved cost
   categories and permissions.
2. Add dormant `OrderProductionStop`/`OrderIncurredCost` tables/APIs in
   Sprint 4 with no active transitions. Allows schema work now but adds
   unvalidated business policy/models outside current production scope; needs
   explicit owner scope change.
3. Implement active post-production cancellation/cost APIs in Sprint 4 even
   though production starts in Sprint 6. Rejected: fakes production control
   and lacks real production evidence.
4. Allow simple post-production cancellation with free-text cost. Rejected:
   violates specification's approved stop/cost process and risks financial
   loss/audit gaps.
5. Allow Orders to calculate costs automatically. Rejected: cost calculation
   belongs to Production/Finance and would invent business rules.

**Recommended option**

Option 1: fail-closed guard now, defer stop/cost recording implementation to
the future owning module with owner-approved rules. It honestly respects the
Sprint 4 scope boundary and avoids fake production/financial controls.

**Security, financial and operational consequences**

- Security: production-started cancellation cannot be triggered through
  ordinary endpoints; future stop/cost actions require separate exact
  permissions and append-only audit; no customer access.
- Financial: no invented cost calculation or refund; future costs are
  explicit integer Toman entries with audit/approval, preventing silent
  financial loss or fabricated refunds. Until Sprint 6, production-started
  cancellations require an offline/manual owner process and cannot be completed
  in system.
- Operational: staff must escalate post-production cases; no self-service
  cancellation once production starts. Future stop workflow will add approval
  steps and cost capture, which owner must define before activation.

**Required permissions**

- Sprint 4: no active production-stop/cost permission; ordinary permissions
  in OD-05 apply only pre-production; production-started attempts fail closed
  before side effects.
- Future reserved (not created/exposed in Sprint 4):
  `orders.approve_production_stop` for stop decision,
  `orders.record_incurred_cost` for recording, optionally
  `orders.approve_incurred_cost` for cost approval, plus
  `orders.review_order_cancellation` for final cancellation decision. No
  customer permission; no automatic calculation/approval.

**Relevant database constraints and tests**

- Sprint 4 constraints/tests: status enum/check and state machine include
  reserved production statuses but no active transition reaches them;
  cancellation/revision services reject production-started statuses; trigger/
  check/defense-in-depth ensures reserved transitions disabled; no
  stop/cost models/routes exist; tests create controlled fixture rows with
  production-started statuses and assert cancellation/revision/delete fail
  closed with no history/audit side effects; concurrent status/cancellation
  race cannot bypass guard.
- Future constraints/tests if separately authorized: partial unique pending
  stop per order; stop status enum/check and immutable decided rows; append-
  only trigger on costs (no update/delete); `amount_toman >= 0` integer check;
  currency `TOM` check; category allow-list validation/fail-closed; FK
  `PROTECT`; stop approval required before post-production `cancelled`;
  Finance refund not simulated; tests for approval/rejection/withdrawal,
  zero-cost confirmation, offsetting correction entries, negative/float
  rejection, concurrent stop requests one winner, permissions/audit.

### OD-07 - Contact/address snapshot requirements

**Exact proposed rule**

- `OrderContactSnapshot` is required for every order revision (including
  revision 1 and metadata/priced revisions), one-to-one with
  `OrderRevision`. Fields:
  - `receiver_name`: required nonblank string (bounded, e.g. max 150).
  - `phone`: required normalized/validated phone (bounded max 20), reusing
    existing phone normalization/validation conventions where applicable.
  - `email`: optional validated bounded email if owner wants it; no secrets or
    payment data.
  - Source: authenticated customer's own profile/order input for online orders,
    or staff-approved input for `in_person`/`admin_created`; customer cannot
    reference another customer's profile/contact. Snapshot stores copied
    values, not a live profile reference.
- `OrderAddressSnapshot` is one-to-one with `OrderRevision` with fields matching
  `CustomerAddress`: `receiver_name`, `receiver_phone`, `province`, `city`,
  `postal_code`, `address_line` (all required when address is required;
  bounded/normalized/validated). Source:
  - Online: customer must select their own `CustomerAddress` by id; server
    verifies ownership. If omitted, use the customer's unique default address
    only if one exists (existing unique default constraint); otherwise return
    validation error. Customer cannot use another customer's address.
  - Staff: may select the target customer's own address or enter approved
    staff input; cannot select another customer's address or arbitrary
    customer id.
  - Snapshot stores copied values; it must not depend on live mutable
    `CustomerAddress` rows (no cascading/live update). Optional source
    traceability id, if stored, must not affect snapshot immutability.
- Add `fulfillment_mode` to `OrderRevision` (immutable snapshot field) with
  values `delivery` and `pickup`:
  - Online baseline: `delivery`; online pickup is not enabled unless owner
    separately approves it.
  - Staff (`in_person`/`admin_created`): must explicitly choose `delivery` or
    `pickup`; no implicit default that hides address requirements.
  - If `delivery`: `OrderAddressSnapshot` is required. If explicit `pickup`:
    address snapshot is optional/null (contact snapshot still required).
- No default shipping rates or unapproved shipping charges (binding decision
  5); fulfillment mode does not calculate shipping cost.
- Changes to contact/address/fulfillment are made only by creating a new
  metadata revision per OD-04; historical snapshots are immutable. Later
  customer profile/address edits or address deletion do not alter stored order
  snapshots. Customer deletion is blocked by `Order.customer` `PROTECT` while
  orders exist.
- Visibility: customers see only their own snapshots via customer serializers;
  staff with `orders.view_order` see per staff serializer; audit payloads
  record snapshot IDs/hashes/redacted summaries, not full sensitive address/
  phone where avoidable.

**Alternative options**

1. **Recommended:** contact snapshot required for all revisions; address
   snapshot required for `delivery`, optional only for explicit `pickup`;
   immutable copies with ownership validation.
2. Require address snapshot for every order/revision including pickup. Simpler
   invariant, but creates unnecessary PII collection for walk-in/pickup orders.
3. Store only live FK to `CustomerAddress` without copying values. Rejected:
   historical orders would mutate when customers edit/delete addresses.
4. Snapshot only on initial confirmation, not on revisions. Rejected: later
   revisions would not preserve exact contact/address version.
5. Allow arbitrary client address text/other customer's address for
   convenience. Rejected: ownership/privacy/PII risk.
6. Multi-destination address list. Deferred by binding decision 7.

**Recommended option**

Option 1. It satisfies confirmed-order snapshot requirements, protects
historical accuracy and customer privacy, and supports in-person pickup without
unnecessary address collection or shipping charges.

**Security, financial and operational consequences**

- Security/privacy: ownership validation prevents cross-customer address/phone
  disclosure; immutable copies preserve evidence; minimal contact fields avoid
  unnecessary PII; customer deletion protected. Staff input must be validated
  and audited.
- Financial: no shipping-rate/fee calculation or default charge; totals remain
  exactly quote snapshot totals. Fulfillment mode is operational metadata only.
- Operational: online customers must have/select an address; staff can process
  pickup orders without an address if explicitly marked pickup. Address/contact
  changes require a new revision, adding audit steps but preserving clarity.

**Required permissions**

- Customer online: own profile/address selection; no staff permission; cannot
  access/modify another customer's address.
- Staff initial conversion: `orders.convert_pricequote` to select/enter
  customer contact/address/fulfillment for the order.
- Staff metadata revision: `orders.revise_order` to change contact/address/
  fulfillment via new revision; `orders.view_order` for reads.
- No permission to edit historical snapshots or live-mutate snapshots; no
  customer direct snapshot edit; no shipping-charge permission in Sprint 4.

**Relevant database constraints and tests**

- Constraints: unique one-to-one `OrderContactSnapshot.revision` and
  `OrderAddressSnapshot.revision`; nonblank/length checks for required fields;
  `fulfillment_mode` enum check; trigger/constraint/service check that
  `delivery` requires address snapshot and explicit `pickup` allows null
  address; immutable update/delete triggers on both snapshot models; FK
  `PROTECT` to revision/order; no live cascading address dependency; phone/
  postal validation service tests; snapshot hash/diff includes contact/address/
  fulfillment.
- Tests: contact required all channels/revisions; online delivery address
  required; pickup without address succeeds with explicit mode; staff must
  choose mode; cross-customer address IDOR rejected; default address fallback
  only when unique default exists; later customer/address edit/delete does not
  change snapshots; metadata revision updates snapshot and preserves prior;
  immutable triggers reject update/delete; customer sees own only; internal
  notes not in snapshot; audit redaction/no full PII leakage; no shipping fee/
  tax calculated; customer deletion blocked by PROTECT while order exists.

### OD-08 - Order number strategy

**Exact proposed rule**

- `Order.order_number` is a nonblank, unique, immutable `CharField` (max
  length 64), generated server-side at order creation and never accepted from
  a client payload.
- Recommended format: `ORD-` followed by 32 uppercase hexadecimal characters
  derived from a UUID4 generated for the number, e.g.
  `ORD-9F3A...` (analogous to Sprint 3 `Q-<UUID hex>` quote numbers but with
  an explicit `ORD-` prefix). It is unique by construction with a database
  unique constraint and collision retry (for example up to 3 attempts, then
  fail closed with a controlled error); it does not use a sequential counter
  or a new PostgreSQL extension.
- `Order.order_number` is immutable after creation (trigger-enforced) and is
  never reused even if an order is cancelled; the internal primary key remains
  a separate UUID. Clients/staff reference orders by UUID in API paths and may
  search/display by order number; exact uniqueness and immutability are
  enforced.
- Format/prefix may be adjusted by the owner before Phase 2 without changing
  immutability/uniqueness rules; recommended baseline is the UUID-derived
  format above.

**Alternative options**

1. **Recommended:** server-generated immutable `ORD-<32 uppercase UUID hex>`
   with unique constraint and retry.
2. Date-based human sequence such as `ORD-YYYYMMDD-000123` using a locked
   counter table or PostgreSQL sequence. More human-readable, but adds
   concurrency/counter state, potential gaps/retries, timezone/date rollover
   rules and operational reset concerns.
3. Owner-provided custom prefix/format (for example invoice-style). Allowed if
   owner specifies exact grammar, but must preserve uniqueness/immutability and
   no sequential enumeration assumption.
4. Client-supplied order number. Rejected: collision/spoofing/audit risk.
5. Reuse order number after cancellation. Rejected: confusion/financial/audit
   risk.

**Recommended option**

Option 1. It matches existing Sprint 3 UUID-derived numbering style, avoids a
new sequence/counter table, is collision-safe under concurrency with the
unique constraint, and remains immutable.

**Security, financial and operational consequences**

- Security: random UUID-derived numbers are not guessable/enumerable as
  sequential IDs, but authorization still relies on ownership/permissions, not
  number secrecy; immutable unique reference prevents confusion/spoofing.
- Financial: stable unique order reference for future payment/refund/
  production/delivery integration; no duplicate reference/collision; no
  sequence reset/gap issues.
- Operational: numbers are longer than short sequential numbers (copy/paste
  and phone support less friendly); staff can still use UUID/order number
  search. No business date/sequence meaning is encoded.

**Required permissions**

- Generated only by the order creation service; no client/staff write
  permission for order number; staff read under `orders.view_order`; customer
  sees own order number under ownership. No special numbering admin
  permission/config in Sprint 4.

**Relevant database constraints and tests**

- Constraints: `order_number` `NOT NULL`, `UNIQUE`, nonblank/length check;
  optional regex check for approved format (`^ORD-[0-9A-F]{32}$` if owner
  confirms format); immutable trigger rejecting update of `order_number`;
  no reuse after cancellation.
- Tests: uniqueness and format on creation; collision retry/fail-closed by
  controlled generator stub; concurrent creations unique; client-supplied
  order_number ignored/rejected; update attempt rejected by service/trigger;
  cancelled order number not reusable; search/display and ownership tests.

### OD-09 - Permission codenames and role mapping

**Exact proposed rule**

- Active Sprint 4 custom/model permission codenames (Django auth permission
  strings):
  - `orders.view_order` — staff list/detail reads (model view permission;
    customer reads use ownership, not this permission).
  - `orders.convert_pricequote` — staff conversion of an accepted quote to
    `in_person`/`admin_created` order.
  - `orders.change_orderstatus` — staff active hold/resume transitions only
    (`awaiting_payment <-> on_hold`).
  - `orders.revise_order` — staff metadata/priced revision creation.
  - `orders.add_ordernote` — staff internal/customer-visible note creation.
  - `orders.request_order_cancellation` — staff cancellation request on behalf
    and withdrawal of own staff-created pending request.
  - `orders.review_order_cancellation` — staff approve/reject cancellation
    requests.
- No `orders.reorder_order` permission exists in Sprint 4 (binding decision
  6). Future `orders.approve_production_stop`/`orders.record_incurred_cost`
  permissions are not created/exposed in Sprint 4 (OD-06). Django's automatic
  model permissions (`add_order`, `change_order`, `delete_order`, etc.) exist
  in the framework but **must not be granted** to any staff group; all writes
  go through services checking the active codenames above. Django Admin is
  read-only/disabled for all order models.
- Recommended role mapping (groups are operational assignments; no migration
  auto-creates groups or assigns permissions):

| Proposed role/group | Active permissions | Notes |
| --- | --- | --- |
| Order Viewer | `orders.view_order` | Read-only staff support/visibility. |
| Order Desk Operator | `orders.view_order`, `orders.convert_pricequote`, `orders.change_orderstatus`, `orders.add_ordernote`, `orders.request_order_cancellation` | Handles in-person/admin orders, holds/resumes, notes, cancellation requests; cannot review cancellation or revise priced orders. |
| Order Revision Operator | `orders.view_order`, `orders.revise_order`, `orders.add_ordernote` | Creates metadata revisions and priced revisions from new accepted quotes; cannot convert/create orders or approve cancellations. |
| Order Cancellation Reviewer | `orders.view_order`, `orders.review_order_cancellation` | Approves/rejects cancellation requests; cannot create/revise orders. |
| Order Manager | All active order permissions above | Broad operational role; recommended no-self-approval rule for staff-initiated cancellation requests (OD-05) still applies unless owner explicitly grants an exception. |

- Customers never receive Django order permissions; customer access is
  authenticated ownership (`HasCustomerProfile`) only. Existing groups receive
  no order permissions automatically; owner maps assignees after explicit
  Sprint 4 authorization. No permission grants reserved transitions or future
  modules' capabilities.

**Alternative options**

1. **Recommended:** exact codenames above with least-privilege role groups and
   no automatic grants.
2. Auto-assign all order permissions to all staff or a default group.
   Rejected: violates least privilege and separation of duties.
3. One broad `orders.manage_order` permission for all operations. Simpler but
   weakens separation (conversion/revision/cancellation review) and audit
   control.
4. Separate request and review permissions only for customers and let staff
   with any order permission cancel directly. Rejected: bypasses review/
   separation.
5. Role names/grouping adjusted by owner (for example combine Desk + Revision
   Operator). Allowed operationally, provided exact permissions and
   separation/no-self-approval rules are preserved; owner must confirm final
   mapping/assignees.

**Recommended option**

Option 1. It provides least privilege, supports small-team role assignment,
keeps high-risk actions separated, and avoids automatic privilege escalation.

**Security, financial and operational consequences**

- Security: least-privilege roles limit insider misuse; separate revision and
  cancellation review permissions reduce fraud/error risk; no auto-grants
  prevent accidental privilege escalation; no reorder/production-stop perms
  means deferred features cannot be called.
- Financial: only authorized staff can convert/revise; priced revisions still
  require new accepted quote/customer re-approval; cancellation review
  permission controls cancellation decisions. No permission grants refund/
  payment/pricing override in Orders.
- Operational: owner must assign groups/users after implementation; some staff
  need multiple roles (or Order Manager) for end-to-end work. Recommended
  no-self-approval may require at least two reviewers or an explicit owner
  exception.

**Required permissions**

- As listed in the codenames/role matrix above; customer routes use
  `IsAuthenticated + HasCustomerProfile` + ownership; staff routes use
  `IsStaffUser` + exact codename(s). Existing Sprint 3 pricing permissions are
  separately required for pricing quote acceptance/override actions. No
  automatic grant, no default Django add/change/delete grant, no customer
  staff permission.

**Relevant database constraints and tests**

- Constraints: permission codenames exist in Django auth permission table;
  no database constraint grants/assigns them; groups/user M2M standard auth
  constraints; migrations must not create/assign order groups or permissions
  to users. Read-only admin configuration prevents write bypass.
- Tests: every route/service action checks exact permission/ownership; missing
  permission returns 403; customer cannot use staff routes; anonymous denied;
  codename existence and role matrix tests; no auto-created groups/assignments
  after migrations; default add/change/delete permissions do not authorize
  service writes/endpoints; admin read-only; no reorder/production-stop
  codename/route; separation/no-self-approval test if adopted; audit actor/
  action recorded; staff with pricing permission but no order permission still
  cannot convert (and vice versa).

### OD-10 - Notes policy

**Exact proposed rule**

- Staff with `orders.add_ordernote` may create notes on an existing order.
  Required fields: `visibility` explicitly `internal` or `customer_visible`
  (no silent default; invalid/missing rejected) and mandatory nonblank bounded
  `body` (recommended max 4000 characters; owner may set different bound).
  Plain text only; no attachments/files, no HTML/script execution, no
  passwords/tokens/secrets/payment-card data.
- Notes are append-only: no edit or delete in API/admin/services; corrections
  require a new note. Author (`PROTECT`) and order (`PROTECT`) are recorded;
  notes do not change order status, totals, snapshots or cancellation state.
  Allowed on any existing order status; no hard-deleted orders.
- Customer order responses include only `customer_visible` notes for the
  customer's own order; `internal` notes are staff-only and never returned to
  customers (including in error payloads, audit excerpts or OpenAPI examples
  containing real data). Staff detail shows notes according to serializer/
  permission. Customers cannot create notes/messages in Sprint 4; customer
  support chat/messaging is deferred to Sprint 8.
- Note creation requires idempotency key and audit record. Audit records note
  ID/order/author/visibility/action/request ID/hash or bounded metadata, not
  the full sensitive internal note body, to avoid duplicating internal content
  into audit surfaces.

**Alternative options**

1. **Recommended:** staff-authored append-only notes with explicit
   `internal`/`customer_visible` visibility; customer notes deferred.
2. Allow customers to write messages/notes now. Rejected: support/CRM scope,
   moderation/abuse handling and notification concerns belong to later sprint.
3. Allow editing/deleting notes with audit history. More flexible, but
   append-only is simpler and preserves evidence; rejected as baseline.
4. Default notes to `customer_visible` for convenience. Rejected: accidental
   internal information disclosure risk.
5. No notes in Sprint 4. Rejected: official Section 8 capability; staff
   operational need.

**Recommended option**

Option 1. It provides safe internal/customer communication with strict
visibility/redaction and immutability, without expanding into Support/CRM.

**Security, financial and operational consequences**

- Security: explicit visibility and append-only triggers prevent accidental
  internal note leakage or tampering; customer serializer redaction is
  mandatory; no attachments reduces malware/storage scope; audit does not copy
  sensitive note bodies.
- Financial: notes do not alter financial data; staff must not promise
  refunds/cancellations via notes without following workflow (no refund
  simulation).
- Operational: staff can document decisions and customer-visible updates;
  corrections require additional notes; customer messaging awaits Sprint 8.

**Required permissions**

- Staff create: `IsStaffUser` + `orders.add_ordernote`; staff read via
  `orders.view_order` (serializer shows visibility appropriately). Customer
  read own `customer_visible` notes via ownership; no customer write
  permission; no anonymous access; no staff permission to edit/delete notes.

**Relevant database constraints and tests**

- Constraints: `visibility` enum check (`internal`/`customer_visible`);
  nonblank/length check on body; immutable/append-only trigger rejecting
  update/delete; FK `PROTECT` order/author; no attachment fields; audit
  sanitization.
- Tests: staff create internal/customer-visible with permission; missing/
  invalid visibility or empty/overlong body rejected; customer detail returns
  only own `customer_visible` notes and never internal notes; cross-customer
  IDOR generic 404; customer cannot create/edit/delete; staff without
  permission 403; update/delete attempts rejected by service/trigger/admin
  read-only; audit contains metadata not full internal body; idempotency
  replay/conflict; notes do not change order status/totals/history.

### OD-11 - Order throttle environment settings and `.env.example`

**Exact proposed rule**

- Add DRF scoped throttles (cache-backed defense-in-depth, never correctness)
  using env-configurable rates consistent with existing `DRF_THROTTLE_*`
  naming:

| Scope | Env var | Proposed non-secret default | Applied to |
| --- | --- | --- | --- |
| `orders_read` | `DRF_THROTTLE_ORDERS_READ` | `120/min` | Customer/staff order GET list/detail |
| `orders_convert` | `DRF_THROTTLE_ORDERS_CONVERT` | `20/min` | Customer/staff quote-to-order conversion |
| `orders_mutation` | `DRF_THROTTLE_ORDERS_MUTATION` | `60/min` | Staff hold/resume, revisions, notes, cancellation withdraw? (withdraw uses cancel request scope as appropriate) |
| `orders_cancel_request` | `DRF_THROTTLE_ORDERS_CANCEL_REQUEST` | `20/min` | Customer/staff cancellation request and withdrawal |
| `orders_cancel_review` | `DRF_THROTTLE_ORDERS_CANCEL_REVIEW` | `30/min` | Staff approve/reject cancellation |

- No `orders_reorder` scope (binding decision 6). Throttles apply to
  authenticated users (customer/staff) using DRF's user-keyed scoped throttle;
  anonymous requests are rejected by authentication. 429 responses use the
  controlled error envelope and include `Retry-After`. Tests override rates in
  test settings for deterministic assertions. Invalid env rate configuration
  must fail startup/check cleanly (or be caught by configuration tests), not
  silently disable protection.
- Update `.env.example` only if the owner approves these env names/defaults;
  values are non-secret defaults. No throttle correctness dependency: if cache
  is unavailable/misconfigured, PostgreSQL transaction/constraint correctness
  still holds and failures must not bypass authorization/state machine.
- Sprint 3 throttle behavior/settings remain unchanged; only additive order
  scopes/settings in authorized Phase 4.

**Alternative options**

1. **Recommended:** env-configurable per-action order scopes above with
   non-secret defaults; `.env.example` update only upon approval.
2. Reuse existing global `user`/`pricing_*` throttles only. Less code/settings,
   but mixes order limits with pricing/global limits and cannot tune sensitive
   order actions independently.
3. Hard-code order rates. Simpler, but harder to tune operationally and
   inconsistent with existing env pattern.
4. No order-specific throttles (rely only on global user throttle). Rejected:
   weaker abuse/DoS protection for sensitive order creation/mutations.

**Recommended option**

Option 1. It follows existing Sprint 3 conventions, provides granular
protection for conversion/mutations/cancellation, and remains configurable
without secrets.

**Security, financial and operational consequences**

- Security: rate limits reduce brute-force/abuse and accidental duplicate
  request storms; per-action limits protect conversion/cancellation review;
  authentication still primary. Cache is not a correctness dependency.
- Financial: throttling does not alter money or pricing; it helps prevent
  abuse/duplicate order creation attempts (idempotency/DB constraints remain
  the real duplicate protection).
- Operational: env vars allow tuning without code deploy; new env names
  require documentation/`.env.example` update and ops awareness. Local Redis
  remains unverified, so multi-instance throttling behavior is not yet proven.

**Required permissions**

- Authenticated user only (customer ownership or staff exact permission still
  applies); throttles add no permission and grant nothing. Anonymous rejected;
  no admin/ops permission required to call endpoints; only deployment config
  ownership for env values.

**Relevant database constraints and tests**

- Constraints: none in database (throttle counters live in cache); settings
  configuration validation tests. No new DB migration for throttles.
- Tests: deterministic rate override; 429 envelope + `Retry-After` on each
  scope; per-user isolation; scope applied only to intended routes; anonymous
  requests denied; no reorder scope; missing/invalid env config handled per
  approved policy; `.env.example` matches approved names only; OpenAPI
  documents 429 where supported; correctness tests pass with cache locmem and
  without assuming Redis.

### OD-12 - Schema/docs endpoint public/unthrottled vs gated

**Exact proposed rule**

- Keep the existing Sprint 3 convention unchanged in Sprint 4:
  `/api/schema/` and `/api/docs/` remain available as currently configured
  (public/unthrottled) while order endpoints themselves require authentication
  and exact permissions/ownership. Add accurate OpenAPI annotations for order
  routes, auth requirements, error envelope, `Idempotency-Key`, enums and
  pagination, and validate schema generation (`spectacular --validate`).
- Do not silently change gating/throttling of schema/docs in Sprint 4; track
  the production-gating decision as owner debt for a later approved change.
  OpenAPI examples/schemas must use synthetic/redacted data and never expose
  real customer/order data, secrets, internal note bodies or internal costs.

**Alternative options**

1. **Recommended:** keep existing convention in Sprint 4, document and track
   owner decision; do not change Sprint 3 behavior.
2. Gate schema/docs behind `IsStaffUser`/admin permission in Sprint 4. Improves
   information hiding, but changes existing Sprint 3 behavior/convention and
   may break developer tooling; requires explicit approval and tests.
3. Enable schema/docs only when `DEBUG=True` or specific env flag. Reduces
   production exposure but adds environment behavior differences; requires
   explicit approval.
4. Disable schema/docs entirely. Rejected: breaks contract validation/
   documentation workflow.

**Recommended option**

Option 1 for Sprint 4. It avoids unapproved changes to completed Sprint 3
behavior and keeps schema validation/developer workflow intact; gating can be
decided separately before production hardening.

**Security, financial and operational consequences**

- Security: public schema reveals endpoint names/enums/error shapes but not
  data or credentials; actual order endpoints remain authenticated/
  authorized. Gating would reduce reconnaissance surface but is not an access
  control substitute. No financial data in schema.
- Financial: none directly; schema examples must not contain real prices/
  customer data or imply tax/shipping/refund behavior.
- Operational: developers/tooling can fetch schema locally; production
  exposure remains an open owner decision. Any gating change must be tested
  and documented.

**Required permissions**

- Current Sprint 3 convention: no extra permission for schema/docs (existing
  behavior); order API endpoints still require authentication/ownership/exact
  staff permissions. If owner later chooses gating, permissions/flag must be
  explicitly approved (for example staff/admin-only or DEBUG/env-gated); not
  implemented by default in Sprint 4.

**Relevant database constraints and tests**

- Constraints: none database-specific for schema/docs; OpenAPI schema
  validation is a build/CI-style check. Ensure schema examples/serializers
  cannot expose real data.
- Tests: `spectacular --validate` passes; order routes/auth/error/
  `Idempotency-Key` documented; schema/docs accessibility matches approved
  policy; no real data/secrets/internal note bodies in schema/examples; auth
  still enforced on order endpoints regardless of schema visibility.

### OD-13 - Production/infrastructure verification

**Exact proposed rule**

- Sprint 4 acceptance is based on local PostgreSQL verification (existing
  suite + new order tests/checks/OpenAPI/migration/live smoke). Keep
  Redis/shared cache, real OTP/SMS provider, Celery worker/beat, Docker/Linux
  production, Nginx/TLS, CI, load testing, backup/restore and browser E2E
  explicitly **unverified** in the Sprint 4 report; do not claim them resolved.
- Tests and live smoke use locmem cache with documented caveat; no production
  access/modification, no real provider calls, no real customer/order data.
  Production `check --deploy` uses temporary check-only environment values, not
  real secrets.
- Before staging/production deployment, owner must explicitly approve and
  verify infrastructure hardening (Redis topology, Celery, TLS/Nginx, CI,
  backup/restore, load, E2E, real SMS/OTP). This is outside Sprint 4 local
  acceptance unless separately authorized.

**Alternative options**

1. **Recommended:** local PostgreSQL acceptance with explicit unverified
   infrastructure debt; verify before staging/production.
2. Include infrastructure/CI/Docker/Linux/E2E/load verification in Sprint 4.
   Broader scope; not required for Orders correctness and not currently
   authorized; would need separate owner approval/resources.
3. Deploy/test in production to verify. Prohibited: no production access/
   changes or real data/provider calls.
4. Ignore/omit caveats in report. Rejected: misleading acceptance claims.

**Recommended option**

Option 1. It matches project process constraints, keeps Sprint 4 focused on
Orders correctness on PostgreSQL, and records operational risk honestly.

**Security, financial and operational consequences**

- Security: local-only verification does not validate TLS/Nginx/Redis/CI/
  production configuration; production deployment without those checks would
  carry operational/security risk. Explicit debt/caveats prevent false
  assurance.
- Financial: no real payment/refund/provider calls; no production financial
  data touched. Infrastructure gaps could affect availability/rate limiting,
  not PostgreSQL financial correctness.
- Operational: staging/production readiness remains blocked on infra
  verification tasks; local smoke uses locmem cache and temporary server, so
  multi-instance throttling/caching behavior is not proven.

**Required permissions**

- No new application permission; local verification uses existing local dev/
  test credentials only (no real secrets). Any future staging/production
  verification requires owner authorization and appropriate ops access, which
  is out of scope now. No production access/modification in Sprint 4.

**Relevant database constraints and tests**

- Constraints: local PostgreSQL test database isolated; no destructive
  operations on development data; no production DB access. No schema changes
  for infra in Sprint 4.
- Tests/checks: full PostgreSQL suite, migrations apply/rollback, `manage.py
  check`, `makemigrations --check --dry-run`, `pip check`, `compileall`,
  OpenAPI validation, temporary-env `check --deploy`, live HTTP smoke with
  locmem caveat; report explicitly lists unverified infrastructure and does
  not claim Redis/Celery/Docker/Linux/Nginx/TLS/CI/load/backup/E2E passed.

### OD-14 - Approval and phase authorization model

**Exact proposed rule**

- The owner must confirm or revise OD-01..OD-13 in this document. After that,
  the owner must explicitly authorize Sprint 4 implementation, either:
  - **phase-by-phase** (recommended): each phase requires separate explicit
    authorization after the prior phase report is accepted; or
  - **all six phases sequentially** in one authorization, with mandatory stop
    for any policy ambiguity, unresolved critical/high in-scope defect, or
    owner-decision change.
- Preserve the six-phase structure from `docs/sprint-4-plan.md`. No phase
  starts implicitly; until explicit authorization the project remains
  **STOPPED** at documentation. Each authorized phase must preserve all 444
  existing tests without weakening, use PostgreSQL for meaningful
  verification, avoid Sprint 3 code/docs changes, fix in-scope defects, update
  its phase report and consolidated debt register, and stop for acceptance
  before Sprint 5 or any independent comprehensive Sprint 3 audit.
- No commit, push, tag, branch, deployment, production access/modification,
  real credentials/secrets, real provider calls, unauthorized dependencies/
  extensions or destructive DB operations at any phase.

**Alternative options**

1. **Recommended:** confirm/revise OD-01..OD-13, then phase-by-phase explicit
   authorization with acceptance gates.
2. Authorize all six phases sequentially in one explicit authorization with
   mandatory stop conditions. Faster, less owner checkpoint overhead, but
   higher risk of proceeding with an unconfirmed assumption.
3. Authorize only Phase 1 (foundation/policy lock) first. Useful if owner wants
   to review foundation code before data model; consistent with
   phase-by-phase.
4. Reject/revise plan or defer Sprint 4. Allowed; no implementation until new
   plan/authorization.

**Recommended option**

Option 1 (phase-by-phase) or Option 3 for the first step: confirm OD-01..
OD-13, then explicitly authorize Phase 1 first and subsequent phases after
phase reports. This maximizes control over security/financial policies while
preserving the accepted six-phase structure.

**Security, financial and operational consequences**

- Security: phase gates allow review of state machine/constraints/permissions
  before services/APIs; explicit owner confirmation of unresolved policies
  prevents implementation from inventing security/financial rules.
- Financial: binding decisions 1-10 and confirmed OD-03/04/05/06 prevent
  silent price changes, tax/shipping invention, refund simulation or
  production-start cancellation bypass.
- Operational: phase reports create clear checkpoints and debt tracking;
  phase-by-phase adds review latency but reduces rework/risk. All-phases
  authorization is faster but must still stop on blockers.

**Required permissions**

- Project owner only: confirms/revises policy recommendations and authorizes
  phases. No technical/API permission is granted by approval; staff permission
  codenames/role assignments still require owner operational assignment after
  implementation (OD-09). Agent/implementer must not self-authorize scope,
  policy, dependencies, commits/pushes or deployment.

**Relevant database constraints and tests**

- Constraints: no database constraints for approval process; process gate
  requires no code/schema changes before authorization. Existing 444 tests
  remain baseline; no migration/model/API/test files created before
  authorization.
- Tests/verification per phase gate: phase report documents exact commands/
  results, PostgreSQL suite count/pass, migration/OpenAPI/check results,
  binding decision/approved OD compliance, no Sprint 3 modifications, no
  unauthorized files/commits/deployments. Acceptance criteria in
  `docs/sprint-4-plan.md` Section 8.5 must pass before Sprint 4 acceptance.

## 3. Owner confirmation checklist

The owner is requested to confirm or revise:

1. OD-01/OD-02: active transition matrix and unified `awaiting_payment`
   initial status.
2. OD-03: accepted-only conversion with conversion-time expiry check using
   database time and one conversion per quote.
3. OD-04: staff-only revisions; metadata-only vs new accepted quote with
   customer re-approval; no staff-on-behalf acceptance for priced revisions.
4. OD-05/OD-06: pre-production cancellation workflow/separation of duties;
   post-production fail-closed guard only in Sprint 4 with stop/cost workflow
   deferred.
5. OD-07: contact always; address for `delivery`, optional for explicit
   `pickup`; immutable snapshots.
6. OD-08: `ORD-<32 uppercase UUID hex>` immutable order number.
7. OD-09: exact permission codenames/role mapping/no automatic grants/no
   self-approval rule if adopted.
8. OD-10: staff-authored append-only notes; customers cannot write notes in
   Sprint 4.
9. OD-11: throttle scopes/env names/defaults and `.env.example` update.
10. OD-12/OD-13: keep schema/docs convention unchanged; infra verification
    remains tracked debt.
11. OD-14: explicit Sprint 4 phase authorization model (recommended:
    phase-by-phase; confirm Phase 1 first).

Until the owner confirms/revises these recommendations and explicitly
authorizes Sprint 4 implementation, **STOP**. No Sprint 4 implementation,
migration, model, API, test, commit, push, deployment or Sprint 3 audit is
authorized.

