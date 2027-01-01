import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Bell, ExternalLink, LogOut, Menu, ShieldOff, X } from "lucide-react";
import { useAuth } from "../../auth/AuthContext";
import { apiFetch } from "../../api/client";
import { customerNav, findNavItem, itemAllowed, staffNav, type NavGroup } from "../../app/navigation";
import { toFaDigits } from "../../api/labels";
import { ThemeToggle } from "../ThemeToggle";
import { useToast } from "../toast";

export function PanelLayout({ variant }: { variant: "customer" | "staff" }) {
  const { user, me, isStaff, isCustomer, hasPermission, logout, logoutAll } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const toast = useToast();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    setOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!open) return;
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, [open]);

  const { data: unread } = useQuery<{ unread_count: number }>({
    queryKey: ["notifications", "unread-count"],
    queryFn: () => apiFetch<{ unread_count: number }>("/notifications/unread-count/"),
    enabled: variant === "customer" && isCustomer,
    staleTime: 15_000,
    refetchInterval: 60_000,
  });

  const fullGroups: NavGroup[] = variant === "staff" ? staffNav : customerNav;
  const groups: NavGroup[] = fullGroups
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => (variant === "staff" ? itemAllowed(item, hasPermission) : true)),
    }))
    .filter((group) => group.items.length > 0);

  const current = findNavItem(fullGroups, location.pathname);
  const pageTitle = current?.label ?? (variant === "staff" ? "کنسول کارکنان" : "پنل مشتری");

  const handleLogout = async () => {
    await logout();
    toast.success("از حساب خارج شدید.");
    navigate("/");
  };

  const handleLogoutAll = async () => {
    await logoutAll();
    toast.success("همه نشست‌های فعال باطل شدند.");
    navigate("/");
  };

  const displayName =
    [user?.first_name, user?.last_name].filter(Boolean).join(" ").trim() || user?.username || "کاربر";

  return (
    <div className="panel-layout">
      {open && <div className="panel-sidebar-backdrop" onClick={() => setOpen(false)} aria-hidden="true" />}
      <aside className={`panel-sidebar ${open ? "open" : ""}`} aria-label="ناوبری پنل">
        <div className="sidebar-brand">
          <Link to={variant === "staff" ? "/console" : "/app"} className="brand">
            <span className="brand-mark" aria-hidden="true">
              <span className="brand-glyph">چ</span>
            </span>
            <span className="brand-copy">
              <span className="brand-name">چاپینو</span>
              <span className="brand-tag">{variant === "staff" ? "STAFF CONSOLE" : "CUSTOMER PANEL"}</span>
            </span>
          </Link>
          <button
            type="button"
            className="sidebar-close"
            onClick={() => setOpen(false)}
            aria-label="بستن منو"
          >
            <X size={17} />
          </button>
        </div>

        <nav className="stack-sm" style={{ gap: 6 }} aria-label="بخش‌ها">
          {groups.map((group) => (
            <div className="side-nav-group" key={group.title}>
              <div className="side-nav-title">{group.title}</div>
              {group.items.map((item) => {
                const Icon = item.icon;
                const isNotifications = item.to === "/app/notifications";
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) => `side-link ${isActive ? "active" : ""}`}
                  >
                    <Icon size={16} />
                    <span>{item.label}</span>
                    {isNotifications && unread && unread.unread_count > 0 && (
                      <span className="side-badge">{toFaDigits(unread.unread_count)}</span>
                    )}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="sidebar-foot">
          <div className="sidebar-user">
            <div className="avatar" aria-hidden="true">
              {displayName.slice(0, 1)}
            </div>
            <div style={{ minWidth: 0 }}>
              <div className="sidebar-user-name">{displayName}</div>
              <div className="sidebar-user-role">
                {variant === "staff" ? "کارمند" : "مشتری"}
                {user?.phone_number ? ` · ${toFaDigits(user.phone_number)}` : ""}
              </div>
            </div>
          </div>
          <Link to="/" className="sidebar-action">
            <ExternalLink size={15} />
            مشاهده وب‌سایت
          </Link>
          <button type="button" className="sidebar-action" onClick={handleLogout}>
            <LogOut size={15} />
            خروج از حساب
          </button>
          {me?.is_active && (
            <button type="button" className="sidebar-action" onClick={handleLogoutAll}>
              <ShieldOff size={15} />
              ابطال همه نشست‌ها
            </button>
          )}
        </div>
      </aside>

      <div className="panel-main">
        <header className="panel-topbar">
          <div className="panel-topbar-start">
            <button
              type="button"
              className="btn btn-ghost btn-icon panel-menu-btn"
              onClick={() => setOpen(true)}
              aria-label="باز کردن منو"
            >
              <Menu size={19} />
            </button>
            <div className="panel-crumb">
              <span>{variant === "staff" ? "کنسول کارکنان" : "پنل مشتری"}</span>
              <span aria-hidden="true">/</span>
              <strong>{pageTitle}</strong>
            </div>
          </div>
          <div className="panel-topbar-end">
            <ThemeToggle />
            {variant === "staff" && isCustomer && (
              <Link to="/app" className="btn btn-sm btn-ghost">
                پنل مشتری
              </Link>
            )}
            {variant === "customer" && isStaff && (
              <Link to="/console" className="btn btn-sm btn-ghost">
                کنسول کارکنان
              </Link>
            )}
            {variant === "customer" && (
              <Link
                to="/app/notifications"
                className="btn btn-sm btn-ghost btn-icon"
                aria-label="اعلان‌ها"
                style={{ position: "relative" }}
              >
                <Bell size={17} />
                {unread && unread.unread_count > 0 && (
                  <span
                    aria-hidden="true"
                    style={{
                      position: "absolute",
                      top: 2,
                      insetInlineEnd: 2,
                      width: 8,
                      height: 8,
                      borderRadius: "50%",
                      background: "var(--vermilion)",
                    }}
                  />
                )}
              </Link>
            )}
            <span className="badge badge-outline small" style={{ display: "none" }} aria-hidden="true">
              {user?.username}
            </span>
          </div>
        </header>

        <div className="panel-content">
          <Outlet />
        </div>
      </div>
    </div>
  );
}
