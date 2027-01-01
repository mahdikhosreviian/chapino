import { describe, expect, it } from "vitest";
import { Route, Routes } from "react-router-dom";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { LoginPage } from "../pages/public/LoginPage";
import { ProductCard } from "../pages/public/ProductCard";
import type { PublicProductList, UserSummary } from "../api/types";
import {
  apiErrorResponse,
  emptyPage,
  installFetch,
  jsonResponse,
  LocationDisplay,
  makeMe,
  makeUser,
  pageOf,
  renderWithProviders,
  seedSession,
  type FetchCall,
} from "./utils";

const category = {
  id: "cat1",
  code: "card",
  name: "کارت ویزیت",
  description: "انواع کارت ویزیت",
  parent: null,
  sort_order: 1,
};

const method = {
  id: "m1",
  code: "offset",
  name: "افست",
  description: "چاپ افست با کیفیت بالا",
  sort_order: 1,
};

const product: PublicProductList = {
  id: "p1",
  sku: "CH-CARD-01",
  name: "کارت ویزیت پرمیوم",
  slug: "premium-card",
  category: { id: "cat1", code: "card", name: "کارت ویزیت" },
  short_description: "کارت ویزیت با چاپ افست و لمینت مات",
  availability_status: "available",
  availability_status_display: "موجود",
  production_methods: [
    { id: "m1", code: "offset", name: "افست" },
    { id: "m2", code: "digital", name: "دیجیتال" },
    { id: "m3", code: "silk", name: "سیلک" },
  ],
  primary_image: {
    id: "img1",
    url: "https://cdn.example.com/card.jpg",
    alt_text: "کارت ویزیت پرمیوم",
    sort_order: 1,
  },
};

function isPath(call: FetchCall, pathname: string): boolean {
  return call.path.split("?")[0] === `/api/v1${pathname}`;
}

function queryOf(call: FetchCall): URLSearchParams {
  return new URL(call.url, "http://localhost").searchParams;
}

function publicCatalogFetch() {
  return installFetch((call) => {
    if (isPath(call, "/catalog/categories/")) {
      return jsonResponse(pageOf([category]));
    }
    if (isPath(call, "/catalog/production-methods/")) {
      return jsonResponse(pageOf([method]));
    }
    if (isPath(call, "/catalog/products/")) {
      const q = queryOf(call);
      const categoryMismatch = Boolean(q.get("category")) && q.get("category") !== category.id;
      const methodMismatch =
        Boolean(q.get("production_method")) &&
        q.get("production_method") !== method.code &&
        !product.production_methods.some((item) => item.code === q.get("production_method"));
      const filtered = categoryMismatch || methodMismatch ? [] : [product];
      return jsonResponse(pageOf(filtered));
    }
    return apiErrorResponse(404, "not_found", { message: `unexpected ${call.method} ${call.path}` });
  }).calls;
}

describe("public storefront smoke", () => {
  it("renders the home page with catalog data using unauthenticated public requests", async () => {
    const calls = publicCatalogFetch();

    renderWithProviders(<App />, { route: "/" });

    expect(
      screen.getByText("استودیوی چاپ و تولید · چاپینو"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "ارسال تمامی سفارش‌ها در کرمان رایگان است" }),
    ).toBeInTheDocument();
    expect(screen.getByText("ارسال رایگان در کرمان")).toBeInTheDocument();
    expect(await screen.findByText("کارت ویزیت پرمیوم")).toBeInTheDocument();
    const card = screen.getByText("کارت ویزیت پرمیوم").closest("article");
    expect(card).not.toBeNull();
    expect(within(card!).queryByText(/تومان/)).not.toBeInTheDocument();
    expect(within(card!).getByText("قیمت پس از استعلام")).toBeInTheDocument();
    expect(
      within(card!)
        .getAllByRole("link", { name: "کارت ویزیت پرمیوم" })
        .every((link) => link.getAttribute("href") === "/catalog/products/p1"),
    ).toBe(true);

    const productCalls = calls.filter((call) => isPath(call, "/catalog/products/"));
    expect(productCalls.length).toBeGreaterThan(0);
    expect(productCalls[0].headers.authorization).toBeUndefined();
    expect(productCalls[0].headers["idempotency-key"]).toBeUndefined();
    const publicCalls = calls.filter((call) => call.path.startsWith("/api/v1/catalog/"));
    expect(publicCalls.every((call) => call.headers.authorization === undefined)).toBe(true);
  });

  it("renders the catalog with filters and honors category deep links", async () => {
    const calls = publicCatalogFetch();

    renderWithProviders(<App />, { route: "/catalog?category=cat1" });

    expect(await screen.findByText("کارت ویزیت پرمیوم")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "محصولات چاپی را مرور کنید" })).toBeInTheDocument();
    expect(
      screen.getByText(
        (_, element) =>
          element?.tagName === "SPAN" &&
          element.textContent?.replace(/\s+/g, " ").trim() === "۱ محصول یافت شد",
      ),
    ).toBeInTheDocument();
    expect(await screen.findByRole("option", { name: "کارت ویزیت" })).toBeInTheDocument();
    expect(screen.getByLabelText(/^دسته‌بندی/)).toHaveValue("cat1");

    const productCall = calls.find((call) => isPath(call, "/catalog/products/"));
    expect(productCall).toBeDefined();
    const q = queryOf(productCall!);
    expect(q.get("category")).toBe("cat1");
    expect(q.get("page")).toBe("1");
    expect(q.get("ordering")).toBe("-created_at");
    expect(productCall!.headers.authorization).toBeUndefined();
  });

  it("sends the production method code for catalog method deep links", async () => {
    const calls = publicCatalogFetch();

    renderWithProviders(<App />, { route: "/catalog?method=offset" });

    expect(await screen.findByText("کارت ویزیت پرمیوم")).toBeInTheDocument();
    expect(await screen.findByRole("option", { name: "افست" })).toBeInTheDocument();
    expect(screen.getByLabelText(/^روش تولید/)).toHaveValue("offset");

    const productCall = calls.find((call) => isPath(call, "/catalog/products/"));
    expect(productCall).toBeDefined();
    expect(queryOf(productCall!).get("production_method")).toBe("offset");
  });

  it("renders a product card with availability, method chips and no invented price", () => {
    renderWithProviders(<ProductCard product={product} />);

    expect(screen.getByText("کارت ویزیت پرمیوم")).toBeInTheDocument();
    expect(screen.getByText("موجود")).toBeInTheDocument();
    expect(screen.getByText("افست")).toBeInTheDocument();
    expect(screen.getByText("دیجیتال")).toBeInTheDocument();
    expect(screen.queryByText("سیلک")).not.toBeInTheDocument();
    expect(screen.getByText(/\+[۰-۹]/)).toBeInTheDocument();
    expect(screen.getByText("قیمت پس از استعلام")).toBeInTheDocument();
    expect(screen.queryByText(/تومان/)).not.toBeInTheDocument();
    expect(screen.getByRole("img", { name: "کارت ویزیت پرمیوم" })).toHaveAttribute(
      "src",
      "https://cdn.example.com/card.jpg",
    );
    expect(screen.getAllByRole("link", { name: /کارت ویزیت پرمیوم/ }).length).toBeGreaterThanOrEqual(1);
  });
});

describe("login flows", () => {
  it("fails closed when customer OTP delivery is unavailable and never shows a code step", async () => {
    const user = userEvent.setup();
    const { calls } = installFetch((call) => {
      if (isPath(call, "/auth/customer/otp/request/")) {
        return apiErrorResponse(503, "sms_unavailable", {
          message: "SMS delivery is not configured.",
        });
      }
      return apiErrorResponse(404, "not_found", { message: `unexpected ${call.path}` });
    });

    renderWithProviders(<App />, { route: "/login" });

    expect(screen.getByRole("heading", { name: "ورود یا ثبت‌نام مشتری" })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^شماره موبایل/), "۰۹۱۲۳۴۵۶۷۸۹");
    await user.click(screen.getByRole("button", { name: "دریافت کد تأیید" }));

    expect(await screen.findByText("ورود ناموفق بود")).toBeInTheDocument();
    expect(
      screen.getByText("ارسال پیامک تأیید در این محیط غیرفعال است؛ ورود مشتری بدون سرویس پیامک واقعی ممکن نیست."),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText(/^کد تأیید/)).not.toBeInTheDocument();

    const request = calls.find((call) => isPath(call, "/auth/customer/otp/request/"));
    expect(request).toBeDefined();
    expect(request!.method).toBe("POST");
    expect(request!.headers.authorization).toBeUndefined();
    expect(request!.headers["idempotency-key"]).toBeUndefined();
    expect(request!.body).toEqual({ phone_number: "09123456789" });
    expect(calls.some((call) => isPath(call, "/auth/customer/otp/verify/"))).toBe(false);
  });

  it("completes the two-step staff login flow and stores the issued session", async () => {
    const user = userEvent.setup();
    const staff: UserSummary = makeUser({
      id: "staff-1",
      username: "staff1",
      phone_number: null,
      first_name: "مریم",
      last_name: "کارمند",
      is_staff: true,
      customer_id: null,
    });
    const { calls } = installFetch((call) => {
      if (isPath(call, "/auth/staff/login/")) {
        return jsonResponse({
          detail: "Verification code issued.",
          challenge_id: "challenge-1",
          expires_in: 300,
          resend_after: 30,
        });
      }
      if (isPath(call, "/auth/staff/otp/verify/")) {
        return jsonResponse({
          access: "staff-access",
          refresh: "staff-refresh",
          token_type: "Bearer",
          expires_in: 900,
          user: staff,
        });
      }
      if (isPath(call, "/users/me/")) {
        return jsonResponse(makeMe(staff, ["orders.view_order"]));
      }
      return apiErrorResponse(404, "not_found", { message: `unexpected ${call.path}` });
    });

    renderWithProviders(
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/console" element={<LocationDisplay testId="destination" />} />
        <Route path="/app" element={<LocationDisplay testId="destination" />} />
      </Routes>,
      { route: "/login?mode=staff" },
    );

    expect(screen.getByRole("heading", { name: "ورود به کنسول کارکنان" })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^نام کاربری/), "staff1");
    await user.type(screen.getByLabelText(/^رمز عبور/), "correct-horse");
    await user.click(screen.getByRole("button", { name: "ادامه و دریافت کد تأیید" }));

    expect(await screen.findByText("staff1")).toBeInTheDocument();
    expect(screen.getByLabelText(/^کد تأیید/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^کد تأیید/), "۱۲۳۴۵۶");
    await user.click(screen.getByRole("button", { name: "تأیید و ورود" }));

    expect(await screen.findByTestId("destination")).toHaveTextContent("/console");

    const loginCall = calls.find((call) => isPath(call, "/auth/staff/login/"));
    expect(loginCall?.body).toEqual({ username: "staff1", password: "correct-horse" });
    expect(loginCall?.headers.authorization).toBeUndefined();

    const verifyCall = calls.find((call) => isPath(call, "/auth/staff/otp/verify/"));
    expect(verifyCall?.body).toEqual({ challenge_id: "challenge-1", code: "123456" });
    expect(verifyCall?.headers.authorization).toBeUndefined();

    const stored = JSON.parse(window.localStorage.getItem("chapino.webapp.session.v1") ?? "{}");
    expect(stored).toMatchObject({
      access: "staff-access",
      refresh: "staff-refresh",
      user: { id: "staff-1", is_staff: true },
    });
    await waitFor(() => expect(calls.some((call) => isPath(call, "/users/me/"))).toBe(true));
    expect(calls.find((call) => isPath(call, "/users/me/"))?.headers.authorization).toBe(
      "Bearer staff-access",
    );
  });
});

describe("authenticated panels smoke", () => {
  it("renders the customer panel dashboard with scoped data and navigation", async () => {
    const customer = makeUser({
      id: "cust-user-1",
      username: "09121112233",
      phone_number: "09121112233",
      first_name: "رضا",
      last_name: "آزمایشی",
      is_staff: false,
      customer_id: "cust-1",
    });
    seedSession(customer, "customer-access");
    const { calls } = installFetch((call) => {
      if (isPath(call, "/users/me/")) return jsonResponse(makeMe(customer, []));
      if (isPath(call, "/notifications/unread-count/")) return jsonResponse({ unread_count: 2 });
      if (isPath(call, "/orders/")) {
        return jsonResponse(
          pageOf([
            {
              id: "o1",
              order_number: "ORD-1001",
              status: "paid",
              channel: "online",
              fulfillment_mode: "delivery",
              currency: "IRT",
              subtotal_toman: 1_000_000,
              adjustments_total_toman: 0,
              grand_total_toman: 1_250_000,
              current_revision_number: 1,
              created_at: "2026-01-02T10:00:00Z",
              updated_at: "2026-01-02T10:00:00Z",
            },
          ]),
        );
      }
      if (isPath(call, "/pricing/quotes/")) return jsonResponse(emptyPage());
      if (isPath(call, "/pricing/quote-requests/")) return jsonResponse(emptyPage());
      return apiErrorResponse(404, "not_found", { message: `unexpected ${call.method} ${call.path}` });
    });

    renderWithProviders(<App />, { route: "/app" });

    expect(await screen.findByRole("heading", { name: "سلام، رضا آزمایشی" })).toBeInTheDocument();
    expect(await screen.findByText("ORD-1001")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /ORD-1001/ })).toHaveAttribute("href", "/app/orders/o1");
    expect(screen.getByRole("link", { name: "سفارش‌ها" })).toHaveAttribute("href", "/app/orders");
    expect(screen.getByRole("link", { name: "درخواست استعلام جدید" })).toHaveAttribute(
      "href",
      "/app/quote-requests/new",
    );
    expect(screen.getByText("هنوز پیش‌فاکتوری ندارید")).toBeInTheDocument();
    expect(screen.queryByText("مالی و پرداخت‌ها")).not.toBeInTheDocument();
    expect(screen.queryByText("کنسول کارکنان")).not.toBeInTheDocument();
    expect(screen.getByText("CUSTOMER PANEL")).toBeInTheDocument();

    const customerCalls = calls.filter(
      (call) => isPath(call, "/users/me/") || isPath(call, "/orders/") || isPath(call, "/notifications/unread-count/"),
    );
    expect(customerCalls.length).toBeGreaterThanOrEqual(3);
    expect(customerCalls.every((call) => call.headers.authorization === "Bearer customer-access")).toBe(true);
    expect(calls.some((call) => call.path.startsWith("/api/v1/orders/admin/"))).toBe(false);
  });

  it("renders the staff console filtered to the account permissions", async () => {
    const staff = makeUser({
      id: "staff-2",
      username: "operator",
      phone_number: null,
      first_name: "علی",
      last_name: "اپراتور",
      is_staff: true,
      customer_id: null,
    });
    seedSession(staff, "staff-access");
    const { calls } = installFetch((call) => {
      if (isPath(call, "/users/me/")) {
        return jsonResponse(makeMe(staff, ["orders.view_order"]));
      }
      if (isPath(call, "/orders/admin/")) {
        return jsonResponse(pageOf([{ id: "o1" }, { id: "o2" }, { id: "o3" }]));
      }
      return apiErrorResponse(404, "not_found", { message: `unexpected ${call.method} ${call.path}` });
    });

    renderWithProviders(<App />, { route: "/console" });

    expect(await screen.findByRole("heading", { name: "کنسول کارکنان — علی اپراتور" })).toBeInTheDocument();
    const orderLinks = await screen.findAllByRole("link", { name: "سفارش‌ها" });
    expect(orderLinks.some((link) => link.getAttribute("href") === "/console/orders")).toBe(true);
    expect(await screen.findByText("۳")).toBeInTheDocument();

    expect(screen.queryByRole("link", { name: "مالی و پرداخت‌ها" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "مشتریان (CRM)" })).not.toBeInTheDocument();
    expect(screen.queryByText("زنجیره تأمین و مالی")).not.toBeInTheDocument();
    expect(screen.getByText("STAFF CONSOLE")).toBeInTheDocument();

    await waitFor(() => expect(calls.some((call) => isPath(call, "/orders/admin/"))).toBe(true));
    expect(calls.some((call) => call.path.includes("/finance/"))).toBe(false);
    expect(calls.some((call) => call.path.includes("/customers/"))).toBe(false);
    expect(
      calls
        .filter((call) => isPath(call, "/users/me/") || isPath(call, "/orders/admin/"))
        .every((call) => call.headers.authorization === "Bearer staff-access"),
    ).toBe(true);
  });

  it("denies a staff route when the account lacks the exact permission", async () => {
    const staff = makeUser({
      id: "staff-3",
      username: "viewer",
      phone_number: null,
      is_staff: true,
      customer_id: null,
    });
    seedSession(staff, "staff-access");
    const { calls } = installFetch((call) => {
      if (isPath(call, "/users/me/")) {
        return jsonResponse(makeMe(staff, ["orders.view_order"]));
      }
      return apiErrorResponse(404, "not_found", { message: `unexpected ${call.method} ${call.path}` });
    });

    renderWithProviders(<App />, { route: "/console/finance" });

    expect(await screen.findByText("مجوز این بخش را ندارید")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /مالی/ })).not.toBeInTheDocument();
    expect(calls.some((call) => call.path.includes("/finance/"))).toBe(false);
    expect(
      calls
        .filter((call) => isPath(call, "/users/me/"))
        .every((call) => call.headers.authorization === "Bearer staff-access"),
    ).toBe(true);
  });
});
