"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { readSession } from "@/lib/session";
import { TeamUsage, UsageRange, errorRatePercent, gradeColor } from "@/lib/usage";

const cardClass = "rounded-2xl border border-border bg-card/60 p-4";

export default function AnalyticsPage() {
  const t = useTranslations("analytics");
  const tErrors = useTranslations("errors");

  const [phase, setPhase] = useState<"loading" | "anonymous" | "ready" | "error">(
    "loading",
  );
  const [range, setRange] = useState<UsageRange>("7d");
  const [data, setData] = useState<TeamUsage | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(
    async (next: UsageRange) => {
      if (!readSession()) {
        setPhase("anonymous");
        return;
      }
      try {
        const body = await apiRequest<TeamUsage>(
          `/analytics/apps?range=${next}`,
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

  useEffect(() => {
    void load(range);
  }, [load, range]);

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
          <div className="mb-1 inline-flex items-center gap-2 rounded-full border border-violet-400/40 bg-violet-400/10 px-2.5 py-0.5 text-xs text-violet-300">
            {t("badge")}
          </div>
          <h1 className="text-xl font-semibold">{t("title")}</h1>
          <p className="text-sm text-slate-400">{t("subtitle")}</p>
        </div>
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
      </header>

      {error && (
        <p className="mt-3 rounded-lg bg-rose-400/10 p-2.5 text-xs text-rose-300">{error}</p>
      )}

      {phase === "loading" && <p className="mt-8 text-sm text-slate-400">{t("loading")}</p>}

      {phase === "ready" && data && (
        <>
          <div className="mt-6 grid grid-cols-3 gap-3">
            <div className={cardClass}>
              <p className="text-[11px] text-slate-500">{t("totalPv")}</p>
              <p className="mt-1 text-lg font-semibold">{data.total_pv}</p>
            </div>
            <div className={cardClass}>
              <p className="text-[11px] text-slate-500">{t("totalUv")}</p>
              <p className="mt-1 text-lg font-semibold">{data.total_uv}</p>
            </div>
            <div className={cardClass}>
              <p className="text-[11px] text-slate-500">{t("totalErrors")}</p>
              <p className="mt-1 text-lg font-semibold">{data.total_errors}</p>
            </div>
          </div>

          {data.apps.length === 0 ? (
            <div className="mt-6 rounded-2xl border border-dashed border-border p-8 text-center">
              <p className="text-sm text-slate-300">{t("empty")}</p>
              <p className="mt-1 text-xs text-slate-500">{t("emptyHint")}</p>
            </div>
          ) : (
            <div className="mt-4 overflow-x-auto rounded-2xl border border-border">
              <table className="w-full text-left text-xs">
                <thead className="bg-white/5 text-slate-400">
                  <tr>
                    <th className="px-3 py-2">{t("app")}</th>
                    <th className="px-3 py-2">PV</th>
                    <th className="px-3 py-2">UV</th>
                    <th className="px-3 py-2">{t("errorRate")}</th>
                    <th className="px-3 py-2">P95</th>
                    <th className="px-3 py-2">{t("score")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.apps.map((app) => (
                    <tr key={app.project_id} className="border-t border-white/5">
                      <td className="px-3 py-2">
                        <a href={`/projects/${app.project_id}/usage`} className="hover:text-violet-300">
                          {app.project_name}
                        </a>
                        <span className="ml-2 text-slate-500">{app.slug}</span>
                      </td>
                      <td className="px-3 py-2">{app.pv}</td>
                      <td className="px-3 py-2">{app.uv}</td>
                      <td className="px-3 py-2">
                        {errorRatePercent(app.pv ? app.errors_5xx / app.pv : 0)}
                      </td>
                      <td className="px-3 py-2">{app.p95_ms} ms</td>
                      <td className="px-3 py-2">
                        <span className={`rounded border px-1.5 py-0.5 ${gradeColor(app.grade)}`}>
                          {app.score ?? "-"} {app.grade ?? ""}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </main>
  );
}
