"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { PageHeader } from "@/components/PageHeader";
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
      <div className="mt-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">{t("title")}</h1>
          <p className="mt-1 text-xs text-muted-foreground">{t("subtitle", { total })}</p>
        </div>
        <div className="flex flex-wrap items-end gap-2 text-xs">
          <label className="text-muted-foreground">
            {t("action")}
            <input
              className="mt-1 block rounded-lg border border-border bg-black/20 px-3 py-1.5 text-xs outline-none focus:border-emerald-400/60"
              value={action}
              onChange={(event) => setAction(event.target.value)}
              placeholder="project.create"
            />
          </label>
          <label className="text-muted-foreground">
            {t("range")}
            <select
              className="mt-1 block rounded-lg border border-border bg-black/20 px-3 py-1.5 text-xs"
              value={hours}
              onChange={(event) => setHours(Number(event.target.value))}
            >
              {[24, 168, 720, 8760].map((value) => (
                <option key={value} value={value}>
                  {value}h
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => void load()}
            className="rounded-lg border border-border px-3 py-1.5 hover:bg-white/5"
          >
            {t("refresh")}
          </button>
        </div>
      </div>

      {error && (
        <p className="mt-3 rounded-lg bg-rose-500/10 p-2.5 text-xs text-rose-300">{error}</p>
      )}
      {phase === "loading" && <p className="mt-4 text-xs text-muted-foreground">{t("loading")}</p>}
      {phase === "ready" && items.length === 0 && (
        <p className="mt-4 text-xs text-muted-foreground">{t("empty")}</p>
      )}

      {items.length > 0 && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-border">
          <table className="w-full text-left text-xs">
            <thead className="bg-white/[0.03] text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">{t("when")}</th>
                <th className="px-3 py-2 font-medium">{t("who")}</th>
                <th className="px-3 py-2 font-medium">{t("action")}</th>
                <th className="px-3 py-2 font-medium">{t("path")}</th>
                <th className="px-3 py-2 font-medium">{t("status")}</th>
                <th className="px-3 py-2 font-medium">{t("ip")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {items.map((item) => (
                <tr key={item.id} className="hover:bg-white/[0.02]">
                  <td className="whitespace-nowrap px-3 py-2 text-muted-foreground">
                    {new Date(item.created_at).toLocaleString()}
                  </td>
                  <td className="px-3 py-2">{item.user_email ?? "—"}</td>
                  <td className="px-3 py-2 font-mono text-emerald-300">{item.action}</td>
                  <td className="px-3 py-2 font-mono text-muted-foreground">
                    {item.method} {item.path}
                  </td>
                  <td
                    className={`px-3 py-2 font-mono ${
                      item.status_code >= 400 ? "text-rose-300" : "text-muted-foreground"
                    }`}
                  >
                    {item.status_code}
                  </td>
                  <td className="px-3 py-2 text-muted-foreground">{item.ip ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  );
}
