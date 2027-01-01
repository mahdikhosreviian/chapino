"use client";
import { useQuery } from "@tanstack/react-query";
import JSONbig from "json-bigint";
import { match, type Row, type User } from "./domain";
const json = JSONbig({
  storeAsString: true,
  protoAction: "ignore",
  constructorAction: "ignore",
});
export class Failure extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
const errors: Record<number, string> = {
  400: "اطلاعات وارد شده را بررسی کنید.",
  401: "برای ادامه دوباره وارد شوید.",
  403: "اجازه این عملیات را ندارید.",
  404: "موردی پیدا نشد.",
  409: "وضعیت تغییر کرده است. اطلاعات را تازه کنید.",
  410: "اعتبار پیوند به پایان رسیده است.",
  413: "حجم فایل بیش از حد مجاز است.",
  429: "تعداد درخواست‌ها زیاد است. کمی صبر کنید.",
};
export async function api<T = Row>(
  path: string,
  method = "GET",
  payload?: unknown,
  key?: string,
): Promise<T> {
  const route = path.split("?")[0],
    op = match(route, method);
  if (!op) throw new Failure(404, errors[404]);
  const raw = payload instanceof Blob || payload instanceof FormData;
  const headers = new Headers();
  if (!raw && payload) headers.set("Content-Type", "application/json");
  if (op.key) {
    if (!key) throw Error("شناسه درخواست لازم است");
    headers.set("Idempotency-Key", key);
  }
  const r = await fetch("/api/" + path.replace(/\/(?=\?|$)/, ""), {
    method,
    headers,
    body: raw ? payload : JSON.stringify(payload),
    cache: "no-store",
  }).catch(() => {
    throw new Failure(0, "اتصال برقرار نشد. دوباره تلاش کنید.");
  });
  if (r.status === 204) return {} as T;
  if (r.ok && r.headers.get("content-type")?.includes("octet-stream"))
    return (await r.blob()) as T;
  const text = await r.text();
  let data: Record<string, unknown> = {};
  if (text && r.headers.get("content-type")?.includes("json")) {
    try {
      data = json.parse(text);
    } catch {
      if (r.ok) throw new Failure(502, "پاسخ سرویس معتبر نیست.");
    }
  }
  if (!r.ok) {
    if (
      r.status === 401 &&
      !path.startsWith("auth/") &&
      /^\/(account|admin)/.test(location.pathname)
    )
      location.replace(
        "/login?" +
          new URLSearchParams({
            staff: location.pathname.startsWith("/admin") ? "1" : "0",
            view: new URLSearchParams(location.search).get("view") || "",
          }),
      );
    const failure = (
      data as {
        error?: { details?: unknown; fields?: unknown; message?: unknown };
      }
    )?.error;
    const detail = failure?.details || failure?.fields;
    throw new Failure(
      r.status,
      (errors[r.status] || "پاسخ سرویس در دسترس نیست.") +
        (detail
          ? " " + JSON.stringify(detail).slice(0, 450)
          : typeof failure?.message === "string"
            ? " " + failure.message.slice(0, 450)
            : ""),
    );
  }
  return data as T;
}
export function useRead<T = Row>(path: string, enabled = true) {
  return useQuery({
    queryKey: [path],
    queryFn: () => api<T>(path),
    enabled: enabled && !!path,
    retry: false,
    staleTime: 10000,
  });
}
export const useMe = () => useRead<User>("users/me/");
export function save(blob: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
