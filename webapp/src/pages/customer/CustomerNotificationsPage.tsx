import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Check, CheckCheck, Mail, MessageSquareText, Smartphone } from "lucide-react";
import { apiFetch, faErrorMessage, newKey } from "../../api/client";
import { useDebouncedValue, usePaginated } from "../../api/hooks";
import {
  NOTIFICATION_EVENT_LABELS,
  formatDateTime,
  infoFor,
  toFaDigits,
} from "../../api/labels";
import type {
  NotificationItem,
  NotificationPreference,
} from "../../api/types";
import {
  Alert,
  Badge,
  EmptyState,
  ErrorBlock,
  JsonDetails,
  LoadingBlock,
  PageHead,
  Pagination,
  Spinner,
  Tabs,
} from "../../components/ui";
import { DataTable, type Column } from "../../components/kit";
import { useToast } from "../../components/toast";

const CHANNEL_ICON = {
  in_app: Bell,
  email: Mail,
  sms: Smartphone,
} as const;

function eventLabel(eventType: string): string {
  return NOTIFICATION_EVENT_LABELS[eventType] ?? eventType;
}

export function CustomerNotificationsPage() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<"inbox" | "preferences">("inbox");
  const [search, setSearch] = useState("");
  const debounced = useDebouncedValue(search);
  const [page, setPage] = useState(1);
  const [busyReadId, setBusyReadId] = useState<string | null>(null);
  const [busyPrefKey, setBusyPrefKey] = useState<string | null>(null);

  useEffect(() => {
    setPage(1);
  }, [debounced]);

  const inboxQuery = usePaginated<NotificationItem>(
    ["customer", "notifications", "inbox"],
    "/notifications/",
    { page, ordering: "-created_at", search: debounced.trim() || undefined },
    { enabled: tab === "inbox" },
  );
  const unreadQuery = useQuery<{ unread_count: number }>({
    queryKey: ["customer", "notifications", "unread-count"],
    queryFn: () => apiFetch("/notifications/unread-count/"),
  });
  const prefsQuery = useQuery<NotificationPreference[]>({
    queryKey: ["customer", "notifications", "preferences"],
    queryFn: () => apiFetch<NotificationPreference[]>("/notifications/preferences/"),
    enabled: tab === "preferences",
  });

  const invalidateInbox = () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["customer", "notifications", "inbox"] }),
      queryClient.invalidateQueries({ queryKey: ["customer", "notifications", "unread-count"] }),
      queryClient.invalidateQueries({ queryKey: ["notifications", "unread-count"] }),
    ]);

  const markReadMutation = useMutation({
    mutationFn: (id: string) =>
      apiFetch(`/notifications/${id}/read/`, {
        method: "POST",
      }),
    onMutate: (id) => setBusyReadId(id),
    onSuccess: async () => {
      await invalidateInbox();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
    onSettled: () => setBusyReadId(null),
  });

  const readAllMutation = useMutation({
    mutationFn: () => apiFetch("/notifications/read-all/", { method: "POST" }),
    onSuccess: async () => {
      toast.success("همه اعلان‌ها خوانده‌شده علامت‌گذاری شدند.");
      await invalidateInbox();
    },
    onError: (error) => toast.error(faErrorMessage(error)),
  });

  const preferenceMutation = useMutation({
    mutationFn: (pref: { channel: string; event_type: string | null; is_enabled: boolean }) =>
      apiFetch("/notifications/preferences/", {
        method: "POST",
        body: {
          request_id: newKey(),
          channel: pref.channel,
          event_type: pref.event_type,
          is_enabled: pref.is_enabled,
        },
        idempotency: true,
      }),
    onMutate: (pref) => setBusyPrefKey(`${pref.channel}:${pref.event_type ?? "all"}`),
    onSuccess: async () => {
      toast.success("تنظیمات اعلان ذخیره شد.");
      await queryClient.invalidateQueries({ queryKey: ["customer", "notifications", "preferences"] });
    },
    onError: (error) => toast.error(faErrorMessage(error)),
    onSettled: () => setBusyPrefKey(null),
  });

  const rows = inboxQuery.data?.results ?? [];
  const unreadCount = unreadQuery.data?.unread_count ?? 0;

  const columns: Column<NotificationItem>[] = useMemo(
    () => [
      {
        key: "title",
        header: "اعلان",
        render: (row) => (
          <div style={{ maxWidth: 460 }}>
            <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
              <strong>{row.title}</strong>
              {!row.read_at && <Badge tone="accent" dot>خوانده‌نشده</Badge>}
            </div>
            <div className="small muted" style={{ marginTop: 4, whiteSpace: "pre-wrap" }}>
              {row.body}
            </div>
            <JsonDetails value={row.payload} summary="جزئیات داده اعلان" />
          </div>
        ),
      },
      {
        key: "event",
        header: "رویداد",
        render: (row) => <span className="small">{eventLabel(row.event_type)}</span>,
      },
      {
        key: "source",
        header: "منبع",
        render: (row) => (
          <span className="small muted mono">
            {row.source_type || "—"}
            {row.source_id ? ` / ${row.source_id.slice(0, 8)}…` : ""}
          </span>
        ),
      },
      {
        key: "created",
        header: "زمان",
        render: (row) => <span className="small muted">{formatDateTime(row.created_at)}</span>,
      },
      {
        key: "action",
        header: "عملیات",
        render: (row) =>
          row.read_at ? (
            <span className="small muted">خوانده‌شده در {formatDateTime(row.read_at)}</span>
          ) : (
            <button
              type="button"
              className="btn btn-sm btn-soft"
              disabled={busyReadId === row.id}
              onClick={() => markReadMutation.mutate(row.id)}
            >
              {busyReadId === row.id ? <Spinner /> : <Check size={14} />}
              خوانده شد
            </button>
          ),
      },
    ],
    [busyReadId, markReadMutation],
  );

  const prefs = useMemo(() => {
    const list = prefsQuery.data ?? [];
    return [...list].sort((a, b) => {
      const channelCompare = a.channel.localeCompare(b.channel);
      if (channelCompare !== 0) return channelCompare;
      return (a.event_type ?? "").localeCompare(b.event_type ?? "");
    });
  }, [prefsQuery.data]);

  return (
    <div className="stack-lg">
      <PageHead
        title="اعلان‌ها"
        subtitle="اعلان‌های درون‌برنامه‌ای و تنظیمات کانال‌های اطلاع‌رسانی حساب شما"
        actions={
          tab === "inbox" ? (
            <button
              type="button"
              className="btn btn-soft"
              onClick={() => readAllMutation.mutate()}
              disabled={readAllMutation.isPending || unreadCount === 0}
            >
              {readAllMutation.isPending ? <Spinner /> : <CheckCheck size={16} />}
              علامت‌گذاری همه به‌عنوان خوانده‌شده
            </button>
          ) : undefined
        }
      />

      <Alert tone="info" title="وضعیت ارسال اعلان‌ها در این محیط">
        اعلان‌های درون‌برنامه‌ای در پنل شما نمایش داده می‌شوند. ارسال واقعی ایمیل و پیامک تا فعال‌سازی رسمی
        سرویس‌های ارائه‌دهنده غیرفعال است (fail-closed)؛ تغییر تنظیمات کانال به معنی ارسال فوری نیست و تحویل
        اعلان‌های ایمیل/پیامک ممکن است در وضعیت «ردشده (غیرفعال)» باقی بماند.
      </Alert>

      <Tabs
        tabs={[
          { id: "inbox", label: "صندوق اعلان‌ها", icon: Bell, count: unreadCount },
          { id: "preferences", label: "تنظیمات کانال‌ها", icon: Smartphone },
        ]}
        active={tab}
        onChange={(value) => setTab(value as "inbox" | "preferences")}
      />

      {tab === "inbox" ? (
        <>
          <div className="filter-bar">
            <div className="field grow">
              <label className="field-label" htmlFor="notifications-search">
                جست‌وجو
              </label>
              <input
                id="notifications-search"
                className="input"
                placeholder="عنوان یا متن اعلان…"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
            <div className="field" style={{ justifyContent: "flex-end" }}>
              <span className="badge badge-accent">
                خوانده‌نشده: <span className="mono">{toFaDigits(unreadQuery.data?.unread_count ?? 0)}</span>
              </span>
            </div>
          </div>

          <section className="panel">
            {inboxQuery.isLoading ? (
              <LoadingBlock />
            ) : inboxQuery.isError ? (
              <ErrorBlock error={inboxQuery.error} onRetry={() => void inboxQuery.refetch()} />
            ) : rows.length === 0 ? (
              <EmptyState
                icon={Bell}
                title="اعلانی وجود ندارد"
                description="با تغییر وضعیت سفارش‌ها، پیش‌فاکتورها و فایل‌ها، اعلان‌های مرتبط در این بخش نمایش داده می‌شوند."
              />
            ) : (
              <>
                <DataTable rows={rows} columns={columns} rowKey={(row) => row.id} />
                <div style={{ padding: "0 16px 14px" }}>
                  <Pagination
                    page={page}
                    count={inboxQuery.data?.count}
                    hasNext={Boolean(inboxQuery.data?.next)}
                    hasPrevious={Boolean(inboxQuery.data?.previous)}
                    onPage={setPage}
                  />
                </div>
              </>
            )}
          </section>
        </>
      ) : (
        <section className="panel panel-pad">
          <div className="panel-head">
            <div>
              <h2 className="panel-title">تنظیمات اعلان‌ها</h2>
              <p className="panel-sub">
                برای هر کانال و رویداد می‌توانید دریافت اعلان را فعال یا غیرفعال کنید. ردیف‌های بدون رویداد
                («همه رویدادها») به‌عنوان تنظیم پیش‌فرض کانال عمل می‌کنند.
              </p>
            </div>
          </div>

          {prefsQuery.isLoading ? (
            <LoadingBlock />
          ) : prefsQuery.isError ? (
            <ErrorBlock error={prefsQuery.error} onRetry={() => void prefsQuery.refetch()} />
          ) : prefs.length === 0 ? (
            <EmptyState
              icon={MessageSquareText}
              title="تنظیماتی برای نمایش نیست"
              description="پس از ایجاد تنظیمات پیش‌فرض اعلان توسط سامانه، گزینه‌ها در این بخش قابل تغییر هستند."
            />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>کانال</th>
                    <th>رویداد</th>
                    <th>وضعیت</th>
                    <th>آخرین به‌روزرسانی</th>
                    <th>تغییر</th>
                  </tr>
                </thead>
                <tbody>
                  {prefs.map((pref) => {
                    const Icon = CHANNEL_ICON[pref.channel as keyof typeof CHANNEL_ICON] ?? Bell;
                    const key = `${pref.channel}:${pref.event_type ?? "all"}`;
                    return (
                      <tr key={pref.id}>
                        <td>
                          <span className="row" style={{ gap: 8 }}>
                            <Icon size={15} />
                            {infoFor("notification_channel", pref.channel).label}
                          </span>
                        </td>
                        <td>{pref.event_type ? eventLabel(pref.event_type) : "همه رویدادها (پیش‌فرض کانال)"}</td>
                        <td>
                          <Badge tone={pref.is_enabled ? "success" : "neutral"} dot>
                            {pref.is_enabled ? "فعال" : "غیرفعال"}
                          </Badge>
                        </td>
                        <td className="small muted">{formatDateTime(pref.updated_at)}</td>
                        <td>
                          <button
                            type="button"
                            className="btn btn-sm btn-soft"
                            disabled={busyPrefKey === key}
                            onClick={() =>
                              preferenceMutation.mutate({
                                channel: pref.channel,
                                event_type: pref.event_type,
                                is_enabled: !pref.is_enabled,
                              })
                            }
                          >
                            {busyPrefKey === key ? <Spinner /> : pref.is_enabled ? "غیرفعال کردن" : "فعال کردن"}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
