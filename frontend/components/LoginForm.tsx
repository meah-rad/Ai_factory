"use client";

import { useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";

import { ApiError, apiRequest } from "@/lib/api";
import { writeSession, type TokenPairLike } from "@/lib/session";
import { Link, useRouter } from "@/lib/navigation";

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
        <label htmlFor="email" className="block text-xs font-medium text-muted-foreground">
          {t("email")}
        </label>
        <input
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          required
          placeholder={t("emailPlaceholder")}
          className="w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none transition-colors focus:border-primary/60 focus:ring-2 focus:ring-primary/20"
        />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="password" className="block text-xs font-medium text-muted-foreground">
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
          className="w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none transition-colors focus:border-primary/60 focus:ring-2 focus:ring-primary/20"
        />
      </div>

      {phase === "error" && errorCode && (
        <p
          role="alert"
          className="rounded-md bg-rose-500/10 px-3 py-2 text-xs leading-relaxed text-rose-300"
        >
          {localize(errorCode)}
          <span className="ml-2 font-mono text-[10px] text-rose-400/70">{errorCode}</span>
        </p>
      )}

      <button
        type="submit"
        disabled={busy}
        className="w-full rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
      >
        {busy ? t("submitting") : t("submit")}
      </button>

      <p className="text-center text-xs text-muted-foreground">
        {t("noAccount")}{" "}
        <Link href="/register" className="text-primary transition-opacity hover:opacity-80">
          {t("createAccount")}
        </Link>
      </p>

      <Link
        href="/"
        className="block text-center text-xs text-muted-foreground transition-colors hover:text-foreground"
      >
        {t("backHome")}
      </Link>
    </form>
  );
}
