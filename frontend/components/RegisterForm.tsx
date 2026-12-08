"use client";

import { useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";

import { ApiError, apiRequest } from "@/lib/api";
import { localeEntries } from "@/lib/locales";
import { writeSession, type TokenPairLike } from "@/lib/session";
import { useRouter } from "@/lib/navigation";

type Phase = "idle" | "submitting" | "error";

interface AuthOut {
  user: { id: string; email: string; display_name: string; locale: string };
  tokens: TokenPairLike;
}

export function RegisterForm() {
  const t = useTranslations("auth");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const router = useRouter();

  const [phase, setPhase] = useState<Phase>("idle");
  const [errorCode, setErrorCode] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setPhase("submitting");
    setErrorCode(null);

    try {
      const result = await apiRequest<AuthOut>("/auth/register", {
        method: "POST",
        headers: { "X-Locale": locale },
        body: JSON.stringify({
          email: String(form.get("email") ?? ""),
          password: String(form.get("password") ?? ""),
          display_name: String(form.get("displayName") ?? ""),
          // 账号语言默认跟随界面语言，之后在账号设置里改
          locale: String(form.get("locale") ?? locale),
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
        <label htmlFor="displayName" className="label">
          {t("displayName")}
        </label>
        <input
          id="displayName"
          name="displayName"
          type="text"
          autoComplete="nickname"
          required
          maxLength={64}
          placeholder={t("displayNamePlaceholder")}
          className="input"
        />
      </div>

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
          autoComplete="new-password"
          required
          minLength={8}
          placeholder={t("passwordPlaceholder")}
          className="input"
        />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="locale" className="label">
          {t("accountLanguage")}
        </label>
        <select
          id="locale"
          name="locale"
          defaultValue={locale}
          className="input"
        >
          {localeEntries.map((entry) => (
            <option key={entry.code} value={entry.code}>
              {entry.native_name}
            </option>
          ))}
        </select>
      </div>

      {phase === "error" && errorCode && (
        <p
          role="alert"
          className="rounded-md bg-rose-50 px-3 py-2 text-sm leading-relaxed text-rose-700"
        >
          {tErrors.has(errorCode) ? tErrors(errorCode) : tErrors("UNKNOWN")}
          <span className="ml-2 font-mono text-xs text-rose-600">{errorCode}</span>
        </p>
      )}

      <button
        type="submit"
        disabled={busy}
        className="btn btn-primary w-full"
      >
        {busy ? t("registerSubmitting") : t("registerSubmit")}
      </button>
    </form>
  );
}
