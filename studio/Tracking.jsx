import React, { useEffect, useState } from 'react';
import { ArrowLeft, MessageCircle } from 'lucide-react';
import { api } from './api';
import { dateTime, money, number, show } from './format';
import { Info, Resource, status } from './AccountData';
import { Address, Addresses } from './Addresses';
import { ArtworkDetails } from './Artwork';
import { OrderFiles } from './OrderFiles';

export function RequestDetail({ item, products, repeat, go }) {
  const product = products.find(p => p.id === item.product_id);
  return <>
    <h3>{product?.name || 'درخواست قیمت'} · {status[item.status]}</h3>
    <small>{dateTime(item.created_at)}</small>
    <ArtworkDetails artwork={item.artwork} />
    {item.notes && <p>{item.notes}</p>}
    {product ? <Resource path={`catalog/products/${product.id}/`}>{full => <>
      {full.attributes.filter(a => Object.hasOwn(item.requested_attributes, a.code)).map(a =>
        <Info key={a.code} label={a.label}>{show(item.requested_attributes[a.code])} {a.unit}</Info>)}
      <button className="reuse" onClick={() => repeat(product, '', item)}>استعلام مجدد با همین مشخصات <ArrowLeft size={16} /></button>
      {item.artwork?.mode === 'upload' && <small>برای استعلام مجدد فایل طرح را دوباره انتخاب کنید.</small>}
    </>}</Resource> : <p>{Object.values(item.requested_attributes).map(show).join('، ')}</p>}
    {item.resulting_quote_id && <button className="primary" onClick={() => go('quotes', item.resulting_quote_id)}>مشاهده پیشنهاد قیمت</button>}
  </>;
}

function Amounts({ item }) {
  return <section className="account-card">
    {item.items.map(line => <div key={line.line_number}>
      <Info label={`${line.target_name || 'خدمات چاپ'} × ${number(line.quantity)}`}>{money(line.line_total_toman)}</Info>
      {[...line.components, ...line.adjustments].map((part, i) => <small className="amount-part" key={i}>{part.label} · {money(part.amount_toman)}</small>)}
    </div>)}
    {!!item.adjustments_total_toman && <Info label="مجموع تعدیلات">{money(item.adjustments_total_toman)}</Info>}
    <Info label="مبلغ نهایی">{money(item.grand_total_toman)}</Info>
  </section>;
}

export function QuoteDetail({ item, go, run, reload }) {
  const [now, setNow] = useState(Date.now);
  const start = Date.parse(item.valid_from), end = Date.parse(item.valid_until);
  useEffect(() => {
    const next = now < start ? start : end;
    if (next > now) {
      const timeout = setTimeout(() => setNow(Date.now()), Math.min(next - now + 50, 2147483647));
      return () => clearTimeout(timeout);
    }
  }, [start, end, now]);
  const active = ['issued', 'accepted'].includes(item.status);
  const valid = now >= start && now < end;
  return <>
    <h3>پیشنهاد قیمت · {status[item.status]}</h3>
    <bdi className="tracking-id">{item.quote_number}</bdi>
    <p>اعتبار تا {dateTime(item.valid_until)}</p>
    <Amounts item={item} />
    <ArtworkDetails artwork={item.artwork} />
    {item.order_id ? <button className="primary" onClick={() => go('orders', item.order_id)}>مشاهده سفارش ثبت‌شده</button>
      : active && !valid ? <p role="status">{now < start ? `این پیشنهاد از ${dateTime(item.valid_from)} معتبر است.` : 'اعتبار پیشنهاد تمام شده است. از بخش استعلام‌ها درخواست تازه‌ای ثبت کنید.'}</p>
      : item.status === 'issued' ? <>
        <p>پس از تأیید مبلغ، نشانی تحویل را انتخاب و سفارش را ثبت کنید.</p>
        <button className="primary" onClick={() => run(async () => {
          await api(`pricing/quotes/${item.id}/accept/`, {});
          reload();
        }, 'قیمت تأیید شد. نشانی تحویل را انتخاب کنید.')}>تأیید قیمت</button>
      </> : item.status === 'accepted' ? <Addresses run={run} checkout complete={address => run(async () => {
        const order = await api('orders/from-quote/', {
          quote: item.id, address_id: address.id,
          contact: { receiver_name: address.receiver_name, phone: address.receiver_phone },
        });
        go('orders', order.id);
      }, 'سفارش شما ثبت شد.')} />
      : item.status === 'superseded' && <button className="reuse" onClick={() => go('quotes')}>بررسی پیشنهاد جدید</button>}
  </>;
}

function Cancellation({ item, run, reload }) {
  const pending = item.cancellation_requests.find(c => c.status === 'pending');
  const path = `orders/${item.id}/cancellation-requests/`;
  return <section>
    {item.cancellation_requests.map(c => <div className="account-card" key={c.id}>
      <strong>درخواست لغو · {status[c.status]}</strong>
      <p>{c.reason}</p>{c.decision_reason && <p>{c.decision_reason}</p>}
    </div>)}
    {pending ? <button className="reuse" onClick={() => run(async () => {
      await api(`${path}${pending.id}/withdraw/`, {});
      reload();
    }, 'درخواست لغو پس گرفته شد.')}>پس گرفتن درخواست لغو</button>
      : ['awaiting_payment', 'on_hold'].includes(item.status) && <details>
        <summary className="danger">درخواست لغو سفارش</summary>
        <form onSubmit={e => {
          e.preventDefault();
          const reason = e.currentTarget.elements.reason.value.trim();
          run(async () => {
            if (!reason) throw Error('دلیل لغو را بنویسید.');
            await api(path, { reason });
            reload();
          }, 'درخواست لغو برای بررسی ثبت شد.');
        }}>
          <p>لغو سفارش پس از بررسی و تأیید چاپینو انجام می‌شود.</p>
          <label>دلیل لغو<textarea name="reason" maxLength={2000} required /></label>
          <button className="primary">ارسال درخواست لغو</button>
        </form>
      </details>}
  </section>;
}

export function OrderDetail({ item, run, go, reload }) {
  return <>
    <h3>سفارش · {status[item.status]}</h3>
    <bdi className="tracking-id">{item.order_number}</bdi>
    <Amounts item={item} />
    {item.address && <Address address={item.address} />}
    {item.fulfillment_mode === 'pickup' && <p>تحویل حضوری</p>}
    <ArtworkDetails artwork={item.artwork} />
    <OrderFiles order={item} run={run} />
    {item.notes.map(n => <p key={n.id}>{n.body} · {dateTime(n.created_at)}</p>)}
    <h3>روند سفارش</h3>
    <ol className="timeline">{item.status_history.map(h => <li key={h.sequence}>
      {status[h.to_status]} <small>{dateTime(h.created_at)}</small>
    </li>)}</ol>
    <button className="reuse" onClick={() => go('tickets', 'new', { order: item })}><MessageCircle size={17} /> پشتیبانی این سفارش</button>
    <Cancellation {...{ item, run, reload }} />
  </>;
}
