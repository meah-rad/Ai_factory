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
  formatDuration,
  isActiveRun,
  passRatePercent,
  type TestRun,
  type TestRunList,
  type TestRunStatus,
  type TestSummary,
} from "@/lib/tests";

type Phase = "loading" | "anonymous" | "ready" | "error";

const cardClass = "rounded-xl border border-border bg-white/[0.02] p-4";
const chipClass =
  "rounded-full border border-border px-2 py-0.5 text-[11px] text-muted-foreground";

function statusTone(status: TestRunStatus): string {
  if (status === "passed") return "text-emerald-300 border-emerald-400/40 bg-emerald-400/10";
  if (status === "failed") return "text-rose-300 border-rose-400/40 bg-rose-400/10";
  if (status === "error") return "text-amber-300 border-amber-400/40 bg-amber-400/10";
  if (status === "running" || status === "pending") {
    return "text-sky-300 border-sky-400/40 bg-sky-400/10";
  }
  return "text-muted-foreground border-border";
}

function kindTone(kind: string): string {
  if (kind === "assertion") return "text-rose-300 border-rose-400/40";
  if (kind === "syntax") return "text-fuchsia-300 border-fuchsia-400/40";
  if (kind === "import") return "text-violet-300 border-violet-400/40";
  if (kind === "timeout") return "text-amber-300 border-amber-400/40";
  if (kind === "environment") return "text-orange-300 border-orange-400/40";
  return "text-muted-foreground border-border";
}

export default function ProjectTestsPage() {
  const t = useTranslations("tests");
  const tProjects = useTranslations("projects");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<Phase>("loading");
  const [project, setProject] = useState<Project | null>(null);
  const [runs, setRuns] = useState<TestRun[]>([]);
  const [summary, setSummary] = useState<TestSummary | null>(null);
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
        const [projectData, runData, summaryData] = await Promise.all([
          apiRequest<Project>(`/projects/${projectId}`, {}, { auth: true }),
          apiRequest<TestRunList>(
            `/projects/${projectId}/tests/runs?limit=30`,
            {},
            { auth: true },
          ),
          apiRequest<TestSummary>(
            `/projects/${projectId}/tests/summary?limit=20`,
            {},
            { auth: true },
          ),
        ]);
        setProject(projectData);
        setRuns(runData.items);
        setSummary(summaryData);
        setPhase("ready");
        setSelectedId((current) => current ?? runData.items[0]?.id ?? null);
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
  }, [load]);

  const hasActiveRun = runs.some((run) => isActiveRun(run.status));

  useEffect(() => {
    if (!hasActiveRun) return;
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      void load(true);
    }, 1500);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [hasActiveRun, load, runs]);

  const selected = useMemo(
    () => runs.find((run) => run.id === selectedId) ?? runs[0] ?? null,
    [runs, selectedId],
  );

  const failures = useMemo(
    () => (selected?.cases ?? []).filter((item) => item.status === "failed" || item.status === "error"),
    [selected],
  );
  const rest = useMemo(
    () => (selected?.cases ?? []).filter((item) => item.status === "passed" || item.status === "skipped"),
    [selected],
  );

  async function runNow() {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await apiRequest<TestRun>(
        `/projects/${projectId}/tests/run`,
        { method: "POST" },
        { auth: true },
      );
      setNotice(t("runStarted"));
      setSelectedId(created.id);
      await load(true);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  const trendMax = Math.max(1, ...(summary?.trend.map((point) => point.total) ?? [1]));

  return (
    <>
      <PageHeader />
      <main className="mx-auto max-w-6xl px-6 py-10">
        <div className="mb-2 text-xs text-muted-foreground">
          <Link href={`/projects/${projectId}`} className="hover:text-foreground">
            ← {tProjects("backToDetail")}
          </Link>
        </div>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold">{t("title")}</h1>
            <p className="mt-1 text-sm text-muted-foreground">
              {project ? project.name : projectId} · {t("subtitle")}
            </p>
          </div>
          <button
            type="button"
            onClick={() => void runNow()}
            disabled={busy || hasActiveRun || phase !== "ready"}
            className="rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-4 py-2 text-sm text-emerald-300 hover:bg-emerald-400/15 disabled:opacity-40"
          >
            {busy || hasActiveRun ? t("running") : t("run")}
          </button>
        </div>

        {phase === "anonymous" && (
          <p className="mt-8 text-sm text-muted-foreground">
            {t("loginRequired")}{" "}
            <Link href="/login" className="text-primary underline">
              {t("login")}
            </Link>
          </p>
        )}
        {phase === "loading" && <p className="mt-8 text-sm text-muted-foreground">{t("loading")}</p>}
        {error && <p className="mt-4 text-sm text-rose-300">{error}</p>}
        {notice && <p className="mt-4 text-sm text-emerald-300">{notice}</p>}

        {phase === "ready" && (
          <>
            <section className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className={cardClass}>
                <div className="text-xs text-muted-foreground">{t("totalRuns")}</div>
                <div className="mt-1 text-2xl font-semibold">{summary?.total_runs ?? 0}</div>
              </div>
              <div className={cardClass}>
                <div className="text-xs text-muted-foreground">{t("passRate")}</div>
                <div className="mt-1 text-2xl font-semibold">
                  {summary ? passRatePercent(summary.pass_rate) : "—"}
                </div>
              </div>
              <div className={cardClass}>
                <div className="text-xs text-muted-foreground">{t("cases")}</div>
                <div className="mt-1 text-2xl font-semibold">
                  {summary ? `${summary.cases_passed}/${summary.cases_total}` : "—"}
                </div>
              </div>
              <div className={cardClass}>
                <div className="text-xs text-muted-foreground">{t("lastRun")}</div>
                <div className="mt-1 flex items-center gap-2">
                  {summary?.last_status ? (
                    <span className={`rounded-full border px-2 py-0.5 text-xs ${statusTone(summary.last_status)}`}>
                      {t(`status.${summary.last_status}`)}
                    </span>
                  ) : (
                    <span className="text-sm text-muted-foreground">{t("never")}</span>
                  )}
                  {summary?.last_run_at && (
                    <span className="text-xs text-muted-foreground">
                      {formatDateTime(summary.last_run_at, locale)}
                    </span>
                  )}
                </div>
              </div>
            </section>

            <section className={`${cardClass} mt-3`}>
              <div className="flex items-center justify-between">
                <div className="text-xs text-muted-foreground">{t("trend")}</div>
                <div className="text-[11px] text-muted-foreground">{t("trendHint")}</div>
              </div>
              {summary && summary.trend.length > 0 ? (
                <div className="mt-3 flex h-16 items-end gap-1.5">
                  {summary.trend.map((point) => {
                    const height = Math.max(6, Math.round((point.total / trendMax) * 56));
                    const ratio = point.total > 0 ? point.passed / point.total : 0;
                    const color =
                      point.status === "passed"
                        ? "bg-emerald-400/70"
                        : point.status === "failed"
                          ? "bg-rose-400/70"
                          : point.status === "error"
                            ? "bg-amber-400/70"
                            : "bg-muted-foreground/40";
                    return (
                      <div
                        key={`${point.created_at}-${point.status}`}
                        className={`flex-1 rounded-t ${color}`}
                        style={{ height }}
                        title={`${formatDateTime(point.created_at, locale)} · ${point.passed}/${point.total} (${(ratio * 100).toFixed(0)}%)`}
                      />
                    );
                  })}
                </div>
              ) : (
                <p className="mt-3 text-sm text-muted-foreground">{t("trendEmpty")}</p>
              )}
            </section>

            <div className="mt-6 grid gap-4 lg:grid-cols-[320px_1fr]">
              <section className="space-y-2">
                <h2 className="text-sm font-medium">{t("historyTitle")}</h2>
                {runs.length === 0 && (
                  <div className={cardClass}>
                    <p className="text-sm text-muted-foreground">{t("historyEmpty")}</p>
                    <p className="mt-1 text-xs text-muted-foreground">{t("workspaceHint")}</p>
                  </div>
                )}
                {runs.map((run) => (
                  <button
                    key={run.id}
                    type="button"
                    onClick={() => setSelectedId(run.id)}
                    className={`w-full rounded-xl border p-3 text-left transition-colors ${
                      selected?.id === run.id
                        ? "border-primary/50 bg-primary/5"
                        : "border-border bg-white/[0.02] hover:bg-white/[0.05]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className={`rounded-full border px-2 py-0.5 text-[11px] ${statusTone(run.status)}`}>
                        {t(`status.${run.status}`)}
                      </span>
                      <span className="text-[11px] text-muted-foreground">
                        {formatDateTime(run.created_at, locale)}
                      </span>
                    </div>
                    <div className="mt-2 text-xs text-muted-foreground">
                      {t("counts", {
                        passed: run.passed,
                        failed: run.failed,
                        errors: run.errors,
                        skipped: run.skipped,
                      })}
                      {" · "}
                      {formatDuration(run.duration_ms)}
                    </div>
                  </button>
                ))}
              </section>

              <section>
                {!selected ? (
                  <div className={cardClass}>
                    <p className="text-sm text-muted-foreground">{t("selectHint")}</p>
                  </div>
                ) : (
                  <div className="space-y-3">
                    <div className={cardClass}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className={`rounded-full border px-2 py-0.5 text-xs ${statusTone(selected.status)}`}>
                            {t(`status.${selected.status}`)}
                          </span>
                          <span className="font-mono text-xs text-muted-foreground">
                            {selected.command}
                          </span>
                        </div>
                        <span className="text-xs text-muted-foreground">
                          {formatDateTime(selected.created_at, locale)}
                        </span>
                      </div>
                      <dl className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                        <div>
                          <dt className="text-muted-foreground">{t("exitCode")}</dt>
                          <dd className="mt-0.5 font-mono">{selected.exit_code ?? "—"}</dd>
                        </div>
                        <div>
                          <dt className="text-muted-foreground">{t("duration")}</dt>
                          <dd className="mt-0.5">{formatDuration(selected.duration_ms)}</dd>
                        </div>
                        <div>
                          <dt className="text-muted-foreground">{t("cases")}</dt>
                          <dd className="mt-0.5">{selected.total}</dd>
                        </div>
                        <div>
                          <dt className="text-muted-foreground">{t("errorCode")}</dt>
                          <dd className="mt-0.5 font-mono">{selected.error_code ?? "—"}</dd>
                        </div>
                      </dl>
                    </div>

                    {failures.length > 0 && (
                      <div className={cardClass}>
                        <h3 className="text-sm font-medium text-rose-300">
                          {t("failureTitle", { count: failures.length })}
                        </h3>
                        <div className="mt-3 space-y-3">
                          {failures.map((item) => (
                            <div key={item.id} className="rounded-lg border border-rose-400/20 bg-rose-400/[0.03] p-3">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono text-sm text-rose-200">{item.name}</span>
                                <span className={`rounded-full border px-2 py-0.5 text-[11px] ${kindTone(item.kind)}`}>
                                  {t(`kind.${item.kind}`)}
                                </span>
                                {item.file_path && (
                                  <span className="font-mono text-[11px] text-muted-foreground">
                                    {item.file_path}
                                    {item.line_no ? `:${item.line_no}` : ""}
                                  </span>
                                )}
                                {item.duration_ms !== null && (
                                  <span className="text-[11px] text-muted-foreground">
                                    {formatDuration(item.duration_ms)}
                                  </span>
                                )}
                              </div>
                              {item.message && (
                                <pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-words text-xs text-rose-200/90">
                                  {item.message}
                                </pre>
                              )}
                              {item.traceback && (
                                <details className="mt-2">
                                  <summary className="cursor-pointer text-[11px] text-muted-foreground hover:text-foreground">
                                    {t("traceback")}
                                  </summary>
                                  <pre className="mt-2 max-h-72 overflow-auto rounded bg-black/40 p-2 text-[11px] leading-relaxed text-muted-foreground">
                                    {item.traceback}
                                  </pre>
                                </details>
                              )}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {selected.cases.length === 0 ? (
                      <div className={cardClass}>
                        <p className="text-sm text-muted-foreground">{t("noCases")}</p>
                        {selected.output && (
                          <details className="mt-2">
                            <summary className="cursor-pointer text-[11px] text-muted-foreground hover:text-foreground">
                              {t("rawOutput")}
                            </summary>
                            <pre className="mt-2 max-h-72 overflow-auto rounded bg-black/40 p-2 text-[11px] text-muted-foreground">
                              {selected.output}
                            </pre>
                          </details>
                        )}
                      </div>
                    ) : (
                      <div className={cardClass}>
                        <h3 className="text-sm font-medium">{t("passedTitle", { count: rest.length })}</h3>
                        <ul className="mt-2 space-y-1.5">
                          {rest.map((item) => (
                            <li key={item.id} className="flex items-center gap-2 text-xs">
                              <span
                                className={
                                  item.status === "passed" ? "text-emerald-300" : "text-muted-foreground"
                                }
                              >
                                {item.status === "passed" ? "✓" : "–"}
                              </span>
                              <span className="font-mono">{item.name}</span>
                              <span className="text-muted-foreground">
                                {t(`caseStatus.${item.status}`)}
                              </span>
                              {item.duration_ms !== null && (
                                <span className="text-muted-foreground">
                                  {formatDuration(item.duration_ms)}
                                </span>
                              )}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                )}
              </section>
            </div>
          </>
        )}
      </main>
    </>
  );
}
