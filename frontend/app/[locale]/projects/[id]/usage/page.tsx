"use client";

import { useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";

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

const cardClass = "card";

export default function UsagePage() {
  const t = useTranslations("usage");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<"loading" | "anonymous" | "ready" | "error">( "loading",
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
      <main className="mx-auto flex w-full max-w-5xl flex-col px-6 py-8 lg:px-8">
        <p className="mt-10 text-sm text-muted-foreground">{t("loginRequired")}</p>
      </main>
    );
  }

  const points = summary?.points ?? [];
  const maxPv = Math.max(1, ...points.map((point) => point.pv));

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col px-6 py-8 lg:px-8">

      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{t("title")}</h1>
          <p className="text-sm text-muted-foreground">{t("subtitle")}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1 rounded-lg border border-border bg-muted p-1">
            {(["24h", "7d", "30d"] as UsageRange[]).map((item) => (
              <button
                key={item}
                onClick={() => setRange(item)}
                type="button"
                className={`rounded-md px-3 py-1.5 text-sm transition ${
                  range === item
                    ? "bg-card font-medium text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {t(`range_${item}` as never)}
              </button>
            ))}
          </div>
          <button
            onClick={() => void handleIngest()}
            disabled={busy}
            className="btn btn-secondary btn-sm"
            type="button"
          >
            {busy ? t("ingesting") : t("ingest")}
          </button>
        </div>
      </header>

      {notice && (
        <p className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{notice}</p>
      )}
      {error && (
        <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>
      )}

      {phase === "loading" && <p className="mt-6 text-sm text-muted-foreground">{t("loading")}</p>}

      {phase === "ready" && summary && !summary.has_data && (
        <div className="mt-6 rounded-xl border border-dashed border-border bg-card px-6 py-10 text-center">
          <p className="text-sm text-muted-foreground">{t("empty")}</p>
          <p className="mx-auto mt-1 max-w-xl text-sm text-muted-foreground">{t("emptyHint")}</p>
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
                <p className="text-sm text-muted-foreground">{label}</p>
                <p className="mt-1 text-2xl font-semibold tracking-tight">{value}</p>
              </div>
            ))}
          </div>

          <div className="mt-4 flex items-center gap-3">
            <div className={`rounded-xl border px-3 py-2 ${gradeColor(summary.grade)}`}>
              <span className="text-xs opacity-80">{t("score")}</span>
              <p className="text-2xl font-semibold tracking-tight">
                {summary.score ?? "-"} <span className="text-xs">{summary.grade ?? ""}</span>
              </p>
            </div>
            <p className="text-sm text-muted-foreground">{t("scoreHint")}</p>
          </div>

          <section className={`${cardClass} mt-4`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold">{t("costTitle")}</h2>
              <span className="text-xs text-muted-foreground">{t("costHint")}</span>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
              <div>
                <p className="text-sm text-muted-foreground">{t("aiCost")}</p>
                <p className="mt-1 text-2xl font-semibold tracking-tight">
                  {formatUsd(cost?.ai_cost_usd ?? 0)}
                </p>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">{t("costPerUv")}</p>
                <p className="mt-1 text-2xl font-semibold tracking-tight">
                  {formatUsd(cost?.cost_per_uv_usd ?? null)}
                </p>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">{t("aiTokens")}</p>
                <p className="mt-1 text-2xl font-semibold tracking-tight">
                  {(cost?.total_tokens ?? 0).toLocaleString()}
                </p>
              </div>
              <div>
                <p className="text-sm text-muted-foreground">{t("aiRequests")}</p>
                <p className="mt-1 text-2xl font-semibold tracking-tight">
                  {cost?.requests ?? 0}
                  {cost && cost.errors > 0 ? (
                    <span className="ml-1 text-xs text-rose-700">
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
                    <code className="font-mono text-muted-foreground">{row.model}</code>
                    <span className="text-muted-foreground">
                      {row.requests} × · {row.total_tokens.toLocaleString()} tok ·{" "}
                      <span className="text-muted-foreground">{formatUsd(row.cost_usd)}</span>
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-3 text-sm text-muted-foreground">{t("costEmpty")}</p>
            )}
          </section>

          <section className={`${cardClass} mt-4`}>
            <h2 className="text-base font-semibold">{t("trendTitle")}</h2>
            {points.length === 0 ? (
              <p className="mt-3 text-sm text-muted-foreground">{t("noTrend")}</p>
            ) : (
              <div className="mt-4 space-y-2">
                {points.map((point) => (
                  <div key={point.day} className="flex items-center gap-3 text-xs">
                    <span className="w-24 shrink-0 text-muted-foreground">
                      {new Date(`${point.day}T00:00:00`).toLocaleDateString(locale, {
                        month: "2-digit",
                        day: "2-digit",
                      })}
                    </span>
                    <div className="h-3 flex-1 overflow-hidden rounded bg-muted">
                      <div
                        className="h-full rounded bg-blue-400/60"
                        style={{ width: `${Math.max(2, (point.pv / maxPv) * 100)}%` }}
                      />
                    </div>
                    <span className="w-28 shrink-0 text-right text-muted-foreground">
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
