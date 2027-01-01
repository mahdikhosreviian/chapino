import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RefreshCw, UploadCloud } from "lucide-react";
import { apiFetch, faErrorMessage, newKey, resolveBackendUrl } from "../../api/client";
import { FILE_FORMAT_LABELS, formatBytes, formatDateTime, toFaDigits } from "../../api/labels";
import type { DesignFile, DownloadGrantResponse, FileVersion, StaffDesignFile } from "../../api/types";
import { useAuth } from "../../auth/AuthContext";
import { Badge, ErrorBlock, JsonDetails, KeyValue, LoadingBlock, Spinner } from "../../components/ui";
import { DataTable, DetailTitle, Section, type Column } from "../../components/kit";
import { useToast } from "../../components/toast";
import { StaffUploadModal } from "./StaffUploadModal";
import { shortCode } from "./shared";

type StaffFileDetail = StaffDesignFile & Partial<DesignFile> & { order_number?: string };

export function StaffFileDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const queryClient = useQueryClient();
  const { hasPermission } = useAuth();
  const [uploadOpen, setUploadOpen] = useState(false);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);

  const query = useQuery<StaffFileDetail>({
    queryKey: ["staff-file", id],
    queryFn: () => apiFetch<StaffFileDetail>(`/files/admin/files/${id}/`),
    enabled: Boolean(id),
  });

  const downloadMutation = useMutation({
    mutationFn: (version: FileVersion) =>
      apiFetch<DownloadGrantResponse>(`/files/admin/versions/${version.id}/download-grants/`, {
        method: "POST",
        body: { request_id: newKey() },
        idempotency: true,
      }),
    onMutate: (version) => setDownloadingId(version.id),
    onSuccess: (grant) => {
      const url = resolveBackendUrl(grant.download_url);
      const opened = window.open(url, "_blank", "noopener,noreferrer");
      if (!opened) {
        toast.error("پنجره دانلود باز نشد. لطفاً اجازه باز کردن پنجره جدید را در مرورگر فعال کنید.");
      } else {
        toast.success("لینک دانلود امن (یک‌بارمصرف) ایجاد شد.");
      }
    },
    onError: (error) => toast.error(faErrorMessage(error)),
    onSettled: () => setDownloadingId(null),
  });

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["staff-file", id] });
  };

  const canDownload = hasPermission("files.download_designfile");
  const canUpload = hasPermission("files.upload_designfile");

  const columns: Column<FileVersion>[] = [
    {
      key: "version",
      header: "نسخه",
      render: (v) => <span className="mono strong">{toFaDigits(v.version_number)}</span>,
    },
    {
      key: "filename",
      header: "نام فایل",
      render: (v) => <span className="ltr" style={{ wordBreak: "break-all" }}>{v.original_filename}</span>,
    },
    {
      key: "format",
      header: "قالب",
      render: (v) => <Badge tone="info">{FILE_FORMAT_LABELS[v.detected_format] ?? v.detected_format}</Badge>,
    },
    {
      key: "size",
      header: "حجم",
      render: (v) => <span className="mono small">{formatBytes(v.size_bytes)}</span>,
    },
    {
      key: "checksum",
      header: "چکسام SHA-256",
      render: (v) => (
        <span className="mono small ltr" title={v.checksum_sha256}>
          {v.checksum_sha256 ? `${v.checksum_sha256.slice(0, 12)}…` : "—"}
        </span>
      ),
    },
    {
      key: "jobs",
      header: "پردازش‌ها",
      render: (v) => {
        const jobs = v.processing_jobs ?? [];
        if (jobs.length === 0) return <span className="muted">—</span>;
        return (
          <div className="tag-list">
            {jobs.map((job, index) => (
              <Badge key={`${job.job_type}-${index}`} tone={job.status === "completed" || job.status === "succeeded" ? "success" : job.status === "failed" ? "danger" : "info"}>
                {job.job_type}: {job.status}
              </Badge>
            ))}
          </div>
        );
      },
    },
    {
      key: "created",
      header: "زمان بارگذاری",
      render: (v) => <span className="small muted">{formatDateTime(v.created_at)}</span>,
    },
    {
      key: "actions",
      header: "عملیات",
      render: (v) =>
        canDownload ? (
          <button
            type="button"
            className="btn btn-sm btn-soft"
            disabled={downloadingId === v.id}
            onClick={() => downloadMutation.mutate(v)}
          >
            {downloadingId === v.id ? <Spinner /> : <Download size={14} />}
            دریافت فایل
          </button>
        ) : (
          <span className="small muted">بدون مجوز دانلود</span>
        ),
    },
  ];

  return (
    <div className="stack-lg">
      <DetailTitle
        backTo="/console/files"
        backLabel="بازگشت به فایل‌های طراحی"
        title={query.data?.display_name ?? "جزئیات فایل طراحی"}
        subtitle={query.data ? `سفارش ${query.data.order_number ?? query.data.order_id}` : undefined}
        badges={
          query.data ? (
            <Badge tone="info">نسخه فعلی: {toFaDigits(query.data.current_version_number)}</Badge>
          ) : undefined
        }
        actions={
          <>
            <button type="button" className="btn btn-sm btn-soft" onClick={() => void refresh()}>
              <RefreshCw size={14} />
              تازه‌سازی
            </button>
            {query.data && canUpload && (
              <button type="button" className="btn btn-sm btn-primary" onClick={() => setUploadOpen(true)}>
                <UploadCloud size={14} />
                بارگذاری نسخه جدید
              </button>
            )}
          </>
        }
      />

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorBlock error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data ? (
        <>
          <Section title="مشخصات فایل">
            <KeyValue
              columns={2}
              items={[
                {
                  label: "سفارش",
                  value: (
                    <Link to={`/console/orders/${query.data.order_id}`} className="mono">
                      {query.data.order_number ?? query.data.order_id}
                    </Link>
                  ),
                },
                { label: "قلم سفارش", value: shortCode(query.data.order_item_id) },
                { label: "مالک", value: shortCode(query.data.owner_id) },
                { label: "ایجادکننده", value: shortCode(query.data.created_by_id) },
                { label: "نسخه فعلی", value: <span className="mono">{toFaDigits(query.data.current_version_number)}</span> },
                { label: "تعداد نسخه‌ها", value: <span className="mono">{toFaDigits(query.data.versions?.length ?? 0)}</span> },
                { label: "زمان ایجاد", value: formatDateTime(query.data.created_at) },
                { label: "آخرین به‌روزرسانی", value: formatDateTime(query.data.updated_at) },
              ]}
            />
            <div className="btn-row" style={{ marginTop: 14 }}>
              <Link to={`/console/prepress?order=${query.data.order_id}`} className="btn btn-sm btn-soft">
                بررسی پیش از چاپ این سفارش
              </Link>
              <Link to={`/console/orders/${query.data.order_id}`} className="btn btn-sm btn-ghost">
                مشاهده سفارش
              </Link>
            </div>
          </Section>

          <Section
            title="نسخه‌های فایل"
            subtitle="دانلود هر نسخه فقط از طریق لینک امن یک‌بارمصرف و با مجوز files.download_designfile انجام می‌شود."
          >
            <DataTable
              rows={query.data.versions ?? []}
              columns={columns}
              rowKey={(v) => v.id}
              emptyTitle="نسخه‌ای ثبت نشده است"
            />
          </Section>

          <Section title="فراداده خام">
            <JsonDetails value={query.data} summary="نمایش پاسخ کامل سرور" />
          </Section>
        </>
      ) : null}

      {query.data && uploadOpen && (
        <StaffUploadModal
          open
          orderId={query.data.order_id}
          orderItemId={query.data.order_item_id ?? undefined}
          designFileId={query.data.id}
          onClose={() => setUploadOpen(false)}
          onDone={async () => {
            setUploadOpen(false);
            toast.success("نسخه جدید فایل طراحی ثبت شد.");
            await refresh();
          }}
        />
      )}
    </div>
  );
}
