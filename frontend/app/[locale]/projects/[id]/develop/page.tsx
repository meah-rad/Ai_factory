"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import type { Agent, AgentList } from "@/lib/agents";
import { DEV_ROLES, type DevRun, type DevRunList, type DevRole } from "@/lib/dev";
import { Link } from "@/lib/navigation";
import { readSession } from "@/lib/session";
import type { Project } from "@/lib/projects";

type Phase = "loading" | "anonymous" | "ready" | "error";

const inputClass =
  "w-full rounded-lg border border-border bg-black/20 px-3 py-2 text-sm outline-none focus:border-emerald-400/60";
const cardClass = "rounded-xl border border-border bg-white/[0.02] p-4";

function stageTone(status: string): string {
  if (status === "succeeded") return "text-emerald-300";
  if (status === "running") return "text-sky-300";
  if (status === "failed") return "text-rose-300";
  return "text-muted-foreground";
}

export default function ProjectDevelopPage() {
  const t = useTranslations("dev");
  const tProjects = useTranslations("projects");
  const tErrors = useTranslations("errors");
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<Phase>("loading");
  const [project, setProject] = useState<Project | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [requirement, setRequirement] = useState("");
  const [maxRounds, setMaxRounds] = useState(1);
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [run, setRun] = useState<DevRun | null>(null);
  const [runs, setRuns] = useState<DevRun[]>([]);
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

  const load = useCallback(async () => {
    if (!readSession()) {
      setPhase("anonymous");
      return;
    }
    setError("");
    try {
      const [projectData, agentData, history] = await Promise.all([
        apiRequest<Project>(`/projects/${projectId}`, {}, { auth: true }),
        apiRequest<AgentList>("/agents?limit=200", {}, { auth: true }),
        apiRequest<DevRunList>(`/dev-runs?project_id=${projectId}&limit=20`, {}, { auth: true }),
      ]);
      setProject(projectData);
      setAgents(agentData.items);
      setRuns(history.items);
      if (history.items.length > 0) setRun((current) => current ?? history.items[0]);
      setPhase("ready");
    } catch (err) {
      setError(describe(err));
      setPhase("error");
    }
  }, [describe, projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  /** 运行中每 2 秒拉一次；结束就停，页面卸载也停。 */
  useEffect(() => {
    if (!run || (run.status !== "pending" && run.status !== "running")) return;
    timer.current = setTimeout(async () => {
      try {
        const fresh = await apiRequest<DevRun>(`/dev-runs/${run.id}`, {}, { auth: true });
        setRun(fresh);
        setRuns((items) => items.map((item) => (item.id === fresh.id ? fresh : item)));
      } catch (err) {
        setError(describe(err));
      }
    }, 2000);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [run, describe]);

  const candidates = useMemo(() => {
    const map: Record<string, Agent[]> = {};
    for (const role of DEV_ROLES) map[role] = [];
    for (const agent of agents) {
      if (agent.enabled && map[agent.role]) map[agent.role].push(agent);
    }
    return map;
  }, [agents]);

  const missingRoles = DEV_ROLES.filter((role) => candidates[role].length === 0);

  const progress = useMemo(() => {
    if (!run) return null;
    const started = run.started_at ? new Date(run.started_at).getTime() : Number.NaN;
    const last = run.steps[run.steps.length - 1];
    const finished = run.finished_at
      ? new Date(run.finished_at).getTime()
      : last?.finished_at
        ? new Date(last.finished_at).getTime()
        : Date.now();
    const elapsed = Number.isFinite(started) ? Math.max(0, Math.round((finished - started) / 1000)) : 0;
    const tokens = run.steps.reduce((sum, step) => sum + (step.tokens ?? 0), 0);
    const current = [...run.steps].reverse().find((step) => step.status === "running") ?? last;
    return { elapsed, tokens, current };
  }, [run]);

  async function handleStart() {
    setError("");
    setNotice("");
    if (requirement.trim().length < 10) {
      setError(t("requirementTooShort"));
      return;
    }
    setBusy(true);
    try {
      const agentIds: Record<string, string> = {};
      for (const role of DEV_ROLES) {
        const chosen = picked[role] || candidates[role][0]?.id;
        if (chosen) agentIds[role] = chosen;
      }
      const created = await apiRequest<DevRun>(
        "/dev-runs",
        {
          method: "POST",
          body: JSON.stringify({
            project_id: projectId,
            requirement,
            agent_ids: agentIds,
            max_fix_rounds: maxRounds,
          }),
        },
        { auth: true },
      );
      setRun(created);
      setRuns((items) => [created, ...items.filter((item) => item.id !== created.id)]);
      setNotice(t("startedNotice"));
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleCancel() {
    if (!run) return;
    setBusy(true);
    setError("");
    try {
      const fresh = await apiRequest<DevRun>(`/dev-runs/${run.id}/cancel`, { method: "POST" }, { auth: true });
      setRun(fresh);
      setNotice(t("cancelledNotice"));
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  if (phase === "loading") {
    return (
      <main className="mx-auto max-w-6xl px-4 py-10">
        <p className="text-sm text-muted-foreground">{t("loading")}</p>
      </main>
    );
  }

  if (phase === "anonymous") {
    return (
      <main className="mx-auto max-w-6xl px-4 py-10">
        <p className="text-sm text-muted-foreground">
          {t("loginRequired")}{" "}
          <Link href="/login" className="text-emerald-300 underline">
            {t("login")}
          </Link>
        </p>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-6xl px-4 py-10">
      <PageHeader />

      <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">{t("title")}</h1>
          <p className="mt-1 text-xs text-muted-foreground">
            {project?.name ?? "—"} · {t("subtitle")}
          </p>
        </div>
        <Link
          href={`/projects/${projectId}`}
          className="rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5"
        >
          {tProjects("backToDetail")}
        </Link>
      </div>

      {notice && (
        <p className="mt-3 rounded-lg bg-emerald-400/10 p-2.5 text-xs text-emerald-300">{notice}</p>
      )}
      {error && (
        <p className="mt-3 rounded-lg bg-rose-500/10 p-2.5 text-xs text-rose-300">{error}</p>
      )}

      <section className={`mt-5 ${cardClass}`}>
        <label className="text-xs text-muted-foreground" htmlFor="requirement">
          {t("requirement")}
        </label>
        <textarea
          id="requirement"
          className={`${inputClass} mt-1.5 min-h-[110px] font-mono text-xs`}
          placeholder={t("requirementHint")}
          value={requirement}
          onChange={(event) => setRequirement(event.target.value)}
          disabled={busy}
        />
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          {DEV_ROLES.map((role: DevRole) => (
            <label key={role} className="text-xs text-muted-foreground">
              {t(`roles.${role}`)}
              <select
                className={`${inputClass} mt-1`}
                value={picked[role] ?? candidates[role][0]?.id ?? ""}
                onChange={(event) => setPicked({ ...picked, [role]: event.target.value })}
                disabled={busy}
              >
                {candidates[role].length === 0 && <option value="">{t("missingAgent")}</option>}
                {candidates[role].map((agent) => (
                  <option key={agent.id} value={agent.id}>
                    {agent.name} · v{agent.current_version}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
        <div className="mt-3 flex flex-wrap items-end justify-between gap-3">
          <label className="text-xs text-muted-foreground">
            {t("rounds")}
            <select
              className={`${inputClass} mt-1 w-28`}
              value={maxRounds}
              onChange={(event) => setMaxRounds(Number(event.target.value))}
              disabled={busy}
            >
              {[0, 1, 2, 3].map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>
          <div className="flex gap-2">
            {run && (run.status === "pending" || run.status === "running") && (
              <button
                type="button"
                onClick={() => void handleCancel()}
                disabled={busy}
                className="rounded-lg border border-border px-3 py-2 text-xs hover:bg-white/5 disabled:opacity-50"
              >
                {t("cancel")}
              </button>
            )}
            <button
              type="button"
              onClick={() => void handleStart()}
              disabled={busy || missingRoles.length > 0}
              className="rounded-lg bg-emerald-400/90 px-4 py-2 text-xs font-medium text-black hover:bg-emerald-300 disabled:opacity-50"
            >
              {busy ? t("starting") : t("start")}
            </button>
          </div>
        </div>
        {missingRoles.length > 0 && (
          <p className="mt-2 text-[11px] text-amber-300">
            {t("missingRoles")}: {missingRoles.join(" / ")}
          </p>
        )}
        <p className="mt-2 text-[11px] text-muted-foreground">{t("hint")}</p>
      </section>

      <section className={`mt-5 ${cardClass}`}>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-medium">{t("historyTitle")}</h2>
          <span className="text-[11px] text-muted-foreground">{t("historyHint")}</span>
        </div>
        {runs.length === 0 ? (
          <p className="mt-2 text-xs text-muted-foreground">{t("historyEmpty")}</p>
        ) : (
          <ul className="mt-2 divide-y divide-border">
            {runs.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => setRun(item)}
                  className={`flex w-full flex-wrap items-center gap-x-3 gap-y-1 py-2 text-left text-[11px] hover:bg-white/[0.03] ${
                    run?.id === item.id ? "text-emerald-300" : "text-muted-foreground"
                  }`}
                >
                  <span className="font-mono">{t(`status.${item.status}`)}</span>
                  <span>{t(`stages.${item.stage}`)}</span>
                  <span>{new Date(item.created_at).toLocaleString()}</span>
                  <span>{item.total_tokens} tok</span>
                  {item.incremental && <span className="text-sky-300">{t("incremental")}</span>}
                  {item.error_code && <span className="text-rose-300">{item.error_code}</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {run && (
        <section className="mt-5 grid gap-4 lg:grid-cols-3">
          <div className={`${cardClass} lg:col-span-2`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-medium">{t("timeline")}</h2>
              <span className="text-xs text-muted-foreground">
                {t("totalElapsed", { seconds: progress?.elapsed ?? 0 })} ·{" "}
                {t("totalTokens", { tokens: progress?.tokens ?? 0 })}
              </span>
            </div>
            {progress?.current && (
              <p className="mt-2 text-[11px] text-muted-foreground">
                {t("currentStage", { stage: t(`stages.${progress.current.stage}`) })} ·{" "}
                {progress.current.agent_name ?? "platform"}
              </p>
            )}
            <ol className="mt-3 space-y-3">
              {run.steps.map((step) => {
                const text = typeof step.output?.text === "string" ? step.output.text : "";
                const seconds =
                  step.started_at && step.finished_at
                    ? Math.max(
                        0,
                        Math.round(
                          (new Date(step.finished_at).getTime() - new Date(step.started_at).getTime()) / 1000,
                        ),
                      )
                    : null;
                return (
                  <li key={step.id} className="border-l border-border pl-3">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-mono text-emerald-300">{t(`stages.${step.stage}`)}</span>
                      {step.round > 0 && <span className="text-muted-foreground">#{step.round}</span>}
                      <span className="text-muted-foreground">
                        {step.agent_name ?? "platform"}
                        {step.agent_version ? ` v${step.agent_version}` : ""}
                      </span>
                      <span className={stageTone(step.status)}>{t(`status.${step.status}`)}</span>
                      {step.tokens > 0 && (
                        <span className="text-muted-foreground">
                          {step.tokens} tok · {step.latency_ms} ms
                        </span>
                      )}
                      {seconds !== null && (
                        <span className="text-muted-foreground">{t("stepSeconds", { seconds })}</span>
                      )}
                    </div>
                    {step.error_message && (
                      <p className="mt-1 text-[11px] text-rose-300">{step.error_message}</p>
                    )}
                    {text && (
                      <details className="mt-1">
                        <summary className="cursor-pointer text-[11px] text-muted-foreground">
                          {t("showOutput")}
                        </summary>
                        <pre className="mt-1 max-h-72 overflow-auto rounded-lg bg-black/30 p-2 text-[11px] whitespace-pre-wrap">
                          {text}
                        </pre>
                      </details>
                    )}
                    {step.stage === "test" && (
                      <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                        {t("testExit")}: {run.test_exit_code ?? "—"}
                      </p>
                    )}
                  </li>
                );
              })}
              {run.steps.length === 0 && (
                <li className="text-xs text-muted-foreground">{t("waiting")}</li>
              )}
            </ol>
          </div>

          <div className={cardClass}>
            <h2 className="text-sm font-medium">{t("result")}</h2>
            <dl className="mt-2 space-y-1.5 text-xs">
              <div className="flex justify-between gap-2">
                <dt className="text-muted-foreground">{t("testExit")}</dt>
                <dd className={run.test_exit_code === 0 ? "text-emerald-300" : "text-rose-300"}>
                  {run.test_exit_code ?? "—"}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-muted-foreground">{t("roundsUsed")}</dt>
                <dd>{run.round}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-muted-foreground">tokens</dt>
                <dd>{run.total_tokens}</dd>
              </div>
            </dl>
            {run.error_code && (
              <p className="mt-2 text-[11px] text-rose-300">
                {run.error_code}: {run.error_message}
              </p>
            )}
            {typeof run.output?.summary === "string" && (
              <pre className="mt-3 max-h-72 overflow-auto rounded-lg bg-black/30 p-2 text-[11px] whitespace-pre-wrap">
                {String(run.output.summary)}
              </pre>
            )}
          </div>
        </section>
      )}
    </main>
  );
}
