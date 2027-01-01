import React, {useEffect, useState} from 'react';
import {ArrowRight, ClipboardList, FileText, Headphones, LogOut, Package, RefreshCw, ShieldCheck} from 'lucide-react';
import {api, allPages, catalog, signIn, logout} from './api';
import {dateTime, digits, money, number, show} from './format';
import {status} from './AccountData';
import './staff.css';

const sections = [
  ['استعلام‌ها', 'pricing/admin/quote-requests/', ClipboardList],
  ['پیشنهادهای قیمت', 'pricing/admin/quotes/', FileText],
  ['سفارش‌ها', 'orders/admin/', Package],
  ['پشتیبانی', 'support/admin/tickets/', Headphones],
];

function StaffLogin({enter}) {
  const [challenge, setChallenge] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setError('');
    try {
      if (!challenge) {
        const result = await api('auth/staff/login/', {username:form.get('username').trim(), password:form.get('password')});
        setChallenge(result.challenge_id);
      } else {
        const data = await api('auth/staff/otp/verify/', {challenge_id:challenge, code:digits(form.get('code').trim())});
        if (!data.user?.is_staff || !data.access) throw Error('دسترسی کارکنان لازم است.');
        signIn(data); enter(data.user);
      }
    } catch (e) {
      setError(e.status === 401 ? (challenge ? 'کد نامعتبر یا منقضی است.' : 'نام کاربری یا رمز عبور درست نیست.') : e.message);
    } finally { setBusy(false); }
  }
  return <main className="staff-entry wrap">
    <form className="staff-box" onSubmit={submit}>
      <ShieldCheck size={34}/><h1>ورود کارکنان</h1>
      <p>{challenge ? 'کد یک‌بارمصرف ارسال‌شده را وارد کنید.' : 'با حساب کاری خود وارد پنل چاپینو شوید.'}</p>
      {challenge ? <label>کد تأیید<input key="otp" name="code" dir="ltr" autoFocus required autoComplete="one-time-code" inputMode="numeric"/></label> : <>
        <label>نام کاربری<input name="username" dir="ltr" required autoComplete="username"/></label>
        <label>رمز عبور<input name="password" dir="ltr" type="password" required autoComplete="current-password"/></label>
      </>}
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'در حال بررسی…' : challenge ? 'ورود به پنل' : 'دریافت کد تأیید'}</button>
      {challenge && <button type="button" disabled={busy} onClick={()=>{setChallenge(null);setError('')}}>بازگشت و درخواست کد تازه</button>}
    </form>
    <div className="staff-cover"><img src="/photos/press.webp" alt=""/><strong>مدیریت سفارش‌های چاپینو</strong></div>
  </main>;
}

function useLoad(path, version, messages=false) {
  const [result, setResult] = useState({});
  useEffect(()=>{
    const controller = new AbortController();
    const {signal} = controller;
    setResult({});
    Promise.all([api(path, undefined, {signal}), messages ? allPages(path+'messages/',signal) : []])
      .then(([data, thread])=>{if(!signal.aborted) setResult({data, thread})})
      .catch(e=>{if(!signal.aborted) setResult({error:e.message})});
    return ()=>controller.abort();
  },[path,version,messages]);
  return result;
}

const title = (row, products) => row.subject || row.order_number || row.quote_number || products[row.product_id] || `استعلام ${row.id.slice(0,8)}`;
const stateLabel = row => status[row.status] || row.status;
const customerOf = row => row.customer ?? row.customer_id ?? '';
const lineName = (item, products) => item.target_name || item.product_name || products[item.product_id];

function Details({section, path, products, back, changed}) {
  const [version, refresh] = useState(0);
  const {data, thread, error} = useLoad(path,version,section===3);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [failure, setFailure] = useState('');
  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const action = event.nativeEvent.submitter.value;
    const text = form.get('text').trim();
    if (!text && action!=='issue') return setFailure('متن را وارد کنید.');
    const actions = {
      issue: [{decision_reason:text}, 'صدور قیمت بر اساس مشخصات ثبت‌شده', 'قیمت صادر شد.'],
      reject: [{reason:text}, 'رد استعلام', 'استعلام رد شد.'],
      messages: [{body:text,is_internal_note:false}, 'ارسال پاسخ به مشتری', 'پاسخ ثبت شد.'],
      notes: [{body:text,visibility:'internal'}, 'ثبت یادداشت داخلی', 'یادداشت ثبت شد.'],
    };
    const [payload, prompt, success] = actions[action];
    if (!window.confirm(`${prompt} را تأیید می‌کنید؟`)) return;
    setBusy(true); setFailure(''); setNotice('');
    try {
      await api(path+action+'/',payload);
      setNotice(success); changed(); refresh(v=>v+1);
    } catch(e) { setFailure(e.message); }
    finally { setBusy(false); }
  }
  const deciding = section===0 && ['submitted','reviewing'].includes(data?.status);
  return <article className="staff-box">
    <button onClick={back} disabled={busy}><ArrowRight size={17}/>بازگشت به فهرست</button>
    {notice && <p role="status">{notice}</p>}
    {error ? <p role="alert">{error}</p> : !data ? <p>در حال دریافت…</p> : <>
      <h2>{title(data,products)}</h2><span>{stateLabel(data)} · {dateTime(data.created_at)}</span>
      <small>شناسه: <bdi>{data.id}</bdi></small>
      {customerOf(data) && <small>شناسه مشتری: <bdi>{customerOf(data)}</bdi></small>}
      {data.grand_total_toman != null && <strong>مبلغ نهایی: {money(data.grand_total_toman)}</strong>}
      {data.valid_until && <p>معتبر تا {dateTime(data.valid_until)}</p>}
      {Object.entries(data.requested_attributes || {}).map(([key,value])=><div key={key}><bdi>{key}</bdi> : {show(value)}</div>)}
      {data.artwork && <p>{data.artwork.mode==='studio' ? `طراحی چاپینو: ${data.artwork.brief || 'بدون توضیح'}` : `فایل مشتری: ${data.artwork.filename}`}</p>}
      <p>{data.description || (typeof data.notes==='string' && data.notes) || data.decision_reason}</p>
      {(data.items || data.lines || []).map((item,i)=><p key={i}>{lineName(item, products) || `ردیف ${number(i+1)}`} · تیراژ {number(item.quantity)} {item.line_total_toman != null && money(item.line_total_toman)}</p>)}
      {(Array.isArray(data.notes)?data.notes:thread).map(message=><div className="staff-message" key={message.id}>
        <small>{message.is_internal_note || message.visibility==='internal' ? 'داخلی · ' : ''}{dateTime(message.created_at)}</small><p>{message.body}</p>
      </div>)}
      {(deciding || section===2 || (section===3 && data.status!=='closed')) && <form onSubmit={submit}>
        <label>{deciding?'توضیح تصمیم (برای رد الزامی است)':section===2?'یادداشت داخلی سفارش':'پاسخ به مشتری'}
          <textarea name="text" maxLength={2000} required={!deciding} rows={3}/></label>
        {failure && <p role="alert">{failure}</p>}
        <div className="tools"><button disabled={busy} className="primary" value={deciding?'issue':section===2?'notes':'messages'}>{deciding?'صدور قیمت طبق تعرفه':section===2?'ثبت یادداشت':'ارسال پاسخ'}</button>
          {deciding && <button disabled={busy} value="reject">رد استعلام</button>}</div>
      </form>}
    </>}
  </article>;
}

function Desk({user}) {
  const [section, select] = useState(0);
  const [page, go] = useState(1);
  const [version, refresh] = useState(0);
  const [id, open] = useState(null);
  const [products, setProducts] = useState({});
  const [query, search] = useState('');
  const [label,path] = sections[section];
  const {data,error} = useLoad(`${path}?page=${page}&page_size=20`,version);
  useEffect(()=>{catalog().then(rows=>setProducts(Object.fromEntries(rows.map(r=>[r.id,r.name])))).catch(()=>setProducts({}))},[]);
  const rows = data?.results.filter(row=>[title(row,products),row.id,row.ticket_number,customerOf(row),stateLabel(row)].join(' ').toLowerCase().includes(digits(query.trim()).toLowerCase()));
  return <main className="wrap staff-desk">
    <aside><small>کاربر: {user.username}</small>{sections.map(([name,,Icon],i)=><button key={name} aria-current={i===section?'page':undefined} onClick={()=>{select(i);go(1);open(null);search('')}}><Icon size={19}/>{name}</button>)}</aside>
    {id ? <Details key={id} section={section} path={`${path}${id}/`} products={products} back={()=>open(null)} changed={()=>refresh(v=>v+1)}/> : <section className="staff-box">
      <div className="title"><h1>{label} {data && <small>({number(data.count)})</small>}</h1><button aria-label="به‌روزرسانی" className="icon" onClick={()=>refresh(v=>v+1)}><RefreshCw size={18}/></button></div>
      <input type="search" aria-label="جستجو در این صفحه" placeholder="جستجو در این صفحه…" value={query} onChange={e=>search(e.target.value)}/>
      {error ? <p role="alert">{error}</p> : !data ? <p>در حال دریافت…</p> : <>
        {!rows.length && <p>موردی یافت نشد.</p>}
        {rows.map(row=><button className="staff-row" key={row.id} onClick={()=>open(row.id)}>
          <span>{title(row,products)}<small>{dateTime(row.created_at)} · <bdi>{row.ticket_number || row.id.slice(0,8)}</bdi></small></span>
          {row.grand_total_toman != null && <span>{money(row.grand_total_toman)}</span>}<span className="badge">{stateLabel(row)}</span>
        </button>)}
        <div className="title"><button disabled={!data.previous} onClick={()=>{go(page-1);search('')}}>قبلی</button>صفحه {number(page)}<button disabled={!data.next} onClick={()=>{go(page+1);search('')}}>بعدی</button></div>
      </>}
    </section>}
  </main>;
}

export function Staff({Brand,ThemeToggle}) {
  const [user,enter] = useState(null);
  useEffect(()=>{
    const expired = ()=>enter(null);
    window.addEventListener('chapino:expired',expired);
    return ()=>window.removeEventListener('chapino:expired',expired);
  },[]);
  return <div className="staff">
    <header><div className="wrap bar"><Brand href="/"/><div className="actions"><ThemeToggle/>
      {user ? <button onClick={()=>{enter(null);logout().catch(()=>{})}}><LogOut size={17}/>خروج</button> : <a href="/">فروشگاه</a>}
    </div></div></header>
    {user ? <Desk user={user}/> : <StaffLogin enter={enter}/>}
  </div>;
}
