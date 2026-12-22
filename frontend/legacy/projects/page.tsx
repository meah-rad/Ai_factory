"use client";

import { useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { ProjectStatusBadge } from "@/components/ProjectStatusBadge";
import { ApiError, apiRequest } from "@/lib/api";
import { Link } from "@/lib/navigation";
import {
  formatDateTime,
  type Project,
  type ProjectList,
  type ProjectStatus,
} from "@/lib/projects";
import { readSession } from "@/lib/session";

type Phase = "loading" | "anonymous" | "ready" | "error";

const FILTERS: Array<ProjectStatus | "all"> = ["all", "draft", "active", "archived"];

export default function ProjectsPage() {
  const t = useTranslations("projects");
  const tErrors = useTranslations("errors");
  const locale = useLocale();

  const [phase, setPhase] = useState<Phase>("loading");
  const [items, setItems] = useState<Project[]>([]);
  const [filter, setFilter] = useState<ProjectStatus | "all">("all");
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");

  const describe = useCallback(
    (err: unknown): string => {
      if (err instanceof ApiError) {
        return tErrors.has(err.code) ? tErrors(err.code) : tErrors("UNKNOWN");
      }
      return tErrors("NETWORK_ERROR");
    },
    [tErrors],
  );

  const load = useCallback(
    async (status: ProjectStatus | "all", query: string) => {
      if (!readSession()) {
        setPhase("anonymous");
        return;
      }
      setPhase("loading");
      setError("");
      const params = new URLSearchParams();
      if (status !== "all") params.set("status", status);
      if (query.trim()) params.set("q", query.trim());
      const suffix = params.toString();
      try {
        const data = await apiRequest<ProjectList>(
          `/projects${suffix ? `?${suffix}` : ""}`,
          {},
          { auth: true },
        );
        setItems(data.items);
        setPhase("ready");
      } catch (err) {
        setError(describe(err));
        setPhase("error");
      }
    },
    [describe],
  );

  useEffect(() => {
    void load(filter, "");
    // 只在筛选变化时重新拉取；搜索框由表单提交触发
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex w-full max-w-6xl flex-col px-6 py-8 lg:px-8">
        <section className="mt-24 text-center">
          <p className="text-sm text-muted-foreground">{t("loginRequired")}</p>
          <Link
            href="/login"
            className="btn btn-primary mt-4"
          >
            {t("goLogin")}
          </Link>
        </section>
      </main>
    );
  }

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col px-6 py-8 lg:px-8">

      <section className="mt-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight">{t("title")}</h2>
          <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted-foreground">
            {t("subtitle")}
          </p>
        </div>
        <Link
          href="/projects/new"
          className="btn btn-primary"
        >
          {t("new")}
        </Link>
      </section>

      <section className="mt-6 flex flex-wrap items-center gap-2">
        {FILTERS.map((item) => (
          <button
            key={item}
            type="button"
            onClick={() => setFilter(item)}
            className={`rounded-full border px-3 py-1 text-sm transition-colors ${
              filter === item
                ? "border-primary/50 bg-primary/15 text-primary"
                : "border-border text-muted-foreground hover:border-primary/30 hover:text-foreground"
            }`}
          >
            {item === "all"
              ? t("filterAll")
              : item === "draft"
                ? t("filterDraft")
                : item === "active"
                  ? t("filterActive")
                  : t("filterArchived")}
          </button>
        ))}

        <form
          className="ml-auto flex items-center gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void load(filter, search);
          }}
        >
          <input
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={t("searchPlaceholder")}
            className="w-56 rounded-lg border border-border bg-card px-3 py-1.5 text-xs outline-none focus:border-primary/60"
          />
          <button
            type="submit"
            className="btn btn-secondary btn-sm"
          >
            {t("refresh")}
          </button>
        </form>
      </section>

      {error && (
        <p className="mt-4 rounded-lg bg-rose-50 p-3 text-sm text-rose-700">
          {error}
        </p>
      )}

      {phase === "loading" && (
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((key) => (
            <div
              key={key}
              className="h-36 animate-pulse rounded-xl border border-border bg-muted"
            />
          ))}
        </div>
      )}

      {phase !== "loading" && items.length === 0 && (
        <div className="mt-10 rounded-xl border border-dashed border-border p-10 text-center">
          <p className="text-sm font-medium">
            {search ? t("noMatch") : t("empty")}
          </p>
          {!search && (
            <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
              {t("emptyHint")}
            </p>
          )}
        </div>
      )}

      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((project) => (
          <Link
            key={project.id}
            href={`/projects/${project.id}`}
            className="group rounded-xl border border-border bg-card p-4 transition-colors hover:border-primary/40"
          >
            <div className="flex items-start justify-between gap-3">
              <h3 className="text-sm font-medium leading-snug group-hover:text-primary">
                {project.name}
              </h3>
              <ProjectStatusBadge status={project.status} />
            </div>
            <p className="mt-1 font-mono text-sm text-muted-foreground">
              {project.slug}
            </p>
            {project.description && (
              <p className="mt-2 line-clamp-2 text-sm leading-relaxed text-muted-foreground">
                {project.description}
              </p>
            )}
            <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
              <span>
                {t("language")}: <span className="text-foreground">{project.locale}</span>
              </span>
              {project.locales.length > 0 && (
                <span>
                  {t("languages")}:{" "}
                  <span className="text-foreground">
                    {project.locales.join(" / ")}
                  </span>
                </span>
              )}
            </div>
            <p className="mt-2 text-sm text-muted-foreground">
              {t("updated")} {formatDateTime(project.updated_at, locale)}
            </p>
          </Link>
        ))}
      </div>
    </main>
  );
}
