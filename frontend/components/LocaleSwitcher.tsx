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
      className="flex items-center gap-1 rounded-lg border border-border bg-muted/20 p-1"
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
              "rounded-md px-2 py-1 text-xs transition-colors",
              active
                ? "bg-primary/15 font-medium text-primary ring-1 ring-primary/30"
                : "text-muted-foreground hover:text-foreground",
            ].join(" ")}
          >
            {item.native_name}
          </Link>
        );
      })}
    </nav>
  );
}
