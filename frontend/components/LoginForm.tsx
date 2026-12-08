"use client";

import { useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";

import { ApiError, apiRequest } from "@/lib/api";
import { writeSession, type TokenPairLike } from "@/lib/session";
import { useRouter } from "@/lib/navigation";

type Phase = "idle" | "submitting" | "error";

/** 后端 AuthOut：user + tokens */
interface AuthOut {
  user: { id: string; email: string; display_name: string; locale: string };
  tokens: TokenPairLike;
}

/**
 * 登录表单。
 *
 * 错误本地化约定：后端只返回错误码（`AUTH_INVALID_CREDENTIALS` 等），前端用
 * `errors.<CODE>` 从词典取文案，取不到退到 `errors.UNKNOWN`。后端因此完全不需要知道界面语言。
 */
export function LoginForm() {
  const t = useTranslations("login");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const router = useRouter();

  const [phase, setPhase] = useState<Phase>("idle");
  const [errorCode, setErrorCode] = useState<string | null>(null);

  function localize(code: string) {
    return tErrors.has(code) ? tErrors(code) : tErrors("UNKNOWN");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setPhase("submitting");
    setErrorCode(null);

    try {
      const result = await apiRequest<AuthOut>("/auth/login", {
        method: "POST",
        headers: { "X-Locale": locale },
        body: JSON.stringify({
          email: String(form.get("email") ?? ""),
          password: String(form.get("password") ?? ""),
        }),
      });
      writeSession(result.tokens);
      router.replace("/");
      router.refresh();
    } catch (error) {
      setErrorCode(error instanceof ApiError ? error.code : "NETWORK_ERROR");
      setPhase("error");
    }
  }

  const busy = phase === "submitting";

  return (
    <form onSubmit={handleSubmit} className="mt-8 space-y-4" noValidate>
      <div className="space-y-1.5">
        <label htmlFor="email" className="label">
          {t("email")}
        </label>
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          required
          placeholder={t("emailPlaceholder")}
          className="input"
        />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="password" className="label">
          {t("password")}
        </label>
        <input
          id="password"
          name="password"
          type="password"
          autoComplete="current-password"
          required
          minLength={8}
          placeholder={t("passwordPlaceholder")}
          className="input"
        />
      </div>

      {phase === "error" && errorCode && (
        <p
          role="alert"
          className="rounded-md bg-rose-50 px-3 py-2 text-sm leading-relaxed text-rose-700"
        >
          {localize(errorCode)}
          <span className="ml-2 font-mono text-xs text-rose-600">{errorCode}</span>
        </p>
      )}

      <button type="submit" disabled={busy} className="btn btn-primary w-full">
        {busy ? t("submitting") : t("submit")}
      </button>
    </form>
  );
}
