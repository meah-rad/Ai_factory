export type UsageRange = "24h" | "7d" | "30d";

export type UsagePoint = {
  day: string;
  pv: number;
  uv: number;
  sessions: number;
  errors_5xx: number;
  p95_ms: number;
  bytes_out: number;
  score: number | null;
  grade: string | null;
};

export type UsageSummary = {
  project_id: string;
  range: UsageRange;
  pv: number;
  uv: number;
  sessions: number;
  errors_5xx: number;
  error_rate: number;
  p95_ms: number;
  bytes_out: number;
  score: number | null;
  grade: string | null;
  has_data: boolean;
  points: UsagePoint[];
};

export type AppUsage = {
  project_id: string;
  project_name: string;
  slug: string;
  pv: number;
  uv: number;
  sessions: number;
  errors_5xx: number;
  p95_ms: number;
  score: number | null;
  grade: string | null;
};

export type TeamUsage = {
  range: UsageRange;
  apps: AppUsage[];
  total_pv: number;
  total_uv: number;
  total_errors: number;
  generated_at: string;
};

export type ModelCost = {
  model: string;
  requests: number;
  total_tokens: number;
  cost_usd: number;
};

export type CostView = {
  project_id: string;
  range: UsageRange;
  pv: number;
  uv: number;
  sessions: number;
  ai_cost_usd: number;
  cost_per_uv_usd: number | null;
  total_tokens: number;
  requests: number;
  errors: number;
  by_model: ModelCost[];
  has_data: boolean;
};

export function formatUsd(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (value === 0) return "$0";
  if (value < 0.01) return `$${value.toFixed(4)}`;
  return `$${value.toFixed(2)}`;
}

export function formatBytes(bytes: number): string {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 10 || unit === 0 ? 0 : 1)} ${units[unit]}`;
}

export function errorRatePercent(rate: number): string {
  return `${(rate * 100).toFixed(2)}%`;
}

export function gradeColor(grade: string | null): string {
  if (grade === "A") return "text-emerald-300 border-emerald-400/40 bg-emerald-400/10";
  if (grade === "B") return "text-sky-300 border-sky-400/40 bg-sky-400/10";
  if (grade === "C") return "text-amber-300 border-amber-400/40 bg-amber-400/10";
  if (grade === "D" || grade === "E")
    return "text-rose-300 border-rose-400/40 bg-rose-400/10";
  return "text-slate-400 border-white/10 bg-white/5";
}
