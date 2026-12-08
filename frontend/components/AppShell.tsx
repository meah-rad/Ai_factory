"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { AccountMenu } from "@/components/AccountMenu";
import { Icon } from "@/components/Icon";
import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import {
  NAV_GROUPS,
  PROJECT_TABS,
  findNavItem,
  isBarePath,
  isNavItemActive,
  parseProjectPath,
} from "@/lib/appNav";
import { Link, usePathname } from "@/lib/navigation";

/**
 * 应用外壳：左侧分组导航 + 顶部面包屑 + 项目二级页签。
 *
 * 结构固定（品牌 / 导航 / 账号与版本），页面只负责正文，所以整个后台的
 * 层级是「一级分组 → 具体页面 → 项目内页签」，不再是一条 9 个链接的平铺顶栏。
 * 首页、登录、注册是公开页，保持无外壳（`isBarePath`）。
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const t = useTranslations("nav");
  const [mobileOpen, setMobileOpen] = useState(false);

  // 路由变化就收起抽屉；Esc 也能关
  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileOpen]);

  if (isBarePath(pathname)) return <>{children}</>;

  return (
    <div className="min-h-screen lg:flex">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-card focus:px-3 focus:py-2 focus:text-sm focus:shadow-pop"
      >
        {t("skipToContent")}
      </a>

      {/* 桌面端固定侧栏 */}
      <aside className="hidden w-[264px] shrink-0 border-r border-border bg-card lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <SidebarContent />
      </aside>

      {/* 移动端抽屉 */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label={t("menu.close")}
            onClick={() => setMobileOpen(false)}
            className="absolute inset-0 h-full w-full bg-slate-900/40"
          />
          <div className="absolute inset-y-0 left-0 flex w-72 max-w-[85%] flex-col bg-card shadow-pop">
            <SidebarContent onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-border bg-card/95 backdrop-blur">
          <div className="flex h-16 items-center gap-3 px-4 lg:px-8">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label={t("menu.open")}
              className="rounded-lg border border-border p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground lg:hidden"
            >
              <Icon name="menu" className="h-5 w-5" />
            </button>

            <Breadcrumbs />

            <div className="ml-auto flex items-center gap-2">
              <AccountMenu />
              <LocaleSwitcher />
            </div>
          </div>
        </header>

        <ProjectTabs />

        <div id="main-content" className="flex-1">
          {children}
        </div>
      </div>
    </div>
  );
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const t = useTranslations("nav");
  const tCommon = useTranslations("common");

  return (
    <>
      <div className="flex h-16 items-center gap-2.5 border-b border-border px-4">
        <Link
          href="/"
          onClick={onNavigate}
          className="flex items-center gap-2.5 rounded-lg outline-none"
        >
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-sm font-bold text-primary-foreground">
            AI
          </span>
          <span className="min-w-0">
            <span className="block truncate text-sm font-semibold leading-tight">
              {tCommon("brand")}
            </span>
            <span className="block truncate text-xs leading-tight text-muted-foreground">
              {tCommon("tagline")}
            </span>
          </span>
        </Link>
        {onNavigate && (
          <button
            type="button"
            onClick={onNavigate}
            aria-label={t("menu.close")}
            className="ml-auto rounded-lg p-2 text-muted-foreground hover:bg-muted"
          >
            <Icon name="close" className="h-5 w-5" />
          </button>
        )}
      </div>

      <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-5" aria-label={tCommon("brand")}>
        {NAV_GROUPS.map((group) => (
          <div key={group.labelKey}>
            <p className="mb-1.5 px-3 text-sm font-medium text-muted-foreground/80">
              {t(group.labelKey)}
            </p>
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const active = isNavItemActive(item, pathname);
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={[ "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors",
                        active
                          ? "bg-primary/10 font-medium text-primary"
                          : "text-foreground/80 hover:bg-muted hover:text-foreground",
                      ].join(" ")}
                    >
                      <Icon name={item.icon} className="h-[18px] w-[18px] shrink-0" />
                      <span className="truncate">{t(item.labelKey)}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="border-t border-border px-4 py-3">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          <a
            href="/api/v1/docs"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 hover:text-foreground"
          >
            {tCommon("apiDocs")}
            <Icon name="external" className="h-3.5 w-3.5" />
          </a>
          <a href="/health" target="_blank" rel="noreferrer" className="hover:text-foreground">
            {tCommon("health")}
          </a>
        </div>
        <p className="mt-1 font-mono text-sm text-muted-foreground/80">
          v{process.env.NEXT_PUBLIC_APP_VERSION ?? "1.0.0"}
        </p>
      </div>
    </>
  );
}

function Breadcrumbs() {
  const pathname = usePathname();
  const t = useTranslations("nav");
  const tTabs = useTranslations("projectNav");

  const project = parseProjectPath(pathname);
  const item = findNavItem(pathname);

  const crumbs: Array<{ label: string; href?: string }> = [];

  if (pathname.startsWith("/projects/new")) {
    crumbs.push({ label: t("items.projects"), href: "/projects" });
    crumbs.push({ label: t("breadcrumb.new") });
  } else if (project) {
    crumbs.push({ label: t("items.projects"), href: "/projects" });
    crumbs.push({ label: t("breadcrumb.detail"), href: `/projects/${project.projectId}` });
    const tab = PROJECT_TABS.find((entry) => entry.segment === project.tab);
    if (tab && tab.segment) crumbs.push({ label: tTabs(tab.labelKey) });
  } else if (item) {
    const group = NAV_GROUPS.find((entry) => entry.items.includes(item));
    // 单页分组（例如「项目」）不重复两级，避免「项目 › 项目列表」这种冗余
    if (group && group.items.length > 1) crumbs.push({ label: t(group.labelKey) });
    crumbs.push({ label: t(item.labelKey) });
  }

  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex min-w-0 items-center gap-1.5 whitespace-nowrap text-sm">
        <li>
          <Link
            href="/"
            className="shrink-0 text-muted-foreground transition-colors hover:text-foreground"
          >
            {t("breadcrumb.home")}
          </Link>
        </li>
        {crumbs.map((crumb, index) => (
          <li key={`${crumb.label}-${index}`} className="flex min-w-0 items-center gap-1.5">
            <Icon name="chevron" className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
            {crumb.href ? (
              <Link
                href={crumb.href}
                className="truncate text-muted-foreground transition-colors hover:text-foreground"
              >
                {crumb.label}
              </Link>
            ) : (
              <span className="truncate font-medium text-foreground">{crumb.label}</span>
            )}
          </li>
        ))}
      </ol>
    </nav>
  );
}

function ProjectTabs() {
  const pathname = usePathname();
  const t = useTranslations("projectNav");
  const project = parseProjectPath(pathname);

  if (!project) return null;

  return (
    <div className="border-b border-border bg-card">
      <div className="flex gap-1 overflow-x-auto px-4 lg:px-8">
        {PROJECT_TABS.map((tab) => {
          const href = tab.segment
            ? `/projects/${project.projectId}/${tab.segment}`
            : `/projects/${project.projectId}`;
          const active = project.tab === tab.segment;
          return (
            <Link
              key={tab.labelKey}
              href={href}
              aria-current={active ? "page" : undefined}
              className={[ "shrink-0 border-b-2 px-3 py-2.5 text-sm transition-colors",
                active
                  ? "border-primary font-medium text-primary"
                  : "border-transparent text-muted-foreground hover:border-border hover:text-foreground",
              ].join(" ")}
            >
              {t(tab.labelKey)}
            </Link>
          );
        })}
      </div>
    </div>
  );
}
