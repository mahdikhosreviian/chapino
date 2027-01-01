import { normalizeToLatinDigits } from "../api/labels";
import type { FormField } from "./ResourceManager";

export type FormInputValues = Record<string, string | boolean>;

function pad2(value: number): string {
  return String(value).padStart(2, "0");
}

/** Convert a backend ISO datetime into the local `YYYY-MM-DDTHH:mm` shape accepted by datetime-local inputs. */
export function toDatetimeLocalInput(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (value instanceof Date) {
    if (Number.isNaN(value.getTime())) return "";
    return `${value.getFullYear()}-${pad2(value.getMonth() + 1)}-${pad2(value.getDate())}T${pad2(value.getHours())}:${pad2(value.getMinutes())}`;
  }
  if (typeof value !== "string") return String(value);
  const raw = value.trim();
  if (!raw) return "";
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(?:\.\d+)?)?$/.test(raw)) {
    return raw.slice(0, 16);
  }
  if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) return `${raw}T00:00`;
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  return `${parsed.getFullYear()}-${pad2(parsed.getMonth() + 1)}-${pad2(parsed.getDate())}T${pad2(parsed.getHours())}:${pad2(parsed.getMinutes())}`;
}

/** Convert a datetime-local value into an ISO-8601 UTC string; returns null when the value is invalid. */
export function fromDatetimeLocalInput(value: string): string | null {
  const raw = value.trim();
  if (!raw) return null;
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(raw)) return null;
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toISOString();
}

export function fieldToInputValue(field: FormField, value: unknown): string | boolean {
  if (field.type === "checkbox") return Boolean(value);
  if (value === null || value === undefined) return "";
  if (field.type === "json") {
    if (typeof value === "string") return value;
    return JSON.stringify(value, null, 2);
  }
  if (field.type === "datetime") return toDatetimeLocalInput(value);
  return String(value);
}

export function initialFormValues(
  fields: FormField[],
  record: Record<string, unknown> | null | undefined,
  fallbackToDefaults = false,
): FormInputValues {
  const out: FormInputValues = {};
  fields.forEach((field) => {
    let raw: unknown;
    if (record && record[field.name] !== undefined) raw = record[field.name];
    else if (!record || fallbackToDefaults) raw = field.defaultValue;
    out[field.name] = fieldToInputValue(field, raw);
  });
  return out;
}

function wasInitiallyFilled(value: string | boolean | undefined): boolean {
  if (typeof value === "boolean") return value;
  return typeof value === "string" && value.trim() !== "";
}

function clearedFieldValue(field: FormField, initialValue: string | boolean | undefined): unknown {
  switch (field.type) {
    case "number":
    case "date":
    case "datetime":
    case "select":
      return null;
    case "json": {
      if (typeof initialValue === "string" && initialValue.trim()) {
        try {
          const parsed: unknown = JSON.parse(initialValue);
          if (Array.isArray(parsed)) return [];
          if (parsed && typeof parsed === "object") return {};
        } catch {
          /* fall through to null */
        }
      }
      return null;
    }
    default:
      return "";
  }
}

export function parseFormFields(
  fields: FormField[],
  values: FormInputValues,
  options: { initial?: FormInputValues | null; allowClear?: boolean } = {},
): { body: Record<string, unknown>; errors: Record<string, string> } {
  const { initial = null, allowClear = false } = options;
  const body: Record<string, unknown> = {};
  const errors: Record<string, string> = {};

  fields.forEach((field) => {
    const raw = values[field.name];
    if (field.type === "checkbox") {
      body[field.name] = Boolean(raw);
      return;
    }
    const text = typeof raw === "string" ? raw.trim() : "";
    if (!text) {
      if (field.required) {
        errors[field.name] = `${field.label} الزامی است.`;
        return;
      }
      if (allowClear && initial && wasInitiallyFilled(initial[field.name])) {
        body[field.name] = clearedFieldValue(field, initial[field.name]);
      }
      return;
    }
    if (field.type === "number") {
      const normalized = normalizeToLatinDigits(text).replace(/,/g, "");
      const num = Number(normalized);
      if (!Number.isFinite(num)) {
        errors[field.name] = `${field.label} باید عدد باشد.`;
        return;
      }
      body[field.name] = field.integer ? Math.trunc(num) : num;
      return;
    }
    if (field.type === "datetime") {
      const iso = fromDatetimeLocalInput(text);
      if (!iso) {
        errors[field.name] = `${field.label} باید تاریخ و زمان معتبر باشد.`;
        return;
      }
      body[field.name] = iso;
      return;
    }
    if (field.type === "json") {
      try {
        body[field.name] = JSON.parse(text);
      } catch {
        errors[field.name] = `${field.label} باید JSON معتبر باشد.`;
      }
      return;
    }
    body[field.name] = text;
  });

  return { body, errors };
}
