export interface MarketApp {
  id: string;
  project_id: string;
  project_name: string;
  project_slug: string;
  deployment_id: string | null;
  url: string | null;
  title_i18n: Record<string, string>;
  summary_i18n: Record<string, string>;
  visibility: "team" | "private";
  is_active: boolean;
  view_count: number;
  install_count: number;
  published_at: string;
  updated_at: string;
}

export interface MarketAppList {
  items: MarketApp[];
  total: number;
}

export interface MarketCloneResult {
  project_id: string;
  project_slug: string;
  files_copied: number;
}

/** M11 的团队访问指标；M10 不计算，只在前端按 project_id 合并。 */
export interface TeamAnalyticsApp {
  project_id: string;
  project_name: string;
  slug: string;
  pv: number;
  uv: number;
  sessions: number;
  errors_5xx: number;
  p95_ms: number;
  uv_prev_week: number;
  wow_pct: number | null;
  score: number | null;
  grade: string | null;
}

export interface TeamAnalytics {
  range: string;
  apps: TeamAnalyticsApp[];
  total_pv: number;
  total_uv: number;
  total_errors: number;
  generated_at: string;
}

export interface MarketCard extends MarketApp {
  week_uv: number;
  prev_week_uv: number;
  wow_pct: number | null;
  score: number | null;
  grade: string | null;
  pv: number;
}

export function mergeCards(
  apps: MarketApp[],
  analytics: TeamAnalyticsApp[],
): MarketCard[] {
  const byProject = new Map(analytics.map((item) => [item.project_id, item]));
  return apps.map((app) => {
    const stats = byProject.get(app.project_id);
    return {
      ...app,
      week_uv: stats?.uv ?? 0,
      prev_week_uv: stats?.uv_prev_week ?? 0,
      wow_pct: stats?.wow_pct ?? null,
      score: stats?.score ?? null,
      grade: stats?.grade ?? null,
      pv: stats?.pv ?? 0,
    };
  });
}

export function localized(
  map: Record<string, string> | undefined,
  locale: string,
  fallback: string,
  defaultLocale: string,
): string {
  const value = map ?? {};
  return value[locale] || value[defaultLocale] || Object.values(value)[0] || fallback;
}
