"use client";

import { useTranslations } from "next-intl";

import { AccountMenu } from "@/components/AccountMenu";
import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import { Link } from "@/lib/navigation";

/**
 * 项目相关页面的顶栏。
 *
 * 这些页面是客户端组件（会话在 localStorage，服务端读不到），所以顶栏也必须是
 * 客户端组件 —— 服务端组件不能被客户端组件 import。
 */
export function PageHeader() {
  const t = useTranslations("common");

  return (
    <header className="relative flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary/15 ring-1 ring-primary/40">
          <span className="text-sm font-bold text-primary">AI</span>
        </div>
        <div>
          <Link
            href="/"
            className="text-base font-semibold tracking-tight transition-colors hover:text-primary"
          >
            {t("brand")}
          </Link>
          <p className="text-xs text-muted-foreground">{t("tagline")} · V1.0</p>
        </div>
      </div>

      <nav className="flex flex-wrap items-center gap-3 text-xs">
        <Link
          href="/projects"
          className="text-muted-foreground transition-colors hover:text-foreground"
        >
          {t("projects")}
        </Link>
        <Link
          href="/settings/providers"
          className="text-muted-foreground transition-colors hover:text-foreground"
        >
          {t("models")}
        </Link>
        <Link
          href="/settings/agents"
          className="text-muted-foreground transition-colors hover:text-foreground"
        >
          {t("agents")}
        </Link>
        <Link
          href="/settings/skills"
          className="text-muted-foreground transition-colors hover:text-foreground"
        >
          {t("skills")}
        </Link>
        <Link
          href="/graphs"
          className="text-muted-foreground transition-colors hover:text-foreground"
        >
          {t("graphs")}
        </Link>
        <Link
          href="/templates"
          className="text-muted-foreground transition-colors hover:text-foreground"
        >
          {t("templates")}
        </Link>
        <Link
          href="/market"
          className="text-muted-foreground transition-colors hover:text-foreground"
        >
          {t("market")}
        </Link>
        <Link
          href="/analytics"
          className="text-muted-foreground transition-colors hover:text-foreground"
        >
          {t("analytics")}
        </Link>
        <AccountMenu />
        <LocaleSwitcher />
      </nav>
    </header>
  );
}
