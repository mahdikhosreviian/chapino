import { useState, type ChangeEvent } from "react";
import { UploadCloud } from "lucide-react";
import { apiFetch, faErrorMessage, fieldErrors, newKey, uploadChunk } from "../../api/client";
import { formatBytes, toFaDigits } from "../../api/labels";
import type { UploadSession } from "../../api/types";
import { Alert, Field, Modal, Spinner } from "../../components/ui";
import { ErrorNotice } from "../../components/kit";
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

export function StaffUploadModal({
  open,
  orderId,
  orderItemId,
  designFileId,
  onClose,
  onDone,
}: {
  open: boolean;
  orderId: string;
  orderItemId?: string;
  designFileId?: string;
  onClose: () => void;
  onDone: (session: UploadSession) => void | Promise<void>;
}) {
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState({ uploaded: 0, total: 0 });

  const reset = () => {
    setFile(null);
    setError(null);
    setErrors({});
    setProgress({ uploaded: 0, total: 0 });
  };

  const close = () => {
    if (busy) return;
    reset();
    onClose();
  };

  const onFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    setFile(event.target.files?.[0] ?? null);
    if (errors.file) setErrors((prev) => ({ ...prev, file: "" }));
  };

  const upload = async () => {
    setError(null);
    const next: Record<string, string> = {};
    if (!orderId) next.order = "شناسه سفارش مقصد مشخص نیست.";
    if (!file) next.file = "فایل طراحی را انتخاب کنید.";
    if (file && file.size === 0) next.file = "فایل انتخاب‌شده خالی است.";
    setErrors(next);
    if (Object.keys(next).length > 0) return;
    if (!file) return;

    setBusy(true);
    setProgress({ uploaded: 0, total: 0 });
    try {
      const checksum = await sha256Hex(file);
      const session = await apiFetch<UploadSession>("/files/admin/upload-sessions/", {
        method: "POST",
        idempotency: true,
        body: {
          order: orderId,
          order_item: orderItemId || undefined,
          design_file: designFileId || undefined,
          filename: file.name,
          total_size_bytes: file.size,
          expected_checksum_sha256: checksum,
          request_id: newKey(),
        },
      });

      const totalChunks = session.total_chunks;
      const uploaded = new Set(session.uploaded_chunks ?? []);
      setProgress({ uploaded: uploaded.size, total: totalChunks });

      for (let index = 0; index < totalChunks; index += 1) {
        if (uploaded.has(index)) continue;
        const start = index * session.chunk_size_bytes;
        const end = Math.min(file.size, start + session.chunk_size_bytes);
        await uploadChunk(`/files/admin/upload-sessions/${session.id}/chunks/`, index, file.slice(start, end), file.name);
        uploaded.add(index);
        setProgress({ uploaded: uploaded.size, total: totalChunks });
      }

      const completed = await apiFetch<UploadSession>(`/files/admin/upload-sessions/${session.id}/complete/`, {
        method: "POST",
        idempotency: true,
        body: { request_id: newKey() },
      });
      toast.success("فایل با موفقیت بارگذاری و تکمیل شد.");
      reset();
      await onDone(completed);
    } catch (err) {
      setError(err);
      setErrors(fieldErrors(err));
      toast.error(faErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const percent = progress.total > 0 ? Math.round((progress.uploaded / progress.total) * 100) : 0;

  return (
    <Modal
      open={open}
      title="بارگذاری فایل طراحی (کارکنان)"
      size="lg"
      onClose={close}
      footer={
        <>
          <button type="button" className="btn btn-ghost" onClick={close} disabled={busy}>
            انصراف
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void upload()} disabled={busy}>
            {busy ? <Spinner /> : <UploadCloud size={15} />}
            بارگذاری
          </button>
        </>
      }
    >
      <div className="stack">
        {error ? <ErrorNotice error={error} /> : null}
        <Alert tone="info">
          فایل به‌صورت بخش‌بخش (chunked) با بررسی چکسام SHA-256 بارگذاری می‌شود. شناسه سفارش:{" "}
          <span className="mono ltr">{orderId || "—"}</span>
          {designFileId ? (
            <>
              {" "}
              — نسخه جدید روی فایل <span className="mono ltr">{designFileId}</span>
            </>
          ) : (
            " — فایل جدید برای سفارش ساخته می‌شود."
          )}
        </Alert>
        {errors.order ? <span className="field-error">{errors.order}</span> : null}
        <Field label="فایل طراحی" htmlFor="staff-upload-file" required error={errors.file || errors.filename}>
          <input id="staff-upload-file" type="file" className="input" onChange={onFileChange} disabled={busy} />
        </Field>
        {file && (
          <div className="small muted">
            {file.name} — {formatBytes(file.size)}
          </div>
        )}
        {busy && (
          <div className="stack-sm">
            <div className="progress" aria-label="پیشرفت بارگذاری">
              <div className="progress-bar" style={{ width: `${percent}%` }} />
            </div>
            <div className="small muted mono">
              {toFaDigits(progress.uploaded)} / {toFaDigits(progress.total)} بخش ({toFaDigits(percent)}٪)
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
