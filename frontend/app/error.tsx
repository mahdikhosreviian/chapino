"use client";
export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <section className="wrap">
      <h1>نمایش صفحه ممکن نشد.</h1>
      <button onClick={reset}>تلاش دوباره</button>
    </section>
  );
}
