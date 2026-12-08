"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";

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

const cardClass = "card";
const chipClass = "rounded-full border border-border px-2 py-0.5 text-sm text-muted-foreground";

function statusTone(status: TestRunStatus): string {
  if (status === "passed") return "text-emerald-700 border-emerald-200 bg-emerald-50";
  if (status === "failed") return "text-rose-700 border-rose-200 bg-rose-50";
  if (status === "error") return "text-amber-700 border-amber-200 bg-amber-50";
  if (status === "running" || status === "pending") {
    return "text-blue-700 border-blue-200 bg-blue-50";
  }
  return "text-muted-foreground border-border";
}

function kindTone(kind: string): string {
  if (kind === "assertion") return "text-rose-700 border-rose-200";
  if (kind === "syntax") return "text-blue-300 border-blue-400/40";
  if (kind === "import") return "text-blue-700 border-blue-200";
  if (kind === "timeout") return "text-amber-700 border-amber-200";
  if (kind === "environment") return "text-orange-700 border-orange-200";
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
      <main className="mx-auto flex w-full max-w-6xl flex-col px-6 py-8 lg:px-8">
        <div className="flex flex-wrap items-start justify-between gap-3">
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
            className="btn btn-secondary"
          >
            {busy || hasActiveRun ? t("running") : t("run")}
          </button>
        </div>

        {phase === "anonymous" && (
          <p className="mt-6 text-sm text-muted-foreground">
            {t("loginRequired")}{" "}
            <Link href="/login" className="text-primary underline">
              {t("login")}
            </Link>
          </p>
        )}
        {phase === "loading" && <p className="mt-6 text-sm text-muted-foreground">{t("loading")}</p>}
        {error && <p className="mt-4 text-sm text-rose-700">{error}</p>}
        {notice && <p className="mt-4 text-sm text-emerald-700">{notice}</p>}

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
                <div className="text-sm font-medium">{t("trend")}</div>
                <div className="text-xs text-muted-foreground">{t("trendHint")}</div>
              </div>
              {summary && summary.trend.length > 0 ? (
                <div className="mt-4 flex h-28 items-end gap-2 border-b border-border pb-1">
                  {summary.trend.map((point) => {
                    const height = Math.max(8, Math.round((point.total / trendMax) * 108));
                    const ratio = point.total > 0 ? point.passed / point.total : 0;
                    const color =
                      point.status === "passed"
                        ? "bg-emerald-500/70"
                        : point.status === "failed"
                          ? "bg-rose-500/70"
                          : point.status === "error"
                            ? "bg-amber-500/70"
                            : "bg-muted-foreground/40";
                    return (
                      <div
                        key={`${point.created_at}-${point.status}`}
                        className={`w-5 shrink-0 rounded-t ${color}`}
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
                <h2 className="text-base font-semibold">{t("historyTitle")}</h2>
                {runs.length === 0 && (
                  <div className={cardClass}>
                    <p className="text-sm text-muted-foreground">{t("historyEmpty")}</p>
                    <p className="mt-1 text-sm text-muted-foreground">{t("workspaceHint")}</p>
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
                        : "border-border bg-card hover:bg-muted"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className={`rounded-full border px-2 py-0.5 text-xs ${statusTone(run.status)}`}>
                        {t(`status.${run.status}`)}
                      </span>
                      <span className="text-xs text-muted-foreground">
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
                        <h3 className="text-sm font-medium text-rose-700">
                          {t("failureTitle", { count: failures.length })}
                        </h3>
                        <div className="mt-3 space-y-3">
                          {failures.map((item) => (
                            <div key={item.id} className="rounded-lg border border-rose-400/20 bg-rose-400/[0.03] p-3">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-mono text-sm text-rose-700">{item.name}</span>
                                <span className={`rounded-full border px-2 py-0.5 text-xs ${kindTone(item.kind)}`}>
                                  {t(`kind.${item.kind}`)}
                                </span>
                                {item.file_path && (
                                  <span className="font-mono text-xs text-muted-foreground">
                                    {item.file_path}
                                    {item.line_no ? `:${item.line_no}` : ""}
                                  </span>
                                )}
                                {item.duration_ms !== null && (
                                  <span className="text-xs text-muted-foreground">
                                    {formatDuration(item.duration_ms)}
                                  </span>
                                )}
                              </div>
                              {item.message && (
                                <pre className="mt-2 overflow-x-auto whitespace-pre-wrap break-words text-xs text-rose-700/90">
                                  {item.message}
                                </pre>
                              )}
                              {item.traceback && (
                                <details className="mt-2">
                                  <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">
                                    {t("traceback")}
                                  </summary>
                                  <pre className="mt-2 max-h-72 overflow-auto rounded bg-muted p-2 text-sm leading-relaxed text-muted-foreground">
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
                            <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">
                              {t("rawOutput")}
                            </summary>
                            <pre className="mt-2 max-h-72 overflow-auto rounded bg-muted p-2 text-xs text-muted-foreground">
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
                                  item.status === "passed" ? "text-emerald-700" : "text-muted-foreground"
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
