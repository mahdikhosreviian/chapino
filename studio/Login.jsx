import React, { useEffect, useState } from 'react';
import { api, signIn } from './api';
import { digits, number, phone } from './format';

export function Login({ run, busy, onSuccess, clearError }) {
  const [mobile, setMobile] = useState('');
  const [challenge, setChallenge] = useState(null);
  const [now, setNow] = useState(Date.now);
  const remaining = end => Math.max(0, Math.ceil((end - now) / 1000));
  const wait = challenge ? remaining(challenge.resend) : 0;
  const expires = challenge ? remaining(challenge.expires) : 0;
  const counting = wait > 0 || expires > 0;
  useEffect(() => {
    if (!counting) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [counting]);
  function request(value) {
    run(async () => {
      if (!/^\+?\d{10,15}$/.test(value)) throw Error('شماره موبایل را کامل وارد کنید.');
      const result = await api('auth/customer/otp/request/', {phone_number: value});
      const start = Date.now();
      setNow(start);
      setMobile(value);
      setChallenge({id: result.challenge_id, resend: start + (result.resend_after ?? 60) * 1000, expires: start + (result.expires_in ?? 180) * 1000});
    });
  }
  function submit(event) {
    event.preventDefault();
    const value = event.currentTarget.elements.entry.value;
    if (!challenge) return request(phone(value));
    if (expires) run(async () => {
      const code = digits(value.trim());
      if (!/^\d+$/.test(code)) throw Error('کد تأیید را با عدد وارد کنید.');
      signIn(await api('auth/customer/otp/verify/', { challenge_id: challenge.id, code }));
      onSuccess();
    });
  }
  return <form onSubmit={submit}>
    <h2>ورود یا ثبت‌نام</h2>
    {challenge && <p>شمارهٔ موبایل: <bdi dir="ltr">{mobile}</bdi></p>}
    <label>{challenge ? 'کد تأیید' : 'شماره موبایل'}
      <input key={challenge?.id || 'phone'} dir="ltr" autoFocus required name="entry"
        defaultValue={challenge ? '' : mobile} disabled={busy}
        inputMode={challenge ? 'numeric' : 'tel'} autoComplete={challenge ? 'one-time-code' : 'tel'}
        maxLength={challenge ? 16 : 20} placeholder={challenge ? '' : '09123456789'} />
    </label>
    {challenge && <small>{expires ? `${number(expires)} ثانیه تا پایان اعتبار کد` : 'اعتبار کد تمام شد. کد تازه‌ای دریافت کنید.'}</small>}
    <button className="primary" disabled={busy || (!!challenge && !expires)}>
      {busy ? 'در حال بررسی…' : challenge ? 'تأیید کد' : 'دریافت کد ورود'}
    </button>
    {challenge && <div className="tools">
      <button type="button" disabled={busy} onClick={() => { clearError(); setChallenge(null); }}>تغییر شماره</button>
      <button type="button" disabled={busy || wait > 0} onClick={() => request(mobile)}>ارسال مجدد {wait > 0 && `(${number(wait)})`}</button>
    </div>}
  </form>;
}
