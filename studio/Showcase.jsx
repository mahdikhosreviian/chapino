import React, { useRef, useState } from "react";
import { ArrowLeft, ArrowRight } from "lucide-react";

const photos = [
  ["color", "بررسی رنگ چاپ با ذره‌بین"],
  ["paper", "نمونه رنگ‌های کاغذ"],
  ["press", "دستگاه چاپ صنعتی"],
];
export function Showcase() {
  const [slide, setSlide] = useState(0),
    touch = useRef(null);
  const change = (step) =>
    setSlide((v) => (v + step + photos.length) % photos.length);
  function move(e) {
    if (
      e.pointerType !== "mouse" ||
      matchMedia("(prefers-reduced-motion: reduce)").matches
    )
      return;
    const el = e.currentTarget,
      rect = el.getBoundingClientRect();
    el.style.setProperty(
      "--x",
      `${(e.clientX - rect.left) / rect.width - 0.5}`,
    );
    el.style.setProperty(
      "--y",
      `${(e.clientY - rect.top) / rect.height - 0.5}`,
    );
  }
  return (
    <div className="visual" role="region" aria-label="گالری عکاسی چاپ">
      <div
        className="photograph"
        onPointerMove={move}
        onPointerLeave={(e) => {
          e.currentTarget.style.removeProperty("--x");
          e.currentTarget.style.removeProperty("--y");
        }}
        onTouchStart={(e) => (touch.current = e.touches[0].clientX)}
        onTouchEnd={(e) => {
          const delta = e.changedTouches[0].clientX - touch.current;
          if (Math.abs(delta) > 55) change(Math.sign(delta));
        }}
      >
        {photos.map(([file, alt], i) => (
          <img
            key={file}
            fetchPriority={i === 0 ? "high" : "low"}
            className={i === slide ? "visible" : ""}
            aria-hidden={i !== slide}
            src={`/photos/${file}.webp`}
            alt={alt}
          />
        ))}
      </div>
      <div className="viewer-controls" dir="ltr">
        <button aria-label="عکس بعدی" onClick={() => change(1)}>
          <ArrowLeft size={19} />
        </button>
        <button aria-label="عکس قبلی" onClick={() => change(-1)}>
          <ArrowRight size={19} />
        </button>
        <span className="counter" aria-live="polite"><b>{String(slide+1).padStart(2,'0')}</b><i style={{'--position':slide}}/>03</span>
      </div>
      <span className="caption">{photos[slide][1]}</span>
    </div>
  );
}
