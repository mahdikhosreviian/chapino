import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ShieldCheck } from "lucide-react";
import { apiFetch } from "../../api/client";
import { faCount } from "../../api/labels";
import { itemAllowed, staffNav } from "../../app/navigation";
import { useAuth } from "../../auth/AuthContext";
import { Alert, PageHead, StatCard } from "../../components/ui";
import type { Paginated } from "../../api/types";

interface CounterDef {
  key: string;
  to: string;
  path: string;
  permission?: string;
}

const COUNTERS: CounterDef[] = [
  { key: "orders", to: "/console/orders", path: "/orders/admin/", permission: "orders.view_order" },
  { key: "quote-requests", to: "/console/quote-requests", path: "/pricing/admin/quote-requests/", permission: "pricing.view_pricequoterequest" },
  { key: "quotes", to: "/console/quotes", path: "/pricing/admin/quotes/", permission: "pricing.view_pricequote" },
  { key: "customers", to: "/console/customers", path: "/customers/", permission: "customers.view_customer" },
  { key: "files", to: "/console/files", path: "/files/admin/files/", permission: "files.view_designfile" },
  { key: "jobs", to: "/console/production", path: "/production/admin/jobs/", permission: "production.view_productionjob" },
];

function DashboardCounter({ def, label }: { def: CounterDef; label: string }) {
  const query = useQuery<Paginated<unknown>>({
    queryKey: ["staff-dashboard", def.key],
    queryFn: () => apiFetch<Paginated<unknown>>(def.path, { query: { page: 1 } }),
    staleTime: 30_000,
  });
  return (
    <Link to={def.to} style={{ textDecoration: "none", color: "inherit" }}>
      <StatCard
        label={label}
        value={query.isLoading ? "…" : query.isError ? "—" : faCount(query.data?.count ?? 0)}
        hint={query.isError ? "دریافت شمارش ممکن نشد" : "مشاهده فهرست"}
      />
    </Link>
  );
}

export function StaffDashboard() {
  const { hasPermission, user, me } = useAuth();
  const groups = staffNav
    .filter((group) => group.title !== "نمای کلی")
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => itemAllowed(item, hasPermission)),
    }))
    .filter((group) => group.items.length > 0);

  const displayName = [user?.first_name, user?.last_name].filter(Boolean).join(" ").trim() || user?.username || "کارمند";
  const visibleCounters = COUNTERS.filter((def) => !def.permission || hasPermission(def.permission));
  const labelFor = (to: string) => {
    for (const group of staffNav) {
      const found = group.items.find((item) => item.to === to);
      if (found) return found.label;
    }
    return to;
  };

  return (
    <div className="stack-lg">
      <PageHead
        title={`کنسول کارکنان — ${displayName}`}
        subtitle="دسترسی‌های شما بر اساس مجوزهای واقعی حساب نمایش داده می‌شود؛ ماژول‌های بدون مجوز پنهان می‌مانند."
      />

      <Alert tone="info" icon={<ShieldCheck size={18} />} title="حریم داده و عملیات حساس">
        هر عملیات مدیریتی مستقیماً روی API چاپینو اجرا می‌شود. درگاه پرداخت آنلاین، اعتبار مشتری، ارسال ایمیل/پیامک و
        خروجی XLSX/PDF در این نسخه fail-closed هستند و از این رابط فعال نمی‌شوند.
      </Alert>

      {visibleCounters.length > 0 && (
        <div className="stat-grid">
          {visibleCounters.map((def) => (
            <DashboardCounter key={def.key} def={def} label={labelFor(def.to)} />
          ))}
        </div>
      )}

      <div className="stack">
        {groups.length === 0 && (
          <Alert tone="warn">
            حساب شما در حال حاضر مجوز دسترسی به هیچ ماژول مدیریتی را ندارد. برای دریافت مجوز با مدیر سامانه هماهنگ کنید.
          </Alert>
        )}
        {groups.map((group) => (
          <section className="panel panel-pad" key={group.title}>
            <div className="panel-head">
              <h2 className="panel-title">{group.title}</h2>
            </div>
            <div className="quick-grid">
              {group.items.map((item) => {
                const Icon = item.icon;
                return (
                  <Link key={item.to} to={item.to} className="quick-link">
                    <span className="quick-link-icon">
                      <Icon size={17} />
                    </span>
                    <span style={{ flex: 1 }}>
                      <strong>{item.label}</strong>
                    </span>
                    <ArrowLeft size={16} />
                  </Link>
                );
              })}
            </div>
          </section>
        ))}
      </div>

      {me && (
        <div className="small muted">
          تعداد مجوزهای فعال حساب: <span className="mono">{faCount(me.permissions.length)}</span>
        </div>
      )}
    </div>
  );
}
