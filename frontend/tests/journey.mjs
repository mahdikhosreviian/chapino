import { chromium, expect } from "@playwright/test";
import { createInterface } from "node:readline";
import { readFile } from "node:fs/promises";
const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
const base = "http://localhost:3105";
async function journey() {
  const fixture = JSON.parse((await lines.next()).value);
  const browser = await chromium.launch({ channel: "msedge" });
  try {
    const customer = await browser.newPage(),
      staff = await browser.newPage();
    for (const p of [customer, staff]) {
      p.setDefaultTimeout(12500);
      p.on("response", (r) => {
        if (r.status() >= 400 && r.url().includes("/api/"))
          console.log(r.status(), new URL(r.url()).pathname);
      });
      p.on("pageerror", (e) => console.log(e.name));
    }
    async function login(p, admin) {
      await p.goto(
        base + "/login" + (admin ? "?staff=1" : "?product=" + fixture.product),
      );
      if (admin) {
        await p.locator("[name=username]").fill(fixture.user);
        await p.locator("[name=password]").fill(fixture.password);
      } else await p.locator("[name=phone]").fill(fixture.phone);
      await p.locator("form button").last().click();
      await p.locator("[name=code]").waitFor();
      await p.locator("[name=code]").fill((await lines.next()).value);
      await p.locator("form button").last().click();
      await p.waitForURL(
        base + (admin ? "/admin" : "/catalog/" + fixture.product),
      );
      if (admin) {
        await p.locator("aside").waitFor();
        await expect(p.locator("aside")).not.toContainText("امور مالی");
      } else await p.locator("form button:enabled").waitFor();
      console.log(
        admin ? "staff OTP and permission menu OK" : "customer OTP OK",
      );
    }
    async function action(p, name, endpoint, fill) {
      await p.getByRole("button", { name, exact: true }).click();
      const dialog = p.locator("dialog[open]");
      if (fill) await fill(dialog);
      const r = p.waitForResponse(
        (r) => r.url().endsWith(endpoint) && r.request().method() === "POST",
      );
      await dialog.locator("form button").last().click();
      const res = await r;
      expect(res.ok()).toBeTruthy();
      await dialog.waitFor({ state: "hidden" });
      return res.json();
    }
    await login(customer, false);
    await login(staff, true);
    await customer.goto(base + "/catalog/" + fixture.unavailable);
    await expect(customer.locator("form button")).toBeDisabled();
    await customer.goto(base + "/catalog/" + fixture.product);
    await customer.locator("[name=finish]").selectOption("matte");
    await customer.locator("form button").click();
    await customer.waitForURL(/account\?view=pricing/);
    console.log("configured quote request OK");
    await staff.goto(base + "/admin?view=pricing/admin/quote-requests/");
    await staff.locator("tbody a").first().click();
    const quote = await action(staff, "صدور پیش‌فاکتور", "/issue");
    console.log("staff issue OK");
    await customer.goto(
      base + "/account?view=pricing/quotes/" + quote.id + "/",
    );
    await action(customer, "پذیرش پیش‌فاکتور", "/accept");
    await customer
      .getByRole("button", { name: "ثبت سفارش از پیش‌فاکتور" })
      .waitFor();
    console.log("customer acceptance OK");
    if (process.argv.includes("--pricing-only")) {
      await customer.getByRole("button", { name: "خروج" }).click();
      await customer.waitForURL(base + "/");
      console.log("logout OK; pricing-only suite complete");
      return;
    }
    const order = await action(
      customer,
      "ثبت سفارش از پیش‌فاکتور",
      "/from-quote",
    );
    expect(order.grand_total_toman).toBe(quote.grand_total_toman);
    console.log("accept and convert OK");
    const sample = (n) =>
      Buffer.concat([
        Buffer.from("%PDF-1.4\n"),
        Buffer.alloc(1050000, 32),
        Buffer.from(`\n%${n}\n%%EOF`),
      ]);
    const upload = async (n) => {
      await customer.locator("input[type=file]").setInputFiles({
        name: `sample${n}.pdf`,
        mimeType: "application/pdf",
        buffer: sample(n),
      });
      await customer.getByText("شروع یا ادامه بارگذاری").click();
      await customer.getByText(/فایل ثبت شد/).waitFor();
    };
    await upload(1);
    await customer.goto(base + "/account?view=files/?order=" + order.id);
    await customer.locator("tbody a").first().click();
    await action(customer, "تأیید این نسخه", "/file-approvals", (d) =>
      d.locator("textarea").fill("QA approval of the first version only"),
    );
    await customer.getByText("تأیید ثبت شده برای همین نسخه").waitFor();
    console.log("chunk upload and exact approval OK");
    const download = customer.waitForEvent("download");
    await customer
      .getByRole("button", { name: "دریافت فایل", exact: true })
      .click();
    const saved = await download;
    expect(saved.suggestedFilename()).toBe("sample1.pdf");
    expect((await readFile(await saved.path())).equals(sample(1))).toBe(true);
    console.log("private download matches uploaded bytes OK");
    await upload(2);
    await customer.getByText("نسخه ۲ · جاری").waitFor();
    await expect(
      customer.getByText("تأیید ثبت شده برای همین نسخه"),
    ).toHaveCount(0);
    console.log("replacement invalidates approval OK");
    await customer.goto(base + "/account?view=orders/" + order.id + "/");
    const requestCancellation = (reason) =>
      action(customer, "درخواست‌های لغو", "/cancellation-requests", (d) =>
        d.locator('[name="reason"]').fill(reason),
      );
    const first = await requestCancellation("QA withdrawal");
    const withdrawn = await action(customer, "پس گرفتن", "/withdraw");
    expect(withdrawn.id).toBe(first.id);
    expect(withdrawn.status).toBe("withdrawn");
    expect(withdrawn.order_status).toBe(order.status);
    const second = await requestCancellation("QA review");
    await staff.goto(base + "/admin?view=orders/admin/" + order.id + "/");
    const approved = await action(staff, "تأیید", "/approve", (d) =>
      d.locator('[name="decision_reason"]').fill("QA approval"),
    );
    expect(approved.id).toBe(second.id);
    expect(approved.order_status).toBe("cancelled");
    await customer.reload();
    await expect(
      customer
        .locator(".workspaceBody .badge")
        .filter({ hasText: "لغو شده" })
        .first(),
    ).toBeVisible();
    await expect(
      customer.getByRole("button", { name: "پس گرفتن" }),
    ).toHaveCount(0);
    console.log("customer withdrawal, staff approval and cancelled state OK");
    await customer.getByRole("button", { name: "خروج" }).click();
    await customer.waitForURL(base + "/");
    console.log("logout OK");
  } finally {
    await browser.close();
  }
}
journey()
  .then(() => process.exit(0))
  .catch((e) => {
    console.error(
      e.stack
        .split("\n")
        .filter((line) => !line.includes("fill("))
        .slice(0, 9)
        .join("\n"),
    );
    process.exit(1);
  });
