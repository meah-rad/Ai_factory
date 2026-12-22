import type { Metadata } from "next";
import { NextIntlClientProvider } from "next-intl";
import { getMessages, getTranslations } from "next-intl/server";
import { notFound } from "next/navigation";

import "@/app/globals.css";
import { getDirection, isSupportedLocale } from "@/lib/locales";

export async function generateMetadata({
  params,
}: {
  params: { locale: string };
}): Promise<Metadata> {
  if (!isSupportedLocale(params.locale)) return {};
  const t = await getTranslations({ locale: params.locale, namespace: "common" });
  return {
    title: t("brand"),
    description: t("tagline"),
  };
}

/**
 * 根布局（`app/[locale]/layout.tsx`）：`<html lang>` 与 `dir` 由实际语言决定，
 * 这样屏幕阅读器、浏览器翻译与字体回退都能拿到正确信息。
 *
 * 非法语言段直接 404，而不是静默回退到默认语言 —— 静默回退会让
 * `/xx/` 这类链接看起来「能打开」，实际上是错的页面。
 */
export default async function LocaleLayout({
  children,
  params,
}: Readonly<{ children: React.ReactNode; params: { locale: string } }>) {
  if (!isSupportedLocale(params.locale)) notFound();

  // Keep the archived workspace dictionaries out of the browser payload.
  const { common, account, auth, login, errors, console: consoleMessages } = await getMessages();

  return (
    <html lang={params.locale} dir={getDirection(params.locale)}>
      <body className="min-h-screen antialiased">
        <NextIntlClientProvider messages={{ common, account, auth, login, errors, console: consoleMessages }}>
          {children}
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
