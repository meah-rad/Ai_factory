export type DevRunStatus = "pending" | "running" | "succeeded" | "failed" | "cancelled";

export interface DevStep {
  id: string;
  stage: string;
  round: number;
  agent_id: string | null;
  agent_name: string | null;
  agent_version: number | null;
  status: string;
  input_text: string | null;
  output: Record<string, unknown> | null;
  tokens: number;
  latency_ms: number;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface DevRun {
  id: string;
  team_id: string;
  project_id: string;
  requirement: string;
  requirement_id: string | null;
  base_commit: string | null;
  skill_snapshot: { slug: string; name: string; version: number; checksum: string }[];
  incremental: boolean;
  status: DevRunStatus;
  stage: string;
  round: number;
  max_fix_rounds: number;
  agent_snapshot: Record<string, { id: string; name: string; role: string; version: number }>;
  output: Record<string, unknown> | null;
  test_exit_code: number | null;
  total_tokens: number;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  steps: DevStep[];
}

export interface DevRunList {
  items: DevRun[];
}

export const DEV_ROLES = ["planner", "architect", "coder", "tester"] as const;
export type DevRole = (typeof DEV_ROLES)[number];
