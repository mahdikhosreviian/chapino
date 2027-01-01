"use client";
import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { UploadCloud, Download } from "lucide-react";
import { api, save, useRead } from "@/lib/api";
import {
  allowed,
  current,
  match,
  number,
  rows,
  type Models,
  type Row,
  type User,
} from "@/lib/domain";
import { Action } from "./Action";
export function DownloadButton({ path, name }: { path: string; name: string }) {
  const [busy, set] = useState(false),
    [message, show] = useState("");
  return (
    <>
      <button
        disabled={busy}
        className="ghost"
        onClick={async () => {
          set(true);
          show("");
          try {
            save(
              await api<Blob>(
                path,
                path.endsWith("download-grants/") ? "POST" : "GET",
                path.endsWith("download-grants/") ? {} : undefined,
                crypto.randomUUID(),
              ),
              name,
            );
          } catch (e) {
            show((e as Error).message);
          } finally {
            set(false);
          }
        }}
      >
        <Download size={16} />
        دریافت فایل
      </button>
      {message && <p role="alert">{message}</p>}
    </>
  );
}
export function Upload({
  user,
  order,
  file,
}: {
  user: User;
  order: string;
  file?: Row;
}) {
  const prefix = user.is_staff ? "files/admin/" : "files/";
  const start = prefix + "upload-sessions/";
  const [selected, select] = useState<File>(),
    [busy, set] = useState(false),
    [message, show] = useState(""),
    [percent, progress] = useState(0);
  const stop = useRef(false);
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  if (!allowed(match(start, "POST")!, user)) return null;
  async function send(blob: File) {
    set(true);
    show("");
    progress(0);
    stop.current = false;
    try {
      if (
        !blob.size ||
        blob.size > Number(process.env.NEXT_PUBLIC_UPLOAD_LIMIT || 104857600) ||
        !/\.(pdf|png|jpe?g|tiff?)$/i.test(blob.name)
      )
        throw Error("حجم یا پسوند فایل مجاز نیست.");
      const hash = Array.from(
        new Uint8Array(
          await crypto.subtle.digest("SHA-256", await blob.arrayBuffer()),
        ),
        (b) => b.toString(16).padStart(2, "0"),
      ).join("");
      const store = [
        "upload",
        user.id,
        order,
        file?.id,
        hash,
        blob.lastModified,
      ].join(":");
      const key = sessionStorage.getItem(store) || crypto.randomUUID();
      sessionStorage.setItem(store, key);
      const init = await api<Models["CustomerUploadSession"]>(
        start,
        "POST",
        {
          order,
          design_file: file?.id,
          order_item: file?.order_item_id,
          filename: blob.name,
          total_size_bytes: blob.size,
          expected_checksum_sha256: hash,
        },
        key,
      );
      const sessionPath = start + init.id + "/";
      const session = await api<Models["CustomerUploadSession"]>(sessionPath);
      if (
        session.status === "failed" ||
        session.status === "cancelled" ||
        Date.parse(session.expires_at) <= Date.now()
      ) {
        sessionStorage.removeItem(store);
        throw Error("نشست پایان یافته است. بارگذاری تازه‌ای آغاز کنید.");
      }
      const size = session.chunk_size_bytes;
      for (let i = 0; i < session.total_chunks; i++) {
        if (stop.current) {
          show("متوقف شد. برای ادامه همین فایل را انتخاب کنید.");
          return;
        }
        if (
          session.status !== "completed" &&
          !session.uploaded_chunks.includes(i)
        )
          await api(
            sessionPath + `chunks/${i}/`,
            "PUT",
            blob.slice(i * size, (i + 1) * size, "application/octet-stream"),
          );
        progress(Math.round((100 * (i + 1)) / session.total_chunks));
      }
      if (session.status !== "completed")
        await api(sessionPath + "complete/", "POST", {}, key + "-finish");
      sessionStorage.removeItem(store);
      select(undefined);
      if (input.current) input.current.value = "";
      show("فایل ثبت شد. نتیجه بررسی را از بخش فایل‌ها دنبال کنید.");
      await client.invalidateQueries();
    } catch (e) {
      show((e as Error).message);
    } finally {
      set(false);
    }
  }
  return (
    <div
      className="drop stack"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if (!busy) select(e.dataTransfer.files[0]);
      }}
    >
      <UploadCloud />
      <strong>{file ? "بارگذاری نسخه جدید" : "ارسال طرح چاپ"}</strong>
      <small>فایل را اینجا رها کنید · PDF، PNG، JPEG، TIFF</small>
      {file && <small>نسخه جدید به تأیید جداگانه نیاز دارد.</small>}
      <input
        ref={input}
        aria-label="انتخاب فایل"
        type="file"
        disabled={busy}
        accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff"
        onChange={(e) => select(e.target.files?.[0])}
      />
      {selected && (
        <small>
          {selected.name} · {number(selected.size)} بایت
        </small>
      )}
      <progress aria-label="پیشرفت بارگذاری" value={percent} max="100" />
      {busy ? (
        <button
          onClick={() => {
            stop.current = true;
          }}
        >
          توقف پس از این قطعه
        </button>
      ) : (
        <button disabled={!selected} onClick={() => selected && send(selected)}>
          شروع یا ادامه بارگذاری
        </button>
      )}
      <small role="status">{message}</small>
    </div>
  );
}
export function Versions({ user, file }: { user: User; file: Row }) {
  const root = `prepress/orders/${file.order_id}/`;
  const path = root + "file-approvals/";
  const reports = useRead(root + "inspections/", !user.is_staff),
    history = useRead(path, !user.is_staff);
  return (
    <>
      {rows(file.versions).map((v) => {
        const download = `files/${user.is_staff ? "admin/" : ""}versions/${v.id}/download-grants/`;
        const inspections = rows(reports.data).filter(
          (i) => i.file_version_id === v.id,
        );
        const approved = rows(history.data).some(
          (a) =>
            a.file_version_id === v.id &&
            a.status === "active" &&
            a.file_checksum_sha256 === v.checksum_sha256,
        );
        const valid = current(file, v);
        const inspected =
          inspections.length > 0 &&
          inspections[0].status !== "requires_revision" &&
          !inspections.some((i) =>
            rows(i.issues).some(
              (issue) =>
                issue.status === "open" && issue.severity === "blocking",
            ),
          );
        return (
          <div className="card stack" key={String(v.id)}>
            <h3>
              نسخه {number(v.version_number)} {valid ? "· جاری" : ""}
            </h3>
            <bdi>{String(v.original_filename)}</bdi>
            <code>{String(v.checksum_sha256)}</code>
            {allowed(match(download, "POST")!, user) && (
              <DownloadButton
                path={download}
                name={String(v.original_filename)}
              />
            )}
            {valid &&
              !user.is_staff &&
              (approved ? (
                <strong>تأیید ثبت شده برای همین نسخه</strong>
              ) : inspected && history.data ? (
                <Action
                  op={match(path, "POST")!}
                  path={path}
                  fixed={{ file_version: v.id }}
                  label="تأیید این نسخه"
                  context={
                    <>
                      <bdi>{String(v.original_filename)}</bdi>
                      <code>{String(v.checksum_sha256)}</code>
                      <p>
                        این تأیید فقط برای نسخه {number(v.version_number)} معتبر
                        است.
                      </p>
                    </>
                  }
                />
              ) : (
                <small>
                  برای تأیید، بررسی همین نسخه و رفع ایرادهای مسدودکننده لازم
                  است.
                </small>
              ))}
          </div>
        );
      })}
      <Upload user={user} order={String(file.order_id)} file={file} />
    </>
  );
}
