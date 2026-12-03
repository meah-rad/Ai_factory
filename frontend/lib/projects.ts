/** M02 项目的数据形状（与后端 ProjectOut 一一对应）。 */

export type ProjectStatus = "draft" | "active" | "archived";

export const PROJECT_STATUSES: ProjectStatus[] = ["draft", "active", "archived"];

export const TECH_STACK_KEYS = [
  "frontend",
  "backend",
  "database",
  "runtime",
  "notes",
] as const;

export type TechStackKey = (typeof TECH_STACK_KEYS)[number];

export interface Project {
  id: string;
  team_id: string;
  name: string;
  slug: string;
  description: string | null;
  locale: string;
  locales: string[];
  status: ProjectStatus;
  tech_stack: Partial<Record<TechStackKey, string>>;
  git_url: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectList {
  items: Project[];
  next_cursor: null;
  has_more: boolean;
}

export interface Requirement {
  id: string;
  project_id: string;
  version: number;
  raw_text: string;
  prd: Record<string, unknown> | null;
  source: string;
  created_by: string | null;
  created_at: string;
}

export interface RequirementList {
  items: Requirement[];
  next_cursor: null;
  has_more: boolean;
}

export interface ProjectConfigs {
  project_id: string;
  values: Record<string, unknown>;
}

export interface CreateProjectInput {
  name: string;
  description?: string | null;
  locale?: string | null;
  locales?: string[];
  tech_stack?: Partial<Record<TechStackKey, string>>;
  git_url?: string | null;
  requirement?: string | null;
}

/** 时间统一按当前界面语言显示（ADR-015：文案与格式不写死）。 */
export function formatDateTime(value: string, locale: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(locale, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}
