"use client";

import { useTranslations } from "next-intl";

import type { ProjectStatus } from "@/lib/projects";

const TONE: Record<ProjectStatus, string> = {
  draft: "border-border bg-muted text-muted-foreground",
  active: "border-emerald-200 bg-emerald-50 text-emerald-700",
  archived: "border-amber-400/30 bg-amber-50 text-amber-700",
};

const LABEL_KEY: Record<ProjectStatus, "statusDraft" | "statusActive" | "statusArchived"> =
  {
    draft: "statusDraft",
    active: "statusActive",
    archived: "statusArchived",
  };

export function ProjectStatusBadge({ status }: { status: ProjectStatus }) {
  const t = useTranslations("projects");
  return (
    <span
      className={`rounded-full border px-2 py-0.5 text-xs ${TONE[status]}`}
    >
      {t(LABEL_KEY[status])}
    </span>
  );
}
