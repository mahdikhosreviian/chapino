import { describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ResourceManager, type ResourceConfig, type ResourceAction } from "./ResourceManager";
import { ApiError } from "../api/client";
import {
  apiErrorResponse,
  installFetch,
  jsonResponse,
  makeMe,
  makeUser,
  pageOf,
  renderWithProviders,
  seedSession,
  type FetchCall,
} from "../test/utils";

type Row = Record<string, unknown>;

const staffUser = makeUser({ is_staff: true, customer_id: null, username: "staff" });
const ALL_PERMISSIONS = ["test.create", "test.edit", "test.delete", "test.action"];

const rowFixture: Row = { id: "i1", name: "کارت ویزیت", active: true };

function baseConfig(overrides: Partial<ResourceConfig<Row>> = {}): ResourceConfig<Row> {
  return {
    title: "آیتم‌های آزمایشی",
    path: "/test/items/",
    queryKey: "test-items",
    columns: [
      { key: "name", header: "نام", render: (row) => String(row.name) },
      { key: "active", header: "فعال", render: (row) => (row.active ? "بله" : "خیر") },
    ],
    fields: [
      { name: "name", label: "نام", required: true },
      { name: "active", label: "فعال", type: "checkbox", defaultValue: true },
    ],
    create: true,
    edit: true,
    remove: true,
    createPermission: "test.create",
    editPermission: "test.edit",
    deletePermission: "test.delete",
    ...overrides,
  };
}

function listCalls(calls: FetchCall[]) {
  return calls.filter((call) => call.method === "GET" && call.path.startsWith("/api/v1/test/items/?"));
}

function setupFetch(options: {
  permissions?: string[];
  listRows?: Row[];
  extra?: (call: FetchCall) => Response | Promise<Response> | undefined;
}) {
  const permissions = options.permissions ?? ALL_PERMISSIONS;
  const rows = options.listRows ?? [rowFixture];
  return installFetch(async (call) => {
    if (call.path === "/api/v1/users/me/") {
      return jsonResponse(makeMe(staffUser, permissions));
    }
    if (call.method === "GET" && call.path.startsWith("/api/v1/test/items/?")) {
      return jsonResponse(pageOf(rows));
    }
    if (call.method === "POST" && call.path === "/api/v1/test/items/") {
      return jsonResponse({ ...(call.body as Row), id: "i2" }, { status: 201 });
    }
    if (call.method === "PATCH" && call.path.startsWith("/api/v1/test/items/")) {
      return jsonResponse({ ...rowFixture, ...(call.body as Row) });
    }
    if (call.method === "DELETE" && call.path.startsWith("/api/v1/test/items/")) {
      return new Response(null, { status: 204 });
    }
    if (call.method === "GET" && call.path.startsWith("/api/v1/test/categories/")) {
      return jsonResponse([
        { id: "c1", code: "C1", name: "کارت" },
        { id: "c2", code: "C2", name: "تراکت" },
      ]);
    }
    const extra = options.extra?.(call);
    if (extra) return extra;
    if (call.method === "POST" && call.path.startsWith("/api/v1/test/items/")) {
      return jsonResponse({ ok: true });
    }
    return apiErrorResponse(404, "not_found", { message: `unexpected ${call.method} ${call.path}` });
  });
}

describe("ResourceManager list & permissions", () => {
  it("loads rows with auth, sends page and debounced search, and shows a detail link", async () => {
    seedSession(staffUser);
    const { calls } = setupFetch({ permissions: ALL_PERMISSIONS });

    renderWithProviders(
      <ResourceManager
        config={baseConfig({
          detailPath: (row) => `/console/test/${String(row.id)}`,
          detailLabel: "مشاهده",
        })}
      />,
    );

    expect(await screen.findByText("کارت ویزیت")).toBeInTheDocument();
    const first = listCalls(calls)[0];
    expect(first).toBeDefined();
    expect(first.headers.authorization).toBe("Bearer access-1");
    expect(new URL(first.url, "http://localhost").searchParams.get("page")).toBe("1");

    expect(screen.getByRole("link", { name: "مشاهده" })).toHaveAttribute("href", "/console/test/i1");

    fireEvent.change(screen.getByLabelText("جست‌وجو"), { target: { value: "ویزیت" } });

    await waitFor(
      () => {
        const matched = listCalls(calls).some(
          (call) => new URL(call.url, "http://localhost").searchParams.get("search") === "ویزیت",
        );
        expect(matched).toBe(true);
      },
      { timeout: 2500 },
    );
  });

  it("hides permission-gated controls when the staff account lacks permissions", async () => {
    seedSession(staffUser);

    const config = baseConfig({
      rowActions: [
        {
          label: "عملیات ویژه",
          permission: "test.action",
          run: async () => undefined,
        },
      ],
      detailPath: (row) => `/console/test/${String(row.id)}`,
    });
    const { calls } = installFetch(async (call) => {
      if (call.path === "/api/v1/users/me/") return jsonResponse(makeMe(staffUser, []));
      if (call.method === "GET" && call.path.startsWith("/api/v1/test/items/?")) {
        return jsonResponse(pageOf([rowFixture]));
      }
      return apiErrorResponse(404, "not_found");
    });

    renderWithProviders(<ResourceManager config={config} />);

    expect(await screen.findByText("کارت ویزیت")).toBeInTheDocument();
    await waitFor(() => expect(calls.some((call) => call.path === "/api/v1/users/me/")).toBe(true));

    expect(screen.queryByRole("button", { name: "افزودن" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "ویرایش" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "حذف" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "عملیات ویژه" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "مشاهده" })).toBeInTheDocument();
  });

  it("shows create, edit, remove and permitted row actions for authorized staff", async () => {
    seedSession(staffUser);
    setupFetch({ permissions: ALL_PERMISSIONS });

    renderWithProviders(
      <ResourceManager
        config={baseConfig({
          rowActions: [
            {
              label: "عملیات ویژه",
              permission: "test.action",
              visible: (row) => row.id === "i1",
              run: async () => undefined,
            },
            {
              label: "عملیات پنهان",
              permission: "test.action",
              visible: () => false,
              run: async () => undefined,
            },
          ],
        })}
      />,
    );

    expect(await screen.findByRole("button", { name: "عملیات ویژه" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "افزودن" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "ویرایش" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "حذف" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "عملیات پنهان" })).not.toBeInTheDocument();
  });
});

describe("ResourceManager create / edit / delete", () => {
  it("validates required fields and creates with request_id, transform and Idempotency-Key", async () => {
    const user = userEvent.setup();
    seedSession(staffUser);
    const { calls } = setupFetch({ permissions: ALL_PERMISSIONS });

    renderWithProviders(
      <ResourceManager
        config={baseConfig({
          transformCreate: (body) => ({ ...body, source: "webapp", name: String(body.name).trim() }),
        })}
      />,
    );

    await screen.findByText("کارت ویزیت");
    await user.click(screen.getByRole("button", { name: "افزودن" }));

    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "ثبت" }));
    expect(await within(dialog).findByText("نام الزامی است.")).toBeInTheDocument();
    expect(calls.some((call) => call.method === "POST" && call.path === "/api/v1/test/items/")).toBe(false);

    await user.type(within(dialog).getByLabelText(/^نام/), "  بروشور رنگی  ");
    await user.click(within(dialog).getByRole("button", { name: "ثبت" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const post = calls.find((call) => call.method === "POST" && call.path === "/api/v1/test/items/");
    expect(post).toBeDefined();
    expect(post!.headers["idempotency-key"]).toMatch(/^[0-9a-f-]{36}$/);
    expect(post!.body).toMatchObject({
      name: "بروشور رنگی",
      active: true,
      source: "webapp",
    });
    expect((post!.body as Row).request_id).toMatch(/^[0-9a-f-]{36}$/);

    expect(await screen.findByText("با موفقیت ثبت شد.")).toBeInTheDocument();
    await waitFor(() => expect(listCalls(calls).length).toBeGreaterThanOrEqual(2));
  });

  it("omits request_id when withRequestId is false but still sends the Idempotency-Key header", async () => {
    const user = userEvent.setup();
    seedSession(staffUser);
    const { calls } = setupFetch({ permissions: ALL_PERMISSIONS });

    renderWithProviders(
      <ResourceManager
        config={baseConfig({
          withRequestId: false,
          fields: [{ name: "name", label: "نام", required: true }],
        })}
      />,
    );

    await screen.findByText("کارت ویزیت");
    await user.click(screen.getByRole("button", { name: "افزودن" }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText(/^نام/), "فولدر");
    await user.click(within(dialog).getByRole("button", { name: "ثبت" }));

    await waitFor(() => expect(calls.some((call) => call.method === "POST")).toBe(true));
    const post = calls.find((call) => call.method === "POST")!;
    expect(post.body).toEqual({ name: "فولدر" });
    expect(post.headers["idempotency-key"]).toBeTruthy();
  });

  it("loads dynamic select options with dot paths and joined labels", async () => {
    const user = userEvent.setup();
    seedSession(staffUser);
    const { calls } = setupFetch({ permissions: ALL_PERMISSIONS });

    renderWithProviders(
      <ResourceManager
        config={baseConfig({
          fields: [
            {
              name: "category",
              label: "دسته‌بندی",
              type: "select",
              required: true,
              optionsFrom: {
                path: "/test/categories/",
                valueKey: "id",
                labelKeys: ["code", "name"],
              },
            },
          ],
        })}
      />,
    );

    await screen.findByText("کارت ویزیت");
    await user.click(screen.getByRole("button", { name: "افزودن" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByRole("option", { name: "C1 کارت" })).toBeInTheDocument();
    expect(within(dialog).getByRole("option", { name: "C2 تراکت" })).toBeInTheDocument();
    expect(calls.some((call) => call.path.startsWith("/api/v1/test/categories/"))).toBe(true);

    await user.selectOptions(within(dialog).getByLabelText(/^دسته‌بندی/), "c2");
    await user.click(within(dialog).getByRole("button", { name: "ثبت" }));
    await waitFor(() => expect(calls.some((call) => call.method === "POST")).toBe(true));
    expect(calls.find((call) => call.method === "POST")!.body).toMatchObject({ category: "c2" });
  });

  it("clears edited optional fields and formats datetime-local values", async () => {
    const user = userEvent.setup();
    seedSession(staffUser);
    const row: Row = {
      id: "i1",
      name: "کارت ویزیت",
      note: "یادداشت قبلی",
      count: 3,
      due_at: new Date(2026, 4, 17, 14, 35, 0, 0).toISOString(),
    };
    const { calls } = setupFetch({ permissions: ALL_PERMISSIONS, listRows: [row] });

    renderWithProviders(
      <ResourceManager
        config={baseConfig({
          columns: [{ key: "name", header: "نام", render: (r) => String(r.name) }],
          fields: [
            { name: "name", label: "نام", required: true },
            { name: "note", label: "یادداشت" },
            { name: "count", label: "تعداد", type: "number" },
            { name: "due_at", label: "موعد", type: "datetime" },
          ],
        })}
      />,
    );

    await screen.findByText("کارت ویزیت");
    await user.click(screen.getByRole("button", { name: "ویرایش" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText(/^موعد/)).toHaveValue("2026-05-17T14:35");

    await user.clear(within(dialog).getByLabelText(/^یادداشت/));
    await user.clear(within(dialog).getByLabelText(/^تعداد/));
    await user.clear(within(dialog).getByLabelText(/^موعد/));
    await user.click(within(dialog).getByRole("button", { name: "ذخیره تغییرات" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const patch = calls.find((call) => call.method === "PATCH");
    expect(patch?.path).toBe("/api/v1/test/items/i1/");
    expect(patch?.body).toMatchObject({ name: "کارت ویزیت", note: "", count: null, due_at: null });
    expect((patch?.body as Row).request_id).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("edits a row with PATCH and deletes after confirmation", async () => {
    const user = userEvent.setup();
    seedSession(staffUser);
    const { calls } = setupFetch({ permissions: ALL_PERMISSIONS });

    renderWithProviders(<ResourceManager config={baseConfig()} />);
    await screen.findByText("کارت ویزیت");

    await user.click(screen.getByRole("button", { name: "ویرایش" }));
    let dialog = await screen.findByRole("dialog");
    const nameInput = within(dialog).getByLabelText(/^نام/);
    expect(nameInput).toHaveValue("کارت ویزیت");
    await user.clear(nameInput);
    await user.type(nameInput, "کارت ویزیت لمینت");
    await user.click(within(dialog).getByRole("button", { name: "ذخیره تغییرات" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const patch = calls.find((call) => call.method === "PATCH");
    expect(patch?.path).toBe("/api/v1/test/items/i1/");
    expect(patch?.headers["idempotency-key"]).toBeTruthy();
    expect(patch?.body).toMatchObject({ name: "کارت ویزیت لمینت", active: true });
    expect((patch?.body as Row).request_id).toMatch(/^[0-9a-f-]{36}$/);

    await user.click(screen.getByRole("button", { name: "حذف" }));
    dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("حذف رکورد")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "حذف" }));

    await waitFor(() => expect(calls.some((call) => call.method === "DELETE")).toBe(true));
    expect(calls.find((call) => call.method === "DELETE")?.path).toBe("/api/v1/test/items/i1/");
    expect(await screen.findByText("رکورد حذف شد.")).toBeInTheDocument();
  });
});

describe("ResourceManager row actions", () => {
  it("submits a multi-field form action with typed values, request_id and success refresh", async () => {
    const user = userEvent.setup();
    seedSession(staffUser);
    const submitSpy = vi.fn(async () => ({ ok: true }));
    const { calls } = setupFetch({ permissions: ALL_PERMISSIONS });

    const action: ResourceAction<Row> = {
      label: "ثبت پرداخت",
      successMessage: "پرداخت دستی ثبت شد.",
      run: async () => undefined,
      form: {
        title: "ثبت پرداخت دستی",
        fields: [
          { name: "amount_toman", label: "مبلغ (تومان)", type: "number", required: true },
          { name: "note", label: "توضیح" },
        ],
        submitLabel: "تایید پرداخت",
        submit: submitSpy,
      },
    };

    renderWithProviders(<ResourceManager config={baseConfig({ rowActions: [action] })} />);

    await screen.findByText("کارت ویزیت");
    await user.click(screen.getByRole("button", { name: "ثبت پرداخت" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("ثبت پرداخت دستی")).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText(/^مبلغ/), "12000");
    await user.type(within(dialog).getByLabelText(/^توضیح/), "پرداخت نقدی");
    await user.click(within(dialog).getByRole("button", { name: "تایید پرداخت" }));

    await waitFor(() => expect(submitSpy).toHaveBeenCalledTimes(1));
    const [row, body, values] = submitSpy.mock.calls[0] as unknown as [
      Row,
      Record<string, unknown>,
      Record<string, string | boolean>,
    ];
    expect(row).toMatchObject({ id: "i1", name: "کارت ویزیت" });
    expect(body).toMatchObject({ amount_toman: 12000, note: "پرداخت نقدی" });
    expect(body.request_id).toMatch(/^[0-9a-f-]{36}$/);
    expect(values).toMatchObject({ amount_toman: "12000", note: "پرداخت نقدی" });

    expect(await screen.findByText("پرداخت دستی ثبت شد.")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(listCalls(calls).length).toBeGreaterThanOrEqual(2));
  });

  it("keeps the form action open and displays server field errors", async () => {
    const user = userEvent.setup();
    seedSession(staffUser);
    const submitSpy = vi.fn(async () => {
      throw new ApiError({
        status: 400,
        code: "validation_error",
        message: "validation failed",
        details: {
          fields: { note: ["توضیح پرداخت الزامی است."] },
        },
        requestId: "req-action-1",
      });
    });
    setupFetch({ permissions: ALL_PERMISSIONS });

    const action: ResourceAction<Row> = {
      label: "ثبت یادداشت",
      run: async () => undefined,
      form: {
        title: "یادداشت مالی",
        withRequestId: false,
        fields: [{ name: "note", label: "توضیح" }],
        submitLabel: "ذخیره یادداشت",
        submit: submitSpy,
      },
    };

    renderWithProviders(<ResourceManager config={baseConfig({ rowActions: [action] })} />);

    await screen.findByText("کارت ویزیت");
    await user.click(screen.getByRole("button", { name: "ثبت یادداشت" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "ذخیره یادداشت" }));

    expect(await within(dialog).findByText("توضیح پرداخت الزامی است.")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    const [, body] = submitSpy.mock.calls[0] as unknown as [Row, Record<string, unknown>];
    expect(body).not.toHaveProperty("request_id");
    expect(body).toEqual({});
  });

  it("runs onSelect handlers locally and confirm-with-reason actions with the reason", async () => {
    const user = userEvent.setup();
    seedSession(staffUser);
    const onSelectSpy = vi.fn();
    const runSpy = vi.fn(async () => ({ ok: true }));
    const ignoredRun = vi.fn(async () => undefined);
    const { calls } = setupFetch({ permissions: ALL_PERMISSIONS });

    const actions: ResourceAction<Row>[] = [
      {
        label: "باز کردن جزئیات",
        onSelect: onSelectSpy,
        run: ignoredRun,
      },
      {
        label: "لغو سفارش",
        confirm: {
          title: "لغو سفارش",
          message: "لغو سفارش قابل بازگشت نیست.",
          confirmLabel: "ثبت لغو",
          danger: true,
          withReason: true,
          reasonLabel: "دلیل لغو",
        },
        run: runSpy,
        successMessage: "سفارش لغو شد.",
      },
    ];

    renderWithProviders(<ResourceManager config={baseConfig({ rowActions: actions })} />);

    await screen.findByText("کارت ویزیت");
    await user.click(screen.getByRole("button", { name: "باز کردن جزئیات" }));
    expect(onSelectSpy).toHaveBeenCalledWith(rowFixture);
    expect(ignoredRun).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "لغو سفارش" }));
    let dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("لغو سفارش قابل بازگشت نیست.")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "ثبت لغو" }));
    expect(await within(dialog).findByText("دلیل لغو را وارد کنید.")).toBeInTheDocument();
    expect(runSpy).not.toHaveBeenCalled();

    await user.type(within(dialog).getByLabelText(/^دلیل لغو/), "درخواست مشتری");
    await user.click(within(dialog).getByRole("button", { name: "ثبت لغو" }));

    await waitFor(() => expect(runSpy).toHaveBeenCalledWith(rowFixture, { reason: "درخواست مشتری" }));
    expect(await screen.findByText("سفارش لغو شد.")).toBeInTheDocument();
    await waitFor(() => expect(listCalls(calls).length).toBeGreaterThanOrEqual(2));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("executes simple confirm actions and reports thrown API errors as toast", async () => {
    const user = userEvent.setup();
    seedSession(staffUser);
    const okSpy = vi.fn(async () => ({ ok: true }));
    const failSpy = vi.fn(async () => {
      throw new ApiError({
        status: 409,
        code: "state_conflict",
        message: "conflict",
      });
    });
    setupFetch({ permissions: ALL_PERMISSIONS });

    const actions: ResourceAction<Row>[] = [
      {
        label: "تایید سریع",
        confirm: { title: "تایید", message: "آیا مطمئن هستید؟", confirmLabel: "بله، تایید" },
        run: okSpy,
      },
      {
        label: "عملیات ناموفق",
        run: failSpy,
      },
    ];

    renderWithProviders(<ResourceManager config={baseConfig({ rowActions: actions })} />);

    await screen.findByText("کارت ویزیت");

    await user.click(screen.getByRole("button", { name: "تایید سریع" }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "بله، تایید" }));
    await waitFor(() => expect(okSpy).toHaveBeenCalledWith(rowFixture, { reason: undefined }));

    await user.click(screen.getByRole("button", { name: "عملیات ناموفق" }));
    await waitFor(() => expect(failSpy).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("وضعیت فعلی اجازه این عملیات را نمی‌دهد؛ صفحه را تازه کنید.")).toBeInTheDocument();
  });
});
