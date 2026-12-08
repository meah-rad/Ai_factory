/**
 * 全站导航结构（唯一来源）。
 *
 * 侧边栏、面包屑共用这份定义 —— 加一个页面只改这里，不会出现「导航里有、
 * 面包屑里没有」这种不一致。`labelKey` 指向 `messages/*.json` 的 `nav` 命名空间，
 * 三种语言共用同一组 key（`scripts/check-i18n.ps1` 会校验 key 集合完全一致）。
 */
export type NavIconName =
  | "projects"
  | "models"
  | "agents"
  | "skills"
  | "templates"
  | "market"
  | "graphs"
  | "analytics"
  | "team"
  | "audit";

export interface NavItem {
  href: string;
  labelKey: string;
  icon: NavIconName;
  /** 命中这些前缀时也算当前页（例如项目详情页仍高亮「项目」） */
  matchPrefixes?: string[];
}

export interface NavGroup {
  labelKey: string;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    labelKey: "groups.projects",
    items: [
      {
        href: "/projects",
        labelKey: "items.projects",
        icon: "projects",
        matchPrefixes: ["/projects"],
      },
    ],
  },
  {
    labelKey: "groups.ai",
    items: [
      { href: "/settings/providers", labelKey: "items.providers", icon: "models" },
      { href: "/settings/agents", labelKey: "items.agents", icon: "agents" },
      { href: "/settings/skills", labelKey: "items.skills", icon: "skills" },
      { href: "/templates", labelKey: "items.templates", icon: "templates" },
      { href: "/market", labelKey: "items.market", icon: "market" },
    ],
  },
  {
    labelKey: "groups.insight",
    items: [
      { href: "/graphs", labelKey: "items.graphs", icon: "graphs" },
      { href: "/analytics", labelKey: "items.analytics", icon: "analytics" },
    ],
  },
  {
    labelKey: "groups.team",
    items: [
      { href: "/settings/team", labelKey: "items.team", icon: "team" },
      { href: "/settings/audit", labelKey: "items.audit", icon: "audit" },
    ],
  },
];

/** 项目内的二级导航：`segment` 为空表示项目概览。 */
export const PROJECT_TABS: Array<{ segment: string; labelKey: string }> = [
  { segment: "", labelKey: "overview" },
  { segment: "production", labelKey: "production" },
  { segment: "develop", labelKey: "develop" },
  { segment: "tests", labelKey: "tests" },
  { segment: "builds", labelKey: "builds" },
  { segment: "deploy", labelKey: "deploy" },
  { segment: "runtime", labelKey: "runtime" },
  { segment: "workspace", labelKey: "workspace" },
  { segment: "usage", labelKey: "usage" },
  { segment: "members", labelKey: "members" },
];

/** 不需要侧边栏的公开页面：首页、登录、注册。 */
export const BARE_PATHS = ["/", "/login", "/register"];

export function isBarePath(pathname: string): boolean {
  return BARE_PATHS.some(
    (bare) => pathname === bare || (bare !== "/" && pathname.startsWith(`${bare}/`)),
  );
}

/** 从 `/projects/<id>/<tab>` 里取出项目 id 与当前二级页签。 */
export function parseProjectPath(pathname: string): {
  projectId: string;
  tab: string;
} | null {
  const match = /^\/projects\/([^/]+)(?:\/([^/]*))?\/?$/.exec(pathname);
  if (!match) return null;
  const projectId = match[1];
  if (!projectId || projectId === "new") return null;
  return { projectId, tab: match[2] ?? "" };
}

export function isNavItemActive(item: NavItem, pathname: string): boolean {
  const prefixes = item.matchPrefixes ?? [item.href];
  return prefixes.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

/** 标题、导航里用的短标签：从路径反查 `nav` 的 labelKey。 */
export function findNavItem(pathname: string): NavItem | null {
  for (const group of NAV_GROUPS) {
    for (const item of group.items) {
      if (isNavItemActive(item, pathname)) return item;
    }
  }
  return null;
}
