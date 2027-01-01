"use client";
import { Suspense, useState } from "react";
import { useEffect } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { LayoutDashboard, ChevronLeft, RefreshCw, Search } from "lucide-react";
import { useMe, useRead } from "@/lib/api";
import {
  allowed,
  canConvert,
  match,
  number,
  ops,
  rows,
  type Row,
  type Operation,
  type User,
} from "@/lib/domain";
import { fa, title } from "@/lib/fa";
import {
  actionDefaults,
  concrete,
  permittedAction,
  related,
} from "@/lib/workflow";
import { State } from "./State";
import { Action } from "./Action";
import { Data, Value } from "./Data";
import { DownloadButton, Upload, Versions } from "./Files";
const root = (u: User) => (u.is_staff ? "/admin" : "/account");
const href = (u: User, path: string) =>
  root(u) + "?view=" + encodeURIComponent(path);
function access(user: User, path: string, method = "GET") {
  const op = match(path, method);
  return op && allowed(op, user) ? op : null;
}
function Menu({ user, path }: { user: User; path: string }) {
  const groups: Record<string, Operation[]> = {};
  for (const op of ops) {
    if (
      op.method !== "GET" ||
      op.path.includes("{") ||
      !allowed(op, user) ||
      /^(auth|users|catalog\/(?!admin))|upload-sessions|unread-count|customers\/me\/organizations/.test(
        op.path,
      )
    )
      continue;
    const group = op.path.split("/")[0];
    (groups[group] ??= []).push(op);
  }
  return (
    <aside>
      <Link className="line" href={root(user)}>
        <LayoutDashboard size={20} />
        نمای کلی
      </Link>
      {Object.entries(groups).map(([g, items]) =>
        items.length === 1 ? (
          <Link
            key={g}
            aria-current={path === items[0].path ? "page" : undefined}
            href={href(user, items[0].path)}
          >
            {title(items[0].path)}
          </Link>
        ) : (
          <details key={g} open={!user.is_staff || path.startsWith(g + "/")}>
            <summary>{fa(g)}</summary>
            {items.map((o) => (
              <Link
                key={o.path}
                aria-current={path === o.path ? "page" : undefined}
                href={href(user, o.path)}
              >
                {title(o.path)}
              </Link>
            ))}
          </details>
        ),
      )}
    </aside>
  );
}
function Metric({ path, user }: { path: string; user: User }) {
  const q = useRead(path);
  const data = q.data;
  const list = rows(data);
  return (
    <article className="card metric">
      <Link className="between" href={href(user, path)}>
        {title(path)}
        <ChevronLeft size={18} />
      </Link>
      {data ? (
        <>
          <strong>{number(data.count ?? list.length)}</strong>
          {list.slice(0, 3).map((r, i) => (
            <div className="between" key={i}>
              <span>
                {String(
                  r.order_number ||
                    r.quote_number ||
                    r.name ||
                    r.title ||
                    r.display_name ||
                    r.material_name ||
                    r.created_at ||
                    "",
                )}
              </span>
              <Value name="status" value={r.status ?? r.is_low_stock} />
            </div>
          ))}
        </>
      ) : (
        <State query={q} />
      )}
    </article>
  );
}
function Overview({ user }: { user: User }) {
  const paths = (
    user.is_staff
      ? [
          "orders/admin/",
          "pricing/admin/quote-requests/",
          "production/admin/jobs/",
          "machines/admin/machines/",
          "inventory/admin/balances/",
          "finance/admin/payments/",
          "support/admin/tickets/",
          "admin/audit-logs/",
        ]
      : [
          "orders/",
          "pricing/quotes/",
          "pricing/quote-requests/",
          "notifications/",
          "files/",
          "support/tickets/",
        ]
  ).filter((p) => access(user, p));
  return (
    <>
      <div className="kicker">
        <i />
        {user.is_staff ? "مرکز عملیات" : "حساب مشتری"}
      </div>
      <h1>{user.first_name || user.username}، خوش آمدید</h1>
      <div className="line actions">
        {!user.is_staff && (
          <>
            <Link className="btn" href="/catalog">
              استعلام جدید
            </Link>
            <Link className="btn ghost" href={href(user, "customers/me/")}>
              {user.first_name && user.last_name
                ? "پروفایل من"
                : "تکمیل پروفایل"}
            </Link>
          </>
        )}
        {access(user, user.is_staff ? "orders/admin/" : "orders/") && (
          <Link
            className="btn ghost"
            href={href(
              user,
              (user.is_staff ? "orders/admin/" : "orders/") +
                "?status=awaiting_payment",
            )}
          >
            در انتظار پرداخت
          </Link>
        )}
      </div>
      <div className="grid">
        {paths.map((p) => (
          <Metric key={p} path={p} user={user} />
        ))}
      </div>
      {!paths.length && <p>گزارش خلاصه‌ای برای سطح دسترسی شما موجود نیست.</p>}
    </>
  );
}
function Actions({
  user,
  path,
  template,
  data,
  now,
}: {
  user: User;
  path: string;
  template: string;
  data: Row;
  now: number;
}) {
  const router = useRouter();
  const list = ops.filter(
    (o) =>
      allowed(o, user) &&
      ((o.path === template && o.method !== "GET") || related(template, o)),
  );
  const convert = "orders/" + (user.is_staff ? "admin/" : "") + "from-quote/";
  const create = access(user, convert, "POST");
  const address = useRead(
    "customers/me/addresses/",
    !user.is_staff && !!data.quote_number && data.status === "accepted",
  );
  return (
    <div className="line actions">
      {list.map((o) => {
        const target =
          path + (o.path === template ? "" : o.path.split("/").at(-2) + "/");
        if (o.method === "PUT" && o.path.includes("addresses")) return null;
        const key = o.path + o.method;
        if (o.method === "GET")
          return target.endsWith("/download/") ? (
            <DownloadButton key={key} path={target} name="report.csv" />
          ) : (
            <Link className="btn ghost" key={key} href={href(user, target)}>
              {title(o.path)}
            </Link>
          );
        if (
          !permittedAction(o, data, user, now) ||
          (o.path !== template &&
            list.some(
              (other) => other.method === "GET" && other.path === o.path,
            ) &&
            !o.path.endsWith("/cancellation-requests/"))
        )
          return null;
        const fixed = actionDefaults(o, data);
        const samePathGet = list.some(
          (other) => other.method === "GET" && other.path === o.path,
        );
        return (
          <Action
            key={key}
            op={o}
            path={target}
            initial={o.method === "PATCH" ? data : undefined}
            fixed={fixed}
            label={
              o.method === "POST" && (o.path === template || samePathGet)
                ? "افزودن · " + title(o.path)
                : undefined
            }
            onSuccess={(r) => {
              if (o.method === "DELETE")
                router.push(
                  href(user, path.split("/").slice(0, -2).join("/") + "/"),
                );
              else if (r.id && access(user, target + r.id + "/"))
                router.push(href(user, target + r.id + "/"));
            }}
          />
        );
      })}
      {!!data.quote_number && create && canConvert(data, now) && (
        <Action
          op={create}
          path={convert}
          fixed={{ quote: data.id }}
          context={rows(address.data).map((r) => (
            <small key={String(r.id)}>
              {String(r.title || r.city)} · <bdi>{String(r.id)}</bdi>
            </small>
          ))}
          onSuccess={(r) =>
            router.push(
              href(
                user,
                convert.replace("from-quote/", r.id ? r.id + "/" : ""),
              ),
            )
          }
        />
      )}
    </div>
  );
}
function Context({
  user,
  data,
  template,
  path,
  now,
}: {
  user: User;
  data: Row;
  template: string;
  path: string;
  now: number;
}) {
  const id = String(data.id);
  const prefix = user.is_staff ? "admin/" : "";
  const pre = `prepress/${prefix}orders/${id}/`;
  const files = user.is_staff ? "files/admin/files/" : "files/";
  const order = template === `orders/${prefix}{id}/`;
  const cancellations = order ? rows(data.cancellation_requests) : [];
  const links = order
    ? [
        pre + "inspections/",
        pre + "file-approvals/",
        pre + "production-readiness/",
        files + "?order=" + id,
      ]
    : template === "customers/{id}/"
      ? ["orders/admin/?customer=" + id]
      : [];
  return (
    <>
      <Actions {...{ user, path, template, data, now }} />
      <div className="line actions">
        {links
          .filter((p) => access(user, p.split("?")[0]))
          .map((p) => (
            <Link key={p} className="btn ghost" href={href(user, p)}>
              {title(p.split("?")[0])}
            </Link>
          ))}
        {order &&
          user.is_staff &&
          access(user, pre + "request-revision/", "POST") && (
            <Action
              path={pre + "request-revision/"}
              op={match(pre + "request-revision/", "POST")!}
            />
          )}
      </div>
      {order &&
        !["cancelled", "cancellation_requested"].includes(
          String(data.status),
        ) && <Upload order={id} user={user} />}
      {cancellations.map((req) => (
        <article className="card stack" key={String(req.id)}>
          <div className="between">
            <h3>{fa("cancellation-requests")}</h3>
            <span className="badge">{fa(String(req.status))}</span>
          </div>
          {!!req.reason && (
            <p>
              <b>{fa("reason")}:</b> {String(req.reason)}
            </p>
          )}
          {!!req.decision_reason && (
            <p>
              <b>{fa("decision_reason")}:</b> {String(req.decision_reason)}
            </p>
          )}
          {data.status === "cancellation_requested" && req.order_id === id && (
            <Actions
              user={user}
              now={now}
              data={req}
              path={`orders/${prefix}${id}/cancellation-requests/${req.id}/`}
              template={`orders/${prefix}{id}/cancellation-requests/{request_id}/`}
            />
          )}
        </article>
      ))}
      {template === files + "{id}/" && (
        <>
          <Link href={href(user, `orders/${prefix}${data.order_id}/`)}>
            مشاهده سفارش مرتبط
          </Link>
          <Versions user={user} file={data} />
        </>
      )}
      {!!data.quote_number && Date.parse(String(data.valid_until)) <= now && (
        <p role="alert">مهلت پیش‌فاکتور به پایان رسیده است.</p>
      )}
      {rows(data.stages).map((stage) => (
        <div className="card" key={String(stage.id)}>
          <h3>
            {String(stage.name || stage.id)} · {fa(String(stage.status))}
          </h3>
          <Actions
            user={user}
            now={now}
            data={stage}
            path={`production/admin/stages/${stage.id}/`}
            template="production/admin/stages/{id}/"
          />
          <Actions
            user={user}
            now={now}
            data={stage}
            path={`${path}stages/${stage.id}/`}
            template="production/admin/jobs/{job_id}/stages/{stage_id}/"
          />
        </div>
      ))}
      {rows(data.issues).map((issue) =>
        user.is_staff && issue.status === "open" ? (
          <div key={String(issue.id)}>
            {String(issue.title)}
            <Actions
              user={user}
              now={now}
              data={issue}
              path={`prepress/admin/issues/${issue.id}/`}
              template="prepress/admin/issues/{id}/"
            />
          </div>
        ) : null,
      )}
    </>
  );
}
function Grid({
  items,
  user,
  path,
  op,
  now,
}: {
  items: Row[];
  user: User;
  path: string;
  op: Operation;
  now: number;
}) {
  const keys = Object.keys(items[0]).filter(
    (k) => !["id", "request_id"].includes(k) && typeof items[0][k] !== "object",
  );
  const priority = [
    "name",
    "title",
    "display_name",
    "order_number",
    "quote_number",
    "phone_number",
    "status",
    "grand_total_toman",
    "created_at",
  ];
  const cols = [
    ...priority.filter((k) => keys.includes(k)),
    ...keys.filter((k) => !priority.includes(k)),
  ].slice(0, 5);
  return (
    <div className="table">
      <table>
        <thead>
          <tr>
            {cols.map((k) => (
              <th key={k}>{fa(k)}</th>
            ))}
            <th>عملیات</th>
          </tr>
        </thead>
        <tbody>
          {items.map((r, i) => {
            const id = String(r.id || r.code);
            let target = path + id + "/";
            if (path.endsWith("/inspections/") && user.is_staff)
              target = `prepress/admin/inspections/${id}/`;
            const detail = access(user, target);
            const child = op.path + "{id}/";
            const alt = path.includes("production/admin/jobs/")
              ? "production/admin/" + path.split("/").at(-2) + "/{id}/"
              : path.endsWith("cancellation-requests/")
                ? op.path.replace("{order_id}", "{id}") + "{request_id}/"
                : child;
            const rowPath = alt.startsWith("production/")
              ? concrete(alt, [id])
              : target;
            return (
              <tr key={i}>
                {cols.map((k) => (
                  <td key={k}>
                    <Value name={k} value={r[k]} />
                  </td>
                ))}
                <td>
                  {detail ? (
                    <Link className="textLink" href={href(user, target)}>
                      جزئیات <ChevronLeft size={16} />
                    </Link>
                  ) : (
                    <details>
                      <summary>نمایش</summary>
                      <Data data={r} />
                      <Actions
                        path={rowPath}
                        template={alt}
                        user={user}
                        data={r}
                        now={now}
                      />
                      {path.includes("/tickets/") &&
                        path.endsWith("/messages/") && (
                          <>
                            <Actions
                              user={user}
                              template="support/messages/{id}/"
                              data={r}
                              path={"support/messages/" + id + "/"}
                              now={now}
                            />
                            {rows(r.attachments).map((a) => {
                              const downloadPath = `support/attachments/${a.id}/download/`;
                              const downloadOp = match(downloadPath, "GET");
                              return downloadOp && allowed(downloadOp, user) ? (
                                <DownloadButton
                                  key={String(a.id)}
                                  path={downloadPath}
                                  name={String(
                                    a.original_filename || "attachment",
                                  )}
                                />
                              ) : null;
                            })}
                          </>
                        )}
                    </details>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
function Resource({
  user,
  op,
  view,
}: {
  user: User;
  op: Operation;
  view: string;
}) {
  const [path, query] = view.split("?");
  const [params, set] = useState(new URLSearchParams(query));
  const q = useRead(path + (params.size ? "?" + params : ""));
  const d = q.data;
  const items = rows(d);
  const page = Number(params.get("page") || 1);
  const go = (n: number) => {
    const p = new URLSearchParams(params);
    p.set("page", String(n));
    set(p);
  };
  const filters = op.query.filter((k) => k !== "page");
  const list = Array.isArray(d) || Array.isArray(d?.results);
  const [clock, tick] = useState(0);
  useEffect(() => {
    if (!d?.quote_number) return;
    const timer = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [d?.quote_number]);
  const now = Math.max(clock, q.dataUpdatedAt);
  return (
    <>
      <div className="between">
        <h1>{title(op.path)}</h1>
        <button
          className="icon"
          aria-label="تازه‌سازی"
          onClick={() => q.refetch()}
        >
          <RefreshCw size={18} />
        </button>
      </div>
      {filters.length > 0 && (
        <details open={!!query}>
          <summary>
            <Search size={16} /> جستجو و فیلتر
          </summary>
          <form
            className="filters"
            onSubmit={(e) => {
              e.preventDefault();
              const next = new URLSearchParams();
              new FormData(e.currentTarget).forEach((v, k) => {
                if (v) next.set(k, String(v));
              });
              set(next);
            }}
          >
            {filters.map((k) => (
              <label key={k}>
                {fa(k)}
                <input defaultValue={params.get(k) || ""} name={k} />
              </label>
            ))}
            <button>اعمال</button>
          </form>
        </details>
      )}
      {d && (
        <Context
          user={user}
          path={path}
          template={op.path}
          data={d}
          now={now}
        />
      )}
      {!d || q.error || (list && !items.length) ? (
        <State query={q} />
      ) : list ? (
        <Grid {...{ items, user, path, op, now }} />
      ) : (
        <article className="card">
          <Data data={d} />
        </article>
      )}
      {list && (
        <div className="line pages">
          <button disabled={!d?.previous} onClick={() => go(page - 1)}>
            قبلی
          </button>
          {number(page)} · {number(d?.count ?? items.length)} مورد
          <button disabled={!d?.next} onClick={() => go(page + 1)}>
            بعدی
          </button>
        </div>
      )}
    </>
  );
}
function Workspace({ staff }: { staff: boolean }) {
  const q = useMe(),
    user = q.data;
  const view = useSearchParams().get("view") || "",
    path = view.split("?")[0];
  if (q.isPending) return <State query={q} />;
  if (!user || user.is_staff !== staff || !user.is_active)
    return (
      <section className="wrap auth">
        <div className="stack">
          <h1>برای این بخش دسترسی لازم است.</h1>
          <Link className="btn" href={staff ? "/login?staff=1" : "/login"}>
            ورود به حساب
          </Link>
        </div>
      </section>
    );
  const op = access(user, path);
  return (
    <div className="workspace wrap">
      <Menu user={user} path={path} />
      <section className="workspaceBody">
        {!view ? (
          <Overview user={user} />
        ) : op && !path.endsWith("/download/") ? (
          <Resource key={view} {...{ op, user, view }} />
        ) : (
          <p>این بخش در دسترس نیست.</p>
        )}
      </section>
    </div>
  );
}
export function Panel({ staff = false }: { staff?: boolean }) {
  return (
    <Suspense>
      <Workspace staff={staff} />
    </Suspense>
  );
}
