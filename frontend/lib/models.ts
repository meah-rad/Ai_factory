export interface ModelSpec {
  id: string;
  display_name: string;
  context_window: number | null;
  input_usd_per_1m?: number;
  output_usd_per_1m?: number;
}

export interface Provider {
  id: string;
  team_id: string;
  name: string;
  kind: string;
  base_url: string;
  resolve_ips: string | null;
  models: ModelSpec[];
  enabled: boolean;
  api_key_last4: string;
  has_key: boolean;
  created_at: string;
  updated_at: string | null;
}

export interface ProviderList {
  items: Provider[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface ProviderTest {
  ok: boolean;
  latency_ms: number;
  upstream_status: number | null;
  models: string[];
  reply: string | null;
  message: string;
}

export interface AgentUsage {
  agent_id: string | null;
  agent_name: string | null;
  requests: number;
  total_tokens: number;
  cost_usd: number;
}

export interface UsageSummary {
  total_requests: number;
  ok_requests: number;
  error_requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
  by_model: Record<string, { requests: number; total_tokens: number; cost_usd: number }>;
  by_agent: AgentUsage[];
}

export interface UsageEvent {
  id: string;
  created_at: string;
  provider_id: string;
  provider_name: string;
  model: string;
  project_id: string | null;
  agent_id: string | null;
  agent_name: string | null;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  status: string;
  error_code: string | null;
  cost_usd: number;
}

export interface UsageEventList {
  items: UsageEvent[];
  total: number;
  has_more: boolean;
}

export function formatUsd(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  if (value === 0) return "$0";
  if (value < 0.01) return `$${value.toFixed(4)}`;
  return `$${value.toFixed(2)}`;
}

export const PROVIDER_KINDS = ["openai_compatible"] as const;

export function formatTokens(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}k`;
  return String(value);
}
