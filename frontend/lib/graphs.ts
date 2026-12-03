// M03 任务编排的前端类型（Day 9）。

export type GraphStatus =
  | "pending"
  | "running"
  | "paused"
  | "succeeded"
  | "failed"
  | "cancelled";

export type NodeStatus = "pending" | "running" | "succeeded" | "failed" | "skipped";

export const GRAPH_STATUSES: GraphStatus[] = [
  "pending",
  "running",
  "paused",
  "succeeded",
  "failed",
  "cancelled",
];

export const GRAPH_ROLES = ["planner", "architect", "coder", "tester"] as const;
export type GraphRole = (typeof GRAPH_ROLES)[number];

export interface GraphNode {
  id: string;
  node_key: string;
  name: string;
  role: string;
  agent_name: string;
  agent_version: number;
  model: string;
  status: NodeStatus;
  attempts: number;
  input_text: string;
  output: unknown;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  depends_on: string[];
}

export interface GraphEdge {
  from_key: string;
  to_key: string;
}

export interface Graph {
  id: string;
  team_id: string;
  project_id: string | null;
  name: string;
  status: GraphStatus;
  input_text: string;
  output: unknown;
  error_code: string | null;
  error_message: string | null;
  max_attempts: number;
  max_parallelism: number;
  step_timeout_seconds: number;
  total_tokens: number;
  nodes: GraphNode[];
  edges: GraphEdge[];
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface GraphList {
  items: Graph[];
}

export interface GraphEvent {
  id: number;
  kind: string;
  from_status: string | null;
  to_status: string;
  detail: unknown;
  created_at: string;
}

export interface GraphEventList {
  items: GraphEvent[];
}

/** 图还在跑吗（决定要不要继续轮询）。 */
export function isActive(status: GraphStatus): boolean {
  return status === "pending" || status === "running" || status === "paused";
}

export function formatDuration(ms: number): string {
  if (!ms) return "—";
  if (ms < 1000) return `${ms} ms`;
  const seconds = Math.round(ms / 100) / 10;
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes} m ${Math.round(seconds - minutes * 60)} s`;
}

/** 输出里优先展示结构化 data，其次是文本。 */
export function outputText(output: unknown): string {
  if (output === null || output === undefined) return "";
  if (typeof output === "string") return output;
  if (typeof output === "object") {
    const record = output as Record<string, unknown>;
    if (record.data !== undefined && record.data !== null) {
      return JSON.stringify(record.data, null, 2);
    }
    if (typeof record.text === "string") return record.text;
    return JSON.stringify(output, null, 2);
  }
  return String(output);
}
