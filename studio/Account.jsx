import React, { useEffect, useRef, useState } from 'react';
import { ArrowRight, Bell, ChevronLeft, ClipboardList, FileText, Headphones, LogOut, MapPin, Package, Receipt, RefreshCw, Truck, UserRound } from 'lucide-react';
import { api } from './api';
import { dateTime, money, number } from './format';
import { Addresses, Profile } from './Addresses';
import { Info, Resource, status } from './AccountData';
import { RequestDetail, QuoteDetail, OrderDetail } from './Tracking';
import './account.css';

const sections = {
  requests: { title: 'استعلام‌ها', path: 'pricing/quote-requests/', icon: ClipboardList, Detail: RequestDetail },
  quotes: { title: 'پیشنهاد قیمت', path: 'pricing/quotes/', icon: FileText, Detail: QuoteDetail },
  orders: { title: 'سفارش‌ها', path: 'orders/', icon: Package, Detail: OrderDetail },
  deliveries: { title: 'مرسوله‌ها', path: 'reports/customer/deliveries/', icon: Truck },
  invoices: { title: 'صورتحساب‌ها', path: 'reports/customer/invoices/', icon: Receipt },
  payments: { title: 'پرداخت‌ها', path: 'reports/customer/payments/', icon: Receipt },
  tickets: { title: 'پشتیبانی', path: 'support/tickets/', icon: Headphones, Detail: Ticket },
  alerts: { title: 'اعلان‌ها', path: 'notifications/', icon: Bell },
  addresses: { title: 'نشانی‌ها', icon: MapPin, Panel: Addresses },
  profile: { title: 'مشخصات من', icon: UserRound, Panel: Profile },
};
const categories = { general: 'عمومی', order: 'سفارش', payment: 'پرداخت', file: 'فایل و طراحی', delivery: 'ارسال', product: 'محصول', technical: 'فنی', other: 'سایر' };
const methods = { pickup: 'حضوری', courier: 'پیک', freight: 'باربری', cash: 'نقدی', card_reader: 'کارتخوان', bank_transfer: 'واریز بانکی', online_gateway: 'درگاه اینترنتی' };

function NewTicket({ order, run, go }) {
  return <form onSubmit={event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    run(async () => {
      if (!data.subject.trim() || !data.description.trim()) throw Error('موضوع و متن درخواست را بنویسید.');
      const ticket = await api(sections.tickets.path, { ...data, order_id: order?.id });
      go('tickets', ticket.id);
    }, 'درخواست پشتیبانی ثبت شد.');
  }}>
    {order && <p>سفارش <bdi>{order.order_number}</bdi></p>}
    <label>بخش مرتبط<select name="category" defaultValue={order ? 'order' : 'general'}>
      {Object.entries(categories).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select></label>
    <label>موضوع<input name="subject" maxLength={255} required /></label>
    <label>شرح درخواست<textarea name="description" rows={5} maxLength={10000} required /></label>
    <button className="primary">ارسال به پشتیبانی</button>
  </form>;
}

async function downloadAttachment(file) {
  const blob = await api(`support/attachments/${file.id}/download/`, undefined, { download: true });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = file.original_filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}

function Ticket({ item, run, go }) {
  const path = `${sections.tickets.path}${item.id}/messages/`;
  return <>
    <h3>{item.subject} · {status[item.status]}</h3>
    <small>{dateTime(item.created_at)} · <bdi>{item.ticket_number}</bdi></small>
    <p>{item.description}</p>
    {item.order && <button className="reuse" onClick={() => go('orders', item.order)}>مشاهده سفارش</button>}
    <Resource path={path} all>{(messages, reload) => <>
      {messages.map(message => <div key={message.id} className="account-card">
        <strong>{message.is_staff_reply ? 'پشتیبانی چاپینو' : 'شما'} · {dateTime(message.created_at)}</strong>
        <p>{message.body}</p>
        {message.attachments.map(file => <button key={file.id} className="reuse" onClick={() => run(() => downloadAttachment(file))}>دریافت {file.original_filename}</button>)}
      </div>)}
      {item.status === 'closed' ? <p>{item.resolution_summary || 'این درخواست بسته شده است.'}</p> : <form onSubmit={e => {
        e.preventDefault();
        const body = e.currentTarget.elements.body.value.trim();
        run(async () => {
          if (!body) throw Error('متن پیام را بنویسید.');
          await api(path, { body });
          reload();
        }, 'پیام ارسال شد.');
      }}>
        <label>پاسخ شما<textarea name="body" maxLength={10000} required /></label>
        <button className="primary">ارسال پیام</button>
      </form>}
    </>}</Resource>
  </>;
}

function Report({ section, item, go }) {
  return <div className="account-card">
    <bdi className="tracking-id">{item.shipment_number || item.invoice_number || item.payment_number}</bdi>
    <small>{dateTime(item.issued_at || item.created_at)}</small>
    {section === 'invoices' ? <>
      <Info label="مبلغ صورتحساب">{money(item.grand_total_toman)}</Info>
      {item.paid_amount_toman != null && <Info label="پرداخت‌شده">{money(item.paid_amount_toman)}</Info>}
      {item.outstanding_amount_toman != null && <Info label="مانده">{money(item.outstanding_amount_toman)}</Info>}
    </> : <>
      <Info label={methods[item.method || item.delivery_method] || 'وضعیت'}>{status[item.status]}</Info>
      {item.amount_toman != null && <Info label="مبلغ">{money(item.amount_toman)}</Info>}
      {item.tracking_code && <Info label="کد رهگیری"><bdi>{item.tracking_code}</bdi></Info>}
      {item.delivered_at && <Info label="تحویل">{dateTime(item.delivered_at)}</Info>}
    </>}
    {item.order && <button className="reuse" onClick={() => go('orders', item.order)}>مشاهده سفارش</button>}
  </div>;
}

function List({ view, go, products, run, data, reload, browse }) {
  const { section, page } = view;
  const { path, Detail } = sections[section];
  const mark = target => run(async () => { await api(path + target, {}); reload(); });
  return <>
    {section === 'tickets' && <button className="primary" onClick={() => go(section, 'new')}>درخواست پشتیبانی جدید</button>}
    {section === 'alerts' && data.results.some(x => !x.read_at) && <button className="reuse" onClick={() => mark('read-all/')}>علامت‌گذاری همه به‌عنوان خوانده‌شده</button>}
    {!data.count && <div className="empty-state">
      <p>{{ requests: 'هنوز استعلامی ثبت نکرده‌اید.', quotes: 'پس از بررسی استعلام، پیشنهاد قیمت اینجا نمایش داده می‌شود.', orders: 'پس از تأیید قیمت و ثبت نهایی، سفارش خود را اینجا ببینید.', tickets: 'درخواست پشتیبانی ندارید.', alerts: 'هنوز اعلانی ندارید.' }[section] || 'هنوز موردی ثبت نشده است.'}</p>
      {['requests', 'quotes', 'orders'].includes(section) && <button className="primary" onClick={browse}>انتخاب محصول</button>}
    </div>}
    {data.results.map(item => {
      if (section === 'alerts') return <div key={item.id} className="account-card">
        <strong>{item.title}</strong><p>{item.body}</p><small>{dateTime(item.created_at)}</small>
        {!item.read_at && <button className="reuse" onClick={() => mark(`${item.id}/read/`)}>خواندم</button>}
      </div>;
      if (!Detail) return <Report key={item.id} {...{ item, section, go }} />;
      const title = item.subject || item.order_number || item.quote_number || products.find(p => p.id === item.product_id)?.name || 'استعلام قیمت';
      const expired = section === 'quotes' && item.status === 'issued' && Date.parse(item.valid_until) <= Date.now();
      return <button className="account-row" key={item.id} onClick={() => go(section, item.id, { page })}>
        <span><bdi>{title}</bdi><small>{dateTime(item.created_at)} {item.grand_total_toman != null && ` · ${money(item.grand_total_toman)}`}</small></span>
        <span className="badge">{status[expired ? 'expired' : item.status] || 'در حال پیگیری'}</span><ChevronLeft size={17} />
      </button>;
    })}
    {(data.previous || data.next) && <div className="tools">
      <button disabled={!data.previous} onClick={() => go(section, null, {page: page - 1})}>قبلی</button>
      <small>صفحهٔ {number(page)}</small>
      <button disabled={!data.next} onClick={() => go(section, null, {page: page + 1})}>بعدی</button>
    </div>}
  </>;
}

export function Account({ products, run: perform, exit, busy, repeat, browse, initialSection }) {
  const [view, setView] = useState({section: initialSection || 'requests', page: 1});
  const [notice, setNotice] = useState(null);
  const top = useRef(null);
  const { section, id, page } = view;
  const { title, Detail, Panel, path } = sections[section];
  function go(section, id = null, extra = {}) {
    setNotice(null);
    setView(prev => ({ section, id, page: 1, ...extra, key: (prev.key || 0) + 1 }));
  }
  function run(action, success) {
    setNotice(null);
    return perform(async () => {
      try {
        await action();
        if (success) setNotice({ text: success });
      } catch (error) {
        setNotice({ text: error.message, error: true });
      }
    });
  }
  useEffect(() => {
    if (top.current) top.current.closest('dialog').scrollTop = 0;
  }, [view, notice]);
  const props = { go, run, repeat, products, view, browse };
  return <>
    <h2 ref={top}>حساب من</h2>
    <fieldset className="workspace" disabled={busy} aria-busy={busy}>
      <div className="account-nav">
        {Object.entries(sections).map(([key, {icon: Icon, title}]) => (
          <button key={key} aria-current={key === section ? 'page' : undefined} onClick={() => go(key)}><Icon size={18} />{title}</button>
        ))}
        <button onClick={exit}><LogOut size={17} /> خروج</button>
      </div>
      <div className="account-main">
        <div className="account-heading">
          {id ? <button onClick={() => go(section, null, {page})}><ArrowRight size={17} /> {title}</button> : <h3>{title}</h3>}
          {!Panel && id !== 'new' && <button title="تازه‌سازی" aria-label="تازه‌سازی" onClick={() => go(section, id, {page})}><RefreshCw size={17} /></button>}
        </div>
        {notice && <p role={notice.error ? 'alert' : 'status'} className={notice.error ? '' : 'success'}>{notice.text}</p>}
        <AccountContent key={view.key} {...props} config={{Panel, Detail, path}} />
      </div>
    </fieldset>
  </>;
}

function AccountContent({ config: {Panel, Detail, path}, ...props }) {
  const { view: {id, order, page} } = props;
  if (Panel) return <Panel run={props.run} />;
  if (id === 'new') return <NewTicket {...props} order={order} />;
  if (id) return <Resource path={`${path}${id}/`}>{(item, reload) => <Detail {...props} item={item} reload={reload} />}</Resource>;
  return <Resource path={`${path}?page=${page}`}>{(data, reload) => <List {...props} data={data} reload={reload} />}</Resource>;
}
