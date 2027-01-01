import React, { useState } from 'react';
import { Check, MapPin, Plus } from 'lucide-react';
import { api } from './api';
import { digits, phone } from './format';
import { Resource } from './AccountData';

const path = 'customers/me/addresses/';

export function Address({ address }) {
  return <div className="address-text">
    <strong>{address.receiver_name} · <bdi dir="ltr">{address.receiver_phone}</bdi></strong>
    <span>{address.province}، {address.city}، {address.address_line}</span>
    <small>کد پستی: <bdi>{address.postal_code}</bdi></small>
  </div>;
}

function AddressForm({ initial, save, cancel }) {
  const [error, setError] = useState('');
  function submit(event) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    for (const key in data) data[key] = data[key].trim();
    data.receiver_phone = phone(data.receiver_phone);
    data.postal_code = digits(data.postal_code).replace(/[\s-]/g, '');
    data.is_default = !!data.is_default;
    if (!data.receiver_name || !data.province || !data.city || !data.address_line) return setError('نام گیرنده و نشانی را کامل کنید.');
    if (!/^\+?\d{10,15}$/.test(data.receiver_phone)) return setError('شماره تماس گیرنده را بررسی کنید.');
    if (!/^\d{10}$/.test(data.postal_code)) return setError('کد پستی باید ۱۰ رقم باشد.');
    setError('');
    save(data);
  }
  return <form className="account-card" onSubmit={submit}>
    <h3>{initial?.id ? 'ویرایش نشانی' : 'نشانی جدید'}</h3>
    <label>عنوان (اختیاری)<input name="label" defaultValue={initial?.label} maxLength={50} placeholder="مثلاً دفتر مرکزی" /></label>
    <div className="form-pair">
      <label>نام گیرنده<input required name="receiver_name" defaultValue={initial?.receiver_name} maxLength={150} autoComplete="name" /></label>
      <label>شماره تماس<input required name="receiver_phone" dir="ltr" type="tel" defaultValue={initial?.receiver_phone} maxLength={20} autoComplete="tel" /></label>
      <label>استان<input required name="province" defaultValue={initial?.province} maxLength={100} autoComplete="address-level1" /></label>
      <label>شهر<input required name="city" defaultValue={initial?.city} maxLength={100} autoComplete="address-level2" /></label>
    </div>
    <label>نشانی کامل<textarea required name="address_line" maxLength={1000} defaultValue={initial?.address_line} autoComplete="street-address" placeholder="خیابان، کوچه، پلاک و واحد" /></label>
    <label>کد پستی<input required name="postal_code" dir="ltr" inputMode="numeric" defaultValue={initial?.postal_code} maxLength={20} autoComplete="postal-code" /></label>
    <label><input type="checkbox" name="is_default" defaultChecked={initial?.is_default} /> نشانی پیش‌فرض</label>
    {error && <p role="alert">{error}</p>}
    <div className="tools"><button type="button" onClick={cancel}>انصراف</button><button className="primary">ذخیره نشانی</button></div>
  </form>;
}

export function Addresses({ run, checkout, complete }) {
  const [edit, setEdit] = useState(null);
  const [selected, select] = useState('');
  const [removing, remove] = useState(null);
  return <Resource path={path} all>{(list, reload) => {
    const chosen = list.find(a => a.id === selected) || list.find(a => a.is_default) || list[0];
    if (edit) return <AddressForm initial={edit} cancel={() => setEdit(null)} save={data => run(async () => {
      const item = await api(edit.id ? `${path}${edit.id}/` : path, data, { method: edit.id ? 'PATCH' : 'POST' });
      select(item.id);
      setEdit(null);
      reload();
    }, 'نشانی ذخیره شد.')} />;
    return <section className="addresses">
      <h3><MapPin size={18} /> {checkout ? 'انتخاب نشانی تحویل' : 'نشانی‌های من'}</h3>
      {!list.length && <p>برای تحویل سفارش، نشانی گیرنده را ثبت کنید.</p>}
      {list.map(item => <div key={item.id} className="account-card">
        <label className="address-choice">
          {checkout && <input type="radio" name="delivery-address" checked={chosen?.id === item.id} onChange={() => select(item.id)} />}
          {item.label || 'نشانی تحویل'}{item.is_default && <small> · پیش‌فرض</small>}
        </label>
        <Address address={item} />
        <div className="inline-actions">
          <button onClick={() => { remove(null); setEdit(item); }}>ویرایش</button>
          {!checkout && !item.is_default && <button onClick={() => run(async () => {
            await api(`${path}${item.id}/`, { is_default: true }, { method: 'PATCH' });
            reload();
          }, 'نشانی پیش‌فرض تغییر کرد.')}>انتخاب پیش‌فرض</button>}
          {!checkout && <button className="danger" onClick={() => remove(item.id)}>حذف</button>}
        </div>
        {removing === item.id && <div className="confirm-box">این نشانی حذف شود؟
          <div className="inline-actions"><button onClick={() => remove(null)}>انصراف</button>
            <button className="danger" onClick={() => run(async () => {
              await api(`${path}${item.id}/`, undefined, { method: 'DELETE' });
              remove(null);
              reload();
            }, 'نشانی حذف شد.')}>تأیید حذف</button></div>
        </div>}
      </div>)}
      <button className="reuse" onClick={() => { remove(null); setEdit({ is_default: !list.length }); }}><Plus size={17} /> افزودن نشانی</button>
      {checkout && chosen && <button className="primary" onClick={() => complete(chosen)}><Check size={18} /> ثبت نهایی سفارش</button>}
    </section>;
  }}</Resource>;
}

function ProfileForm({ profile, run, reload }) {
  const [type, setType] = useState(profile.customer_type);
  return <form onSubmit={event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    run(async () => {
      await api('customers/me/', data, { method: 'PATCH' });
      reload();
    }, 'اطلاعات حساب ذخیره شد.');
  }}>
    <h3>مشخصات حساب · <bdi dir="ltr">{profile.phone_number}</bdi></h3>
    <div className="form-pair">
      <label>نام<input name="first_name" maxLength={150} defaultValue={profile.first_name} /></label>
      <label>نام خانوادگی<input name="last_name" maxLength={150} defaultValue={profile.last_name} /></label>
    </div>
    <label>ایمیل<input name="email" dir="ltr" type="email" defaultValue={profile.email} /></label>
    <label>نوع حساب<select name="customer_type" value={type} onChange={e => setType(e.target.value)}>
      <option value="individual">حقیقی</option><option value="legal">حقوقی</option>
    </select></label>
    <label>نام شرکت{type === 'individual' && ' (اختیاری)'}<input name="company_name" maxLength={255} required={type === 'legal'} defaultValue={profile.company_name} /></label>
    <button className="primary">ذخیره اطلاعات</button>
  </form>;
}

export function Profile({ run }) {
  return <Resource path="customers/me/">{(profile, reload) => <ProfileForm profile={profile} run={run} reload={reload} />}</Resource>;
}
