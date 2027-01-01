import Link from "next/link";
import Image from "next/image";
import {
  ArrowDown,
  ArrowLeft,
  ScanLine,
  Layers3,
  ClipboardCheck,
} from "lucide-react";
import { Showcase } from "@/components/Catalog";
import { Studio } from "@/components/Studio";
import {
  ArrowUpLeft,
  SwatchBook,
  PackageOpen,
  FileCheck2,
  MessagesSquare,
} from "lucide-react";
import "./studio.css";
import "./home.css";
export default function Home() {
  return (
    <>
      <div className="printIntro">
        <div className="wrap printSpread">
          <div className="printCopy">
            <div className="kicker">
              <i />
              چاپخانه آنلاین چاپینو
            </div>
            <h1>
              طرح تو،
              <br />
              <em>روی کاغذ و فراتر از آن</em>
            </h1>
            <p>
              از کارت ویزیت تا بسته‌بندی، محصولت رو انتخاب کن و با مشخص کردن جنس و تیراژ، قیمت چاپ رو بگیر.
            </p>
            <div className="line">
              <Link href="/catalog" className="btn">
                مشاهده محصولات <ArrowLeft size={19} />
              </Link>
              <Link className="textLink" href="#studio">
                استودیوی سه‌بعدی <ArrowDown size={17} />
              </Link>
            </div>
          </div>
          <div className="coverPhoto">
            <Image fill preload sizes="(max-width: 740px) 90vw, 50vw" src="/prints/swatches.jpg" alt="بادبزن نمونه‌رنگ‌های کاغذی" />
          </div>
        </div>
      </div>
      <div className="paper"><Showcase /></div>
      <section id="studio" className="modelGallery">
        <div className="wrap">
          <h2>استودیوی سه‌بعدی چاپ</h2>
          <p>یک مدل رو انتخاب کن و با کشیدن روی تصویر، از زاویه‌های مختلف ببینش.</p>
        </div>
        <Studio />
      </section>
      <div className="wrap shortcuts">
        {[
          {
            Icon: SwatchBook,
            title: "انتخاب محصول",
            hint: "مرور دسته‌های چاپ",
            url: "/catalog",
          },
          {
            Icon: PackageOpen,
            title: "پیگیری سفارش",
            hint: "وضعیت و تاریخچه سفارش",
            url: "/account?view=orders/",
          },
          {
            Icon: FileCheck2,
            title: "فایل‌های چاپ",
            hint: "بررسی و تأیید نسخه‌ها",
            url: "/account?view=files/",
          },
          {
            Icon: MessagesSquare,
            title: "پشتیبانی",
            hint: "گفتگو با کارشناسان",
            url: "/account?view=support/tickets/",
          },
        ].map(({ Icon, title, hint, url }) => (
          <Link key={url} href={url}>
            <span>
              <Icon size={29} />
            </span>
            <div>
              <strong>{title}</strong>
              <small>{hint}</small>
            </div>
            <ArrowUpLeft size={16} />
          </Link>
        ))}
      </div>
      <section id="process" className="wrap">
        <div className="kicker">
          <i />
          مسیر تولید
        </div>
        <h2>چطور سفارش بدهم؟</h2>
        <div className="grid">
          {[
            [
              Layers3,
              "انتخاب و استعلام",
              "ویژگی‌های محصول را مشخص کن. درخواست برای بررسی و صدور پیش‌فاکتور به کارشناس می‌رسد.",
            ],
            [
              ClipboardCheck,
              "تأیید و ثبت سفارش",
              "جزئیات و مهلت قیمت را بررسی کن و پیش‌فاکتور پذیرفته‌شده را به سفارش تبدیل کن.",
            ],
            [
              ScanLine,
              "کنترل فایل چاپ",
              "فایل را بارگذاری کن، نتیجه بررسی را ببین و همان نسخه‌ای را که برای چاپ می‌خواهی تأیید کن.",
            ],
          ].map(([Icon, title, desc], i) => (
            <article key={i} className="card step">
              <Icon />
              <h3>{String(title)}</h3>
              <p>{String(desc)}</p>
            </article>
          ))}
        </div>
      </section>
      <section id="faq" className="wrap faq">
        <h2>سوالات متداول</h2>
        <div>
          {[
            [
              "قیمت چاپ چه زمانی مشخص می‌شود؟",
              "پس از بررسی درخواست، مبلغ نهایی و مهلت اعتبار را در بخش پیش‌فاکتورها می‌بینی.",
            ],
            [
              "چه فایل‌هایی پذیرفته می‌شوند؟",
              "فرمت‌های PDF، PNG، JPEG و TIFF پشتیبانی می‌شوند. نوع واقعی و یکپارچگی فایل توسط سرور بررسی می‌شود.",
            ],
            [
              "اگر فایل را تغییر بدهم چه می‌شود؟",
              "تأیید قبلی برای نسخه جدید معتبر نیست. بعد از بررسی، نسخه جدید را جداگانه تأیید کن.",
            ],
            [
              "آیا امکان لغو سفارش وجود دارد؟",
              "در وضعیت‌های مجاز پیش از تولید می‌توانی درخواست لغو ثبت کنی. نتیجه پس از بررسی مشخص می‌شود.",
            ],
          ].map(([q, a]) => (
            <details key={q}>
              <summary>{q}</summary>
              <p>{a}</p>
            </details>
          ))}
        </div>
      </section>
    </>
  );
}
