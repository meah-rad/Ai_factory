/** M03 Agent 相关类型与常量（与后端 schemas/agent.py 对齐）。 */

export const AGENT_ROLES = ["planner", "architect", "coder", "tester", "custom"] as const;
export type AgentRole = (typeof AGENT_ROLES)[number];

export interface AgentVersion {
  version: number;
  system_prompt: string;
  output_schema: Record<string, unknown> | null;
  temperature: number;
  max_tokens: number;
  max_steps: number;
  skills: string[];
  tools: string[];
  created_at: string;
}

export interface Agent {
  id: string;
  team_id: string;
  name: string;
  role: AgentRole | string;
  description: string | null;
  provider_id: string | null;
  model: string;
  current_version: number;
  enabled: boolean;
  created_at: string;
  updated_at: string | null;
  version: AgentVersion;
}

export interface AgentList {
  items: Agent[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface AgentRun {
  id: string;
  agent_id: string;
  agent_version: number;
  status: "ok" | "error" | string;
  text: string;
  data: unknown;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
}

export interface RunList {
  items: AgentRun[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface AgentTemplate {
  key: string;
  name: string;
  role: string;
  description: string;
  system_prompt: string;
  tools: string[];
}

export interface TemplateList {
  items: AgentTemplate[];
}
