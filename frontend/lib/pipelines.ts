/** 流水线（Day 8）前端类型：与后端 `schemas/pipeline.py` 一一对应。 */

export type PipelineStatus = "pending" | "running" | "succeeded" | "failed" | "cancelled";
export type StepStatus = "pending" | "running" | "succeeded" | "failed" | "skipped";

export interface PipelineStep {
  id: string;
  seq: number;
  agent_id: string;
  agent_name: string;
  role: string;
  agent_version: number;
  model: string;
  status: StepStatus;
  attempts: number;
  input_text: string | null;
  output: { text?: string; data?: unknown } | null;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  latency_ms: number;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface Pipeline {
  id: string;
  team_id: string;
  project_id: string | null;
  name: string;
  status: PipelineStatus;
  input_text: string;
  output: { text?: string; data?: unknown } | null;
  error_code: string | null;
  error_message: string | null;
  max_attempts: number;
  total_tokens: number;
  steps: PipelineStep[];
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface PipelineList {
  items: Pipeline[];
  next_cursor: string | null;
  has_more: boolean;
}

export const PIPELINE_STATUSES: PipelineStatus[] = [
  "pending",
  "running",
  "succeeded",
  "failed",
  "cancelled",
];

export function isActive(status: PipelineStatus): boolean {
  return status === "pending" || status === "running";
}

export function formatDuration(ms: number): string {
  if (!ms) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}
