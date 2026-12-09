"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";

import { ApiError, apiRequest } from "@/lib/api";
import { readSession } from "@/lib/session";
import {
  ContainerStat,
  LogList,
  RuntimeOverview,
  formatSampleTime,
} from "@/lib/runtime";

const cardClass = "card";

function anomalyLabel(key: string): string {
  return `anomaly_${key}`;
}

export default function RuntimePage() {
  const t = useTranslations("runtime");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<"loading" | "anonymous" | "ready" | "error">( "loading",
  );
  const [overview, setOverview] = useState<RuntimeOverview | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [logs, setLogs] = useState<LogList | null>(null);
  const [stats, setStats] = useState<ContainerStat[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const describe = useCallback(
    (err: unknown): string => {
      if (err instanceof ApiError) {
        return tErrors.has(err.code as never) ? tErrors(err.code as never) : err.message;
      }
      return err instanceof Error ? err.message : t("loadFailed");
    },
    [t, tErrors],
  );

  const load = useCallback(async () => {
    if (!readSession()) {
      setPhase("anonymous");
      return;
    }
    try {
      const body = await apiRequest<RuntimeOverview>(`/projects/${projectId}/runtime`, {}, { auth: true });
      setOverview(body);
      setPhase("ready");
      setSelected((current) => {
        if (current && body.items.some((item) => item.deployment_id === current)) {
          return current;
        }
        return body.items[0]?.deployment_id ?? null;
      });
    } catch (err) {
      setError(describe(err));
      setPhase("error");
    }
  }, [describe, projectId]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 10_000);
    return () => window.clearInterval(timer);
  }, [load]);

  const loadDetail = useCallback(
    async (deploymentId: string) => {
      try {
        const [logBody, statBody] = await Promise.all([
          apiRequest<LogList>(`/deployments/${deploymentId}/logs?tail=200`, {}, { auth: true }),
          apiRequest<ContainerStat[]>(
            `/projects/${projectId}/runtime/stats?deployment_id=${deploymentId}&limit=20`,
            {},
            { auth: true },
          ),
        ]);
        setLogs(logBody);
        setStats(statBody);
      } catch (err) {
        setError(describe(err));
      }
    },
    [describe, projectId],
  );

  useEffect(() => {
    if (selected) {
      void loadDetail(selected);
    } else {
      setLogs(null);
      setStats([]);
    }
  }, [loadDetail, selected]);

  async function handleSample() {
    setBusy("sample");
    setError("");
    try {
      const body = await apiRequest<RuntimeOverview>(
        `/projects/${projectId}/runtime/sample`,
        { method: "POST" },
        { auth: true },
      );
      setOverview(body);
      setNotice(t("sampled"));
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleRestart(deploymentId: string) {
    setBusy(deploymentId);
    setError("");
    try {
      await apiRequest(`/deployments/${deploymentId}/restart`, { method: "POST" }, { auth: true });
      setNotice(t("restarted"));
      await load();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(null);
    }
  }

  const items = overview?.items ?? [];
  const selectedItem = useMemo(
    () => items.find((item) => item.deployment_id === selected) ?? null,
    [items, selected],
  );

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex w-full max-w-5xl flex-col px-6 py-8 lg:px-8">
        <p className="mt-10 text-sm text-muted-foreground">{t("loginRequired")}</p>
      </main>
    );
  }

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col px-6 py-8 lg:px-8">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{t("title")}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{t("subtitle")}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => void load()}
            className="btn btn-secondary btn-sm"
            type="button"
          >
            {t("refresh")}
          </button>
          <button
            onClick={() => void handleSample()}
            disabled={busy !== null}
            className="btn btn-primary btn-sm"
            type="button"
          >
            {busy === "sample" ? t("sampling") : t("sample")}
          </button>
        </div>
      </header>

      {notice ? (
        <p className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
          {error}
        </p>
      ) : null}

      {phase === "loading" ? (
        <p className="mt-6 text-sm text-muted-foreground">{t("loading")}</p>
      ) : null}

      {phase === "ready" && items.length === 0 ? (
        <div className="mt-6 rounded-xl border border-dashed border-border bg-card px-6 py-10 text-center">
          <p className="text-sm font-medium">{t("empty")}</p>
          <p className="mt-1 text-sm text-muted-foreground">{t("emptyHint")}</p>
        </div>
      ) : null}

      {items.length > 0 ? (
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          {items.map((item) => {
            const running = item.container_status === "running";
            const active = selected === item.deployment_id;
            return (
              <article
                key={item.deployment_id}
                className={`card flex flex-col gap-3 ${active ? "ring-1 ring-primary/30" : ""}`}
              >
                <div className="flex items-start justify-between gap-2">
                  <button
                    onClick={() => setSelected(item.deployment_id)}
                    type="button"
                    className="truncate text-left font-mono text-sm font-medium hover:text-primary"
                  >
                    {item.container_name}
                  </button>
                  <span className={`badge ${running ? "badge-success" : "badge-danger"}`}>
                    {item.container_status}
                  </span>
                </div>
                <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm text-muted-foreground">
                  <div>rev v{item.revision}</div>
                  <div>HTTP :{item.port}</div>
                  <div>CPU {item.cpu_pct.toFixed(1)}%</div>
                  <div>MEM {item.mem_mb.toFixed(1)} MB</div>
                  <div className="col-span-2 truncate">
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-primary hover:underline"
                    >
                      {item.url}
                    </a>
                  </div>
                  {item.started_at ? (
                    <div className="col-span-2 truncate">start {item.started_at}</div>
                  ) : null}
                </dl>
                {item.anomalies.length > 0 ? (
                  <div className="flex flex-wrap gap-1">
                    {item.anomalies.map((code) => (
                      <span key={code} className="badge badge-warning">
                        {t(anomalyLabel(code) as never)}
                      </span>
                    ))}
                  </div>
                ) : null}
                <div className="mt-auto flex gap-2">
                  <button
                    onClick={() => void handleRestart(item.deployment_id)}
                    disabled={busy !== null || !running}
                    className="btn btn-secondary btn-sm"
                    type="button"
                  >
                    {busy === item.deployment_id ? t("restarting") : t("restart")}
                  </button>
                  <button
                    onClick={() => setSelected(item.deployment_id)}
                    className="btn btn-secondary btn-sm"
                    type="button"
                  >
                    {t("logs")}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      ) : null}

      {selectedItem ? (
        <div className="mt-6 grid gap-4 lg:grid-cols-2">
          <section className="card">
            <h2 className="text-base font-semibold">{t("logsTitle")}</h2>
            <div className="mt-3 max-h-[420px] overflow-auto rounded-lg border border-border bg-muted p-3 font-mono text-[13px] leading-6 text-slate-700">
              {logs === null ? (
                <p className="text-muted-foreground">{t("loading")}</p>
              ) : logs.items.length === 0 ? (
                <p className="text-muted-foreground">{t("logsEmpty")}</p>
              ) : (
                logs.items.map((entry) => (
                  <div key={entry.id} className="whitespace-pre-wrap break-words">
                    {entry.ts ? (
                      <span className="mr-2 text-muted-foreground">
                        {formatSampleTime(entry.ts, locale)}
                      </span>
                    ) : null}
                    {entry.message}
                  </div>
                ))
              )}
            </div>
          </section>

          <section className="card">
            <h2 className="text-base font-semibold">{t("statsTitle")}</h2>
            {stats.length === 0 ? (
              <p className="mt-3 text-sm text-muted-foreground">{t("statsEmpty")}</p>
            ) : (
              <div className="mt-3 overflow-hidden rounded-lg border border-border">
                <table className="table">
                  <thead>
                    <tr>
                      <th>{t("time")}</th>
                      <th>CPU%</th>
                      <th>MEM MB</th>
                      <th>{t("net")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stats.map((row) => (
                      <tr key={row.id}>
                        <td className="whitespace-nowrap">
                          {formatSampleTime(row.sampled_at, locale)}
                        </td>
                        <td>{row.cpu_pct.toFixed(1)}</td>
                        <td>{row.mem_mb.toFixed(1)}</td>
                        <td className="whitespace-nowrap">
                          ↓{row.net_rx_mb.toFixed(1)} / ↑{row.net_tx_mb.toFixed(1)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      ) : null}
    </main>
  );
}
