export type Factor = {
  key: string;
  label: string;
  score: number;
  max_score: number;
  detail: string;
};

export type Suggestion = {
  action: string;
  reason: string;
};

export type AppOverview = {
  project_id: string;
  project_name: string;
  slug: string;
  pv: number;
  uv: number;
  sessions: number;
  errors_5xx: number;
  error_rate: number;
  p95_ms: number;
  bytes_out: number;
  cpu_pct: number | null;
  mem_mb: number | null;
  ai_cost_usd: number;
  ai_tokens: number;
  ai_requests: number;
  cost_per_uv_usd: number | null;
  score: number;
  grade: string;
  factors: Factor[];
  suggestion: Suggestion | null;
};

export type Overview = {
  range: string;
  apps: AppOverview[];
  total_pv: number;
  total_uv: number;
  total_errors: number;
  total_cost_usd: number;
  generated_at: string;
};

export const RANGES = ["24h", "7d", "30d"] as const;
export type Range = (typeof RANGES)[number];
export type UsageRange = Range;

export function formatCost(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `$${value.toFixed(4)}`;
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${(value * 100).toFixed(2)}%`;
}
