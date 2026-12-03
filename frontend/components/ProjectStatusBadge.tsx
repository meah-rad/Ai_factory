"use client";

import { useTranslations } from "next-intl";

import type { ProjectStatus } from "@/lib/projects";

const TONE: Record<ProjectStatus, string> = {
  draft: "border-border bg-muted/40 text-muted-foreground",
  active: "border-emerald-400/30 bg-emerald-400/10 text-emerald-300",
  archived: "border-amber-400/30 bg-amber-400/10 text-amber-300",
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
      className={`rounded-full border px-2 py-0.5 text-[11px] ${TONE[status]}`}
    >
      {t(LABEL_KEY[status])}
    </span>
  );
}
