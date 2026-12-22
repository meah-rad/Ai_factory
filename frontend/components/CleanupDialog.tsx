"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";

import { ApiError, apiRequest } from "@/lib/api";
import { accountScope, formatBytes, type AppRow } from "@/lib/console";

type Resource = {
  id: string;
  kind: "container" | "image";
  version: number;
  tag: string;
  size: number | null;
  protected: boolean;
  current: boolean;
};

type Preview = {
  current_id: string | null;
  host_port: number | null;
  latest_revision: number;
  resources: Resource[];
  can_release: boolean;
};

type Result = { removed: string[]; absent: string[]; skipped: string[]; released_port: number | null };

export function CleanupDialog({ app, close, refresh }: {
  app: AppRow;
  close: () => void;
  refresh: () => void;
}) {
  const t = useTranslations("console");
  const dialog = useRef<HTMLDialogElement>(null);
  const path = `/console/platform/projects/${app.project_id}/cleanup`;
  const [plan, setPlan] = useState<Preview>();
  const [ids, setIds] = useState(new Set<string>());
  const [release, setRelease] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result>();

  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    const controller = new AbortController();
    apiRequest<Preview>(path, { signal: controller.signal }, accountScope).then(setPlan).catch((e) => {
      if (!controller.signal.aborted) setError(t(e instanceof ApiError && e.status === 409 ? "inProgress" : "previewError"));
    });
    return () => { controller.abort(); element.close(); };
  }, [path, t]);

  const rows = plan?.resources ?? [];
  const kept = rows.filter((r) => r.kind === "container" && !ids.has(r.id));
  const canRelease = plan?.can_release && !kept.some((r) => r.current || r.size != null);
  const selected = rows.filter((r) => ids.has(r.id));
  const total = selected.reduce((sum, r) => sum + (r.size ?? 0), 0);

  function toggle(row: Resource, checked: boolean) {
    const next = new Set(ids);
    if (checked) next.add(row.id);
    else {
      next.delete(row.id);
      if (row.kind === "container") {
        for (const r of rows) if (r.kind === "image" && r.tag === row.tag) next.delete(r.id);
        if (row.current || row.size != null) setRelease(false);
      }
    }
    setIds(next);
  }

  function selectHistory() {
    const batch = new Set<string>();
    for (const r of [...rows].reverse().filter((r) => r.kind === "container").concat(
      [...rows].reverse().filter((r) => r.kind === "image"),
    )) {
      if (!r.current && !r.protected && batch.size < 50) batch.add(r.id);
    }
    setIds(batch);
    setRelease(false);
  }

  async function clean() {
    if (!plan || busy || !window.confirm(t("cleanupConfirm", {
      name: app.name, count: ids.size, port: release ? `:${plan.host_port}` : "—",
    }))) return;
    setBusy(true);
    try {
      setResult(await apiRequest<Result>(path, { method: "POST", body: JSON.stringify({
        current_id: plan.current_id, host_port: plan.host_port, latest_revision: plan.latest_revision,
        ids: [...ids], release_port: release,
      }) }, accountScope));
    } catch {
      setError(t("actionError", { name: app.name }));
    } finally {
      setBusy(false);
      refresh();
    }
  }

  return <dialog ref={dialog} aria-labelledby="cleanup-title" onCancel={(e) => {
    e.preventDefault(); if (!busy) close();
  }} className="m-auto max-h-[90dvh] w-[min(94vw,38rem)] rounded-xl bg-card p-0 text-sm text-foreground shadow-xl backdrop:bg-black/40">
    <div className="space-y-4 p-5">
      <div>
        <h2 id="cleanup-title" className="break-words text-lg font-semibold">{t("cleanup")} · {app.name}</h2>
        <p className="mt-1 break-all text-xs text-muted-foreground">{app.team} · {app.project_id}</p>
      </div>
      {error ? <p role="alert" className="text-danger">{error}</p> : result ? <div role="status" className="space-y-2">
        <p>{t("cleanupResult", { removed: result.removed.length, absent: result.absent.length, skipped: result.skipped.length })}</p>
        {result.released_port && <p>{t("releasedPort", { port: result.released_port })}</p>}
        {(result.skipped.length > 0 || (release && !result.released_port)) && <p className="text-warning">{t("partial")}</p>}
        {selected.filter((r) => result.skipped.includes(r.id)).map((r) => <div key={r.id} className="break-all text-xs">{t(r.kind)} v{r.version} · {r.tag}</div>)}
      </div> : !plan ? <p role="status">{t("loading")}</p> : <>
        <p className="text-xs leading-relaxed text-muted-foreground">{t("cleanupHint")}</p>
        {rows.some((r) => !r.current && !r.protected) && <button className="text-xs font-medium text-primary" disabled={busy}
          onClick={() => { if (ids.size) { setIds(new Set()); setRelease(false); } else selectHistory(); }}>
          {t(ids.size ? "clearSelection" : "historyBatch")}
        </button>}
        <div className="max-h-[40dvh] divide-y overflow-y-auto rounded-lg border">
          {rows.map((row) => {
            const referenced = row.kind === "image" && kept.some((r) => r.tag === row.tag);
            const disabled = busy || row.protected || referenced || (ids.size >= 50 && !ids.has(row.id));
            return <label key={row.id} className={`flex items-center gap-3 p-3 ${disabled ? "text-muted-foreground" : "cursor-pointer hover:bg-muted"}`}>
              <input type="checkbox" disabled={disabled} checked={ids.has(row.id)} onChange={(e) => toggle(row, e.target.checked)} />
              <span className="min-w-0 flex-1">
                {t(row.kind)} v{row.version} {row.current && <span className="badge badge-info">{t("current")}</span>}
                {row.protected ? ` · ${t("protected")}` : referenced ? ` · ${t("referenced")}` : ""}
                <span className="block break-all text-xs text-muted-foreground">{row.tag}</span>
              </span>
              <span className="text-xs tabular-nums">{row.size == null ? t("notFound") : formatBytes(row.size)}</span>
            </label>;
          })}
          {!rows.length && <p className="p-4 text-muted-foreground">{t("noResources")}</p>}
        </div>
        {plan.host_port && <label className={`flex items-center gap-2 ${canRelease ? "" : "text-muted-foreground"}`}>
          <input type="checkbox" disabled={busy || !canRelease} checked={release} onChange={(e) => setRelease(e.target.checked)} />
          {t("releasePort", { port: plan.host_port })}
        </label>}
        <p className="text-xs text-muted-foreground">{t("selected", { count: ids.size, size: formatBytes(total) })}</p>
      </>}
      <div className="flex flex-wrap justify-end gap-2">
        <button className="btn-secondary" disabled={busy} onClick={close}>{t("close")}</button>
        {plan && !result && !error && <button className="btn-danger" disabled={busy || (!ids.size && !release)} onClick={clean}>
          {busy ? t("loading") : t("cleanup")}
        </button>}
      </div>
    </div>
  </dialog>;
}
