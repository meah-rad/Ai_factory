/** M07 测试中心的数据形状（与后端 TestRunOut / TestSummaryOut 一一对应）。 */

export type TestRunStatus =
  | "pending"
  | "running"
  | "passed"
  | "failed"
  | "error"
  | "cancelled";

export type TestCaseStatus = "passed" | "failed" | "error" | "skipped";

export type FailureKind =
  | "assertion"
  | "import"
  | "syntax"
  | "timeout"
  | "environment"
  | "runtime"
  | "unknown";

export interface TestCase {
  id: string;
  name: string;
  status: TestCaseStatus;
  duration_ms: number | null;
  message: string;
  traceback: string;
  file_path: string;
  line_no: number | null;
  kind: FailureKind;
}

export interface TestRun {
  id: string;
  team_id: string;
  project_id: string;
  status: TestRunStatus;
  command: string;
  total: number;
  passed: number;
  failed: number;
  errors: number;
  skipped: number;
  duration_ms: number;
  exit_code: number | null;
  output: string;
  error_code: string | null;
  created_by: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  cases: TestCase[];
}

export interface TestRunList {
  items: TestRun[];
}

export interface TestTrendPoint {
  created_at: string;
  status: TestRunStatus;
  total: number;
  passed: number;
}

export interface TestSummary {
  total_runs: number;
  last_status: TestRunStatus | null;
  last_run_at: string | null;
  pass_rate: number;
  cases_total: number;
  cases_passed: number;
  trend: TestTrendPoint[];
}

export const TEST_RUN_STATUSES: TestRunStatus[] = [
  "pending",
  "running",
  "passed",
  "failed",
  "error",
  "cancelled",
];

export function isActiveRun(status: TestRunStatus): boolean {
  return status === "pending" || status === "running";
}

export function formatDuration(ms: number | null): string {
  if (ms === null || Number.isNaN(ms)) return "—";
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

export function passRatePercent(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}
