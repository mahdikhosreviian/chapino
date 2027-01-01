import React, { useEffect, useState } from 'react';
import { FileText, PenTool, Upload, X } from 'lucide-react';
import './artwork.css';

const methods = [
  { mode: 'upload', label: 'طرح آماده دارم', Icon: Upload },
  { mode: 'studio', label: 'طراحی توسط چاپینو', Icon: PenTool },
];
const accept = '.pdf,.png,.jpg,.jpeg,.tif,.tiff';
const maxBytes = 40 * 1024 * 1024;

function fileSize(bytes) {
  const mb = bytes >= 1024 * 1024;
  const size = mb ? bytes / (1024 * 1024) : Math.max(1, Math.ceil(bytes / 1024));
  return size.toLocaleString('fa-IR', { maximumFractionDigits: 1 }) + (mb ? ' مگابایت' : ' کیلوبایت');
}

function FileInfo({ file, filename, size_bytes }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    if (!file || !/\.(png|jpe?g)$/i.test(file.name)) {
      setUrl('');
      return;
    }
    const preview = URL.createObjectURL(file);
    setUrl(preview);
    return () => URL.revokeObjectURL(preview);
  }, [file]);
  return (
    <div className="design-file">
      {url ? <img src={url} onError={() => setUrl('')} alt="پیش‌نمایش طرح" /> : <FileText size={24} />}
      <div><bdi>{file?.name || filename}</bdi><small>{fileSize(file?.size || size_bytes)}</small></div>
    </div>
  );
}

export function ArtworkFields({ value, onChange }) {
  const { mode, file, brief } = value;
  const [error, setError] = useState('');
  function selectFile(event) {
    const next = event.target.files[0];
    if (!next) return;
    let message = '';
    if (!/\.(pdf|png|jpe?g|tiff?)$/i.test(next.name)) message = 'فرمت فایل باید PDF، JPG، PNG یا TIFF باشد.';
    else if (!next.size) message = 'فایل خالی است. یک فایل دیگر انتخاب کنید.';
    else if (next.size > maxBytes) message = 'حجم فایل باید حداکثر ۴۰ مگابایت باشد.';
    setError(message);
    if (message) event.target.value = '';
    onChange({ mode, file: message ? null : next });
  }
  return (
    <fieldset className="design">
      <legend>طرح چاپی <sup>*</sup></legend>
      <div className="design-options">
        {methods.map(({ mode: id, label, Icon }) => (
          <label key={id}>
            <input type="radio" name="design_mode" value={id} required checked={mode === id}
              onChange={() => { setError(''); onChange({ mode: id }); }} />
            <Icon size={18} aria-hidden="true" />{label}
          </label>
        ))}
      </div>
      {mode === 'upload' && (
        <div className="design-panel">
          {file && (
            <div className="design-selected">
              <FileInfo file={file} />
              <button className="icon" type="button" aria-label="حذف فایل طرح" onClick={() => onChange({ mode })}><X size={18} /></button>
            </div>
          )}
          <label className="design-picker" key={file ? 'replace' : 'choose'}>
            <Upload size={18} />{file ? 'تغییر فایل' : 'انتخاب فایل طرح'}
            <input type="file" name="design_file" accept={accept} onChange={selectFile}
              required={!file} aria-describedby="design-hint" />
          </label>
          <small id="design-hint">یک فایل <bdi>PDF، JPG، PNG</bdi> یا <bdi>TIFF</bdi> تا ۴۰ مگابایت. فایل همراه درخواست ارسال می‌شود.</small>
          {error && <p role="alert">{error}</p>}
        </div>
      )}
      {mode === 'studio' && (
        <div className="design-panel">
          <label>توضیحات برای طراح (اختیاری)
            <textarea name="design_brief" maxLength={1000} rows={3} value={brief || ''}
              onChange={e => onChange({ mode, brief: e.target.value })}
              placeholder="مثلاً زمینه سرمه‌ای، لوگو در مرکز و شماره تماس پایین طرح" />
          </label>
          <small>متن، رنگ و سبک دلخواهتان را بنویسید. هزینهٔ طراحی پس از بررسی اعلام می‌شود.</small>
        </div>
      )}
    </fieldset>
  );
}

export function designLabel(artwork) {
  return artwork?.mode === 'upload' ? 'طرح مشتری' : artwork?.mode === 'studio' ? 'طراحی توسط چاپینو' : '—';
}

export function ArtworkDetails({ artwork }) {
  if (!artwork?.mode) return null;
  return (
    <div className="design-details">
      <strong>{designLabel(artwork)}</strong>
      {artwork.mode === 'upload' && <FileInfo {...artwork} />}
      {artwork.brief && <p>{artwork.brief}</p>}
    </div>
  );
}
