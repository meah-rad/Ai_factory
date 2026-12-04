"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { Link } from "@/lib/navigation";
import { formatDateTime, type Project } from "@/lib/projects";
import { readSession } from "@/lib/session";
import {
  formatBytes,
  isActiveBuild,
  shortImageId,
  type BuildImage,
  type BuildList,
  type BuildStatus,
  type DockerfilePreview,
} from "@/lib/builds";

type Phase = "loading" | "anonymous" | "ready" | "error";

const cardClass = "rounded-xl border border-border bg-white/[0.02] p-4";
const chipClass =
  "rounded-full border border-border px-2 py-0.5 text-[11px] text-muted-foreground";

function statusTone(status: BuildStatus): string {
  if (status === "succeeded") return "text-emerald-300 border-emerald-400/40 bg-emerald-400/10";
  if (status === "failed") return "text-rose-300 border-rose-400/40 bg-rose-400/10";
  if (status === "cancelled") return "text-muted-foreground border-border";
  return "text-sky-300 border-sky-400/40 bg-sky-400/10";
}

export default function ProjectBuildsPage() {
  const t = useTranslations("builds");
  const tProjects = useTranslations("projects");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<Phase>("loading");
  const [project, setProject] = useState<Project | null>(null);
  const [builds, setBuilds] = useState<BuildImage[]>([]);
  const [preview, setPreview] = useState<DockerfilePreview | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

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
    async (quiet = false) => {
      if (!readSession()) {
        setPhase("anonymous");
        return;
      }
      if (!quiet) setPhase("loading");
      try {
        const [projectData, buildData, previewData] = await Promise.all([
          apiRequest<Project>(`/projects/${projectId}`),
          apiRequest<BuildList>(`/projects/${projectId}/builds?limit=30`),
          apiRequest<DockerfilePreview>(`/projects/${projectId}/builds/dockerfile`),
        ]);
        setProject(projectData);
        setBuilds(buildData.items);
        setPreview(previewData);
        setSelectedId((current) => current ?? buildData.items[0]?.id ?? null);
        setPhase("ready");
      } catch (err) {
        if (!quiet) {
          setError(describe(err));
          setPhase("error");
        }
      }
    },
    [describe, projectId],
  );

  useEffect(() => {
    void load();
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [load]);

  const active = useMemo(() => builds.some((item) => isActiveBuild(item.status)), [builds]);

  useEffect(() => {
    if (phase !== "ready" || !active) return;
    timer.current = setTimeout(() => void load(true), 1500);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [active, builds, load, phase]);

  const startBuild = useCallback(async () => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await apiRequest<BuildImage>(`/projects/${projectId}/builds`, {
        method: "POST",
      });
      setNotice(t("buildQueued"));
      setSelectedId(created.id);
      await load(true);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }, [describe, load, projectId, t]);

  const selected = builds.find((item) => item.id === selectedId) ?? null;

  if (phase === "anonymous") {
    return (
      <div className="mx-auto max-w-3xl px-6 py-24 text-center">
        <p className="text-sm text-muted-foreground">{t("loginRequired")}</p>
        <Link className="mt-4 inline-block text-sm underline" href="/login">
          {t("goLogin")}
        </Link>
      </div>
    );
  }

  return (
    <div className="min-h-screen">
      <PageHeader />
      <main className="mx-auto max-w-6xl space-y-6 px-6 py-10">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs uppercase tracking-[0.2em] text-muted-foreground">
              {t("title")}
            </p>
            <h1 className="mt-1 text-2xl font-semibold">
              {project?.name ?? t("projectFallback")}
            </h1>
            <p className="mt-1 text-sm text-muted-foreground">{t("subtitle")}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              className="rounded-lg border border-border px-3 py-2 text-sm hover:bg-white/5"
              href={`/projects/${projectId}`}
            >
              {t("backToProject")}
            </Link>
            <button
              className="rounded-lg bg-foreground px-3 py-2 text-sm font-medium text-background disabled:opacity-50"
              disabled={busy || active}
              onClick={() => void startBuild()}
              type="button"
            >
              {active ? t("building") : busy ? t("queueing") : t("build")}
            </button>
          </div>
        </div>

        {error ? (
          <p className="rounded-lg border border-rose-400/40 bg-rose-400/10 px-3 py-2 text-sm text-rose-200">
            {error}
          </p>
        ) : null}
        {notice ? (
          <p className="rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-3 py-2 text-sm text-emerald-200">
            {notice}
          </p>
        ) : null}

        <section className="grid gap-4 lg:grid-cols-3">
          <div className={`${cardClass} lg:col-span-1`}>
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-medium">{t("dockerfileTitle")}</h2>
              <span className={chipClass}>{preview?.stack ?? "—"}</span>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">
              {preview
                ? `${t("dockerfileSource")}: ${preview.source} · ${preview.path}`
                : t("dockerfileLoading")}
            </p>
            <pre className="mt-3 max-h-72 overflow-auto rounded-lg bg-black/40 p-3 text-[11px] leading-relaxed text-foreground/90">
              {preview?.dockerfile ?? ""}
            </pre>
          </div>

          <div className={`${cardClass} lg:col-span-2`}>
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-medium">{t("historyTitle")}</h2>
              <span className={chipClass}>{builds.length}</span>
            </div>
            <div className="mt-3 space-y-2">
              {builds.length === 0 ? (
                <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-sm text-muted-foreground">
                  {t("empty")}
                </p>
              ) : (
                builds.map((item) => (
                  <button
                    className={`w-full rounded-lg border px-3 py-2 text-left text-sm transition ${
                      item.id === selectedId
                        ? "border-foreground/40 bg-white/[0.06]"
                        : "border-border hover:bg-white/[0.04]"
                    }`}
                    key={item.id}
                    onClick={() => setSelectedId(item.id)}
                    type="button"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">v{item.version}</span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[11px] ${statusTone(
                          item.status,
                        )}`}
                      >
                        {t(`status_${item.status}`)}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                      <span className="font-mono">{item.tag}</span>
                      <span>{formatDateTime(item.created_at, locale)}</span>
                      {item.status === "succeeded" ? (
                        <>
                          <span>{formatBytes(item.size_bytes)}</span>
                          <span className="font-mono">{shortImageId(item.image_id)}</span>
                        </>
                      ) : null}
                    </div>
                  </button>
                ))
              )}
            </div>
          </div>
        </section>

        {selected ? (
          <section className={cardClass}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-medium">{t("logTitle")}</h2>
              <div className="flex flex-wrap gap-2 text-[11px] text-muted-foreground">
                <span className="font-mono">{selected.tag}</span>
                {selected.commit_sha ? (
                  <span className="font-mono">commit {selected.commit_sha}</span>
                ) : null}
                <span>{formatBytes(selected.size_bytes)}</span>
                <span>
                  {t("duration")}: {(selected.duration_ms / 1000).toFixed(1)}s
                </span>
              </div>
            </div>
            {selected.error_code ? (
              <p className="mt-2 rounded-lg border border-rose-400/40 bg-rose-400/10 px-3 py-2 text-xs text-rose-200">
                {tErrors.has(selected.error_code)
                  ? tErrors(selected.error_code)
                  : selected.error_code}
              </p>
            ) : null}
            <pre className="mt-3 max-h-[28rem] overflow-auto rounded-lg bg-black/50 p-3 text-[11px] leading-relaxed text-foreground/90">
              {selected.build_log || t("noLog")}
            </pre>
          </section>
        ) : null}

        {phase === "loading" ? (
          <p className="text-sm text-muted-foreground">{t("loading")}</p>
        ) : null}
      </main>
    </div>
  );
}
