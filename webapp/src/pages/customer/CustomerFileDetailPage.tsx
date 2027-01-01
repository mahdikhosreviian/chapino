import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, FileText, GitCompare, UploadCloud } from "lucide-react";
import { apiFetch, faErrorMessage, newKey, resolveBackendUrl } from "../../api/client";
import {
  FILE_FORMAT_LABELS,
  formatBytes,
  formatDateTime,
  toFaDigits,
} from "../../api/labels";
import type { DesignFile, DownloadGrantResponse, FileVersion } from "../../api/types";
import {
  Badge,
  EmptyState,
  ErrorBlock,
  Field,
  JsonDetails,
  KeyValue,
  LoadingBlock,
  SmartDataView,
  Spinner,
} from "../../components/ui";
import { DetailTitle, QueryState, Section } from "../../components/kit";
import { useToast } from "../../components/toast";

interface FileVersionComparison {
  design_file_id: string;
  from_version: FileVersion;
  to_version: FileVersion;
  identical_checksum: boolean;
  same_format: boolean;
  size_delta_bytes: number;
  changed_fields: string[];
  from_metadata: unknown;
  to_metadata: unknown;
}

export function CustomerFileDetailPage() {
  const { id = "" } = useParams();
  const toast = useToast();
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [fromVersion, setFromVersion] = useState("");
  const [toVersion, setToVersion] = useState("");
  const [compareRequested, setCompareRequested] = useState(false);

  const fileQuery = useQuery<DesignFile>({
    queryKey: ["customer", "file", id],
    queryFn: () => apiFetch(`/files/${id}/`),
    enabled: Boolean(id),
  });

  const compareQuery = useQuery<FileVersionComparison>({
    queryKey: ["customer", "file-compare", id, fromVersion, toVersion],
    queryFn: () =>
      apiFetch<FileVersionComparison>(`/files/${id}/versions/compare/`, {
        query: { from_version: Number(fromVersion), to_version: Number(toVersion) },
      }),
    enabled: Boolean(id && compareRequested && fromVersion && toVersion && fromVersion !== toVersion),
  });

  const downloadMutation = useMutation({
    mutationFn: (version: FileVersion) =>
      apiFetch<DownloadGrantResponse>(`/files/versions/${version.id}/download-grants/`, {
        method: "POST",
        body: { request_id: newKey() },
        idempotency: true,
      }),
    onMutate: (version) => setDownloadingId(version.id),
    onSuccess: (grant) => {
      const url = resolveBackendUrl(grant.download_url);
      const opened = window.open(url, "_blank", "noopener,noreferrer");
      if (!opened) {
        toast.error("مرورگر پنجره جدید را مسدود کرد. لطفاً اجازه بازکردن پنجره جدید را بدهید و دوباره تلاش کنید.");
      } else {
        toast.success("لینک دانلود یک‌بارمصرف در پنجره جدید باز شد.");
      }
    },
    onError: (error) => toast.error(faErrorMessage(error)),
    onSettled: () => setDownloadingId(null),
  });

  return (
    <QueryState query={fileQuery} loadingLabel="در حال دریافت فایل…">
      {(file) => {
        const versions = file.versions ?? [];
        return (
          <div className="stack-lg">
            <DetailTitle
              backTo="/app/files"
              backLabel="بازگشت به فایل‌های طراحی"
              title={file.display_name}
              badges={<Badge tone="outline">نسخه فعلی {toFaDigits(file.current_version_number)}</Badge>}
              subtitle={`ثبت‌شده در ${formatDateTime(file.created_at)} — آخرین به‌روزرسانی ${formatDateTime(file.updated_at)}`}
              actions={
                <>
                  <Link to={`/app/orders/${file.order_id}`} className="btn btn-sm btn-soft">
                    مشاهده سفارش
                  </Link>
                  <Link
                    to={`/app/files/upload?order=${file.order_id}&design_file=${file.id}`}
                    className="btn btn-sm btn-primary"
                  >
                    <UploadCloud size={15} />
                    بارگذاری نسخه جدید
                  </Link>
                </>
              }
            />

            <Section title="مشخصات فایل">
              <KeyValue
                columns={3}
                items={[
                  { label: "شناسه فایل", value: <span className="mono ltr">{file.id}</span> },
                  { label: "شناسه سفارش", value: <Link to={`/app/orders/${file.order_id}`} className="mono ltr">{file.order_id}</Link> },
                  { label: "قلم سفارش", value: file.order_item_id ? <span className="mono ltr">{file.order_item_id}</span> : "—" },
                  { label: "تعداد نسخه‌ها", value: toFaDigits(versions.length) },
                  { label: "نسخه فعلی", value: toFaDigits(file.current_version_number) },
                  { label: "آخرین به‌روزرسانی", value: formatDateTime(file.updated_at) },
                ]}
              />
            </Section>

            <Section title="نسخه‌های فایل" subtitle="دانلود هر نسخه از طریق لینک یک‌بارمصرف و کوتاه‌مدت انجام می‌شود.">
              {versions.length === 0 ? (
                <EmptyState icon={FileText} title="نسخه‌ای ثبت نشده است" />
              ) : (
                <div className="stack">
                  {versions.map((version) => (
                    <div className="panel panel-pad" key={version.id}>
                      <div className="row-between" style={{ flexWrap: "wrap", gap: 10 }}>
                        <div>
                          <strong>
                            نسخه {toFaDigits(version.version_number)} — {version.original_filename}
                          </strong>
                          <div className="small muted">
                            {FILE_FORMAT_LABELS[version.detected_format] ?? version.detected_format} ·{" "}
                            {formatBytes(version.size_bytes)} · {formatDateTime(version.created_at)}
                          </div>
                        </div>
                        <button
                          type="button"
                          className="btn btn-sm btn-soft"
                          onClick={() => downloadMutation.mutate(version)}
                          disabled={downloadingId === version.id}
                        >
                          {downloadingId === version.id ? <Spinner /> : <Download size={15} />}
                          دریافت فایل
                        </button>
                      </div>
                      <div className="small muted mono ltr" style={{ marginTop: 8, wordBreak: "break-all" }}>
                        sha256: {version.checksum_sha256}
                      </div>
                      {(version.processing_jobs ?? []).length > 0 && (
                        <div className="stack-sm" style={{ marginTop: 10 }}>
                          <div className="small muted">وظایف پردازش فایل</div>
                          {(version.processing_jobs ?? []).map((job, index) => (
                            <div className="row-between small" key={`${job.job_type}-${index}`} style={{ flexWrap: "wrap", gap: 8 }}>
                              <span className="mono">{job.job_type}</span>
                              <span className="row" style={{ gap: 8 }}>
                                <Badge tone={job.status === "completed" || job.status === "succeeded" ? "success" : job.status === "failed" ? "danger" : "info"}>
                                  {job.status}
                                </Badge>
                                {job.error_code && <span style={{ color: "var(--danger)" }}>{job.error_code}</span>}
                                <span className="muted">{formatDateTime(job.finished_at)}</span>
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                      <JsonDetails value={version.checksum} summary="جزئیات چکسام" />
                    </div>
                  ))}
                </div>
              )}
            </Section>

            <Section title="مقایسه نسخه‌ها" subtitle="دو نسخه از همین فایل را از نظر چکسام، قالب، حجم و فراداده مقایسه کنید.">
              <div className="filter-bar">
                <div className="field">
                  <label className="field-label" htmlFor="compare-from">
                    از نسخه
                  </label>
                  <select
                    id="compare-from"
                    className="select"
                    value={fromVersion}
                    onChange={(event) => {
                      setFromVersion(event.target.value);
                      setCompareRequested(false);
                    }}
                  >
                    <option value="">انتخاب نسخه…</option>
                    {versions.map((version) => (
                      <option key={version.id} value={String(version.version_number)}>
                        نسخه {toFaDigits(version.version_number)} — {version.original_filename}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label className="field-label" htmlFor="compare-to">
                    به نسخه
                  </label>
                  <select
                    id="compare-to"
                    className="select"
                    value={toVersion}
                    onChange={(event) => {
                      setToVersion(event.target.value);
                      setCompareRequested(false);
                    }}
                  >
                    <option value="">انتخاب نسخه…</option>
                    {versions.map((version) => (
                      <option key={version.id} value={String(version.version_number)}>
                        نسخه {toFaDigits(version.version_number)} — {version.original_filename}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field" style={{ justifyContent: "flex-end" }}>
                  <button
                    type="button"
                    className="btn btn-soft"
                    onClick={() => setCompareRequested(true)}
                    disabled={!fromVersion || !toVersion || fromVersion === toVersion}
                  >
                    <GitCompare size={15} />
                    مقایسه
                  </button>
                </div>
              </div>
              {fromVersion && toVersion && fromVersion === toVersion && (
                <Field label="" htmlFor="compare-same" error="برای مقایسه، دو نسخه متفاوت انتخاب کنید.">
                  <span id="compare-same" />
                </Field>
              )}
              {compareRequested && compareQuery.isLoading && <LoadingBlock label="در حال مقایسه نسخه‌ها…" />}
              {compareRequested && compareQuery.isError && (
                <ErrorBlock error={compareQuery.error} onRetry={() => void compareQuery.refetch()} />
              )}
              {compareRequested && compareQuery.data && (
                <div className="stack" style={{ marginTop: 12 }}>
                  <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
                    <Badge tone={compareQuery.data.identical_checksum ? "success" : "warn"}>
                      {compareQuery.data.identical_checksum ? "چکسام یکسان" : "چکسام متفاوت"}
                    </Badge>
                    <Badge tone={compareQuery.data.same_format ? "success" : "warn"}>
                      {compareQuery.data.same_format ? "قالب یکسان" : "قالب متفاوت"}
                    </Badge>
                    <Badge tone="outline">
                      اختلاف حجم: <span className="mono">{formatBytes(Math.abs(compareQuery.data.size_delta_bytes))}</span>
                    </Badge>
                  </div>
                  <SmartDataView value={compareQuery.data} />
                </div>
              )}
            </Section>
          </div>
        );
      }}
    </QueryState>
  );
}
