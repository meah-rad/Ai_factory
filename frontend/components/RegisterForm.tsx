"use client";

import { useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";

import { ApiError, apiRequest } from "@/lib/api";
import { localeEntries } from "@/lib/locales";
import { writeSession, type TokenPairLike } from "@/lib/session";
import { Link, useRouter } from "@/lib/navigation";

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
        <label htmlFor="displayName" className="block text-xs font-medium text-muted-foreground">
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
          className="w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none transition-colors focus:border-primary/60 focus:ring-2 focus:ring-primary/20"
        />
      </div>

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
          autoComplete="new-password"
          required
          minLength={8}
          placeholder={t("passwordPlaceholder")}
          className="w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none transition-colors focus:border-primary/60 focus:ring-2 focus:ring-primary/20"
        />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="locale" className="block text-xs font-medium text-muted-foreground">
          {t("accountLanguage")}
        </label>
        <select
          id="locale"
          name="locale"
          defaultValue={locale}
          className="w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none transition-colors focus:border-primary/60 focus:ring-2 focus:ring-primary/20"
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
          className="rounded-md bg-rose-500/10 px-3 py-2 text-xs leading-relaxed text-rose-300"
        >
          {tErrors.has(errorCode) ? tErrors(errorCode) : tErrors("UNKNOWN")}
          <span className="ml-2 font-mono text-[10px] text-rose-400/70">{errorCode}</span>
        </p>
      )}

      <button
        type="submit"
        disabled={busy}
        className="w-full rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
      >
        {busy ? t("registerSubmitting") : t("registerSubmit")}
      </button>

      <p className="text-center text-xs text-muted-foreground">
        {t("haveAccount")}{" "}
        <Link href="/login" className="text-primary transition-opacity hover:opacity-80">
          {t("goSignIn")}
        </Link>
      </p>
    </form>
  );
}
