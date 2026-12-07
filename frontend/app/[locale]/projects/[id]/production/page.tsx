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
  isActiveProduction,
  PRODUCTION_STAGES,
  stageIndex,
  type ProductionRun,
  type ProductionRunList,
  type ProductionStatus,
} from "@/lib/production";

type Phase = "loading" | "anonymous" | "ready" | "error";

const cardClass = "rounded-xl border border-border bg-white/[0.02] p-4";
const inputClass =
  "w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none focus:border-foreground/40";
const labelClass = "text-xs font-medium text-muted-foreground";

function statusTone(status: ProductionStatus): string {
  if (status === "succeeded") return "text-emerald-300 border-emerald-400/40 bg-emerald-400/10";
  if (status === "failed") return "text-rose-300 border-rose-400/40 bg-rose-400/10";
  if (status === "cancelled") return "text-muted-foreground border-border";
  return "text-sky-300 border-sky-400/40 bg-sky-400/10";
}

function stepTone(status: string): string {
  if (status === "succeeded") return "border-emerald-400/60 bg-emerald-400/20 text-emerald-200";
  if (status === "running") return "border-sky-400/60 bg-sky-400/20 text-sky-200";
  if (status === "failed") return "border-rose-400/60 bg-rose-400/20 text-rose-200";
  if (status === "skipped") return "border-border bg-white/5 text-muted-foreground";
  return "border-border text-muted-foreground";
}

export default function ProjectProductionPage() {
  const t = useTranslations("production");
  const tProjects = useTranslations("projects");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<Phase>("loading");
  const [project, setProject] = useState<Project | null>(null);
  const [runs, setRuns] = useState<ProductionRun[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [requirement, setRequirement] = useState("");
  const [maxFixRounds, setMaxFixRounds] = useState(1);
  const [busy, setBusy] = useState(false);
  const [acting, setActing] = useState(false);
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
        const [projectData, listData] = await Promise.all([
          apiRequest<Project>(`/projects/${projectId}`),
          apiRequest<ProductionRunList>(`/projects/${projectId}/production-runs`),
        ]);
        setProject(projectData);
        setRuns(listData.items);
        setSelectedId((current) => current ?? listData.items[0]?.id ?? null);
        setPhase("ready");
        setError("");
      } catch (err) {
        setError(describe(err));
        setPhase("error");
      }
    },
    [describe, projectId],
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!runs.some((run) => isActiveProduction(run.status))) return;
    timer.current = setTimeout(() => void load(true), 2500);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [runs, load]);

  const selected = useMemo(
    () => runs.find((run) => run.id === selectedId) ?? runs[0] ?? null,
    [runs, selectedId],
  );

  async function startRun() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await apiRequest<ProductionRun>(
        `/projects/${projectId}/production-runs`,
        {
          method: "POST",
          body: JSON.stringify({
            requirement,
            max_fix_rounds: maxFixRounds,
          }),
        },
      );
      setNotice(t("noticeStarted"));
      setRequirement("");
      setSelectedId(created.id);
      await load(true);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function act(run: ProductionRun, action: "cancel" | "retry") {
    setActing(true);
    setError("");
    setNotice("");
    try {
      const next = await apiRequest<ProductionRun>(
        `/production-runs/${run.id}/${action}`,
        { method: "POST" },
      );
      setNotice(action === "cancel" ? t("noticeCancelled") : t("noticeRetried"));
      setSelectedId(next.id);
      await load(true);
    } catch (err) {
      setError(describe(err));
    } finally {
      setActing(false);
    }
  }

  if (phase === "loading") {
    return (
      <main className="mx-auto flex min-h-screen w-full max-w-5xl flex-col gap-6 px-5 py-8">
        <PageHeader />
        <p className="text-sm text-muted-foreground">{t("loading")}</p>
      </main>
    );
  }

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex min-h-screen w-full max-w-5xl flex-col gap-6 px-5 py-8">
        <PageHeader />
        <p className="text-sm text-muted-foreground">{t("loginRequired")}</p>
        <Link className="text-sm underline" href="/login">
          {tProjects("loginNow")}
        </Link>
      </main>
    );
  }

  const activeStage = selected ? stageIndex(selected.stage) : -1;

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-6xl flex-col gap-5 px-5 py-8">
      <PageHeader />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-semibold">{t("title")}</h1>
            <span className="rounded-full border border-border px-2 py-0.5 text-[11px] uppercase tracking-wide text-muted-foreground">
              {t("badge")}
            </span>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {project ? project.name : projectId} · {t("subtitle")}
          </p>
        </div>
        <Link
          className="rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5"
          href={`/projects/${projectId}`}
        >
          ← {tProjects("title")}
        </Link>
      </div>

      {notice && (
        <p className="rounded-lg bg-emerald-400/10 p-2.5 text-xs text-emerald-300">{notice}</p>
      )}
      {error && (
        <p className="rounded-lg bg-rose-500/10 p-2.5 text-xs text-rose-300">{error}</p>
      )}

      <section className={cardClass}>
        <h2 className="text-sm font-semibold">{t("startTitle")}</h2>
        <p className="mt-1 text-xs text-muted-foreground">{t("startHint")}</p>
        <textarea
          className={`${inputClass} mt-3 min-h-28`}
          value={requirement}
          placeholder={t("requirementPlaceholder")}
          onChange={(event) => setRequirement(event.target.value)}
        />
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <div className="w-40">
            <div className={labelClass}>{t("fixRounds")}</div>
            <select
              className={inputClass}
              value={maxFixRounds}
              onChange={(event) => setMaxFixRounds(Number(event.target.value))}
            >
              {[0, 1, 2, 3].map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            className="rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-3 py-2 text-xs text-emerald-300 hover:bg-emerald-400/15 disabled:opacity-50"
            disabled={busy || requirement.trim().length < 10}
            onClick={() => void startRun()}
          >
            {busy ? t("starting") : t("start")}
          </button>
        </div>
      </section>

      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        <section className={cardClass}>
          <h2 className="text-sm font-semibold">{t("historyTitle")}</h2>
          {runs.length === 0 ? (
            <p className="mt-2 text-xs text-muted-foreground">{t("historyEmpty")}</p>
          ) : (
            <ul className="mt-3 space-y-2">
              {runs.map((run) => (
                <li key={run.id}>
                  <button
                    type="button"
                    className={`w-full rounded-lg border px-2.5 py-2 text-left text-xs ${
                      selected?.id === run.id ? "border-foreground/40 bg-white/5" : "border-border"
                    }`}
                    onClick={() => setSelectedId(run.id)}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px]">{run.id.slice(0, 8)}</span>
                      <span className={`rounded-full border px-1.5 py-0.5 text-[10px] ${statusTone(run.status)}`}>
                        {t(`status_${run.status}`)}
                      </span>
                    </div>
                    <div className="mt-1 line-clamp-2 text-muted-foreground">
                      {run.requirement_text}
                    </div>
                    <div className="mt-1 text-[10px] text-muted-foreground">
                      {formatDateTime(run.created_at, locale)}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className={cardClass}>
          {!selected ? (
            <p className="text-xs text-muted-foreground">{t("runEmpty")}</p>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold">{t("runTitle")}</h2>
                  <p className="mt-1 font-mono text-[11px] text-muted-foreground">{selected.id}</p>
                </div>
                <div className="flex gap-2">
                  {isActiveProduction(selected.status) && (
                    <button
                      type="button"
                      className="rounded-lg border border-rose-400/40 bg-rose-400/10 px-2.5 py-1.5 text-xs text-rose-300 disabled:opacity-50"
                      disabled={acting}
                      onClick={() => void act(selected, "cancel")}
                    >
                      {acting ? t("cancelling") : t("cancel")}
                    </button>
                  )}
                  {(selected.status === "failed" || selected.status === "cancelled") && (
                    <button
                      type="button"
                      className="rounded-lg border border-sky-400/40 bg-sky-400/10 px-2.5 py-1.5 text-xs text-sky-300 disabled:opacity-50"
                      disabled={acting}
                      onClick={() => void act(selected, "retry")}
                    >
                      {acting ? t("retrying") : t("retry")}
                    </button>
                  )}
                </div>
              </div>

              <ol className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
                {PRODUCTION_STAGES.map((stage, index) => {
                  const step = selected.steps.find((item) => item.stage === stage);
                  const status = step?.status ?? (index <= activeStage ? "succeeded" : "pending");
                  return (
                    <li
                      key={stage}
                      className={`rounded-lg border px-2 py-1.5 text-[11px] ${stepTone(status)}`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span>{t(`stage_${stage}`)}</span>
                        <span className="opacity-80">{t(`step_${status}`)}</span>
                      </div>
                    </li>
                  );
                })}
              </ol>

              <dl className="mt-4 grid gap-2 text-xs sm:grid-cols-2">
                <div>
                  <dt className={labelClass}>{t("tokens")}</dt>
                  <dd className="mt-0.5">{selected.total_tokens}</dd>
                </div>
                <div>
                  <dt className={labelClass}>{t("appUrl")}</dt>
                  <dd className="mt-0.5 break-all">
                    {selected.app_url ? (
                      <a className="text-emerald-300 underline" href={selected.app_url}>
                        {selected.app_url}
                      </a>
                    ) : (
                      "—"
                    )}
                  </dd>
                </div>
              </dl>

              {selected.error_message && (
                <div className="mt-3 rounded-lg bg-rose-500/10 p-2.5 text-xs text-rose-300">
                  <div className="font-medium">{selected.error_code}</div>
                  <div className="mt-1 whitespace-pre-wrap break-words">{selected.error_message}</div>
                </div>
              )}

              <div className="mt-4 flex flex-wrap gap-2 text-xs">
                {selected.dev_run_id && (
                  <Link className="rounded-lg border border-border px-2.5 py-1.5 hover:bg-white/5" href={`/projects/${projectId}/develop`}>
                    {t("openDev")} →
                  </Link>
                )}
                {selected.build_id && (
                  <Link className="rounded-lg border border-border px-2.5 py-1.5 hover:bg-white/5" href={`/projects/${projectId}/builds`}>
                    {t("openBuild")} →
                  </Link>
                )}
                {selected.deployment_id && (
                  <Link className="rounded-lg border border-border px-2.5 py-1.5 hover:bg-white/5" href={`/projects/${projectId}/deploy`}>
                    {t("openDeploy")} →
                  </Link>
                )}
              </div>

              <div className="mt-4">
                <h3 className={labelClass}>{t("requirementLabel")}</h3>
                <p className="mt-1 whitespace-pre-wrap break-words text-xs text-muted-foreground">
                  {selected.requirement_text}
                </p>
              </div>
            </>
          )}
        </section>
      </div>
    </main>
  );
}
