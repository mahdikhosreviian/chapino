import { NextRequest, NextResponse } from "next/server";
import { blocked, match } from "@/lib/domain";
const base = process.env.CHAPINO_API || "http://127.0.0.1:8000/api/v1/";
const origin = process.env.CHAPINO_ORIGIN || "http://localhost:3000";
const options = {
  httpOnly: true,
  secure: origin.startsWith("https:"),
  sameSite: "lax" as const,
  path: "/api",
};
const noStore = { "Cache-Control": "private, no-store" };
const error = (status: number) =>
  NextResponse.json({ status }, { status, headers: noStore });
type Pair = { access: string; refresh: string };
const inflight = new Map<string, Promise<Pair | null>>();
function rotate(refresh: string) {
  const prior = inflight.get(refresh);
  if (prior) return prior;
  const result = fetch(base + "auth/token/refresh/", {
    method: "POST",
    redirect: "error",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh }),
    cache: "no-store",
  })
    .then(async (r) => {
      if (r.status === 401 || r.status === 400) return null;
      if (!r.ok) throw Error();
      return (await r.json()) as Pair;
    })
    .finally(() => inflight.delete(refresh));
  inflight.set(refresh, result);
  return result;
}
async function handler(req: NextRequest) {
  const method = req.method,
    path = req.nextUrl.pathname.slice(5) + "/";
  if (method !== "GET" && req.headers.get("origin") !== origin)
    return error(403);
  const operation = match(path, method);
  if (!operation || blocked(path, method) || path === "auth/token/refresh/")
    return error(404);
  const logout = path === "auth/logout/",
    login = path.startsWith("auth/") && !path.includes("logout");
  const anonymous =
    login || logout || (path.startsWith("catalog/") && !operation.staff);
  const refresh = req.cookies.get("cp_refresh")?.value;
  let access = req.cookies.get("cp_access")?.value;
  let tokens: Pair | null = null;
  const finish = (res: NextResponse) => {
    if (logout || tokens || (!anonymous && res.status === 401)) {
      for (const k of ["access", "refresh"] as const)
        res.cookies.set("cp_" + k, logout ? "" : tokens?.[k] || "", {
          ...options,
          ...(!tokens || logout ? { maxAge: 0 } : {}),
        });
    }
    return res;
  };
  try {
    if (!anonymous && !access && !refresh) return error(401);
    const headers = new Headers();
    for (const k of ["content-type", "idempotency-key", "x-chunk-sha256"]) {
      const v = req.headers.get(k);
      if (v) headers.set(k, v);
    }
    if (logout) headers.set("Content-Type", "application/json");
    const body = logout
      ? JSON.stringify({ refresh })
      : method === "GET"
        ? undefined
        : await req.arrayBuffer();
    const send = () => {
      if (access && !anonymous)
        headers.set("authorization", "Bearer " + access);
      return fetch(base + path + req.nextUrl.search, {
        method,
        headers,
        body,
        redirect: "error",
        cache: "no-store",
      });
    };
    let upstream = await send();
    if (upstream.status === 401 && refresh && !anonymous) {
      tokens = await rotate(refresh);
      if (!tokens) return finish(error(401));
      access = tokens.access;
      upstream = await send();
    }
    if (upstream.status >= 500) return finish(error(upstream.status));
    if (login && upstream.ok && path.endsWith("/verify/")) {
      const data = await upstream.json();
      if (!data.access || !data.refresh) return error(502);
      tokens = data;
      return finish(
        NextResponse.json({ user: data.user }, { headers: noStore }),
      );
    }
    if (path.endsWith("/download-grants/") && upstream.ok) {
      const grant = await upstream.json();
      const url = new URL(grant.download_url, base);
      if (
        url.origin !== new URL(base).origin ||
        !/^\/api\/v1\/files\/download-grants\/[\da-f-]+\/$/.test(url.pathname)
      )
        return finish(error(502));
      upstream = await fetch(url, { redirect: "error", cache: "no-store" });
      if (!upstream.ok) return finish(error(410));
    }
    const type = upstream.headers.get("content-type") || "";
    const binary =
      path.endsWith("/download/") || path.endsWith("/download-grants/");
    if (
      !type.includes("application/json") &&
      upstream.status !== 204 &&
      !binary
    )
      return finish(error(502));
    const out = new Headers(noStore);
    out.set(
      "Content-Type",
      binary && upstream.ok ? "application/octet-stream" : "application/json",
    );
    if (binary && upstream.ok) out.set("Content-Disposition", "attachment");
    return finish(
      new NextResponse(upstream.body, {
        status: upstream.status,
        headers: out,
      }),
    );
  } catch {
    return finish(error(502));
  }
}
export {
  handler as GET,
  handler as POST,
  handler as PUT,
  handler as PATCH,
  handler as DELETE,
};
