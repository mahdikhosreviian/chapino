import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { normalizeToLatinDigits, toFaDigits } from "../../api/labels";
import { Badge } from "../../components/ui";
import type { FormField, FieldOption } from "../../components/ResourceManager";

/** Read a numeric-ish form value as a normalized Latin decimal string (safe for DRF DecimalField). */
export function latinNum(values: Record<string, unknown>, key: string): string | undefined {
  const raw = values[key];
  if (raw === null || raw === undefined) return undefined;
  const text = normalizeToLatinDigits(String(raw)).replace(/,/g, "").trim();
  return text === "" ? undefined : text;
}

export type Row = Record<string, unknown>;

export function str(row: Row, key: string, fallback = "—"): string {
  const value = row[key];
  if (value === null || value === undefined || value === "") return fallback;
  return String(value);
}

export function idLink(id: unknown, to: string, label?: string): ReactNode {
  if (id === null || id === undefined || id === "") return <span className="muted">—</span>;
  const text = String(id);
  const short = label ?? (text.length > 12 ? `${text.slice(0, 8)}…` : text);
  return (
    <Link to={to} className="mono small" title={text}>
      {toFaDigits(short)}
    </Link>
  );
}

export function shortCode(value: unknown): ReactNode {
  if (value === null || value === undefined || value === "") return <span className="muted">—</span>;
  const text = String(value);
  return (
    <span className="mono small" title={text}>
      {toFaDigits(text.length > 14 ? `${text.slice(0, 8)}…` : text)}
    </span>
  );
}

export function yesNo(value: unknown): ReactNode {
  if (value === true) return <Badge tone="success">بله</Badge>;
  if (value === false) return <Badge tone="neutral">خیر</Badge>;
  return "—";
}

export function boolOptions(): FieldOption[] {
  return [
    { value: "true", label: "بله" },
    { value: "false", label: "خیر" },
  ];
}

export function fieldFrom(
  name: string,
  label: string,
  type: FormField["type"] = "text",
  extra: Partial<FormField> = {},
): FormField {
  return { name, label, type, ...extra };
}

export function jsonField(name: string, label: string, extra: Partial<FormField> = {}): FormField {
  return { name, label, type: "json", ...extra };
}

export function selectField(
  name: string,
  label: string,
  options: FieldOption[],
  extra: Partial<FormField> = {},
): FormField {
  return { name, label, type: "select", options, ...extra };
}

export function optionsFrom(path: string, extra: Partial<FormField> = {}): FieldOption[] {
  void path;
  void extra;
  return [];
}

export function apiOption(path: string, labelKey = "name", hintKey?: string) {
  return { path, labelKey, hintKey };
}

/** Build a checkbox field with an explicit default. */
export function checkField(name: string, label: string, defaultValue = false, extra: Partial<FormField> = {}): FormField {
  return { name, label, type: "checkbox", defaultValue, ...extra };
}

export function extractErrorText(error: unknown): string {
  return error instanceof Error ? error.message : "";
}
