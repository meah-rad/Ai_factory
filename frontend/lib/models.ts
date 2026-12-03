export interface ModelSpec {
  id: string;
  display_name: string;
  context_window: number | null;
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

export interface UsageSummary {
  total_requests: number;
  ok_requests: number;
  error_requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  by_model: Record<string, { requests: number; total_tokens: number }>;
}

export const PROVIDER_KINDS = ["openai_compatible"] as const;

export function formatTokens(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}k`;
  return String(value);
}
