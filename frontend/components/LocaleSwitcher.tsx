"use client";

import { useLocale } from "next-intl";

import { Link, usePathname } from "@/lib/navigation";
import { localeEntries } from "@/lib/locales";

/**
 * 语言切换器：**完全由注册表快照渲染**，没有写死的三种语言。
 * 注册表里加一种语言并重建前端后，这里自动多一个按钮。
 */
export function LocaleSwitcher() {
  const activeLocale = useLocale();
  const pathname = usePathname();

  return (
    <nav
      aria-label="Language"
      className="flex shrink-0 items-center gap-0.5 rounded-lg border border-border bg-muted p-0.5"
    >
      {localeEntries.map((item) => {
        const active = item.code === activeLocale;
        return (
          <Link
            key={item.code}
            href={pathname}
            locale={item.code}
            hrefLang={item.code}
            aria-current={active ? "true" : undefined}
            title={item.english_name}
            className={[
              "whitespace-nowrap rounded-md px-2 py-1 text-xs font-medium transition-colors",
              active
                ? "bg-card text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground",
            ].join(" ")}
          >
            <span className="sm:hidden">{item.code.split("-")[0].toUpperCase()}</span>
            <span className="hidden sm:inline">{item.native_name}</span>
          </Link>
        );
      })}
    </nav>
  );
}
