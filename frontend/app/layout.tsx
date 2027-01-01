import localFont from "next/font/local";
import "./style.css";
import { Shell } from "@/components/Shell";
const estedad = localFont({
  src: "./Estedad.woff2",
  weight: "100 900",
  display: "swap",
  variable: "--font-estedad",
});
export const metadata = {
  title: "چاپینو | استودیوی چاپ",
  description:
    "از انتخاب محصول و استعلام قیمت تا بررسی فایل و پیگیری سفارش چاپ",
};
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fa" dir="rtl" className={estedad.variable} data-scroll-behavior="smooth">
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
