import React, { useState as state, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowLeft,
  ArrowUpLeft,
  Search,
  UserRound,
  LockKeyhole,
  Moon,
  ChevronDown,
  Building2,
  Menu,
  X,
  Heart,
  Check,
  Palette,
  BookOpen,
  Box,
  Shirt,
  Printer,
  Gift,
  Sticker,
  Image,
  PenTool,
  ArrowRight, FileText, ClipboardList, ScanLine, Cpu, Coffee, Cable, Watch, Sun, Truck, ChevronLeft, Maximize2,
} from "lucide-react";
import "@fontsource-variable/vazirmatn";
import "./style.css";
import "./staff-link.css";
import { Showcase } from "./Showcase";
import { ArtworkFields, ArtworkDetails, designLabel } from './Artwork';
import { ColorField, DimensionFields, readFields } from './ProductFields';
import { digits, number, numeric, show } from './format';
import { Account } from './Account';
import { Login } from './Login';
import { api, catalog, signedIn, logout, submitQuote } from "./api";
import catalogPhotos from './catalog-photos.json';
import './theme.css';

function ThemeToggle() {
  const root = document.documentElement;
  const [dark, setDark] = state(root.dataset.theme === 'dark');
  const label = dark ? 'فعال‌سازی تم روشن' : 'فعال‌سازی تم تیره';
  function toggle() {
    const next = dark ? 'light' : 'dark';
    root.dataset.theme = next;
    root.style.colorScheme = next;
    setDark(!dark);
    try { localStorage.setItem('chapino.theme', next); } catch { /* Storage may be disabled. */ }
  }
  return <button className="icon theme-toggle" aria-label={label} title={label} onClick={toggle}>
    {dark ? <Sun size={20}/> : <Moon size={20}/>}
  </button>;
}

const featured = [
  "business-card",
  "letterhead-envelope",
  "brochure-flyer",
  "magazine-yearbook",
  "cardboard-box",
  "promotional-pen",
];
const hasPhoto = slug => featured.includes(slug) || Object.hasOwn(catalogPhotos, slug);
const names = [
  "کارت ویزیت",
  "سربرگ و پاکت",
  "بروشور و تراکت",
  "مجله و سالنامه",
  "جعبه مقوایی",
  "خودکار تبلیغاتی",
];
const normalize = (s) =>
    digits(s || '')
      .replace(/[\s‌ـ\u064B-\u065F-]/g, "")
      .replace(/[يى]/g, "ی")
      .replaceAll("ك", "ک")
      .replace(/[آأإ]/g, 'ا')
      .toLowerCase();
const categoryIcons={wide_format_advertising:Printer,uv_uv_dtf:Sticker,glow_reflective:Sun,paper_office:FileText,lanyard_bracelet:Watch,decorative_products:Image,textile_apparel:Shirt,packaging_box:Box,book_publishing:BookOpen,engraving_industrial:Cpu,design_specialized_services:PenTool,promotional_gifts:Gift,carpet_rug:Palette,mug_tableware:Coffee,digital_accessories:Cable};
function CategoryIcon({code}){const Icon=categoryIcons[code]||Printer;return <Icon size={22}/>}
function Thumbnail({ product, ...props }) {
  const [failed, setFailed] = state(false);
  return !failed && hasPhoto(product.slug)
    ? <img {...props} alt="" src={`/photos/${product.slug}.webp`} onError={() => setFailed(true)} />
    : <CategoryIcon code={product.category.code} />;
}
function Brand({href = '#home'}) {
  return (
    <a className="brand" href={href}>
      <svg width="42" height="43" viewBox="0 0 42 43">
        <path fill="#163ff0" d="M1 12 21 1 41 12 21 23Z M1 22l5-3 15 8 15-8 5 3-20 11z"/>
        <path fill="#08b9d7" d="M1 31l5-3 15 8 15-8 5 3-20 11z"/>
        <path fill="#fff" d="m11 12 10-5.5 4 2.2-10 5.5Z" />
      </svg>
      چاپینو
    </a>
  );
}
function Dialog({ close, children, kind, busy }) {
  const ref = useRef();
  useEffect(() => {
    const d = ref.current;
    const heading = d.querySelector('h2');
    heading?.setAttribute('id','dialog-heading');
    d.showModal();
    d.querySelector('.finder input, [name=entry]')?.focus();
    return () => d.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={kind}
      aria-labelledby="dialog-heading"
      onCancel={(event)=>{
        if (event.target !== event.currentTarget) return;
        event.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <article>
        <button className="icon close" type="button" disabled={busy} aria-label="بستن" onClick={close}>
          <X />
        </button>
        {children}
      </article>
    </dialog>
  );
}
function Attributes({ product, submit, initial, organization }) {
  const [error, setError] = state(null);
  const [artwork, setArtwork] = state(initial?.artwork || {});
  const [values,change]=state(()=>initial?.requested_attributes||{});
  const [zoom,setZoom]=state(false);
  const [photoAvailable, setPhotoAvailable] = state(hasPhoto(product.slug));
  const zoomRef=useRef();
  function update(e){
    setError(null);const input=e.target;if(input.name==='_notes')return;
    const a=product.attributes.find(item=>item.code===input.name);if(!a)return;
    let v=input.value;
    if(a.data_type==='multi_choice')v=new FormData(e.currentTarget).getAll(a.code);
    if(a.data_type==='boolean'&&v)v=v==='yes';
    if(['integer','decimal'].includes(a.data_type)&&v)v=numeric(v);
    change(prev=>({...prev,[a.code]:v}));
  }
  function save(e) {
    e.preventDefault();
    if (!artwork.mode || (artwork.mode === 'upload' && !artwork.file)) {
      return setError({message:'روش آماده‌سازی طرح را انتخاب کنید و در صورت داشتن طرح، فایل آن را اضافه کنید.'});
    }
    const form = new FormData(e.currentTarget);
    const checked = readFields(product.attributes, form, values);
    if (checked.message) {
      const field = e.currentTarget.querySelector(`[name="${CSS.escape(checked.field)}"]`);
      field?.focus();
      field?.scrollIntoView({block:'center'});
      return setError(checked);
    }
    const unchanged = initial?.artwork === artwork && initial.notes === form.get('_notes') &&
      JSON.stringify(checked.result) === JSON.stringify(initial.requested_attributes);
    submit({
      product: product.id,
      requested_attributes: checked.result,
      notes: form.get("_notes"),
      artwork,
      requestKey: (unchanged && initial.requestKey) || crypto.randomUUID(),
    });
  }
  return (
    <form className="config" onChange={update} onSubmit={save}>
      <div className="fields">
      <p className="description">{product.description||product.short_description}</p>
      <ArtworkFields value={artwork} onChange={setArtwork} />
      {product.attributes.map(
        ({
          label,
          unit,
          code,
          data_type: t,
          options,
          is_required,
          validation_rules: r,
          preset_value,
        }, index) => {
          const attribute = product.attributes[index];
          const setValue = next => { setError(null); change(prev => ({ ...prev, [code]: next })); };
          const current = values[code] ?? preset_value ?? '';
          const warning = error?.field?.split('.')[0] === code && <p role="alert">{error.message}</p>;
          if (t === 'dimension') return <div key={code}>
            <DimensionFields attribute={attribute} value={current} onChange={setValue} />{warning}
          </div>;
          const props = {
            name: code,
            required: is_required,
            defaultValue:
              initial?.requested_attributes[code] ?? preset_value ?? "",
          };
          const isNumber = ["integer", "decimal"].includes(t);
          return (
            <div key={code}>
              <label htmlFor={code}>
                {code === 'notes' ? 'توضیحات فنی فایل' : label}
                {unit && ` (${unit})`}
                {is_required && <sup> *</sup>}
              </label>
              {t === 'color' ? <ColorField attribute={attribute} value={current} onChange={setValue} /> : t === "multi_choice" ? (
                <div className="chips">
                  {options.map((o, i) => (
                    <label key={o}>
                      <input
                        id={i === 0 ? code : undefined}
                        type="checkbox"
                        name={code}
                        value={o}
                        disabled={!!r.max_items&&current.length>=r.max_items&&!current.includes(o)}
                        defaultChecked={props.defaultValue.includes(o)}
                      />
                      {o}
                    </label>
                  ))}
                  {r.max_items && (
                    <small>حداکثر {number(r.max_items)} مورد</small>
                  )}
                </div>
              ) : t === "boolean" ? (
                <select
                  id={code}
                  {...props}
                  defaultValue={
                    props.defaultValue === true
                      ? "yes"
                      : props.defaultValue === false
                        ? "no"
                        : ""
                  }
                >
                  <option value="">انتخاب کنید</option>
                  <option value="yes">بله</option>
                  <option value="no">خیر</option>
                </select>
              ) : t === "single_choice" ? (
                <select id={code} {...props}>
                  <option value="">انتخاب کنید</option>
                  {options.map((o) => (
                    <option key={o}>{o}</option>
                  ))}
                </select>
              ) : t === 'text' && r.max_length > 255 ? (
                <textarea id={code} {...props} rows={3} minLength={r.min_length} maxLength={r.max_length}
                  placeholder={r.min_length ? `حداقل ${number(r.min_length)} نویسه` : ''} />
              ) : (
                <input
                  id={code}
                  {...props}
                  type="text"
                  inputMode={isNumber?(t==='integer'?'numeric':'decimal'):'text'}
                  minLength={r.min_length}
                  maxLength={r.max_length}
                  placeholder={
                    r.min_value != null ? "حداقل " + number(r.min_value) : ""
                  }
                />
              )}
              {warning}
            </div>
          );
        },
      )}
      <label>
        توضیحات تکمیلی
        <textarea
          name="_notes"
          maxLength={2000}
          defaultValue={initial?.notes ?? organization}
        />
      </label>
      </div>
      <aside className="summary">
      {photoAvailable && (
        <button type="button" className="sample" aria-label="بزرگ‌نمایی عکس" onClick={()=>{setZoom(true);zoomRef.current.showModal()}}>
          <img className="product-photo" src={`/photos/${product.slug}.webp`} alt={product.name} onError={() => setPhotoAvailable(false)}/>
          <Maximize2 size={18}/>
        </button>
      )}
      <dialog className="lightbox" aria-label={product.name} ref={zoomRef} onClose={()=>setZoom(false)} onClick={()=>zoomRef.current.close()}>{zoom&&<><img src={`/photos/${product.slug}.webp`} alt={product.name}/><button type="button" className="icon" aria-label="بستن عکس"><X/></button></>}</dialog>
      <h3><ClipboardList size={19}/>خلاصهٔ درخواست</h3>
      <dl aria-live="polite">
        <div><dt>طرح چاپی</dt><dd>{designLabel(artwork)}</dd></div>
        {product.attributes.map(a => {
          const value = values[a.code] ?? a.preset_value;
          const empty = value == null || value === '' || (Array.isArray(value) && !value.length);
          if (!a.is_required && empty) return null;
          const shown = a.data_type === 'integer' && /^\d+$/.test(value) ? number(value) : show(value);
          return <div key={a.code}><dt>{a.label}</dt><dd>{empty ? '—' : shown}{!empty && a.unit ? ' ' + a.unit : ''}</dd></div>;
        })}
      </dl>
      <small>قیمت پس از بررسی مشخصات اعلام می‌شود.</small>
      {error && !error.field && <p role="alert">{error.message}</p>}
      <button className="primary">
        مرور درخواست <ArrowLeft />
      </button>
      </aside>
    </form>
  );
}
function App() {
  const shelf=useRef(null);
  const operation = useRef(false);
  const previousRequest = useRef(null);
  const editFromReview = useRef(false);
  const [business, setBusiness] = state({});
  const [receipt, setReceipt] = state(null);
  const [from,setFrom]=state('');
  const [loaded,setLoaded]=state(false);
  const [products, set] = state([]),
    [failed, fail] = state(false),
    [modal, M] = state(""),
    [query, Q] = state(""),
    [category, C] = state(""),
    [selected, S] = state(null),
    [draft, D] = state(null),
    [accountSection, setAccountSection] = state('requests'),
    [busy, B] = state(false),
    [error, E] = state(""),
    [saved, F] = state(() => {try{const ids=JSON.parse(localStorage.getItem('favorites')||'[]');return Array.isArray(ids)?ids:[]}catch{return []}});
  function toggleSaved(id){const next=saved.includes(id)?saved.filter(item=>item!==id):[...saved,id];F(next);try{localStorage.setItem('favorites',JSON.stringify(next))}catch{/* Memory only if storage is disabled. */}}
  function load() {
    fail(false);
    setLoaded(false);
    catalog()
      .then(set)
      .catch(() => fail(true)).finally(()=>setLoaded(true));
  }
  useEffect(load, []);
  useEffect(() => {
    const expired = () => { M('login'); E('برای ادامه دوباره وارد شوید.'); };
    window.addEventListener('chapino:expired', expired);
    return () => window.removeEventListener('chapino:expired', expired);
  }, []);
  useEffect(()=>{const shortcut=e=>{if(!modal&&(e.ctrlKey||e.metaKey)&&e.code==='KeyK'){e.preventDefault();browse()}};window.addEventListener('keydown',shortcut);return()=>window.removeEventListener('keydown',shortcut)},[modal,busy]);
  async function run(fn) {
    if (operation.current) return;
    operation.current = true;
    B(true);
    E("");
    try {
      await fn();
    } catch (e) {
      E(e.message);
    } finally {
      operation.current = false;
      B(false);
    }
  }
  function open(m) {
    if (busy) return;
    M(m);
    E("");
  }
  function account(section = 'requests') {
    if (busy) return;
    editFromReview.current = false;
    D(null);
    setAccountSection(section);
    open(signedIn() ? "account" : "login");
  }
  function browse(cat = "") {
    Q("");
    C(cat);
    editFromReview.current = false;
    open("catalog");
  }
  const [organization, setOrganization] = state("");
  function choose(p, org = "",previous=null) {
    if(busy)return;
    editFromReview.current = false;
    if(modal!=='product')setFrom(['catalog','favorites','account','business'].includes(modal)?modal:'');
    previousRequest.current = previous;
    if (modal === 'account') setAccountSection('requests');
    setOrganization(org);
    D(null);
    S(p);
    open("product");
    run(async () => {const full=await api("catalog/products/" + p.id + "/");S(full);
      if(previous){const attrs={};for(const a of full.attributes){const v=previous.requested_attributes[a.code];if(v==null)continue;if(a.data_type==='single_choice'&&!a.options.includes(v))continue;
        if(a.data_type==='multi_choice'){if(Array.isArray(v))attrs[a.code]=v.filter(o=>a.options.includes(o)).slice(0,a.validation_rules.max_items??v.length);continue}attrs[a.code]=v}
        const artwork = previous.artwork;
        D({product:p.id, notes:previous.notes||'', requested_attributes:attrs,
          artwork: artwork && { mode: artwork.mode, brief: artwork.brief }})}
    });
  }
  const featuredCards = featured
    .map((slug) => products.find((p) => p.slug === slug))
    .filter(Boolean);
  const cards = featuredCards.length ? featuredCards : products.slice(0, 6);
  const search = normalize(query);
  const results = products.filter(
    (p) =>
      (!category || p.category.name === category) &&
      [p.name,p.short_description,p.category.name,p.sku,p.slug].some(text => normalize(text).includes(search)) &&
      (modal !== "favorites" || saved.includes(p.id)),
  );
  const links = (
    <>
      <button onClick={() => browse()}>
        محصولات چاپی <ChevronDown size={16} />
      </button>
      <button onClick={() => open("business")}>چاپ سازمانی</button>
      <button onClick={() => account('orders')}>پیگیری سفارش</button>
      <button onClick={() => open("guide")}>راهنمای سفارش</button>
    </>
  );
  return (
    <div id="home">
      <header>
        <div className="wrap bar">
          <button
            className="mobile icon"
            aria-label="فهرست"
            onClick={() => open("menu")}
          >
            <Menu />
          </button>
          <Brand />
          <nav>{links}</nav>
          <div className="actions">
            <ThemeToggle />
            <button
              aria-label="جستجو"
              className="search-trigger"
              onClick={() => browse()}
            >
              <Search size={19}/><span>جستجوی محصول</span><kbd dir="ltr">Ctrl K</kbd>
            </button>
            <button
              aria-label="علاقه‌مندی‌ها"
              className="icon"
              onClick={() => {
                C("");
                Q("");
                open("favorites");
              }}
            >
              <Heart fill={saved.length ? "#ff7852" : "none"} />
            </button>
            <button className="login" onClick={() => account()}>
              <UserRound size={20} />
              {signedIn() ? "حساب من" : "ورود | ثبت‌نام"}
            </button>
          </div>
        </div>
      </header>
      <main>
        <section className="hero-band">
          <div className="hero wrap">
            <div className="copy">
              <div className="eyebrow">
                <span className="inks" aria-hidden="true"><i/><i/><i/><i/></span> سامانه سفارش آنلاین چاپ
              </div>
              <h1>
                چاپ حرفه‌ای برای
                <br />
                <em>کسب‌وکار شما</em>
              </h1>
              <p>
                از کارت ویزیت تا بسته‌بندی اختصاصی، مشخصات چاپ را انتخاب کنید و پیشنهاد قیمت بگیرید.
              </p>
              <div className="cta">
                <button className="primary" onClick={() => browse()}>
                  شروع سفارش <ArrowLeft size={20} />
                </button>
                <button className="corporate" onClick={() => open("business")}>
                  <Building2 size={20} />
                  سفارش سازمانی
                </button>
              </div>
            </div>
            <Showcase />
          </div>
        </section>
        <div className="wrap content">
          <div className="title">
            <h2>منتخب محصولات چاپی</h2>
            <div className="shelf-actions"><button onClick={() => browse()}>همه محصولات <ArrowLeft size={17}/></button>
            <button className="round" aria-label="محصولات قبلی" onClick={()=>shelf.current?.scrollBy({left:shelf.current.clientWidth*.8})}><ArrowRight size={18}/></button>
            <button className="round" aria-label="محصولات بعدی" onClick={()=>shelf.current?.scrollBy({left:-shelf.current.clientWidth*.8})}><ArrowLeft size={18}/></button></div>
          </div>
          {failed ? (
            <button onClick={load}>
              دریافت محصولات ممکن نشد · تلاش دوباره
            </button>
          ) : !products.length ? (
            loaded?'در حال حاضر محصولی موجود نیست.':"در حال دریافت محصولات…"
          ) : (
            <div className="grid" ref={shelf}>
              {cards.map((p, i) => (
                <div key={p.id} className={"card c" + i}>
                  <button className="tile" onClick={() => choose(p)}>
                    <Thumbnail product={p} width="680" height="470" />
                    <span>
                      <strong>{names[featured.indexOf(p.slug)] || p.name}<small>{p.category.name}</small></strong>
                      <ArrowUpLeft size={19} />
                    </span>
                  </button>
                  <button
                    className="like"
                    aria-label={"ذخیره " + p.name}
                    aria-pressed={saved.includes(p.id)}
                    onClick={()=>toggleSaved(p.id)}
                  >
                    <Heart
                      size={17}
                      fill={saved.includes(p.id) ? "#ff754b" : "none"}
                    />
                  </button>
                </div>
              ))}
            </div>
          )}
          <div className="title">
            <h2>دسته‌بندی محصولات</h2>
            {!!products.length&&<small>{number(products.length)} محصول</small>}
          </div>
          <div className="categories">
            {[...new Map(products.map((p) => [p.category.code,p.category.name]))].map(
              ([code,cat]) => {
                const Icon = categoryIcons[code]||Printer;
                return (
                  <button key={cat} onClick={() => browse(cat)}>
                    <Icon />
                    {cat}
                    <ChevronLeft size={17} />
                  </button>
                );
              },
            )}
          </div>
          <section className="business-strip"><div><span className="eyebrow"><Building2 size={18}/> ویژه شرکت‌ها و ادارات</span><h2>استعلام چاپ سازمانی</h2><p>نام سازمان و شماره درخواست داخلی را همراه مشخصات چاپ بفرستید. در صورت نیاز، پیش‌فاکتور رسمی درخواست کنید.</p><button className="primary" onClick={()=>open('business')}>ثبت درخواست سازمانی <ArrowLeft size={18}/></button></div><img src="/photos/press.webp" loading="lazy" alt="نمای دستگاه چاپ"/></section>
          <section className="steps">{[[ClipboardList,'انتخاب محصول','جنس، اندازه و تیراژ را مشخص کنید.'],[FileText,'دریافت پیشنهاد قیمت','قیمت و مهلت اعتبار را در حساب خود ببینید.'],[ScanLine,'تأیید و ثبت سفارش','پس از تأیید قیمت، سفارش را نهایی کنید.'],[Truck,'پیگیری تا تحویل','آخرین وضعیت سفارش را دنبال کنید.']].map(([Icon,title,text])=><div key={title}><Icon/><h3>{title}</h3><small>{text}</small></div>)}</section>
          <footer>
            <Brand />
            <a href="/photos/credits.txt" target="_blank" rel="noreferrer">
              منابع عکس‌ها
            </a>
            <button onClick={() => open("guide")}>راهنمای ثبت سفارش</button>
            <button onClick={() => account('tickets')}>پشتیبانی</button>
            <a className="staff-link" href="/staff" target="_blank" rel="noreferrer">
              <LockKeyhole size={16} aria-hidden="true" /> ورود کارکنان
            </a>
          </footer>
        </div>
      </main>
      {modal && (
        <Dialog key={modal} kind={modal} busy={busy} close={() => {
          if (modal === 'product' && !busy && editFromReview.current) {
            editFromReview.current = false;
            open('review');
            return;
          }
          if (modal === 'product' && !busy) D(null);
          if (modal === 'review') editFromReview.current = false;
          if (modal === 'business') setBusiness({});
          open(modal==='product'?from:modal==='review'?'product':modal==='login'&&draft?'review':'');
        }}>
          {modal === "business" && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                const org = f.get("org").trim();
                if (!org) return E("نام سازمان را وارد کنید.");
                const p = products.find((x) => x.id === f.get("product"));
                setBusiness(Object.fromEntries(f));
                if (p)
                  choose(
                    p,
                    [
                      `سازمان: ${org}`,
                      f.get("ref").trim() &&
                        `شماره درخواست: ${f.get("ref").trim()}`,
                      f.has("invoice") && "درخواست پیش‌فاکتور رسمی",
                    ]
                      .filter(Boolean)
                      .join("\n"),
                  );
              }}
            >
              <h2>استعلام چاپ سازمانی</h2>
              <p>
                مشخصات سازمان به توضیحات درخواست قیمت اضافه می‌شود. در مرحله
                بعد، تیراژ و جزئیات چاپ را مشخص کنید.
              </p>
              <label>
                نام سازمان یا شرکت
                <input name="org" required maxLength={150} defaultValue={business.org} />
              </label>
              <label>
                شماره درخواست داخلی (اختیاری)
                <input name="ref" maxLength={60} defaultValue={business.ref} />
              </label>
              <label>
                محصول
                <select required name="product" defaultValue={business.product || ''}>
                  <option value="">انتخاب محصول</option>
                  {products.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <input type="checkbox" name="invoice" defaultChecked={!!business.invoice} /> درخواست پیش‌فاکتور رسمی
              </label>
              {failed && <button type="button" className="reuse" onClick={load}>دریافت مجدد فهرست محصولات</button>}
              {!failed && !products.length && <p>{loaded ? 'فعلاً محصولی موجود نیست.' : 'در حال دریافت محصولات…'}</p>}
              <button className="primary" disabled={!products.length}>
                تعیین مشخصات چاپ <ArrowLeft />
              </button>
            </form>
          )}
          {modal === "menu" && (
            <div className="menu">
              <h2>چاپینو</h2>
              {links}
            </div>
          )}
          {["catalog", "favorites"].includes(modal) && (
            <>
              <h2>{modal === "catalog" ? "انتخاب محصول" : "علاقه‌مندی‌ها"}</h2>
              <div className="finder"><input
                autoFocus
                aria-label="جستجوی محصول" placeholder="نام یا کد محصول…"
                value={query}
                onChange={(e) => Q(e.target.value)}
              />
              <select
                aria-label="دسته‌بندی"
                value={category}
                onChange={(e) => C(e.target.value)}
              >
                <option value="">همه دسته‌بندی‌ها</option>
                {[...new Set(products.map((p) => p.category.name))].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select></div>
              <div className="result-count"><p role="status">{!loaded ? 'در حال دریافت…' : `${number(results.length)} محصول`}</p>
                {(query || category) && <button onClick={() => { Q(''); C(''); }}>پاک کردن فیلترها</button>}
              </div>
              <div className="matches">{results.map((p) => (
                <div key={p.id} className="match"><button className="result" onClick={() => choose(p)}>
                  <Thumbnail product={p} loading="lazy" decoding="async" />
                  <span>
                    {p.name}
                    <small>{p.category.name}</small>
                  </span>
                </button><button className="icon" aria-label={'ذخیره '+p.name} aria-pressed={saved.includes(p.id)} onClick={()=>toggleSaved(p.id)}><Heart size={17} fill={saved.includes(p.id)?'#ff7852':'none'}/></button></div>
              ))}</div>
              {loaded && !results.length && (
                <p>
                  {failed
                    ? <>اتصال به کاتالوگ برقرار نشد. <button onClick={e => {
                        e.currentTarget.closest('dialog').querySelector('.finder input').focus();
                        load();
                      }}>تلاش دوباره</button></>
                    : query || category ? 'محصولی با این مشخصات پیدا نشد.'
                    : modal === 'favorites'
                      ? <>برای ذخیرهٔ محصول روی قلب بزنید. <button onClick={() => browse()}>مشاهده محصولات</button></>
                      : 'در حال حاضر محصولی موجود نیست.'}
                </p>
              )}
            </>
          )}
          {modal === "product" && (
            <>
              <h2>{selected.name}</h2>
              {selected.attributes ? (
                <Attributes
                  product={selected}
                  organization={organization}
                  initial={draft}
                  submit={(d) => {
                    editFromReview.current = false;
                    D(d);
                    open("review");
                  }}
                />
              ) : busy ? (
                "در حال دریافت مشخصات…"
              ) : (
                <button onClick={() => choose(selected, organization, previousRequest.current)}>
                  تلاش دوباره
                </button>
              )}
            </>
          )}
          {modal === "review" && (
            <>
              <h2>مرور درخواست قیمت</h2>
              <h3>{selected.name}</h3>
              <ArtworkDetails artwork={draft.artwork} />
              {selected.attributes
                .filter((a) => a.code in draft.requested_attributes)
                .map((a) => (
                  <p className="line" key={a.code}>
                    {a.label}
                    <b>{show(draft.requested_attributes[a.code])} {a.unit}</b>
                  </p>
                ))}
              <p>{draft.notes}</p>
              <p>
                قیمت پس از بررسی در حساب شما نمایش داده می‌شود. در این مرحله
                پرداختی ندارید.
              </p>
              <div className="tools">
                <button disabled={busy} onClick={() => { editFromReview.current = true; open("product"); }}>ویرایش</button>
                <button
                  className="primary"
                  disabled={busy}
                  onClick={() =>
                    signedIn()
                      ? run(async () => {
                          const request = await submitQuote(draft);
                          setReceipt(request);
                          setBusiness({});
                          previousRequest.current = null;
                          editFromReview.current = false;
                          D(null);
                          M("done");
                        })
                      : open("login")
                  }
                >
                  {busy ? 'در حال ارسال…' : signedIn() ? "ارسال درخواست" : "ورود و ادامه"}
                </button>
              </div>
            </>
          )}
          {modal === 'login' && <Login run={run} busy={busy} clearError={() => E('')}
            onSuccess={() => M(draft ? 'review' : 'account')} />}
          {modal === "done" && (
            <>
              <Check />
              <h2>درخواست قیمت ثبت شد</h2>
              <p>{selected.name} · در انتظار بررسی</p>
              <ArtworkDetails artwork={receipt?.artwork} />
              {receipt?.id && <p>شناسهٔ درخواست: <bdi className="tracking-id">{receipt.id}</bdi></p>}
              <button className="primary" onClick={() => account()}>
                مشاهده استعلام‌ها
              </button>
            </>
          )}
          {modal === "account" && (
            <Account
              initialSection={accountSection}
              browse={() => browse()}
              repeat={choose}
              products={products}
              busy={busy}
              run={run}
              exit={() =>
                run(async () => {
                  M("");
                  await logout();
                })
              }
            />
          )}
          {modal === "guide" && (
            <>
              <h2>راهنمای سفارش چاپ</h2>
              <h3>۱. انتخاب و تنظیم محصول</h3>
              <p>
                محصول، جنس، اندازه و تیراژ را مشخص کنید. اگر طرح آماده دارید، فایل آن را انتخاب کنید.
                برای سفارش طراحی به چاپینو، گزینهٔ «طراحی توسط چاپینو» را بزنید و ایده‌تان را بنویسید.
              </p>
              <h3>۲. استعلام قیمت</h3>
              <p>
                پس از ورود با موبایل، مشخصات را مرور و درخواست را ارسال کنید.
                نتیجه را در «پیگیری سفارش» و بخش «پیشنهاد قیمت» ببینید.
              </p>
              <h3>۳. ثبت و پیگیری</h3>
              <p>
                مبلغ و مهلت پیشنهاد را بررسی کنید. پس از تأیید قیمت، نشانی تحویل را انتخاب یا اضافه کنید و «ثبت نهایی سفارش» را بزنید.
              </p>
              <h3>۴. تأیید طرح و تحویل</h3>
              <p>در «سفارش‌ها» روی شمارهٔ سفارش و سپس «فایل‌ها و تأیید طرح چاپ» بزنید. آخرین نسخه را پیش از تأیید بررسی کنید. کد رهگیری ارسال در «مرسوله‌ها» نمایش داده می‌شود.</p>
              <button className="reuse" onClick={() => account('tickets')}>ارسال پیام به پشتیبانی</button>
              <button className="primary" onClick={() => browse()}>
                انتخاب محصول <ArrowLeft />
              </button>
            </>
          )}
          {error && <p role="alert">{error}</p>}
        </Dialog>
      )}
    </div>
  );
}
const root = createRoot(document.getElementById('root'));
if (/^\/staff\/?$/.test(location.pathname)) {
  document.title = 'پنل کارکنان | چاپینو';
  import('./Staff.jsx').then(({Staff}) => root.render(<Staff Brand={Brand} ThemeToggle={ThemeToggle}/>))
    .catch(() => root.render(<a href="/staff">بارگذاری پنل انجام نشد. تلاش دوباره</a>));
} else root.render(<App />);
