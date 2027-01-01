"use client";
import { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { digits } from "@/lib/domain";
import { match } from "@/lib/domain";
function Login({ staff }: { staff: boolean }) {
  const [challenge, set] = useState("");
  const [message, show] = useState("");
  const {
    register,
    handleSubmit,
    reset,
    formState: { isSubmitting },
  } = useForm<Record<string, string>>({ shouldUnregister: true });
  const next = useSearchParams().get("product");
  const view = useSearchParams().get("view") || "";
  return (
    <section className="wrap auth">
      <form
        className="card stack"
        onSubmit={handleSubmit(async (v) => {
          show("");
          try {
            if (challenge) {
              await api(
                `auth/${staff ? "staff" : "customer"}/otp/verify/`,
                "POST",
                { challenge_id: challenge, code: digits(v.code.trim()) },
              );
              if (view && match(view.split("?")[0], "GET")?.staff === staff) {
                location.replace(
                  (staff ? "/admin" : "/account") +
                    "?view=" +
                    encodeURIComponent(view),
                );
                return;
              }
              location.replace(
                staff
                  ? "/admin"
                  : next && z.uuid().safeParse(next).success
                    ? "/catalog/" + next
                    : "/account",
              );
              return;
            }
            const phone = digits(v.phone || "").trim();
            if (
              !staff &&
              !z
                .string()
                .regex(/^\+?[\d\s()-]{10,20}$/)
                .safeParse(phone).success
            ) {
              show("شماره موبایل را بررسی کنید.");
              return;
            }
            const r = await api<{ challenge_id: string }>(
              staff ? "auth/staff/login/" : "auth/customer/otp/request/",
              "POST",
              staff
                ? { username: v.username, password: v.password }
                : { phone_number: phone },
            );
            reset();
            set(r.challenge_id);
          } catch (e) {
            show((e as Error).message);
          }
        })}
      >
        <ShieldCheck size={38} color="var(--cyan)" />
        <h1>
          {challenge
            ? "تأیید کد یک‌بارمصرف"
            : staff
              ? "ورود کارکنان"
              : "ورود یا ثبت‌نام"}
        </h1>
        {challenge ? (
          <>
            <label>
              کد تأیید
              <input
                {...register("code")}
                autoComplete="one-time-code"
                inputMode="numeric"
                dir="ltr"
                required
                maxLength={16}
              />
            </label>
            <button
              type="button"
              className="ghost"
              onClick={() => {
                set("");
                show("");
              }}
            >
              بازگشت و درخواست دوباره
            </button>
          </>
        ) : staff ? (
          <>
            <label>
              نام کاربری
              <input
                {...register("username")}
                autoComplete="username"
                required
              />
            </label>
            <label>
              رمز عبور
              <input
                {...register("password")}
                autoComplete="current-password"
                type="password"
                required
              />
            </label>
          </>
        ) : (
          <>
            <label>
              شماره موبایل
              <input
                {...register("phone")}
                placeholder="09xx xxx xxxx"
                type="tel"
                autoComplete="tel"
                dir="ltr"
                required
              />
            </label>
            <small>با تأیید شماره جدید، حساب شما ساخته می‌شود.</small>
          </>
        )}
        {message && <p role="alert">{message}</p>}
        <button disabled={isSubmitting}>
          {isSubmitting
            ? "در حال بررسی…"
            : challenge
              ? "تأیید و ورود"
              : "درخواست کد تأیید"}
        </button>
        <Link href={staff ? "/login" : "/login?staff=1"}>
          {staff ? "ورود مشتریان" : "ورود کارکنان"}
        </Link>
      </form>
    </section>
  );
}
function Form() {
  const staff = useSearchParams().get("staff") === "1";
  return <Login key={String(staff)} staff={staff} />;
}
export default function Page() {
  return (
    <Suspense>
      <Form />
    </Suspense>
  );
}
