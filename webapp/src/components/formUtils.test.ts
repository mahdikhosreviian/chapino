import { describe, expect, it } from "vitest";
import {
  fieldToInputValue,
  fromDatetimeLocalInput,
  initialFormValues,
  parseFormFields,
  toDatetimeLocalInput,
} from "./formUtils";
import type { FormField } from "./ResourceManager";

describe("datetime-local conversion", () => {
  it("formats backend ISO values into local datetime-local input values", () => {
    const local = new Date(2026, 4, 17, 14, 35, 0, 0);
    expect(toDatetimeLocalInput(local.toISOString())).toBe("2026-05-17T14:35");
    expect(toDatetimeLocalInput("2026-05-17T14:35:00")).toBe("2026-05-17T14:35");
    expect(toDatetimeLocalInput("2026-05-17")).toBe("2026-05-17T00:00");
    expect(toDatetimeLocalInput("")).toBe("");
    expect(toDatetimeLocalInput(null)).toBe("");
  });

  it("converts datetime-local values into ISO strings and rejects invalid input", () => {
    const local = new Date(2026, 4, 17, 14, 35, 0, 0);
    expect(fromDatetimeLocalInput("2026-05-17T14:35")).toBe(local.toISOString());
    expect(fromDatetimeLocalInput("")).toBeNull();
    expect(fromDatetimeLocalInput("not-a-date")).toBeNull();
  });

  it("builds initial input values for json, checkbox and datetime fields", () => {
    const fields: FormField[] = [
      { name: "title", label: "عنوان" },
      { name: "options", label: "گزینه‌ها", type: "json" },
      { name: "active", label: "فعال", type: "checkbox" },
      { name: "starts_at", label: "شروع", type: "datetime" },
      { name: "state", label: "وضعیت", type: "select", defaultValue: "draft" },
    ];
    const values = initialFormValues(
      fields,
      {
        title: "نمونه",
        options: [{ id: 1 }],
        active: 1,
        starts_at: new Date(2026, 0, 2, 3, 4, 0, 0).toISOString(),
      },
      true,
    );
    expect(values.title).toBe("نمونه");
    expect(values.options).toBe(JSON.stringify([{ id: 1 }], null, 2));
    expect(values.active).toBe(true);
    expect(values.starts_at).toBe("2026-01-02T03:04");
    expect(values.state).toBe("draft");
    expect(fieldToInputValue({ name: "starts_at", label: "شروع", type: "datetime" }, "2026-01-02T03:04:05Z")).toMatch(
      /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/,
    );
  });
});

describe("parseFormFields clearing semantics", () => {
  const fields: FormField[] = [
    { name: "title", label: "عنوان", required: true },
    { name: "amount", label: "مبلغ", type: "number" },
    { name: "category", label: "دسته", type: "select" },
    { name: "due_on", label: "تاریخ", type: "date" },
    { name: "starts_at", label: "شروع", type: "datetime" },
    { name: "tags", label: "برچسب‌ها", type: "json" },
    { name: "rules", label: "قواعد", type: "json" },
    { name: "active", label: "فعال", type: "checkbox" },
    { name: "optional_empty", label: "خالی" },
  ];
  const initial = {
    title: "کارت",
    amount: "12000",
    category: "c1",
    due_on: "2026-01-01",
    starts_at: "2026-01-01T10:00",
    tags: "[]",
    rules: "{}",
    active: true,
    optional_empty: "",
  };
  const cleared = {
    title: "کارت",
    amount: "",
    category: "",
    due_on: "",
    starts_at: "",
    tags: "",
    rules: "",
    active: false,
    optional_empty: "",
  };

  it("sends explicit clear values for initially filled optional fields on edit", () => {
    const { body, errors } = parseFormFields(fields, cleared, { initial, allowClear: true });
    expect(errors).toEqual({});
    expect(body).toEqual({
      title: "کارت",
      amount: null,
      category: null,
      due_on: null,
      starts_at: null,
      tags: [],
      rules: {},
      active: false,
    });
    expect("optional_empty" in body).toBe(false);
  });

  it("omits empty optional fields when clearing is not allowed", () => {
    const { body, errors } = parseFormFields(
      fields,
      { ...cleared, title: "" },
      { initial, allowClear: false },
    );
    expect(errors).toMatchObject({
      title: "عنوان الزامی است.",
    });
    expect(body).toEqual({ active: false });
  });

  it("parses typed values and validates numbers, JSON and datetimes", () => {
    const valid = parseFormFields(fields, {
      title: "  بروشور  ",
      amount: "۱۲,۰۰۰",
      category: "c1",
      due_on: "2026-02-03",
      starts_at: "2026-02-03T04:05",
      tags: '["a"]',
      rules: '{"x":1}',
      active: true,
      optional_empty: "",
    });
    expect(valid.errors).toEqual({});
    expect(valid.body).toMatchObject({
      title: "بروشور",
      amount: 12000,
      category: "c1",
      due_on: "2026-02-03",
      tags: ["a"],
      rules: { x: 1 },
      active: true,
    });
    expect(typeof valid.body.starts_at).toBe("string");
    expect(valid.body.starts_at).toBe(new Date(2026, 1, 3, 4, 5).toISOString());

    const invalid = parseFormFields(fields, {
      title: "",
      amount: "abc",
      starts_at: "not-a-date",
      tags: "{invalid",
      rules: "{}",
      active: false,
    });
    expect(invalid.errors).toMatchObject({
      title: "عنوان الزامی است.",
      amount: "مبلغ باید عدد باشد.",
      starts_at: "شروع باید تاریخ و زمان معتبر باشد.",
      tags: "برچسب‌ها باید JSON معتبر باشد.",
    });
  });
});
