"use client";

import { useTranslations } from "next-intl";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { PageHeader } from "@/components/PageHeader";
import { apiRequest } from "@/lib/api";
import {
  type Pipeline,
  type PipelineList,
  type PipelineStatus,
  formatDuration,
  isActive,
} from "@/lib/pipelines";
import { formatDateTime } from "@/lib/projects";
import { readSession } from "@/lib/session";

type Phase = "loading" | "anonymous" | "ready" | "error";

const POLL_MS = 4000;

const STATUS_STYLE: Record<PipelineStatus, string> = {
  pending: "bg-muted/20 text-muted-foreground",
  running: "bg-primary/15 text-primary",
  succeeded: "bg-emerald-500/15 text-emerald-300",
  failed: "bg-rose-500/15 text-rose-300",
  cancelled: "bg-amber-500/15 text-amber-300",
};

const STEP_STYLE: Record<string, string> = {
  pending: "border-border text-muted-foreground",
  running: "border-primary/50 text-primary",
  succeeded: "border-emerald-500/40 text-emerald-300",
  failed: "border-rose-500/40 text-rose-300",
  skipped: "border-amber-500/40 text-amber-300",
};

export default function PipelinesPage() {
  const t = useTranslations("pipelines");
  const tCommon = useTranslations("common");
  const tAgents = useTranslations("agents");
  const tErrors = useTranslations("errors");
  const locale = useParams<{ locale: string }>().locale;

  const [phase, setPhase] = useState<Phase>("loading");
  const [items, setItems] = useState<Pipeline[]>([]);
  const [selected, setSelected] = useState<Pipeline | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const message = useCallback(
    (err: unknown): string => {
      const code = (err as { code?: string })?.code ?? "UNKNOWN";
      if (code === "PIPELINE_ROLE_MISSING") {
        const missing = (err as { details?: { missing?: string[] } })?.details?.missing ?? [];
        return t("missingRoles", { roles: missing.join(", ") });
      }
      return tErrors.has(code) ? tErrors(code) : tErrors("UNKNOWN");
    },
    [t, tErrors],
  );

  const loadList = useCallback(async () => {
    const data = await apiRequest<PipelineList>("/pipelines?limit=20", {}, { auth: true });
    setItems(data.items);
    return data.items;
  }, []);

  useEffect(() => {
    if (!readSession()) {
      setPhase("anonymous");
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        await loadList();
        if (!cancelled) setPhase("ready");
      } catch (err) {
        if (!cancelled) {
          setError(message(err));
          setPhase("error");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [loadList, message]);

  // 轮询：列表里只要还有 pending/running 就继续刷；选中项也单独刷，保证时间线是新。
  useEffect(() => {
    if (phase !== "ready") return;
    const anyActive = items.some((item) => isActive(item.status)) || (selected && isActive(selected.status));
    if (!anyActive) return;
    const timer = setTimeout(async () => {
      try {
        await loadList();
        if (selectedId) {
          const detail = await apiRequest<Pipeline>(`/pipelines/${selectedId}`, {}, { auth: true });
          setSelected(detail);
        }
      } catch {
        /* 轮询失败不打断页面，下一轮再试 */
      }
    }, POLL_MS);
    return () => clearTimeout(timer);
  }, [phase, items, selected, selectedId, loadList]);

  const openDetail = async (id: string) => {
    setSelectedId(id);
    setError(null);
    try {
      setSelected(await apiRequest<Pipeline>(`/pipelines/${id}`, {}, { auth: true }));
    } catch (err) {
      setError(message(err));
    }
  };

  const start = async () => {
    if (!input.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await apiRequest<Pipeline>(
        "/pipelines/from-template",
        {
          method: "POST",
          body: JSON.stringify({ input: input.trim(), max_attempts: 2 }),
        },
        { auth: true },
      );
      setInput("");
      setSelected(created);
      setSelectedId(created.id);
      await loadList();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    if (!selected) return;
    setBusy(true);
    try {
      const updated = await apiRequest<Pipeline>(
        `/pipelines/${selected.id}/cancel`,
        { method: "POST" },
        { auth: true },
      );
      setSelected(updated);
      await loadList();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  };

  const progress = useMemo(() => {
    if (!selected) return 0;
    const done = selected.steps.filter((s) => s.status === "succeeded").length;
    return Math.round((done / Math.max(selected.steps.length, 1)) * 100);
  }, [selected]);

  if (phase === "loading") {
    return (
      <main className="mx-auto flex min-h-screen max-w-6xl flex-col px-6 py-10">
        <PageHeader />
        <div className="mt-10 space-y-3">
          <div className="h-6 w-40 animate-pulse rounded bg-muted/20" />
          <div className="h-24 animate-pulse rounded-xl bg-muted/20" />
        </div>
      </main>
    );
  }

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex min-h-screen max-w-6xl flex-col px-6 py-10">
        <PageHeader />
        <div className="mt-16 flex flex-col items-center gap-3 text-center">
          <p className="text-sm text-muted-foreground">{t("loginRequired")}</p>
          <a
            href={`/${locale}/login`}
            className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground"
          >
            {tCommon("signIn")}
          </a>
        </div>
      </main>
    );
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-6xl flex-col px-6 py-10">
      <PageHeader />

      <div className="mt-8 flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold tracking-tight">{t("title")}</h1>
        <span className="rounded-full bg-primary/15 px-2.5 py-0.5 text-xs text-primary">
          {t("badge")}
        </span>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">{t("subtitle")}</p>

      {error ? (
        <p className="mt-4 rounded-lg bg-rose-500/10 p-3 text-xs text-rose-300">{error}</p>
      ) : null}

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
        <section className="rounded-xl border border-border bg-background/50 p-5">
          <h2 className="text-sm font-medium">{t("newTitle")}</h2>
          <p className="mt-1 text-xs text-muted-foreground">{t("newHint")}</p>
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            rows={5}
            placeholder={t("inputPlaceholder")}
            className="mt-3 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:border-primary/60"
          />
          <button
            type="button"
            onClick={start}
            disabled={busy || !input.trim()}
            className="mt-3 w-full rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground disabled:opacity-50"
          >
            {busy ? t("starting") : t("start")}
          </button>
          <p className="mt-2 text-[11px] text-muted-foreground">{t("runtimeHint")}</p>

          <h3 className="mt-6 text-sm font-medium">{t("listTitle")}</h3>
          <ul className="mt-3 space-y-2">
            {items.length === 0 ? (
              <li className="rounded-lg border border-dashed border-border p-3 text-xs text-muted-foreground">
                {t("empty")}
              </li>
            ) : (
              items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => openDetail(item.id)}
                    className={`w-full rounded-lg border px-3 py-2 text-left transition-colors ${
                      selectedId === item.id
                        ? "border-primary/50 bg-primary/5"
                        : "border-border hover:border-primary/30"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-xs font-medium">{item.name}</span>
                      <span
                        className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] ${STATUS_STYLE[item.status]}`}
                      >
                        {t(`status.${item.status}` as never)}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center justify-between text-[11px] text-muted-foreground">
                      <span>{formatDateTime(item.created_at, locale)}</span>
                      <span>{t("tokensShort", { tokens: item.total_tokens })}</span>
                    </div>
                  </button>
                </li>
              ))
            )}
          </ul>
        </section>

        <section className="rounded-xl border border-border bg-background/50 p-5">
          {!selected ? (
            <p className="text-xs text-muted-foreground">{t("selectHint")}</p>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-medium">{selected.name}</h2>
                  <p className="mt-0.5 text-[11px] text-muted-foreground">
                    {t("stepCount", { count: selected.steps.length })} ·{" "}
                    {t("tokenTotal", { tokens: selected.total_tokens })}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className={`rounded-full px-2 py-0.5 text-[10px] ${STATUS_STYLE[selected.status]}`}>
                    {t(`status.${selected.status}` as never)}
                  </span>
                  {isActive(selected.status) ? (
                    <button
                      type="button"
                      onClick={cancel}
                      disabled={busy}
                      className="rounded-lg border border-border px-3 py-1 text-[11px] text-muted-foreground hover:text-foreground disabled:opacity-50"
                    >
                      {busy ? t("cancelling") : t("cancel")}
                    </button>
                  ) : null}
                </div>
              </div>

              <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-muted/20">
                <div className="h-full bg-primary transition-all" style={{ width: `${progress}%` }} />
              </div>

              {selected.error_message ? (
                <p className="mt-3 rounded-lg bg-rose-500/10 p-3 text-xs text-rose-300">
                  {selected.error_code}: {selected.error_message}
                </p>
              ) : null}

              <ol className="mt-4 space-y-2">
                {selected.steps.map((step) => (
                  <li
                    key={step.id}
                    className={`rounded-lg border p-3 ${STEP_STYLE[step.status] ?? "border-border"}`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-medium">
                        {step.seq}. {step.agent_name} · {tAgents(`role.${step.role}` as never)}
                      </span>
                      <span className="text-[10px]">
                        {t(`status.${step.status}` as never)}
                        {step.attempts > 1 ? ` · ${t("attempts", { count: step.attempts })}` : ""}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-3 text-[10px] text-muted-foreground">
                      <span>v{step.agent_version}</span>
                      <span>{step.model}</span>
                      <span>{t("tokenTotal", { tokens: step.total_tokens })}</span>
                      <span>{formatDuration(step.latency_ms)}</span>
                    </div>
                    {step.error_message ? (
                      <p className="mt-1 text-[11px] text-rose-300">{step.error_message}</p>
                    ) : null}
                    {step.output?.text ? (
                      <details className="mt-1">
                        <summary className="cursor-pointer text-[11px] text-muted-foreground">
                          {t("showOutput")}
                        </summary>
                        <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap rounded bg-muted/10 p-2 text-[11px]">
                          {step.output.text}
                        </pre>
                      </details>
                    ) : null}
                  </li>
                ))}
              </ol>

              {selected.output?.text ? (
                <div className="mt-4">
                  <h3 className="text-xs font-medium">{t("finalOutput")}</h3>
                  <pre className="mt-1 max-h-56 overflow-auto whitespace-pre-wrap rounded-lg border border-border bg-muted/10 p-3 text-[11px]">
                    {selected.output.text}
                  </pre>
                </div>
              ) : null}
            </>
          )}
        </section>
      </div>
    </main>
  );
}
