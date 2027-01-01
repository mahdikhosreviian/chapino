import React, { useRef, useState } from 'react';
import { Check, Download, FileText, RefreshCw, Upload } from 'lucide-react';
import { api } from './api';
import { Resource } from './AccountData';
import { dateTime, number } from './format';

const blocked = new Set(['cancelled', 'completed', 'rejected', 'refunded', 'refund_pending', 'cancellation_requested']);
const labels = { passed: 'بررسی شد', issues_found: 'دارای موارد قابل بررسی', requires_revision: 'نیاز به اصلاح' };

async function download(version) {
  const result = await api(`files/versions/${version.id}/download-grants/`, {});
  const url = new URL(result.download_url, location.origin);
  if (url.origin !== location.origin || !url.pathname.startsWith('/api/v1/files/download-grants/')) throw Error('پیوند دریافت فایل معتبر نیست.');
  const link = document.createElement('a');
  link.href = url.href;
  link.download = version.original_filename;
  link.click();
}

function Revision({ order, design, run, reload }) {
  const [file, change] = useState(null);
  const [progress, setProgress] = useState(0);
  const pending = useRef(null);
  const input = useRef(null);
  function reset() {
    pending.current = null;
    change(null);
    setProgress(0);
    if (input.current) input.current.value = '';
  }
  function send(event) {
    event.preventDefault();
    run(async () => {
      if (!file?.size || !/\.(png|jpe?g|pdf|tiff?)$/i.test(file.name)) throw Error('یک فایل غیرخالی با فرمت PDF، JPG، PNG یا TIFF انتخاب کنید.');
      if (file.size > 100 * 1024 * 1024) throw Error('حجم نسخهٔ جدید باید حداکثر ۱۰۰ مگابایت باشد.');
      const path = 'files/upload-sessions/';
      const designId = design?.id ?? null;
      let record = pending.current;
      if (record && (
        record.order !== order || record.design !== designId ||
        record.filename !== file.name || record.size !== file.size ||
        record.session.status !== 'in_progress' ||
        !(Date.parse(record.session.expires_at) > Date.now())
      )) {
        record = null;
        pending.current = null;
      }
      try {
        if (!record) {
          const session = await api(path, {
            order, design_file: design?.id, filename: file.name, total_size_bytes: file.size,
          });
          record = pending.current = { session, order, design: designId, filename: file.name, size: file.size };
        }
        const { session } = record;
        const base = `${path}${session.id}/`;
        const total = session.total_chunks;
        const uploaded = new Set(Array.isArray(session.uploaded_chunks) ? session.uploaded_chunks : []);
        const update = () => setProgress(total ? Math.round(100 * uploaded.size / total) : 0);
        update();
        for (let i = 0; i < total; i++) {
          if (uploaded.has(i)) continue;
          const start = session.chunk_size_bytes * i;
          await api(`${base}chunks/${i}/`, file.slice(start, start + session.chunk_size_bytes), {method: 'PUT'});
          uploaded.add(i);
          session.uploaded_chunks = [...uploaded];
          update();
        }
        await api(`${base}complete/`, {});
        reset();
        reload();
      } catch (error) {
        if (error.status >= 400 && error.status < 500 && error.status !== 401 && error.status !== 429) reset();
        throw error;
      }
    }, 'فایل برای بررسی ارسال شد.');
  }
  return <details className="file-actions">
    <summary><Upload size={16} /> {design ? 'ارسال نسخهٔ اصلاح‌شده' : 'افزودن فایل چاپ'}</summary>
    <form onSubmit={send}>
      <small>PDF، JPG، PNG یا TIFF تا ۱۰۰ مگابایت. {design && 'نسخهٔ جدید به تأیید مجدد نیاز دارد.'}</small>
      <label>فایل چاپ<input ref={input} type="file" required accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff" onChange={event => {
        change(event.target.files[0] ?? null);
        pending.current = null;
        setProgress(0);
      }} /></label>
      {!!progress && <progress value={progress} max={100} aria-label="پیشرفت ارسال فایل" />}
      <button className="primary">{progress ? 'ادامه و ثبت فایل' : 'ارسال فایل'}</button>
    </form>
  </details>;
}

function CurrentFile({ design, order, approvals, inspections, run, reload }) {
  const version = design.versions.find(v => v.version_number === design.current_version_number);
  if (!version) return <p>نسخهٔ جاری در دسترس نیست.</p>;
  const approved = approvals.find(a => a.file_version_id === version.id && a.status === 'active');
  const checks = inspections.filter(entry => entry.file_version_id === version.id);
  const issues = checks.flatMap(c => c.issues).filter(issue => issue.status === 'open');
  const inspection = checks[0];
  const job = version.processing_jobs.find(j => j.job_type === 'basic_processing');
  const canApprove = inspection && job?.status === 'succeeded' && inspection.status !== 'requires_revision' && !issues.some(i => i.severity === 'blocking');
  const consent = `نسخهٔ ${number(version.version_number)} فایل «${version.original_filename}» را بررسی کردم و برای چاپ تأیید می‌کنم.`;
  const editable = !blocked.has(order.status);
  return <div className="account-card">
    <strong><bdi>{version.original_filename}</bdi></strong>
    <p>نسخهٔ {number(version.version_number)} · {dateTime(version.created_at)}</p>
    <button className="reuse" onClick={() => run(() => download(version))}><Download size={16} /> دریافت فایل</button>
    <p>{labels[inspection?.status] || (job?.status === 'failed' ? 'بررسی فایل ناموفق بود.' : 'در انتظار بررسی فایل')}</p>
    {inspection?.source === 'manual' && inspection.summary && <p>{inspection.summary}</p>}
    {issues.map(issue => <p key={issue.id}>{issue.severity === 'blocking' && 'نیاز به اصلاح: '}{issue.title} · {issue.description}</p>)}
    {approved ? <strong className="approved"><Check size={16} /> تأیید شد · {dateTime(approved.approved_at)}</strong>
      : editable && canApprove && <form onSubmit={e => {
        e.preventDefault();
        run(async () => {
          await api(`prepress/orders/${order.id}/file-approvals/`, { file_version: version.id, approval_text: consent });
          reload();
        }, 'تأیید طرح ثبت شد.');
      }}>
        <label><input type="checkbox" required /> {consent}</label>
        <button className="primary">تأیید طرح برای چاپ</button>
      </form>}
    {editable && <Revision order={order.id} design={design} run={run} reload={reload} />}
  </div>;
}

export function OrderFiles({ order, run }) {
  const [open, setOpen] = useState(false);
  return <section>
    <button className="reuse" aria-expanded={open} onClick={() => setOpen(!open)}><FileText size={18} /> فایل‌ها و تأیید طرح چاپ</button>
    {open && <Resource path={`files/?order=${order.id}`} all>{(files, reload) => <>
      <button onClick={reload}><RefreshCw size={15} /> تازه‌سازی وضعیت فایل‌ها</button>
      {!files.length ? <p>هنوز فایلی برای این سفارش آماده نشده است.</p> : (
        <Resource path={`prepress/orders/${order.id}/inspections/`} all>{inspections =>
          <Resource path={`prepress/orders/${order.id}/file-approvals/`}>{approvals =>
            files.map(design => <CurrentFile key={design.id} {...{ design, order, approvals, inspections, run, reload }} />)
          }</Resource>
        }</Resource>
      )}
      {!blocked.has(order.status) && <Revision order={order.id} run={run} reload={reload} />}
    </>}</Resource>}
  </section>;
}
