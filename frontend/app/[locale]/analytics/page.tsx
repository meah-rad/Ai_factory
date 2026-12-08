"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { ApiError, apiRequest } from "@/lib/api";
import { canRole, useTeamRole } from "@/lib/permissions";
import { readSession } from "@/lib/session";
import { formatCost, Overview, UsageRange } from "@/lib/analytics";

const cardClass = "card";

export default function AnalyticsPage() {
  const t = useTranslations("analytics");
  const tErrors = useTranslations("errors");
  const { role } = useTeamRole();
  const canBackfill = canRole(role, "team:manage");

  const [phase, setPhase] = useState<"loading" | "anonymous" | "ready" | "error">( "loading",
  );
  const [range, setRange] = useState<UsageRange>("7d");
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [backfilling, setBackfilling] = useState(false);
  const [notice, setNotice] = useState("");

  const load = useCallback(
    async (next: UsageRange) => {
      if (!readSession()) {
        setPhase("anonymous");
        return;
      }
      try {
        const body = await apiRequest<Overview>(
          `/analytics/overview?range=${next}`,
          {},
          { auth: true },
        );
        setData(body);
        setPhase("ready");
      } catch (err) {
        setError(
          err instanceof ApiError
            ? tErrors.has(err.code as never)
              ? tErrors(err.code as never)
              : err.message
            : err instanceof Error
              ? err.message
              : t("loadFailed"),
        );
        setPhase("error");
      }
    },
    [t, tErrors],
  );

  const backfill = useCallback(async () => {
    setBackfilling(true);
    setNotice("");
    try {
      const body = await apiRequest<{ rows: number; days: number }>( "/analytics/backfill",
        { method: "POST", body: JSON.stringify({ days: 7 }) },
        { auth: true },
      );
      setNotice(t("backfillDone", { rows: body.rows }));
      await load(range);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("loadFailed"));
    } finally {
      setBackfilling(false);
    }
  }, [load, range, t]);

  useEffect(() => {
    void load(range);
  }, [load, range]);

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
        <div className="flex items-center gap-2">
          {canBackfill && (
            <button
              onClick={() => void backfill()}
              disabled={backfilling}
              className="btn btn-secondary btn-sm"
            >
              {backfilling ? t("backfilling") : t("backfill")}
            </button>
          )}
          <div className="flex items-center gap-1 rounded-lg bg-muted p-1 text-sm">
            {(["24h", "7d", "30d"] as UsageRange[]).map((item) => (
              <button
                key={item}
                onClick={() => setRange(item)}
                className={`rounded-md px-2.5 py-1 ${
                  range === item
                    ? "bg-card font-medium text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {t(`range_${item}` as never)}
              </button>
            ))}
          </div>
        </div>
      </header>

      {notice && (
        <p className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{notice}</p>
      )}

      {error && (
        <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>
      )}

      {phase === "loading" && <p className="mt-6 text-sm text-muted-foreground">{t("loading")}</p>}

      {phase === "ready" && data && (
        <>
          <div className="mt-6 grid grid-cols-2 gap-3 md:grid-cols-4">
            <div className={cardClass}>
              <p className="text-sm text-muted-foreground">{t("totalPv")}</p>
              <p className="mt-1 text-2xl font-semibold">{data.total_pv}</p>
            </div>
            <div className={cardClass}>
              <p className="text-sm text-muted-foreground">{t("totalUv")}</p>
              <p className="mt-1 text-2xl font-semibold">{data.total_uv}</p>
            </div>
            <div className={cardClass}>
              <p className="text-sm text-muted-foreground">{t("totalErrors")}</p>
              <p className="mt-1 text-2xl font-semibold">{data.total_errors}</p>
            </div>
            <div className={cardClass}>
              <p className="text-sm text-muted-foreground">{t("totalCost")}</p>
              <p className="mt-1 text-2xl font-semibold">
                {formatCost(data.total_cost_usd)}
              </p>
            </div>
          </div>

          {data.apps.length === 0 ? (
            <div className="mt-6 rounded-xl border border-dashed border-border bg-card p-8 text-center">
              <p className="text-sm font-medium">{t("empty")}</p>
              <p className="mt-1 text-sm text-muted-foreground">{t("emptyHint")}</p>
            </div>
          ) : (
            <div className="mt-4 space-y-2">
              {data.apps.map((app) => {
                const expanded = open === app.project_id;
                return (
                  <div
                    key={app.project_id}
                    className="rounded-xl border border-border bg-card"
                  >
                    <button
                      onClick={() => setOpen(expanded ? null : app.project_id)}
                      className="flex w-full flex-wrap items-center gap-3 px-4 py-3 text-left text-sm"
                    >
                      <span className="badge shrink-0">
                        {app.score} {app.grade}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm text-foreground">
                          {app.project_name}
                        </span>
                        <span className="block truncate text-xs text-muted-foreground">
                          {app.slug}
                        </span>
                      </span>
                      <span className="text-muted-foreground">
                        UV {app.uv} · PV {app.pv} ·{" "}
                        {(app.error_rate * 100).toFixed(2)}% 5xx
                      </span>
                      <span className="text-muted-foreground">P95 {app.p95_ms}ms</span>
                      <span className="text-muted-foreground">
                        {formatCost(app.ai_cost_usd)}
                      </span>
                    </button>
                    {expanded && (
                      <div className="border-t border-border px-4 py-3 text-sm text-muted-foreground">
                        <div className="grid gap-2 md:grid-cols-2">
                          {app.factors.map((factor) => (
                            <div
                              key={factor.key}
                              className="flex items-center justify-between rounded-lg bg-muted px-3 py-2"
                            >
                              <span>
                                {factor.label}
                                <span className="ml-2 text-muted-foreground">
                                  {factor.detail}
                                </span>
                              </span>
                              <span className="text-muted-foreground">
                                {factor.score}/{factor.max_score}
                              </span>
                            </div>
                          ))}
                        </div>
                        <div className="mt-3 flex flex-wrap gap-4 text-muted-foreground">
                          <span>
                            CPU{" "}
                            {app.cpu_pct === null
                              ? "—"
                              : `${app.cpu_pct.toFixed(1)}%`}{" "}
                            · 内存{" "}
                            {app.mem_mb === null
                              ? "—"
                              : `${app.mem_mb.toFixed(0)}MB`}
                          </span>
                          <span>
                            AI {app.ai_requests} 次 / {app.ai_tokens} tokens · 每 UV{" "}
                            {formatCost(app.cost_per_uv_usd)}
                          </span>
                        </div>
                        {app.suggestion && (
                          <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-emerald-700">
                            {app.suggestion.action}：{app.suggestion.reason}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </main>
  );
}
