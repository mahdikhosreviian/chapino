import { describe, expect, it } from "vitest";
import { Route, Routes } from "react-router-dom";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { OrderDetail, UserSummary } from "../api/types";
import { StaffFinancePage } from "../pages/staff/StaffFinancePage";
import { StaffOrderDetailPage } from "../pages/staff/StaffOrderDetailPage";
import { StaffQuoteRequestsPage } from "../pages/staff/StaffQuoteRequestsPage";
import {
  apiErrorResponse,
  emptyPage,
  installFetch,
  jsonResponse,
  LocationDisplay,
  makeMe,
  makeUser,
  renderWithProviders,
  seedSession,
  type FetchCall,
} from "./utils";

function isPath(call: FetchCall, pathname: string): boolean {
  return call.path.split("?")[0] === `/api/v1${pathname}`;
}

const staffUser: UserSummary = makeUser({
  id: "staff-forms-1",
  username: "forms-operator",
  phone_number: null,
  first_name: "سارا",
  last_name: "کارشناس",
  is_staff: true,
  customer_id: null,
});

const order: OrderDetail = {
  id: "o1",
  order_number: "ORD-1001",
  status: "paid",
  channel: "online",
  fulfillment_mode: "delivery",
  currency: "IRT",
  subtotal_toman: 100_000,
  adjustments_total_toman: 0,
  grand_total_toman: 100_000,
  current_revision_number: 2,
  created_at: "2026-01-02T10:00:00Z",
  updated_at: "2026-01-02T10:00:00Z",
  contact: null,
  address: null,
  items: [],
  notes: [],
  status_history: [],
  cancellation_requests: [],
  confirmed_at: null,
  cancelled_at: null,
  cancellation_reason: null,
  revisions: [],
};

describe("staff quote request form validation", () => {
  it("requires exactly one basis and valid attribute JSON before posting", async () => {
    const user = userEvent.setup();
    seedSession(staffUser, "staff-access");
    const { calls } = installFetch((call) => {
      if (isPath(call, "/users/me/")) {
        return jsonResponse(makeMe(staffUser, ["pricing.change_pricequote"]));
      }
      if (isPath(call, "/pricing/admin/quote-requests/") && call.method === "GET") {
        return jsonResponse(emptyPage());
      }
      if (isPath(call, "/pricing/admin/quote-requests/") && call.method === "POST") {
        return jsonResponse({ id: "qr-new" }, { status: 201 });
      }
      return apiErrorResponse(404, "not_found", { message: `unexpected ${call.method} ${call.path}` });
    });

    renderWithProviders(
      <Routes>
        <Route path="/console/quote-requests" element={<StaffQuoteRequestsPage />} />
        <Route path="/console/quote-requests/:id" element={<LocationDisplay testId="destination" />} />
      </Routes>,
      { route: "/console/quote-requests" },
    );

    await screen.findByRole("heading", { name: "درخواست‌های استعلام قیمت" });
    await user.click(screen.getByRole("button", { name: "ثبت درخواست برای مشتری" }));
    const dialog = await screen.findByRole("dialog");

    await user.type(within(dialog).getByLabelText(/^شناسه مشتری/), "11111111-1111-1111-1111-111111111111");
    await user.type(within(dialog).getByLabelText(/^شناسه محصول/), "22222222-2222-2222-2222-222222222222");
    await user.type(within(dialog).getByLabelText(/^شناسه کد سرویس/), "33333333-3333-3333-3333-333333333333");
    await user.click(within(dialog).getByRole("button", { name: "ثبت درخواست" }));

    expect(
      await within(dialog).findByText(
        "فقط یکی از محصول یا کد سرویس را مشخص کنید؛ درخواست باید دقیقاً یک مبنا داشته باشد.",
      ),
    ).toBeInTheDocument();
    expect(calls.some((call) => call.method === "POST")).toBe(false);

    const productInput = within(dialog).getByLabelText(/^شناسه محصول/);
    const serviceInput = within(dialog).getByLabelText(/^شناسه کد سرویس/);
    await user.clear(productInput);
    await user.clear(serviceInput);
    await user.click(within(dialog).getByRole("button", { name: "ثبت درخواست" }));
    expect(await within(dialog).findByText("یکی از محصول یا کد سرویس الزامی است.")).toBeInTheDocument();
    expect(calls.some((call) => call.method === "POST")).toBe(false);

    await user.type(serviceInput, "33333333-3333-3333-3333-333333333333");
    const attrs = within(dialog).getByLabelText(/^ویژگی‌های درخواستی/);
    fireEvent.change(attrs, { target: { value: "{invalid" } });
    await user.click(within(dialog).getByRole("button", { name: "ثبت درخواست" }));
    expect(
      await within(dialog).findByText("ویژگی‌های درخواستی باید JSON معتبر باشد."),
    ).toBeInTheDocument();
    expect(calls.some((call) => call.method === "POST")).toBe(false);

    fireEvent.change(attrs, { target: { value: '{"size":"A4"}' } });
    await user.click(within(dialog).getByRole("button", { name: "ثبت درخواست" }));

    await waitFor(() =>
      expect(calls.some((call) => call.method === "POST" && isPath(call, "/pricing/admin/quote-requests/"))).toBe(true),
    );
    const post = calls.find((call) => call.method === "POST" && isPath(call, "/pricing/admin/quote-requests/"));
    expect(post?.body).toMatchObject({
      customer: "11111111-1111-1111-1111-111111111111",
      service_code: "33333333-3333-3333-3333-333333333333",
      notes: "",
      requested_attributes: { size: "A4" },
    });
    expect(post?.body as Record<string, unknown>).not.toHaveProperty("product");
    expect((post?.body as Record<string, unknown>).request_id).toMatch(/^[0-9a-f-]{36}$/);
    expect(post?.headers["idempotency-key"]).toMatch(/^[0-9a-f-]{36}$/);
    expect(await screen.findByTestId("destination")).toHaveTextContent("/console/quote-requests/qr-new");
  });
});

describe("staff order detail validation", () => {
  it("validates transition and revision forms before mutating", async () => {
    const user = userEvent.setup();
    seedSession(staffUser, "staff-access");
    const { calls } = installFetch((call) => {
      if (isPath(call, "/users/me/")) {
        return jsonResponse(makeMe(staffUser, ["orders.change_orderstatus", "orders.revise_order"]));
      }
      if (isPath(call, "/orders/admin/o1/") && call.method === "GET") {
        return jsonResponse(order);
      }
      if (isPath(call, "/orders/admin/o1/transition/") && call.method === "POST") {
        return jsonResponse(order);
      }
      if (isPath(call, "/orders/admin/o1/revisions/") && call.method === "POST") {
        return jsonResponse(order);
      }
      return apiErrorResponse(404, "not_found", { message: `unexpected ${call.method} ${call.path}` });
    });

    renderWithProviders(
      <Routes>
        <Route path="/console/orders/:id" element={<StaffOrderDetailPage />} />
      </Routes>,
      { route: "/console/orders/o1" },
    );

    await screen.findByRole("heading", { name: /سفارش/ });
    await user.click(await screen.findByRole("button", { name: /تغییر وضعیت/ }));
    let dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "اعمال وضعیت" }));
    expect(await within(dialog).findByText("وضعیت مقصد الزامی است.")).toBeInTheDocument();
    expect(await within(dialog).findByText("دلیل تغییر وضعیت الزامی است.")).toBeInTheDocument();
    expect(calls.some((call) => call.method === "POST")).toBe(false);

    await user.selectOptions(within(dialog).getByLabelText(/^وضعیت مقصد/), "awaiting_file");
    await user.type(within(dialog).getByLabelText(/^دلیل تغییر وضعیت/), "تأیید پرداخت دستی");
    await user.click(within(dialog).getByRole("button", { name: "اعمال وضعیت" }));

    await waitFor(() =>
      expect(calls.some((call) => call.method === "POST" && isPath(call, "/orders/admin/o1/transition/"))).toBe(true),
    );
    const transition = calls.find(
      (call) => call.method === "POST" && isPath(call, "/orders/admin/o1/transition/"),
    );
    expect(transition?.body).toMatchObject({
      target_status: "awaiting_file",
      expected_status: "paid",
      expected_revision: 2,
      reason: "تأیید پرداخت دستی",
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /ثبت نسخه جدید/ }));
    dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/^اطلاعات تماس/), { target: { value: "{bad" } });
    fireEvent.change(within(dialog).getByLabelText(/^نشانی جدید/), { target: { value: "[]" } });
    await user.click(within(dialog).getByRole("button", { name: "ثبت نسخه" }));
    expect(await within(dialog).findByText("دلیل تغییر الزامی است.")).toBeInTheDocument();
    expect(await within(dialog).findByText("اطلاعات تماس باید JSON معتبر باشد.")).toBeInTheDocument();
    expect(calls.some((call) => isPath(call, "/orders/admin/o1/revisions/"))).toBe(false);
  });
});

describe("staff finance payment form", () => {
  it("does not render a notes field the payments endpoint rejects", async () => {
    const user = userEvent.setup();
    seedSession(staffUser, "staff-access");
    installFetch((call) => {
      if (isPath(call, "/users/me/")) {
        return jsonResponse(makeMe(staffUser, ["finance.record_payment"]));
      }
      if (isPath(call, "/finance/admin/cash-accounts/") && call.method === "GET") {
        return jsonResponse(emptyPage());
      }
      if (isPath(call, "/finance/admin/payments/") && call.method === "GET") {
        return jsonResponse(emptyPage());
      }
      if (isPath(call, "/customers/") && call.method === "GET") {
        return jsonResponse(emptyPage());
      }
      return apiErrorResponse(404, "not_found", { message: `unexpected ${call.method} ${call.path}` });
    });

    renderWithProviders(<StaffFinancePage />, { route: "/console/finance" });

    await user.click(await screen.findByRole("tab", { name: /پرداخت‌های مشتریان/ }));
    const createButtons = await screen.findAllByRole("button", { name: /ثبت پرداخت/ });
    await user.click(createButtons[0]);
    const dialog = await screen.findByRole("dialog");

    expect(within(dialog).getByLabelText(/^مبلغ/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/^روش پرداخت/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/^شماره پیگیری/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/^زمان پرداخت/)).toBeInTheDocument();
    expect(within(dialog).queryByLabelText(/^یادداشت/)).not.toBeInTheDocument();
  });
});
