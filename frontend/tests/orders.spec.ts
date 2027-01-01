import { expect, test, type Page } from "@playwright/test";

async function orderPage(page: Page, permissions?: string[], own = false) {
  const staff = !!permissions;
  const path = staff ? "orders/admin/o1" : "orders/o1";
  const request = {
    id: "r1",
    order_id: "o1",
    order_status: "cancellation_requested",
    status: "pending",
    reason: "تغییر طرح",
    ...(staff && {
      requester_id: own ? "me" : "other",
      initiated_by_staff: own,
    }),
  };
  await page.route("**/api/users/me", (route) =>
    route.fulfill({
      json: {
        id: "me",
        is_staff: staff,
        is_active: true,
        permissions: permissions ?? [],
      },
    }),
  );
  await page.route(`**/api/${path}`, (route) =>
    route.fulfill({
      json: {
        id: "o1",
        status: request.order_status,
        cancellation_requests: [request],
      },
    }),
  );
  await page.goto(`/${staff ? "admin" : "account"}?view=${path}/`);
  const card = page
    .locator("article")
    .filter({ has: page.getByRole("heading", { name: "درخواست‌های لغو" }) });
  await expect(card).toContainText(request.reason);
  return { card, request };
}

test("customer withdrawal retries the same intent and refreshes order state", async ({
  page,
}) => {
  const { card, request } = await orderPage(page);
  const url = "**/api/orders/o1/cancellation-requests/r1/withdraw";
  const keys: string[] = [];
  await page.route(url, async (route) => {
    const req = route.request();
    const key = req.headers()["idempotency-key"];
    expect(req.method()).toBe("POST");
    expect(key).toBeTruthy();
    expect(req.postDataJSON()).toEqual({
      reason: "ادامه چاپ",
      request_id: key,
    });
    keys.push(key);
    if (keys.length === 1)
      return route.fulfill({
        status: 502,
        body: "{",
        contentType: "application/json",
      });
    request.status = "withdrawn";
    request.order_status = "awaiting_payment";
    await route.fulfill({ json: request });
  });
  const withdraw = card.getByRole("button", { name: "پس گرفتن" });
  await withdraw.click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("دلیل").fill("ادامه چاپ");
  const submit = dialog.getByRole("button", { name: "تأیید و ثبت" });
  await submit.click();
  await expect(dialog.getByRole("alert")).toContainText("پاسخ سرویس");
  await submit.click();
  await expect(withdraw).toHaveCount(0);
  expect(keys).toEqual([keys[0], keys[0]]);
});

for (const role of ["viewer", "reviewer", "requester"]) {
  test(`staff cancellation controls: ${role}`, async ({ page }) => {
    const permissions = ["orders.view_order"];
    if (role !== "viewer")
      permissions.push(
        "orders.review_order_cancellation",
        "orders.request_order_cancellation",
      );
    const { card } = await orderPage(page, permissions, role === "requester");
    for (const name of ["تأیید", "رد", "پس گرفتن"]) {
      const visible =
        name === "پس گرفتن" ? role === "requester" : role === "reviewer";
      await expect(card.getByRole("button", { name, exact: true })).toHaveCount(
        visible ? 1 : 0,
      );
    }
  });
}
