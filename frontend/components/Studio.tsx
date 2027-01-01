"use client";
import { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Rotate3D,
  Pause,
  Play,
  Maximize2,
  Minimize2,
  RotateCcw,
  ArrowRight,
} from "lucide-react";
import Link from "next/link";
import { useRead } from "@/lib/api";
import type { Models } from "@/lib/domain";
const categoryCodes = [
  "",
  "mug_tableware",
  "packaging_box",
  "textile_apparel",
  "book_publishing",
  "paper_office",
  "promotional_gifts",
  "lanyard_bracelet",
  "wide_format_advertising",
  "decorative_products",
  "paper_office",
];
const labels = [
  "استودیوی چاپ",
  "چاپ روی ماگ",
  "چاپ بسته‌بندی",
  "چاپ تیشرت",
  "دفتر کلاسوری",
  "کارت ویزیت",
  "خودکار",
  "دستبند",
  "پوستر فضایی",
  "چاپ هنری",
  "چاپ عکس",
  "دستگاه چاپ",
];
export function Studio() {
  const categories = useRead<{ results: Models["PublicCategory"][] }>(
    "catalog/categories/",
  );
  const mount = useRef<HTMLDivElement>(null);
  const studio = useRef<HTMLDivElement>(null);
  const [fullscreen, expand] = useState(false);
  const [canExpand, enable] = useState(false);
  const controller = useRef<{
    choose: (i: number) => void;
    pause: () => void;
    turn: (x: number) => void;
    activate: () => void;
    reset: () => void;
  } | null>(null);
  const [index, select] = useState(0),
    [paused, set] = useState(false),
    [ready, show] = useState(false);
  const category = categories.data?.results.find(
    (g) => g.code === categoryCodes[index],
  );
  useEffect(() => {
    const host = mount.current!;
    const sync = () => expand(document.fullscreenElement === studio.current);
    document.addEventListener("fullscreenchange", sync);
    let cancelled = false,
      dispose: (() => void) | undefined;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    import("./scene")
      .then(async ({ scene }) => {
        if (cancelled) return;
        const c = await scene(host, reduced, select);
        if (cancelled) {
          c.dispose();
          return;
        }
        controller.current = c;
        dispose = c.dispose;
        show(true);
        enable(!!document.fullscreenEnabled);
        set(reduced);
      })
      .catch(() => show(false));
    return () => {
      cancelled = true;
      document.removeEventListener("fullscreenchange", sync);
      dispose?.();
    };
  }, []);
  return (
    <div className="studio" ref={studio}>
      <div
        className="viewport"
        ref={mount}
        tabIndex={ready ? 0 : -1}
        role="group"
        aria-label="مدل سه‌بعدی؛ برای چرخش بکشید یا از کلیدهای جهت استفاده کنید"
        onKeyDown={(e) => {
          if (e.key === "Escape" && !fullscreen) controller.current?.choose(0);
          if (e.key === "Home") controller.current?.reset();
          if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
            e.preventDefault();
            controller.current?.turn(e.key === "ArrowLeft" ? -0.25 : 0.25);
          }
          if (e.key === "Enter") controller.current?.activate();
        }}
      />
      {!ready && (
        <div
          className="studioPreview"
          role="img"
          aria-label="دستگاه چاپ و نمونه‌های چاپی"
        />
      )}
      {ready && (
        <>
          <div className="sceneLabel">
            {index ? (
              <button onClick={() => controller.current?.choose(0)}>
                <ArrowRight size={15} /> بازگشت به استودیو
              </button>
            ) : (
              <>
                <Rotate3D size={17} /> برای نمای نزدیک، محصول را انتخاب کن
              </>
            )}
          </div>
          {index > 0 && category && (
            <Link
              href={"/catalog?category=" + category.id}
              className="sceneShop"
            >
              مشاهده {category.name} ←
            </Link>
          )}
          <div className="studioTools">
            {canExpand && (
              <button
                aria-label={fullscreen ? "خروج از تمام صفحه" : "تمام صفحه"}
                onClick={async () => {
                  try {
                    if (fullscreen) await document.exitFullscreen();
                    else await studio.current?.requestFullscreen();
                  } catch {
                    enable(false);
                  }
                }}
              >
                {fullscreen ? <Minimize2 size={18} /> : <Maximize2 size={18} />}
              </button>
            )}
            <button
              aria-label="بازنشانی زاویه"
              title="بازنشانی زاویه"
              onClick={() => controller.current?.reset()}
            >
              <RotateCcw size={18} />
            </button>
          </div>
          <div className="controls" role="group" aria-label="کنترل استودیو">
            <button
              aria-label="مدل قبلی"
              onClick={() =>
                controller.current?.choose(
                  (index + labels.length - 1) % labels.length,
                )
              }
            >
              <ChevronRight size={16} />
            </button>
            <span aria-live="polite">{labels[index]}</span>
            <button
              aria-label="مدل بعدی"
              onClick={() =>
                controller.current?.choose((index + 1) % labels.length)
              }
            >
              <ChevronLeft size={16} />
            </button>
            <button
              aria-label={paused ? "پخش" : "توقف حرکت"}
              onClick={() => {
                controller.current?.pause();
                set(!paused);
              }}
            >
              {paused ? <Play size={15} /> : <Pause size={15} />}
            </button>
            <button
              aria-label="چرخاندن مدل"
              onClick={() => controller.current?.turn(0.5)}
            >
              <Rotate3D size={19} />
            </button>
          </div>
        </>
      )}
    </div>
  );
}
