import { describe, expect, it } from "vitest";
import {
  ApiError,
  NetworkError,
  apiDownload,
  apiFetch,
  buildUrl,
  clearSession,
  faErrorMessage,
  fieldErrors,
  getSession,
  newKey,
  resolveBackendUrl,
  saveSession,
} from "./client";
import { cleanParams, extractItems, totalCount } from "./hooks";
import {
  apiErrorResponse,
  installFetch,
  jsonResponse,
  makeSession,
  makeUser,
  seedSession,
} from "../test/utils";

describe("API URL and query helpers", () => {
  it("builds API URLs with cleaned query parameters", () => {
    expect(buildUrl("/orders/", { page: 2, search: "", active: true, none: null, undef: undefined })).toBe(
      "/api/v1/orders/?page=2&active=true",
    );
    expect(buildUrl("/api/v1/files/abc/")).toBe("/api/v1/files/abc/");
    expect(buildUrl("orders/")).toBe("/api/v1/orders/");
    expect(buildUrl("https://cdn.example.com/files/abc/", { page: 2 })).toBe(
      "https://cdn.example.com/files/abc/?page=2",
    );
    expect(buildUrl("https://cdn.example.com/files/abc/?x=1", { page: 2 })).toBe(
      "https://cdn.example.com/files/abc/?x=1&page=2",
    );
  });

  it("resolves backend-relative links safely", () => {
    expect(resolveBackendUrl("/api/v1/files/download-grants/g1/")).toBe("/api/v1/files/download-grants/g1/");
    expect(resolveBackendUrl("https://cdn.example.com/report.csv")).toBe("https://cdn.example.com/report.csv");
    expect(resolveBackendUrl("files/abc/")).toBe("/api/v1/files/abc/");
  });

  it("cleans query params and tolerates both list shapes", () => {
    expect(cleanParams({ a: 1, b: "", c: null, d: undefined, e: false, f: 0 })).toEqual({
      a: 1,
      e: false,
      f: 0,
    });
    const rows = [{ id: "a" }, { id: "b" }];
    expect(extractItems(rows)).toEqual(rows);
    expect(extractItems({ count: 2, next: null, previous: null, results: rows })).toEqual(rows);
    expect(extractItems(null)).toEqual([]);
    expect(totalCount(rows)).toBe(2);
    expect(totalCount({ count: 9, next: null, previous: null, results: rows })).toBe(9);
    expect(totalCount(undefined)).toBe(0);
  });
});

describe("apiFetch contract", () => {
  it("attaches the bearer token and parses JSON responses", async () => {
    seedSession(makeUser(), "access-abc");
    const { calls } = installFetch(() =>
      jsonResponse({ count: 1, next: null, previous: null, results: [{ id: "o1" }] }),
    );

    const data = await apiFetch<{ count: number }>("/orders/", { query: { page: 1 } });

    expect(data.count).toBe(1);
    expect(calls).toHaveLength(1);
    expect(calls[0].path).toBe("/api/v1/orders/?page=1");
    expect(calls[0].headers.authorization).toBe("Bearer access-abc");
    expect(calls[0].headers.accept).toBe("application/json");
  });

  it("skips Authorization for public requests and handles 204 responses", async () => {
    seedSession(makeUser(), "access-abc");
    const { calls } = installFetch((call) =>
      call.method === "GET"
        ? jsonResponse({ results: [] })
        : new Response(null, { status: 204 }),
    );

    await apiFetch("/catalog/products/", { auth: "none" });
    const result = await apiFetch("/anything/", { method: "DELETE" });

    expect(calls[0].headers.authorization).toBeUndefined();
    expect(result).toBeUndefined();
  });

  it("adds a generated or explicit Idempotency-Key header on mutations", async () => {
    seedSession(makeUser(), "access-abc");
    const { calls } = installFetch(() => jsonResponse({ ok: true }, { status: 201 }));

    await apiFetch("/orders/admin/notes/", {
      method: "POST",
      body: { request_id: "r1", body: "note" },
      idempotency: true,
    });
    await apiFetch("/delivery/admin/shipments/", {
      method: "POST",
      body: { request_id: "r2" },
      idempotency: "fixed-idempotency-key",
    });

    expect(calls[0].headers["idempotency-key"]).toMatch(/^[0-9a-f-]{36}$/);
    expect(calls[0].headers["content-type"]).toBe("application/json");
    expect(calls[0].body).toEqual({ request_id: "r1", body: "note" });
    expect(calls[1].headers["idempotency-key"]).toBe("fixed-idempotency-key");
  });

  it("reuses the same Idempotency-Key when retrying a mutation after a 401 refresh", async () => {
    seedSession(makeUser(), "access-old", "refresh-old");
    const { calls } = installFetch((call) => {
      if (call.path === "/api/v1/auth/token/refresh/") {
        return jsonResponse({ access: "access-new", refresh: "refresh-new" });
      }
      if (call.headers.authorization === "Bearer access-new") {
        return jsonResponse({ ok: true }, { status: 201 });
      }
      return apiErrorResponse(401, "token_not_valid", { message: "expired" });
    });

    await apiFetch("/orders/admin/notes/", {
      method: "POST",
      body: { request_id: "r1", body: "note" },
      idempotency: true,
    });

    const attempts = calls.filter(
      (call) => call.method === "POST" && call.path === "/api/v1/orders/admin/notes/",
    );
    expect(attempts).toHaveLength(2);
    expect(attempts[0].headers["idempotency-key"]).toMatch(/^[0-9a-f-]{36}$/);
    expect(attempts[1].headers["idempotency-key"]).toBe(attempts[0].headers["idempotency-key"]);
    expect(attempts[0].headers.authorization).toBe("Bearer access-old");
    expect(attempts[1].headers.authorization).toBe("Bearer access-new");
  });

  it("refreshes expired access tokens with a single-flight refresh", async () => {
    const user = makeUser();
    seedSession(user, "access-old", "refresh-old");
    let refreshCalls = 0;
    let releaseRefresh: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      releaseRefresh = resolve;
    });

    const { calls } = installFetch(async (call) => {
      if (call.path === "/api/v1/auth/token/refresh/") {
        refreshCalls += 1;
        await gate;
        return jsonResponse({ access: "access-new", refresh: "refresh-new" });
      }
      if (call.headers.authorization === "Bearer access-new") {
        return jsonResponse({ ok: true });
      }
      return apiErrorResponse(401, "token_not_valid", { message: "expired" });
    });

    const first = apiFetch<{ ok: boolean }>("/orders/");
    const second = apiFetch<{ ok: boolean }>("/quotes/");

    // Let both initial 401 responses reach the shared refresh promise before releasing it.
    await new Promise((resolve) => window.setTimeout(resolve, 0));
    expect(refreshCalls).toBe(1);
    releaseRefresh();

    const results = await Promise.all([first, second]);
    expect(results).toEqual([{ ok: true }, { ok: true }]);
    expect(refreshCalls).toBe(1);
    expect(calls.filter((call) => call.path === "/api/v1/auth/token/refresh/")).toHaveLength(1);
    expect(calls.filter((call) => call.headers.authorization === "Bearer access-new")).toHaveLength(2);
    expect(getSession()).toMatchObject({ access: "access-new", refresh: "refresh-new", user: { id: user.id } });
    expect(JSON.parse(window.localStorage.getItem("chapino.webapp.session.v1") ?? "{}")).toMatchObject({
      access: "access-new",
      refresh: "refresh-new",
    });
  });

  it("clears the session when refresh fails", async () => {
    seedSession(makeUser(), "access-old", "refresh-old");
    installFetch((call) => {
      if (call.path === "/api/v1/auth/token/refresh/") {
        return apiErrorResponse(401, "token_not_valid", { message: "invalid refresh" });
      }
      return apiErrorResponse(401, "token_not_valid", { message: "expired" });
    });

    await expect(apiFetch("/orders/")).rejects.toMatchObject({
      status: 401,
      code: "token_not_valid",
    });
    expect(getSession()).toBeNull();
    expect(window.localStorage.getItem("chapino.webapp.session.v1")).toBeNull();
  });

  it("fetches protected downloads with authentication and refreshes on 401", async () => {
    seedSession(makeUser(), "access-old", "refresh-old");
    const { calls } = installFetch((call) => {
      if (call.path === "/api/v1/auth/token/refresh/") {
        return jsonResponse({ access: "access-new", refresh: "refresh-new" });
      }
      if (call.headers.authorization === "Bearer access-new") {
        return new Response("csv-data", {
          status: 200,
          headers: { "Content-Type": "text/csv" },
        });
      }
      return apiErrorResponse(401, "token_not_valid", { message: "expired" });
    });

    const blob = await apiDownload("/reports/admin/exports/e1/download/");

    expect(await blob.text()).toBe("csv-data");
    expect(calls.at(-1)?.headers.authorization).toBe("Bearer access-new");
    expect(calls.at(-1)?.headers.accept).toBe("*/*");
  });
});

describe("error parsing and Persian messages", () => {
  it("maps envelope errors, field errors and request identifiers", async () => {
    installFetch(() =>
      apiErrorResponse(409, "credit_unavailable", {
        message: "raw backend message",
        details: {
          fields: { amount_toman: ["مبلغ نامعتبر است."], note: "توضیح" },
          retry_after: 12,
        },
        requestId: "req-123",
      }),
    );

    let caught: unknown;
    try {
      await apiFetch("/customers/c1/credit-account/", { method: "POST", body: {} });
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(ApiError);
    const error = caught as ApiError;
    expect(error.status).toBe(409);
    expect(error.code).toBe("credit_unavailable");
    expect(error.requestId).toBe("req-123");
    expect(error.retryAfter).toBe(12);
    expect(faErrorMessage(error)).toContain("اعتبار مشتری");
    expect(faErrorMessage(error)).toContain("fail-closed");
    expect(fieldErrors(error)).toEqual({
      amount_toman: "مبلغ نامعتبر است.",
      note: "توضیح",
    });
  });

  it("formats throttling responses with Retry-After and Persian digits", async () => {
    installFetch(() =>
      apiErrorResponse(429, "throttled", {
        message: "slow down",
        headers: { "Retry-After": "7" },
      }),
    );

    let caught: unknown;
    try {
      await apiFetch("/orders/");
    } catch (error) {
      caught = error;
    }
    const error = caught as ApiError;
    expect(error.retryAfter).toBe(7);
    const message = faErrorMessage(error);
    expect(message).toContain("تعداد درخواست‌ها زیاد بود");
    expect(message).toMatch(/[۷7]/);
  });

  it("falls back to generic status messages and network errors", async () => {
    installFetch(() => new Response("server exploded", { status: 500, statusText: "Server Error" }));
    await expect(apiFetch("/orders/")).rejects.toMatchObject({ status: 500 });
    await expect(apiFetch("/orders/")).rejects.toBeInstanceOf(ApiError);

    installFetch(() => Promise.reject(new TypeError("Failed to fetch")));
    let caught: unknown;
    try {
      await apiFetch("/orders/");
    } catch (error) {
      caught = error;
    }
    expect(caught).toBeInstanceOf(NetworkError);
    expect(faErrorMessage(caught)).toContain("ارتباط با سرور برقرار نشد");
  });

  it("generates UUID-shaped keys and manages sessions safely", () => {
    expect(newKey()).toMatch(/^[0-9a-f-]{36}$/);
    const session = makeSession(makeUser());
    saveSession(session);
    expect(getSession()).toEqual(session);
    clearSession();
    expect(getSession()).toBeNull();
    window.localStorage.setItem("chapino.webapp.session.v1", "not-json");
    expect(getSession()).toBeNull();
  });
});
