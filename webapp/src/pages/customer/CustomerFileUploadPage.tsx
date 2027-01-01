import { useEffect, useMemo, useState, type ChangeEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileUp, UploadCloud } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors, newKey, uploadChunk } from "../../api/client";
import { formatBytes, infoFor, toFaDigits } from "../../api/labels";
import type {
  DesignFile,
  OrderSummary,
  Paginated,
  UploadSession,
} from "../../api/types";
import { Alert, ErrorBlock, Field, LoadingBlock, Spinner } from "../../components/ui";
import { DetailTitle, ErrorNotice, Section } from "../../components/kit";
import { useToast } from "../../components/toast";

async function sha256Hex(file: File): Promise<string | undefined> {
  try {
    if (!globalThis.crypto?.subtle) return undefined;
    const buffer = await file.arrayBuffer();
    const digest = await crypto.subtle.digest("SHA-256", buffer);
    return Array.from(new Uint8Array(digest))
      .map((byte) => byte.toString(16).padStart(2, "0"))
      .join("");
  } catch {
    return undefined;
  }
}

interface UploadProgress {
  sessionId?: string;
  uploadedChunks: number;
  totalChunks: number;
  stage: "idle" | "creating" | "uploading" | "completing" | "done" | "error";
}

const INITIAL_PROGRESS: UploadProgress = {
  uploadedChunks: 0,
  totalChunks: 0,
  stage: "idle",
};

export function CustomerFileUploadPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const toast = useToast();

  const initialOrder = searchParams.get("order") ?? "";
  const initialDesignFile = searchParams.get("design_file") ?? "";

  const [orderId, setOrderId] = useState(initialOrder);
  const [orderSearch, setOrderSearch] = useState("");
  const [designFileId, setDesignFileId] = useState(initialDesignFile);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const [progress, setProgress] = useState<UploadProgress>(INITIAL_PROGRESS);

  useEffect(() => {
    if (initialOrder) setOrderId(initialOrder);
    if (initialDesignFile) setDesignFileId(initialDesignFile);
  }, [initialOrder, initialDesignFile]);

  const ordersQuery = useQuery<Paginated<OrderSummary>>({
    queryKey: ["customer", "orders", "upload-picker", orderSearch],
    queryFn: () =>
      apiFetch("/orders/", { query: { page: 1, ordering: "-created_at", search: orderSearch.trim() || undefined } }),
    staleTime: 20_000,
  });

  const filesQuery = useQuery<Paginated<DesignFile>>({
    queryKey: ["customer", "files", "upload-picker", orderId],
    queryFn: () => apiFetch("/files/", { query: { order: orderId, page: 1 } }),
    enabled: Boolean(orderId),
    staleTime: 15_000,
  });

  const orders = ordersQuery.data?.results ?? [];
  const designFiles = filesQuery.data?.results ?? [];
  const selectedOrder = useMemo(() => orders.find((order) => order.id === orderId), [orders, orderId]);

  const busy = ["creating", "uploading", "completing"].includes(progress.stage);
  const percent =
    progress.totalChunks > 0 ? Math.round((progress.uploadedChunks / progress.totalChunks) * 100) : 0;

  const onFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const next = event.target.files?.[0] ?? null;
    setFile(next);
    if (localErrors.file) setLocalErrors((prev) => ({ ...prev, file: "" }));
  };

  const upload = async () => {
    setError(null);
    const errors: Record<string, string> = {};
    if (!orderId) errors.order = "سفارش مقصد را انتخاب کنید.";
    if (!file) errors.file = "فایل طراحی را انتخاب کنید.";
    if (file && file.size === 0) errors.file = "فایل انتخاب‌شده خالی است.";
    if (Object.keys(errors).length > 0) {
      setLocalErrors(errors);
      return;
    }
    if (!file) return;
    setLocalErrors({});
    setProgress({ ...INITIAL_PROGRESS, stage: "creating" });

    try {
      const checksum = await sha256Hex(file);
      const session = await apiFetch<UploadSession>("/files/upload-sessions/", {
        method: "POST",
        idempotency: true,
        body: {
          order: orderId,
          design_file: designFileId || undefined,
          filename: file.name,
          total_size_bytes: file.size,
          expected_checksum_sha256: checksum,
          request_id: newKey(),
        },
      });

      const totalChunks = session.total_chunks;
      const uploaded = new Set(session.uploaded_chunks ?? []);
      setProgress({
        sessionId: session.id,
        uploadedChunks: uploaded.size,
        totalChunks,
        stage: "uploading",
      });

      for (let index = 0; index < totalChunks; index += 1) {
        if (uploaded.has(index)) continue;
        const start = index * session.chunk_size_bytes;
        const end = Math.min(file.size, start + session.chunk_size_bytes);
        const chunk = file.slice(start, end);
        await uploadChunk(`/files/upload-sessions/${session.id}/chunks/`, index, chunk, file.name);
        uploaded.add(index);
        setProgress({
          sessionId: session.id,
          uploadedChunks: uploaded.size,
          totalChunks,
          stage: "uploading",
        });
      }

      setProgress((prev) => ({ ...prev, stage: "completing" }));
      const completed = await apiFetch<UploadSession>(`/files/upload-sessions/${session.id}/complete/`, {
        method: "POST",
        idempotency: true,
        body: { request_id: newKey() },
      });
      setProgress((prev) => ({ ...prev, stage: "done", uploadedChunks: totalChunks }));
      toast.success("فایل با موفقیت بارگذاری و تکمیل شد.");
      const targetFileId = completed.design_file_id ?? session.design_file_id;
      if (targetFileId) navigate(`/app/files/${targetFileId}`);
      else navigate("/app/files");
    } catch (err) {
      setError(err);
      setProgress((prev) => ({ ...prev, stage: "error" }));
      setLocalErrors(fieldErrors(err));
      toast.error(faErrorMessage(err));
    }
  };

  return (
    <div className="stack-lg" style={{ maxWidth: 900 }}>
      <DetailTitle
        backTo="/app/files"
        backLabel="بازگشت به فایل‌های طراحی"
        title="بارگذاری فایل طراحی"
        subtitle="فایل برای سفارش انتخاب‌شده به‌صورت بخش‌بخش (chunked) و با بررسی چکسام بارگذاری می‌شود."
      />

      <Alert tone="info" title="بارگذاری امن بخش‌بخش">
        فایل به بخش‌های کوچک‌تر تقسیم و هر بخش جداگانه ارسال می‌شود. پذیرش قالب و محتوای فایل توسط سرور بررسی
        می‌شود؛ قالب‌های مجاز را از پیشخوان یا پشتیبانی جویا شوید. اگر برای همان سفارش فایل قبلی دارید، می‌توانید
        نسخه جدید را روی همان فایل ثبت کنید.
      </Alert>

      <Section title="انتخاب سفارش و فایل">
        <div className="stack">
          {error ? <ErrorNotice error={error} /> : null}

          <div className="form-grid">
            <Field
              label="جست‌وجوی سفارش"
              htmlFor="upload-order-search"
              hint="برای پیدا کردن سفارش، شماره سفارش را بنویسید."
            >
              <input
                id="upload-order-search"
                className="input"
                placeholder="شماره سفارش…"
                value={orderSearch}
                onChange={(event) => setOrderSearch(event.target.value)}
              />
            </Field>
            <Field label="سفارش مقصد" htmlFor="upload-order" required error={localErrors.order}>
              <select
                id="upload-order"
                className={`select ${localErrors.order ? "has-error" : ""}`.trim()}
                value={orderId}
                onChange={(event) => {
                  setOrderId(event.target.value);
                  setDesignFileId("");
                }}
              >
                <option value="">
                  {ordersQuery.isLoading ? "در حال بارگذاری سفارش‌ها…" : "انتخاب سفارش…"}
                </option>
                {orders.map((order) => (
                  <option key={order.id} value={order.id}>
                    {order.order_number} — {infoFor("order", order.status).label}
                  </option>
                ))}
              </select>
            </Field>
          </div>

          {!initialOrder && ordersQuery.isError && (
            <ErrorBlock error={ordersQuery.error} onRetry={() => void ordersQuery.refetch()} />
          )}
          {selectedOrder && (
            <div className="small muted">
              سفارش انتخاب‌شده: <strong className="mono">{selectedOrder.order_number}</strong> — وضعیت:{" "}
              <span className="mono">{selectedOrder.status}</span>
            </div>
          )}
          {orderId && !selectedOrder && ordersQuery.isLoading && <LoadingBlock label="در حال دریافت سفارش…" />}
          {orderId && !selectedOrder && !ordersQuery.isLoading && (
            <div className="small muted">
              سفارش انتخاب‌شده در صفحه اول فهرست نیست؛ شناسه آن: <span className="mono ltr">{orderId}</span>
            </div>
          )}

          <Field
            label="فایل طراحی مقصد"
            htmlFor="upload-design-file"
            hint="اگر خالی بماند، فایل جدیدی برای سفارش ساخته می‌شود. برای ارسال نسخه جدید، فایل موجود را انتخاب کنید."
          >
            <select
              id="upload-design-file"
              className="select"
              value={designFileId}
              onChange={(event) => setDesignFileId(event.target.value)}
              disabled={!orderId || filesQuery.isLoading}
            >
              <option value="">
                {filesQuery.isLoading ? "در حال بارگذاری فایل‌های سفارش…" : "ایجاد فایل جدید برای این سفارش"}
              </option>
              {designFiles.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.display_name} — نسخه فعلی {toFaDigits(item.current_version_number)}
                </option>
              ))}
            </select>
          </Field>

          <Field label="فایل طراحی" htmlFor="upload-file" required error={localErrors.file || localErrors.filename}>
            <input
              id="upload-file"
              className="input"
              type="file"
              onChange={onFileChange}
              disabled={busy}
            />
          </Field>
          {file && (
            <div className="note-card">
              <div className="row-between" style={{ flexWrap: "wrap", gap: 8 }}>
                <strong>{file.name}</strong>
                <span className="mono small">{formatBytes(file.size)}</span>
              </div>
              {file.size === 0 && <div className="small" style={{ color: "var(--danger)" }}>فایل خالی است.</div>}
            </div>
          )}

          {progress.stage !== "idle" && (
            <div className="panel panel-pad">
              <div className="row-between" style={{ marginBottom: 8 }}>
                <strong>
                  {progress.stage === "creating" && "در حال ایجاد نشست بارگذاری…"}
                  {progress.stage === "uploading" && "در حال ارسال بخش‌های فایل…"}
                  {progress.stage === "completing" && "در حال نهایی‌سازی و بررسی فایل…"}
                  {progress.stage === "done" && "بارگذاری تکمیل شد"}
                  {progress.stage === "error" && "بارگذاری متوقف شد"}
                </strong>
                {progress.totalChunks > 0 && (
                  <span className="mono small">
                    {toFaDigits(progress.uploadedChunks)} / {toFaDigits(progress.totalChunks)} بخش ({toFaDigits(percent)}٪)
                  </span>
                )}
              </div>
              <div className="progress" aria-hidden="true">
                <div
                  className="progress-bar"
                  style={{ width: `${progress.stage === "done" ? 100 : percent}%` }}
                />
              </div>
              {progress.stage === "done" && (
                <div className="small" style={{ marginTop: 8, color: "var(--success)" }}>
                  <CheckCircle2 size={14} /> فایل با موفقیت تکمیل شد؛ در حال انتقال به صفحه فایل…
                </div>
              )}
              {progress.stage === "error" && (
                <div className="small" style={{ marginTop: 8, color: "var(--danger)" }}>
                  <AlertTriangle size={14} /> در صورت نیاز یک نشست بارگذاری جدید شروع کنید.
                </div>
              )}
            </div>
          )}

          <div className="btn-row">
            <button type="button" className="btn btn-primary" onClick={() => void upload()} disabled={busy}>
              {busy ? <Spinner /> : <UploadCloud size={16} />}
              {busy ? "در حال بارگذاری…" : "شروع بارگذاری"}
            </button>
            <Link to="/app/files" className="btn btn-ghost">
              انصراف
            </Link>
          </div>
          <div className="small muted">
            <FileUp size={13} style={{ verticalAlign: "-2px" }} /> حداکثر حجم و قالب مجاز توسط سیاست فایل سرور
            کنترل می‌شود و در صورت رد شدن، پیام خطای سرور نمایش داده می‌شود.
          </div>
        </div>
      </Section>
    </div>
  );
}
