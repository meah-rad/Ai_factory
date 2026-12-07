export type ProductionStatus =
  | "pending"
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled";

export type ProductionStage =
  | "requirement"
  | "prd"
  | "tasks"
  | "develop"
  | "test"
  | "build"
  | "deploy"
  | "verify";

export type ProductionStepStatus =
  | "pending"
  | "running"
  | "succeeded"
  | "failed"
  | "skipped";

export type ProductionStep = {
  id: string;
  stage: ProductionStage;
  seq: number;
  status: ProductionStepStatus;
  input: Record<string, unknown> | null;
  output: Record<string, unknown> | null;
  tokens: number;
  error_code: string | null;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
};

export type ProductionRun = {
  id: string;
  team_id: string;
  project_id: string;
  requirement_id: string | null;
  requirement_text: string;
  status: ProductionStatus;
  stage: ProductionStage;
  prd: Record<string, unknown> | null;
  tasks: Array<Record<string, string>> | null;
  agent_ids: Record<string, string> | null;
  dev_run_id: string | null;
  test_run_id: string | null;
  build_id: string | null;
  deployment_id: string | null;
  app_url: string | null;
  max_fix_rounds: number;
  total_tokens: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  steps: ProductionStep[];
};

export type ProductionRunList = { items: ProductionRun[] };

export const PRODUCTION_STAGES: ProductionStage[] = [
  "requirement",
  "prd",
  "tasks",
  "develop",
  "test",
  "build",
  "deploy",
  "verify",
];

export function isActiveProduction(status: ProductionStatus): boolean {
  return status === "pending" || status === "running";
}

export function stageIndex(stage: ProductionStage): number {
  return PRODUCTION_STAGES.indexOf(stage);
}
