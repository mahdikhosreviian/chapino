import test from "node:test";
import assert from "node:assert/strict";
import { renderToStaticMarkup } from "react-dom/server";
import {
  allowed,
  available,
  blocked,
  canConvert,
  current,
  match,
  ops,
  toman,
  type User,
} from "../lib/domain";
import { attributes, type Attribute } from "../lib/attributes";
import { actionDefaults, permittedAction, related } from "../lib/workflow";
import { Value } from "../components/Data";
import { State } from "../components/State";
const user = {
  id: "staff-user",
  is_staff: true,
  is_active: true,
  permissions: ["orders.view_order"],
} as User;
test("permissions are exact and all staff routes have gates", () => {
  assert(ops.filter((o) => o.staff).every((o) => o.permissions.length));
  assert(allowed(match("orders/admin/", "GET")!, user));
  assert(!allowed(match("orders/admin/abc/transition/", "POST")!, user));
  assert(!allowed(match("admin/audit-logs/", "GET")!, user));
  assert(!match("admin/audit-logs/", "PATCH"));
  assert(!match("finance/gateway/callback/", "POST"));
  assert(blocked("finance/admin/credit-ledger/", "POST"));
});
test("availability defaults closed", () => {
  for (const status of [
    "out_of_stock",
    "discontinued",
    "temporarily_unavailable",
    "other",
  ])
    assert(!available(status));
  assert(available("quote_required"));
});
test("quote validity is bounded", () => {
  const q = {
    status: "accepted",
    valid_from: "2026-01-01",
    valid_until: "2026-02-01",
  };
  assert(canConvert(q, Date.parse("2026-01-15")));
  assert(!canConvert(q, Date.parse("2026-02-01")));
  assert(!canConvert({ ...q, status: "issued" }, Date.parse("2026-01-15")));
});
test("revision invalidates previous approval", () => {
  assert(
    !current({ current_version_number: 2 }, { id: "a", version_number: 1 }),
  );
  assert(!current({}, {}));
  assert(
    current({ current_version_number: 2 }, { id: "b", version_number: 2 }),
  );
});
test("only hold and resume are active", () => {
  const op = match("orders/admin/x/transition/", "POST")!;
  assert(!permittedAction(op, { status: "cancelled" }, user, 0));
  assert(permittedAction(op, { status: "on_hold" }, user, 0));
});
test("attribute mapping limits and decimal precision", () => {
  const f = new FormData();
  f.set("x", "2.03000");
  const fields = [
    {
      code: "x",
      label: "x",
      is_required: true,
      data_type: "decimal",
      validation_rules: { max_value: 3 },
    } as Attribute,
  ];
  assert.equal(attributes(fields, f).x, "2.03000");
  f.set("x", "4");
  assert.throws(() => attributes(fields, f));
  f.delete("x");
  assert.throws(() => attributes(fields, f));
});
test("money is formatted without float conversion", () => {
  const amount = "9007199254740993";
  assert.equal(toman(amount), "۹٬۰۰۷٬۱۹۹٬۲۵۴٬۷۴۰٬۹۹۳ تومان");
  assert.match(
    renderToStaticMarkup(<Value name="total_toman" value={amount} />),
    /۹۹۳ تومان/,
  );
});
test("empty and error components are distinct", () => {
  const query = { isPending: false, error: null, refetch: () => {} };
  assert.match(renderToStaticMarkup(<State query={query} />), /هنوز/);
  assert.match(
    renderToStaticMarkup(
      <State query={{ ...query, error: Error("offline") }} />,
    ),
    /offline/,
  );
});
test("order cancellation actions respect state and requester", () => {
  const customer = {
    ...user,
    id: "customer-user",
    is_staff: false,
    permissions: [],
  } as User;
  const createCustomer = match("orders/x/cancellation-requests/", "POST")!;
  assert(!permittedAction(createCustomer, { status: "paid" }, customer, 0));
  assert(
    permittedAction(
      createCustomer,
      { status: "awaiting_payment" },
      customer,
      0,
    ),
  );
  const withdrawCustomer = match(
    "orders/x/cancellation-requests/y/withdraw/",
    "POST",
  )!;
  const pending = { status: "pending", order_status: "cancellation_requested" };
  assert(permittedAction(withdrawCustomer, pending, customer, 0));
  assert(
    !permittedAction(
      withdrawCustomer,
      { ...pending, order_status: "cancelled" },
      customer,
      0,
    ),
  );
  assert(
    !permittedAction(
      withdrawCustomer,
      { ...pending, status: "withdrawn" },
      customer,
      0,
    ),
  );
  const approve = match(
    "orders/admin/x/cancellation-requests/y/approve/",
    "POST",
  )!;
  const withdrawStaff = match(
    "orders/admin/x/cancellation-requests/y/withdraw/",
    "POST",
  )!;
  assert(
    !permittedAction(
      approve,
      { ...pending, requester_id: user.id, initiated_by_staff: true },
      user,
      0,
    ),
  );
  assert(
    permittedAction(approve, { ...pending, requester_id: "other" }, user, 0),
  );
  assert(
    permittedAction(
      withdrawStaff,
      {
        ...pending,
        requester_id: user.id,
        initiated_by_staff: true,
      },
      user,
      0,
    ),
  );
  assert(
    !permittedAction(
      withdrawStaff,
      {
        ...pending,
        requester_id: user.id,
        initiated_by_staff: false,
      },
      user,
      0,
    ),
  );
});
test("nested related actions only match direct child collections", () => {
  assert(
    related(
      "orders/admin/{id}/cancellation-requests/{request_id}/",
      match("orders/admin/x/cancellation-requests/y/approve/", "POST")!,
    ),
  );
  assert(
    related(
      "orders/{id}/cancellation-requests/{request_id}/",
      match("orders/x/cancellation-requests/y/withdraw/", "POST")!,
    ),
  );
  assert(
    !related(
      "orders/{id}/",
      match("orders/x/cancellation-requests/y/withdraw/", "POST")!,
    ),
  );
});
test("shared support attachment permissions are explicit", () => {
  const shared = ops.filter((o) => o.staff_permissions);
  assert.equal(shared.length, 2);
  assert(shared.every((o) => !o.staff && o.permissions.length === 0));
  const upload = match("support/messages/x/attachments/", "POST")!;
  const uploader = {
    ...user,
    permissions: ["support.add_ticketattachment"],
  } as User;
  const customer = { ...user, is_staff: false, permissions: [] } as User;
  assert(allowed(upload, customer));
  assert(allowed(upload, uploader));
  assert(!allowed(upload, user));
  const download = match("support/attachments/x/download/", "GET")!;
  assert(!allowed(download, user));
  assert(
    allowed(download, {
      ...user,
      permissions: ["support.view_ticketattachment"],
    } as User),
  );
});
test("revision actions pin the current revision and transition state", () => {
  const revision = match("orders/admin/x/revisions/", "POST")!;
  assert.deepEqual(actionDefaults(revision, { current_revision_number: 3 }), {
    expected_revision: 3,
  });
  assert.deepEqual(actionDefaults(revision, {}), {});
  const transition = match("orders/admin/x/transition/", "POST")!;
  assert.deepEqual(
    actionDefaults(transition, {
      status: "awaiting_payment",
      current_revision_number: 2,
    }),
    {
      expected_status: "awaiting_payment",
      target_status: "on_hold",
      expected_revision: 2,
    },
  );
  const override = match("pricing/admin/quotes/x/override/", "POST")!;
  assert.deepEqual(actionDefaults(override, { snapshot_hash: "abc" }), {
    expected_snapshot_hash: "abc",
  });
});
test("staff can create quote requests while customer list form stays hidden", () => {
  const staffOp = match("pricing/admin/quote-requests/", "POST")!;
  const customerOp = match("pricing/quote-requests/", "POST")!;
  assert(permittedAction(staffOp, {}, user, 0));
  assert(
    !permittedAction(
      customerOp,
      {},
      { ...user, is_staff: false, permissions: [] } as User,
      0,
    ),
  );
});
