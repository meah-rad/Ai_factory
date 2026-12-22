"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { ApiError, apiRequest } from "@/lib/api";
import type { AuditLog, AuditLogList } from "@/lib/audit";
import { Link } from "@/lib/navigation";
import { readSession } from "@/lib/session";

type Phase = "loading" | "anonymous" | "ready" | "error";

export default function AuditPage() {
  const t = useTranslations("audit");
  const tErrors = useTranslations("errors");
  const [phase, setPhase] = useState<Phase>("loading");
  const [items, setItems] = useState<AuditLog[]>([]);
  const [total, setTotal] = useState(0);
  const [action, setAction] = useState("");
  const [hours, setHours] = useState(168);
  const [error, setError] = useState("");

  const describe = useCallback(
    (err: unknown): string => {
      if (err instanceof ApiError) return tErrors.has(err.code) ? tErrors(err.code) : tErrors("UNKNOWN");
      return tErrors("NETWORK_ERROR");
    },
    [tErrors],
  );

  const load = useCallback(async () => {
    if (!readSession()) {
      setPhase("anonymous");
      return;
    }
    setPhase("loading");
    try {
      const params = new URLSearchParams({ since_hours: String(hours), limit: "200" });
      if (action.trim()) params.set("action", action.trim());
      const data = await apiRequest<AuditLogList>(`/audit-logs?${params.toString()}`, {}, { auth: true });
      setItems(data.items);
      setTotal(data.total);
      setPhase("ready");
    } catch (err) {
      setError(describe(err));
      setPhase("error");
    }
  }, [action, describe, hours]);

  useEffect(() => {
    void load();
  }, [load]);

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex w-full max-w-6xl flex-col px-6 py-8 lg:px-8">
        <p className="text-sm text-muted-foreground">
          {t("loginRequired")}{" "}
          <Link href="/login" className="text-emerald-700 underline">
            {t("login")}
          </Link>
        </p>
      </main>
    );
  }

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col px-6 py-8 lg:px-8">
      <div className="mt-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{t("title")}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{t("subtitle", { total })}</p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <label className="block">
            <span className="label">{t("action")}</span>
            <input
              className="input w-48"
              value={action}
              onChange={(event) => setAction(event.target.value)}
              placeholder="project.create"
            />
          </label>
          <label className="block">
            <span className="label">{t("range")}</span>
            <select
              className="input w-32"
              value={hours}
              onChange={(event) => setHours(Number(event.target.value))}
            >
              {[
                [24, t("last24h")],
                [168, t("last7d")],
                [720, t("last30d")],
                [8760, t("last365d")],
              ].map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <button type="button" onClick={() => void load()} className="btn btn-secondary">
            {t("refresh")}
          </button>
        </div>
      </div>

      {error && (
        <p className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>
      )}
      {phase === "loading" && <p className="mt-4 text-sm text-muted-foreground">{t("loading")}</p>}
      {phase === "ready" && items.length === 0 && (
        <p className="mt-4 text-sm text-muted-foreground">{t("empty")}</p>
      )}

      {items.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-border">
          <table className="table min-w-[720px]">
            <thead>
              <tr>
                <th>{t("when")}</th>
                <th>{t("who")}</th>
                <th>{t("action")}</th>
                <th>{t("path")}</th>
                <th>{t("status")}</th>
                <th>{t("ip")}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td className="whitespace-nowrap text-muted-foreground">
                    {new Date(item.created_at).toLocaleString()}
                  </td>
                  <td>{item.user_email ?? "—"}</td>
                  <td className="font-mono text-primary">{item.action}</td>
                  <td className="font-mono text-muted-foreground">
                    {item.method} {item.path}
                  </td>
                  <td>
                    <span
                      className={`badge ${
                        item.status_code >= 500
                          ? "badge-danger"
                          : item.status_code >= 400
                            ? "badge-warning"
                            : "badge-success"
                      }`}
                    >
                      {item.status_code}
                    </span>
                  </td>
                  <td className="text-muted-foreground">{item.ip ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}
