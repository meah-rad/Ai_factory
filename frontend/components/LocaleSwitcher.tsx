"use client";

import { useLocale, useTranslations } from "next-intl";

import { usePathname, useRouter } from "@/lib/navigation";
import { localeEntries } from "@/lib/locales";

/** 语言下拉选择器，默认语言由平台语言注册表（zh-CN）决定。 */
export function LocaleSwitcher() {
  const activeLocale = useLocale();
  const pathname = usePathname();
  const router = useRouter();
  const t = useTranslations("common");

  return (
    <label className="relative inline-flex shrink-0 items-center">
      <span className="sr-only">{t("switchLanguage")}</span>
      <select
        aria-label={t("switchLanguage")}
        value={activeLocale}
        onChange={(event) => {
          router.replace(pathname, { locale: event.target.value });
        }}
        className="h-9 appearance-none rounded-lg border border-border bg-card px-3 pr-8 text-sm text-foreground outline-none transition-colors hover:border-primary/50 focus:border-primary focus:ring-2 focus:ring-primary/15"
      >
        {localeEntries.map((item) => (
          <option key={item.code} value={item.code}>
            {item.native_name}
          </option>
        ))}
      </select>
      <span className="pointer-events-none absolute right-2 text-xs text-muted-foreground">⌄</span>
    </label>
  );
}
