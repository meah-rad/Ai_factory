"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { readSession } from "@/lib/session";
import {
  ContainerStat,
  LogList,
  RuntimeOverview,
  formatSampleTime,
} from "@/lib/runtime";

const cardClass = "rounded-2xl border border-border bg-card/60 p-4";

function anomalyLabel(key: string): string {
  return `anomaly_${key}`;
}

export default function RuntimePage() {
  const t = useTranslations("runtime");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<"loading" | "anonymous" | "ready" | "error">(
    "loading",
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
      <main className="mx-auto max-w-5xl px-6 py-10">
        <PageHeader />
        <p className="mt-10 text-sm text-slate-400">{t("loginRequired")}</p>
      </main>
    );
  }

  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      <PageHeader />

      <header className="mt-8 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="mb-1 inline-flex items-center gap-2 rounded-full border border-cyan-400/40 bg-cyan-400/10 px-2.5 py-0.5 text-xs text-cyan-300">
            {t("badge")}
          </div>
          <h1 className="text-xl font-semibold">{t("title")}</h1>
          <p className="text-sm text-slate-400">{t("subtitle")}</p>
        </div>
        <div className="flex gap-2">
          <button
            onClick={() => void load()}
            className="rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5"
          >
            {t("refresh")}
          </button>
          <button
            onClick={() => void handleSample()}
            disabled={busy !== null}
            className="rounded-lg border border-cyan-400/40 bg-cyan-400/10 px-3 py-1.5 text-xs text-cyan-300 hover:bg-cyan-400/15 disabled:opacity-50"
          >
            {busy === "sample" ? t("sampling") : t("sample")}
          </button>
        </div>
      </header>

      {notice && (
        <p className="mt-3 rounded-lg bg-emerald-400/10 p-2.5 text-xs text-emerald-300">{notice}</p>
      )}
      {error && (
        <p className="mt-3 rounded-lg bg-rose-400/10 p-2.5 text-xs text-rose-300">{error}</p>
      )}

      {phase === "loading" && <p className="mt-8 text-sm text-slate-400">{t("loading")}</p>}

      {phase === "ready" && items.length === 0 && (
        <div className="mt-8 rounded-2xl border border-dashed border-border p-8 text-center">
          <p className="text-sm text-slate-300">{t("empty")}</p>
          <p className="mt-1 text-xs text-slate-500">{t("emptyHint")}</p>
        </div>
      )}

      <div className="mt-6 grid gap-3 md:grid-cols-2">
        {items.map((item) => {
          const running = item.container_status === "running";
          return (
            <div
              key={item.deployment_id}
              className={`${cardClass} ${selected === item.deployment_id ? "border-cyan-400/50" : ""}`}
            >
              <div className="flex items-start justify-between gap-2">
                <button
                  onClick={() => setSelected(item.deployment_id)}
                  className="text-left font-mono text-sm hover:text-cyan-300"
                >
                  {item.container_name}
                </button>
                <span
                  className={`rounded-full border px-2 py-0.5 text-[11px] ${
                    running
                      ? "border-emerald-400/40 bg-emerald-400/10 text-emerald-300"
                      : "border-rose-400/40 bg-rose-400/10 text-rose-300"
                  }`}
                >
                  {item.container_status}
                </span>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-y-1.5 text-xs text-slate-400">
                <div>rev v{item.revision}</div>
                <div>: {item.port}</div>
                <div>CPU {item.cpu_pct.toFixed(1)}%</div>
                <div>MEM {item.mem_mb.toFixed(1)} MB</div>
                <div className="col-span-2 truncate">
                  <a href={item.url} target="_blank" rel="noreferrer" className="text-cyan-300 hover:underline">
                    {item.url}
                  </a>
                </div>
                {item.started_at && (
                  <div className="col-span-2 truncate">start {item.started_at}</div>
                )}
              </dl>
              {item.anomalies.length > 0 && (
                <div className="mt-2 flex flex-wrap gap-1">
                  {item.anomalies.map((code) => (
                    <span
                      key={code}
                      className="rounded border border-amber-400/40 bg-amber-400/10 px-1.5 py-0.5 text-[11px] text-amber-300"
                    >
                      {t(anomalyLabel(code) as never)}
                    </span>
                  ))}
                </div>
              )}
              <div className="mt-3 flex gap-2">
                <button
                  onClick={() => void handleRestart(item.deployment_id)}
                  disabled={busy !== null || !running}
                  className="rounded-lg border border-border px-2.5 py-1 text-xs hover:bg-white/5 disabled:opacity-50"
                >
                  {busy === item.deployment_id ? t("restarting") : t("restart")}
                </button>
                <button
                  onClick={() => setSelected(item.deployment_id)}
                  className="rounded-lg border border-border px-2.5 py-1 text-xs hover:bg-white/5"
                >
                  {t("logs")}
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {selectedItem && (
        <div className="mt-8 grid gap-4 lg:grid-cols-2">
          <section className={cardClass}>
            <h2 className="text-sm font-medium">{t("logsTitle")}</h2>
            <div className="mt-3 max-h-[420px] overflow-auto rounded-lg bg-black/40 p-3 font-mono text-[11px] leading-5 text-slate-300">
              {logs === null ? (
                <p className="text-slate-500">{t("loading")}</p>
              ) : logs.items.length === 0 ? (
                <p className="text-slate-500">{t("logsEmpty")}</p>
              ) : (
                logs.items.map((entry) => (
                  <div key={entry.id} className="whitespace-pre-wrap break-words">
                    {entry.ts && (
                      <span className="mr-2 text-slate-600">
                        {formatSampleTime(entry.ts, locale)}
                      </span>
                    )}
                    {entry.message}
                  </div>
                ))
              )}
            </div>
          </section>

          <section className={cardClass}>
            <h2 className="text-sm font-medium">{t("statsTitle")}</h2>
            {stats.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">{t("statsEmpty")}</p>
            ) : (
              <table className="mt-3 w-full text-left text-xs">
                <thead className="text-slate-500">
                  <tr>
                    <th className="py-1">{t("time")}</th>
                    <th>CPU%</th>
                    <th>MEM MB</th>
                    <th>{t("net")}</th>
                  </tr>
                </thead>
                <tbody>
                  {stats.map((row) => (
                    <tr key={row.id} className="border-t border-white/5 text-slate-300">
                      <td className="py-1">{formatSampleTime(row.sampled_at, locale)}</td>
                      <td>{row.cpu_pct.toFixed(1)}</td>
                      <td>{row.mem_mb.toFixed(1)}</td>
                      <td>
                        ↓{row.net_rx_mb.toFixed(1)} / ↑{row.net_tx_mb.toFixed(1)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </div>
      )}
    </main>
  );
}
