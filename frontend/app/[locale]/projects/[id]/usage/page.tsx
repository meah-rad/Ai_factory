"use client";

import { useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { readSession } from "@/lib/session";
import {
  CostView,
  UsageRange,
  UsageSummary,
  errorRatePercent,
  formatBytes,
  formatUsd,
  gradeColor,
} from "@/lib/usage";

const cardClass = "rounded-2xl border border-border bg-card/60 p-4";

export default function UsagePage() {
  const t = useTranslations("usage");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<"loading" | "anonymous" | "ready" | "error">(
    "loading",
  );
  const [range, setRange] = useState<UsageRange>("7d");
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [cost, setCost] = useState<CostView | null>(null);
  const [busy, setBusy] = useState(false);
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

  const load = useCallback(
    async (next: UsageRange) => {
      if (!readSession()) {
        setPhase("anonymous");
        return;
      }
      try {
        const [body, costBody] = await Promise.all([
          apiRequest<UsageSummary>(
            `/projects/${projectId}/usage?range=${next}`,
            {},
            { auth: true },
          ),
          apiRequest<CostView>(
            `/projects/${projectId}/cost-view?range=${next}`,
            {},
            { auth: true },
          ).catch(() => null),
        ]);
        setSummary(body);
        setCost(costBody);
        setPhase("ready");
      } catch (err) {
        setError(describe(err));
        setPhase("error");
      }
    },
    [describe, projectId],
  );

  useEffect(() => {
    void load(range);
  }, [load, range]);

  async function handleIngest() {
    setBusy(true);
    setError("");
    try {
      await apiRequest("/analytics/ingest", { method: "POST" }, { auth: true });
      setNotice(t("ingested"));
      await load(range);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  if (phase === "anonymous") {
    return (
      <main className="mx-auto max-w-5xl px-6 py-10">
        <PageHeader />
        <p className="mt-10 text-sm text-slate-400">{t("loginRequired")}</p>
      </main>
    );
  }

  const points = summary?.points ?? [];
  const maxPv = Math.max(1, ...points.map((point) => point.pv));

  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      <PageHeader />

      <header className="mt-8 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="mb-1 inline-flex items-center gap-2 rounded-full border border-violet-400/40 bg-violet-400/10 px-2.5 py-0.5 text-xs text-violet-300">
            {t("badge")}
          </div>
          <h1 className="text-xl font-semibold">{t("title")}</h1>
          <p className="text-sm text-slate-400">{t("subtitle")}</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex rounded-lg border border-border p-0.5 text-xs">
            {(["24h", "7d", "30d"] as UsageRange[]).map((item) => (
              <button
                key={item}
                onClick={() => setRange(item)}
                className={`rounded-md px-2.5 py-1 ${
                  range === item ? "bg-violet-400/15 text-violet-300" : "text-slate-400 hover:bg-white/5"
                }`}
              >
                {t(`range_${item}` as never)}
              </button>
            ))}
          </div>
          <button
            onClick={() => void handleIngest()}
            disabled={busy}
            className="rounded-lg border border-violet-400/40 bg-violet-400/10 px-3 py-1.5 text-xs text-violet-300 hover:bg-violet-400/15 disabled:opacity-50"
          >
            {busy ? t("ingesting") : t("ingest")}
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

      {phase === "ready" && summary && !summary.has_data && (
        <div className="mt-8 rounded-2xl border border-dashed border-border p-8 text-center">
          <p className="text-sm text-slate-300">{t("empty")}</p>
          <p className="mx-auto mt-1 max-w-xl text-xs text-slate-500">{t("emptyHint")}</p>
        </div>
      )}

      {phase === "ready" && summary && summary.has_data && (
        <>
          <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
            {[
              [t("pv"), summary.pv.toString()],
              [t("uv"), summary.uv.toString()],
              [t("sessions"), summary.sessions.toString()],
              [t("errorRate"), errorRatePercent(summary.error_rate)],
              [t("p95"), `${summary.p95_ms} ms`],
              [t("bytes"), formatBytes(summary.bytes_out)],
            ].map(([label, value]) => (
              <div key={label} className={cardClass}>
                <p className="text-[11px] text-slate-500">{label}</p>
                <p className="mt-1 text-lg font-semibold">{value}</p>
              </div>
            ))}
          </div>

          <div className="mt-4 flex items-center gap-3">
            <div className={`rounded-xl border px-3 py-2 ${gradeColor(summary.grade)}`}>
              <span className="text-[11px] opacity-80">{t("score")}</span>
              <p className="text-lg font-semibold">
                {summary.score ?? "-"} <span className="text-xs">{summary.grade ?? ""}</span>
              </p>
            </div>
            <p className="text-xs text-slate-500">{t("scoreHint")}</p>
          </div>

          <section className={`${cardClass} mt-4`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-medium">{t("costTitle")}</h2>
              <span className="text-[11px] text-slate-500">{t("costHint")}</span>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
              <div>
                <p className="text-[11px] text-slate-500">{t("aiCost")}</p>
                <p className="mt-1 text-lg font-semibold">
                  {formatUsd(cost?.ai_cost_usd ?? 0)}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-slate-500">{t("costPerUv")}</p>
                <p className="mt-1 text-lg font-semibold">
                  {formatUsd(cost?.cost_per_uv_usd ?? null)}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-slate-500">{t("aiTokens")}</p>
                <p className="mt-1 text-lg font-semibold">
                  {(cost?.total_tokens ?? 0).toLocaleString()}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-slate-500">{t("aiRequests")}</p>
                <p className="mt-1 text-lg font-semibold">
                  {cost?.requests ?? 0}
                  {cost && cost.errors > 0 ? (
                    <span className="ml-1 text-xs text-rose-300">
                      / {t("aiErrors", { count: cost.errors })}
                    </span>
                  ) : null}
                </p>
              </div>
            </div>
            {cost && cost.by_model.length > 0 ? (
              <div className="mt-4 space-y-1 text-xs">
                {cost.by_model.map((row) => (
                  <div
                    key={row.model}
                    className="flex items-center justify-between border-t border-border/60 py-1.5"
                  >
                    <code className="font-mono text-slate-300">{row.model}</code>
                    <span className="text-slate-500">
                      {row.requests} × · {row.total_tokens.toLocaleString()} tok ·{" "}
                      <span className="text-slate-300">{formatUsd(row.cost_usd)}</span>
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-3 text-xs text-slate-500">{t("costEmpty")}</p>
            )}
          </section>

          <section className={`${cardClass} mt-4`}>
            <h2 className="text-sm font-medium">{t("trendTitle")}</h2>
            {points.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">{t("noTrend")}</p>
            ) : (
              <div className="mt-4 space-y-2">
                {points.map((point) => (
                  <div key={point.day} className="flex items-center gap-3 text-xs">
                    <span className="w-24 shrink-0 text-slate-500">
                      {new Date(`${point.day}T00:00:00`).toLocaleDateString(locale, {
                        month: "2-digit",
                        day: "2-digit",
                      })}
                    </span>
                    <div className="h-3 flex-1 overflow-hidden rounded bg-white/5">
                      <div
                        className="h-full rounded bg-violet-400/60"
                        style={{ width: `${Math.max(2, (point.pv / maxPv) * 100)}%` }}
                      />
                    </div>
                    <span className="w-28 shrink-0 text-right text-slate-400">
                      {point.pv} PV / {point.uv} UV
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </main>
  );
}
