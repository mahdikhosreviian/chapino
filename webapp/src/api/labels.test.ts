import { describe, expect, it } from "vitest";
import {
  NOTIFICATION_EVENT_LABELS,
  REPORT_TITLES_FA,
  STATUS_MAPS,
  faCount,
  formatBytes,
  formatIsoDate,
  fullName,
  infoFor,
  isEmailLike,
  normalizeToLatinDigits,
  optionsFor,
  orderStatusOptions,
  parseDate,
  shortId,
  toFaDigits,
  toman,
  truncate,
} from "./labels";

describe("Persian formatting helpers", () => {
  it("converts digits between Latin and Persian forms", () => {
    expect(toFaDigits(1405)).toBe("۱۴۰۵");
    expect(toFaDigits("ORD-1024")).toBe("ORD-۱۰۲۴");
    expect(normalizeToLatinDigits("۰۹۱۲۳۴۵۶۷۸۹")).toBe("09123456789");
    expect(normalizeToLatinDigits("٠١٢٣")).toBe("0123");
    expect(normalizeToLatinDigits("Order-12")).toBe("Order-12");
  });

  it("formats money with Toman and handles missing values", () => {
    expect(toman(null)).toBe("—");
    expect(toman(undefined)).toBe("—");
    const formatted = toman(125000);
    expect(formatted).toContain("تومان");
    expect(formatted).toMatch(/[۰-۹]/);
    expect(faCount(null)).toBe("—");
    expect(faCount(0)).toMatch(/[۰-۹]/);
  });

  it("formats byte sizes and truncates text", () => {
    expect(formatBytes(null)).toBe("—");
    expect(formatBytes(512)).toContain("بایت");
    expect(formatBytes(2048)).toContain("کیلوبایت");
    expect(formatBytes(3 * 1024 * 1024)).toContain("مگابایت");
    expect(shortId("abcdefghijklmnop", 4)).toBe("abcd…");
    expect(shortId("abc", 4)).toBe("abc");
    expect(shortId(null)).toBe("—");
    expect(truncate("abcdefghij", 5)).toBe("abcd…");
    expect(truncate("abc", 5)).toBe("abc");
  });

  it("handles dates, names and emails", () => {
    expect(parseDate("not-a-date")).toBeNull();
    expect(parseDate(null)).toBeNull();
    expect(parseDate("2026-01-02T03:04:05Z")).toBeInstanceOf(Date);
    expect(formatIsoDate(new Date(2026, 0, 2))).toBe("2026-01-02");
    expect(fullName({ first_name: "سارا", last_name: "محمدی", username: "sara" })).toBe("سارا محمدی");
    expect(fullName({ username: "sara" })).toBe("sara");
    expect(fullName(null)).toBe("—");
    expect(isEmailLike("user@example.com")).toBe(true);
    expect(isEmailLike("invalid")).toBe(false);
  });
});

describe("status and report label maps", () => {
  it("resolves known statuses, unknown values and empty values", () => {
    expect(infoFor("order", "paid")).toEqual({ label: "پرداخت‌شده", tone: "success" });
    expect(infoFor("order", "some_new_status")).toEqual({ label: "some_new_status", tone: "neutral" });
    expect(infoFor("order", null)).toEqual({ label: "—", tone: "neutral" });
    expect(infoFor("missing_kind", "paid")).toEqual({ label: "paid", tone: "neutral" });
  });

  it("produces select options from status maps", () => {
    const options = optionsFor("order");
    expect(options.some((option) => option.value === "paid" && option.label === "پرداخت‌شده")).toBe(true);
    expect(orderStatusOptions()).toEqual(optionsFor("order"));
    expect(optionsFor("does_not_exist")).toEqual([]);
  });

  it("covers key backend status vocabularies", () => {
    for (const kind of [
      "order",
      "quote",
      "quote_request",
      "ticket",
      "job",
      "stage",
      "shipment",
      "export",
      "inspection",
      "purchase_order",
      "reservation",
      "stock_count",
      "machine_status",
      "approval",
      "moderation_status",
      "delivery_status",
      "provider_kind",
      "credit_direction",
      "outsourcing",
    ]) {
      expect(STATUS_MAPS[kind]).toBeDefined();
      expect(Object.keys(STATUS_MAPS[kind]).length).toBeGreaterThan(0);
    }
    expect(NOTIFICATION_EVENT_LABELS.shipment_dispatched).toBe("ارسال مرسوله");
    expect(Object.keys(NOTIFICATION_EVENT_LABELS)).toHaveLength(13);
    expect(REPORT_TITLES_FA.sales_daily).toBe("فروش و وصول روزانه");
  });
});
