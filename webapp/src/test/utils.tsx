import type { ReactElement, ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { vi } from "vitest";
import type { Session, UserMe, UserSummary } from "../api/types";
import { AuthProvider } from "../auth/AuthContext";
import { ToastProvider } from "../components/toast";
import { ThemeProvider } from "../theme/ThemeContext";

export const SESSION_KEY = "chapino.webapp.session.v1";

export function makeUser(overrides: Partial<UserSummary> = {}): UserSummary {
  return {
    id: "user-1",
    username: "user1",
    phone_number: "09120000000",
    email: "user1@example.com",
    first_name: "رضا",
    last_name: "آزمایشی",
    is_staff: false,
    customer_id: "cust-1",
    ...overrides,
  };
}

export function makeMe(user: UserSummary, permissions: string[] = [], overrides: Partial<UserMe> = {}): UserMe {
  return {
    ...user,
    is_active: true,
    date_joined: "2026-01-01T00:00:00Z",
    last_login: "2026-01-02T00:00:00Z",
    permissions,
    ...overrides,
  };
}

export function makeSession(user: UserSummary, access = "access-1", refresh = "refresh-1"): Session {
  return { access, refresh, user };
}

export function seedSession(user: UserSummary, access = "access-1", refresh = "refresh-1"): Session {
  const session = makeSession(user, access, refresh);
  window.localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  return session;
}

export function createTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0, staleTime: 0 },
      mutations: { retry: false },
    },
  });
}

export function renderWithProviders(
  ui: ReactElement,
  options: { route?: string; queryClient?: QueryClient } = {},
) {
  const queryClient = options.queryClient ?? createTestQueryClient();

  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[options.route ?? "/"]}>
          <ToastProvider>
            <ThemeProvider>
              <AuthProvider>{children}</AuthProvider>
            </ThemeProvider>
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>
    );
  }

  return { queryClient, ...render(ui, { wrapper: Wrapper }) };
}

export function LocationDisplay({ testId = "location" }: { testId?: string }) {
  const location = useLocation();
  return (
    <div data-testid={testId}>
      {location.pathname}
      {location.search}
    </div>
  );
}

export function jsonResponse(
  body: unknown,
  init: { status?: number; headers?: Record<string, string> } = {},
): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status: init.status ?? 200,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
}

export function apiErrorResponse(
  status: number,
  code: string,
  options: {
    message?: string;
    details?: unknown;
    requestId?: string;
    headers?: Record<string, string>;
  } = {},
): Response {
  return jsonResponse(
    {
      error: {
        code,
        message: options.message ?? code,
        details: options.details ?? null,
        request_id: options.requestId ?? "req-test",
      },
    },
    { status, headers: options.headers },
  );
}

export interface FetchCall {
  url: string;
  path: string;
  method: string;
  headers: Record<string, string>;
  body: unknown;
  rawBody: BodyInit | undefined;
}

export function installFetch(handler: (call: FetchCall) => Response | Promise<Response>) {
  const calls: FetchCall[] = [];
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url =
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    const headers: Record<string, string> = {};
    if (init?.headers instanceof Headers) {
      init.headers.forEach((value, key) => {
        headers[key.toLowerCase()] = value;
      });
    } else if (init?.headers && typeof init.headers === "object") {
      Object.entries(init.headers as Record<string, string>).forEach(([key, value]) => {
        headers[key.toLowerCase()] = value;
      });
    }
    let body: unknown;
    if (typeof init?.body === "string") {
      try {
        body = JSON.parse(init.body);
      } catch {
        body = init.body;
      }
    }
    const path = url.replace(/^https?:\/\/[^/]+/i, "");
    const call: FetchCall = {
      url,
      path,
      method: (init?.method ?? "GET").toUpperCase(),
      headers,
      body,
      rawBody: init?.body ?? undefined,
    };
    calls.push(call);
    return handler(call);
  });
  vi.stubGlobal("fetch", mock);
  return { calls, mock };
}

export function emptyPage<T = unknown>() {
  return { count: 0, next: null, previous: null, results: [] as T[] };
}

export function pageOf<T>(items: T[]) {
  return { count: items.length, next: null, previous: null, results: items };
}
