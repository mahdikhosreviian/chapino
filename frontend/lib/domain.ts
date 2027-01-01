import type { components } from "./schema";
import contract from "./contract.json";
export type Models = components["schemas"];
export type User = Models["UserMe"];
export type Row = Record<string, unknown>;
export type Operation = {
  path: string;
  method: string;
  model: string;
  staff: boolean;
  permissions: string[];
  staff_permissions?: string[];
  key: boolean;
  query: string[];
};
export const ops: Operation[] = contract.ops;
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const patterns = new Map<Operation, RegExp>();
export function match(path: string, method: string) {
  return ops.find((o) => {
    if (o.method !== method) return false;
    let pattern = patterns.get(o);
    if (!pattern) {
      pattern = new RegExp(
        "^" +
          o.path
            .split(/(\{[^}]+\})/)
            .map((part) =>
              /^\{[^}]+\}$/.test(part) ? "[a-zA-Z0-9_-]+" : escape(part),
            )
            .join("") +
          "$",
      );
      patterns.set(o, pattern);
    }
    return pattern.test(path);
  });
}
export function allowed(o: Operation, user: User) {
  if (!user.is_active) return false;
  if (user.is_staff) {
    const required = o.staff ? o.permissions : o.staff_permissions || [];
    return (
      required.length > 0 &&
      required.every((p) => user.permissions.includes(p))
    );
  }
  return !o.staff;
}
export function blocked(path: string, method: string) {
  return (
    method !== "GET" &&
    /credit-account|credit-ledger|finance\/admin\/refunds|notifications\/admin\/providers/.test(
      path,
    )
  );
}
export function available(status: string) {
  return ["available", "quote_required"].includes(status);
}
export function canConvert(q: Row, now = Date.now()) {
  return (
    q.status === "accepted" &&
    Date.parse(String(q.valid_from)) <= now &&
    now < Date.parse(String(q.valid_until))
  );
}
export function current(file: Row, version: Row) {
  return (
    !!version.id &&
    typeof file.current_version_number === "number" &&
    file.current_version_number === version.version_number
  );
}
export function rows(data: unknown): Row[] {
  if (Array.isArray(data)) return data;
  const result = (data as Row)?.results;
  return Array.isArray(result) ? result : [];
}
export function digits(v: string) {
  return v.replace(/[۰-۹٠-٩]/g, (c) => String(c.charCodeAt(0) % 16));
}
export function number(v: unknown) {
  const s = String(v);
  return /^-?\d+$/.test(s) ? BigInt(s).toLocaleString("fa-IR") : s;
}
export const toman = (v: unknown) => number(v) + " تومان";
