import { defaultLocale } from "@/lib/locales";

export interface TemplateOut {
  key: string;
  name: string;
  name_i18n: Record<string, string>;
  description_i18n: Record<string, string>;
  category: string;
  tech_stack: Record<string, unknown>;
  skills: string[];
  is_builtin: boolean;
  file_count: number;
}

export interface TemplateFile {
  path: string;
  size: number;
}

export interface TemplateDetail extends TemplateOut {
  files: TemplateFile[];
}

export interface InstantiateResult {
  project_id: string;
  project_slug: string;
  template_key: string;
  files_written: number;
  head: string | null;
  skills_found: string[];
  skills_missing: string[];
}

export function templateName(
  item: Pick<TemplateOut, "name" | "name_i18n">,
  locale: string,
): string {
  return item.name_i18n?.[locale] || item.name;
}

export function templateDescription(
  item: Pick<TemplateOut, "description_i18n">,
  locale: string,
): string {
  const map = item.description_i18n ?? {};
  return (
    map[locale] ||
    map[defaultLocale] ||
    Object.values(map).find((value) => Boolean(value)) ||
    ""
  );
}
