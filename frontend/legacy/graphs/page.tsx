"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useTranslations } from "next-intl";

import { Link, useRouter } from "@/lib/navigation";
import { apiRequest, ApiError } from "@/lib/api";
import { formatDateTime } from "@/lib/projects";
import { readSession } from "@/lib/session";
import {
  GRAPH_STATUSES,
  type Graph,
  type GraphList,
  type GraphStatus,
  formatDuration,
  isActive,
  outputText,
} from "@/lib/graphs";

type Phase = "loading" | "anonymous" | "ready" | "error";

const POLL_MS = 4000;

const STATUS_STYLES: Record<GraphStatus, string> = {
  pending: "bg-muted text-muted-foreground",
  running: "bg-blue-500/15 text-blue-700",
  paused: "bg-amber-500/15 text-amber-700",
  succeeded: "bg-emerald-500/15 text-emerald-700",
  failed: "bg-rose-500/15 text-rose-700",
  cancelled: "bg-muted text-muted-foreground",
};

function StatusBadge({ status }: { status: GraphStatus }) {
  const t = useTranslations("graphs");
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[status]}`}
    >
      {t(`status.${status}` as never) || status}
    </span>
  );
}

export default function GraphsPage() {
  const t = useTranslations("graphs");
  const tCommon = useTranslations("common");
  const tErrors = useTranslations("errors");
  const router = useRouter();

  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState<string | null>(null);
  const [items, setItems] = useState<Graph[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<Graph | null>(null);
  const [input, setInput] = useState("");
  const [parallelism, setParallelism] = useState(2);
  const [timeoutSeconds, setTimeoutSeconds] = useState(300);
  const [starting, setStarting] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const describeError = useCallback(
    (err: unknown): string => {
      if (err instanceof ApiError) {
        if (err.code === "GRAPH_ROLE_MISSING") {
          const missing = (err.details?.missing as string[] | undefined) ?? [];
          return t("missingRoles", { roles: missing.join(", ") });
        }
        return tErrors.has(err.code as never) ? tErrors(err.code as never) : err.message;
      }
      return err instanceof Error ? err.message : String(err);
    },
    [t, tErrors],
  );

  const load = useCallback(async () => {
    const session = readSession();
    if (!session) {
      setPhase("anonymous");
      return;
    }
    try {
      const list = await apiRequest<GraphList>("/graphs?limit=20", {}, { auth: true });
      setItems(list.items);
      setSelectedId((current) => {
        if (current && list.items.some((item) => item.id === current)) return current;
        return list.items[0]?.id ?? null;
      });
      setPhase("ready");
    } catch (err) {
      setError(describeError(err));
      setPhase("error");
    }
  }, [describeError]);

  const loadOne = useCallback(
    async (id: string) => {
      try {
        const graph = await apiRequest<Graph>(`/graphs/${id}`, {}, { auth: true });
        setSelected(graph);
      } catch (err) {
        setError(describeError(err));
      }
    },
    [describeError],
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!selectedId) {
      setSelected(null);
      return;
    }
    void loadOne(selectedId);
  }, [selectedId, loadOne]);

  const polling = useMemo(() => {
    const activeInList = items.some((item) => isActive(item.status));
    const activeSelected = selected ? isActive(selected.status) : false;
    return activeInList || activeSelected;
  }, [items, selected]);

  useEffect(() => {
    if (phase !== "ready" || !polling) return;
    const timer = window.setTimeout(() => {
      void load();
      if (selectedId) void loadOne(selectedId);
    }, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [phase, polling, selectedId, load, loadOne]);

  async function start() {
    if (!input.trim() || starting) return;
    setStarting(true);
    setNotice(null);
    setError(null);
    try {
      const graph = await apiRequest<Graph>( "/graphs/from-template",
        {
          method: "POST",
          body: JSON.stringify({
            input: input.trim(),
            max_parallelism: parallelism,
            step_timeout_seconds: timeoutSeconds,
            max_attempts: 2,
          }),
        },
        { auth: true },
      );
      setInput("");
      setSelectedId(graph.id);
      setSelected(graph);
      setNotice(t("started"));
      await load();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setStarting(false);
    }
  }

  async function act(action: "pause" | "resume" | "cancel", nodeId?: string) {
    if (!selected) return;
    const key = nodeId ? `retry:${nodeId}` : action;
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      const path = nodeId
        ? `/graphs/${selected.id}/nodes/${nodeId}/retry`
        : `/graphs/${selected.id}/${action}`;
      await apiRequest(path, { method: "POST" }, { auth: true });
      await loadOne(selected.id);
      await load();
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(null);
    }
  }

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-6 py-8 lg:px-8">
        <section className="card">
          <h1 className="text-2xl font-semibold">{t("title")}</h1>
          <p className="mt-2 text-sm text-muted-foreground">{t("loginRequired")}</p>
          <Link
            href="/login"
            className="btn btn-primary mt-4"
          >
            {tCommon("signIn")}
          </Link>
        </section>
      </main>
    );
  }

  const doneCount = selected ? selected.nodes.filter((node) => node.status === "succeeded").length : 0;
  const progress = selected && selected.nodes.length ? Math.round((doneCount / selected.nodes.length) * 100) : 0;

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-6 py-8 lg:px-8">

      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{t("title")}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{t("subtitle")}</p>
        </div>
        <button type="button" onClick={() => router.refresh()} className="btn btn-secondary btn-sm">
          {t("refresh")}
        </button>
      </header>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
          {notice}
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-5">
        <section className="flex flex-col gap-4 lg:col-span-2">
          <div className="card">
            <h2 className="text-base font-semibold">{t("newTitle")}</h2>
            <p className="mt-1 text-sm text-muted-foreground">{t("newHint")}</p>
            <textarea
              value={input}
              onChange={(event) => setInput(event.target.value)}
              rows={6}
              placeholder={t("inputPlaceholder")}
              className="input mt-3 h-auto py-2"
            />
            <div className="mt-3 grid grid-cols-2 gap-3">
              <label className="block">
                <span className="label">{t("parallelism")}</span>
                <input
                  type="number"
                  min={1}
                  max={8}
                  value={parallelism}
                  onChange={(event) => setParallelism(Number(event.target.value) || 1)}
                  className="input"
                />
              </label>
              <label className="block">
                <span className="label">{t("stepTimeout")}</span>
                <input
                  type="number"
                  min={30}
                  max={3600}
                  value={timeoutSeconds}
                  onChange={(event) => setTimeoutSeconds(Number(event.target.value) || 300)}
                  className="input"
                />
              </label>
            </div>
            <button
              type="button"
              onClick={() => void start()}
              disabled={starting || !input.trim()}
              className="btn btn-primary mt-4 w-full"
            >
              {starting ? t("starting") : t("start")}
            </button>
            <p className="mt-2 text-sm text-muted-foreground">{t("runtimeHint")}</p>
          </div>

          <div className="card">
            <h2 className="text-base font-semibold">{t("listTitle")}</h2>
            {phase === "loading" && (
              <div className="mt-3 space-y-2">
                {[0, 1, 2].map((key) => (
                  <div key={key} className="h-10 animate-pulse rounded-lg bg-muted" />
                ))}
              </div>
            )}
            {phase === "ready" && items.length === 0 && (
              <p className="mt-3 text-sm text-muted-foreground">{t("empty")}</p>
            )}
            <ul className="mt-3 space-y-2">
              {items.map((graph) => (
                <li key={graph.id}>
                  <button
                    type="button"
                    onClick={() => setSelectedId(graph.id)}
                    className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                      graph.id === selectedId
                        ? "border-primary/40 bg-primary/5"
                        : "border-border bg-card hover:border-primary/30"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-sm">{graph.name}</span>
                      <StatusBadge status={graph.status} />
                    </div>
                    <div className="mt-1 flex items-center justify-between text-xs text-muted-foreground">
                      <span>{formatDateTime(graph.created_at, "zh-CN")}</span>
                      <span>
                        {t("listMeta", { nodes: graph.nodes.length, tokens: graph.total_tokens })}
                      </span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="flex flex-col gap-4 lg:col-span-3">
          {!selected && (
            <div className="rounded-xl border border-dashed border-border p-6 text-sm text-muted-foreground">
              {t("selectHint")}
            </div>
          )}

          {selected && (
            <>
              <div className="card">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <h2 className="text-base font-semibold">{selected.name}</h2>
                    <StatusBadge status={selected.status} />
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {isActive(selected.status) && selected.status !== "paused" && (
                      <button
                        type="button"
                        onClick={() => void act("pause")}
                        disabled={busy !== null}
                        className="btn btn-secondary btn-sm"
                      >
                        {t("pause")}
                      </button>
                    )}
                    {selected.status === "paused" && (
                      <button
                        type="button"
                        onClick={() => void act("resume")}
                        disabled={busy !== null}
                        className="rounded-lg border border-emerald-200 px-3 py-1.5 text-xs text-emerald-700 disabled:opacity-50"
                      >
                        {t("resume")}
                      </button>
                    )}
                    {isActive(selected.status) && (
                      <button
                        type="button"
                        onClick={() => void act("cancel")}
                        disabled={busy !== null}
                        className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs text-rose-700 disabled:opacity-50"
                      >
                        {t("cancel")}
                      </button>
                    )}
                  </div>
                </div>

                <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                  <div
                    className="h-full rounded-full bg-emerald-500/70 transition-all"
                    style={{ width: `${progress}%` }}
                  />
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                  <span>
                    {doneCount}/{selected.nodes.length} {t("nodeCount")}
                  </span>
                  <span>
                    {t("tokenTotal", { tokens: selected.total_tokens })}
                  </span>
                  <span>
                    {t("parallelLimit")}: {selected.max_parallelism}
                  </span>
                  <span>
                    {t("nodeTimeout")}: {selected.step_timeout_seconds}s
                  </span>
                </div>

                {selected.error_message && (
                  <div className="mt-3 rounded-lg bg-rose-50 p-3 text-xs text-rose-700">
                    {selected.error_code ? `${selected.error_code}: ` : ""}
                    {selected.error_message}
                  </div>
                )}
              </div>

              <div className="card">
                <h3 className="text-sm font-semibold">{t("timeline")}</h3>
                <ol className="mt-3 space-y-2">
                  {selected.nodes.map((node) => (
                    <li key={node.id} className="rounded-lg border border-border px-3 py-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-muted-foreground">
                            {node.node_key}
                          </span>
                          <span className="text-sm">{node.agent_name}</span>
                          <span className="text-xs text-muted-foreground">{node.role}</span>
                        </div>
                        <div className="flex items-center gap-2">
                          {node.attempts > 1 && (
                            <span className="text-xs text-amber-700">
                              {t("attempts")} {node.attempts}
                            </span>
                          )}
                          <StatusBadge status={node.status as GraphStatus} />
                        </div>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
                        <span>v{node.agent_version}</span>
                        <span>{node.model}</span>
                        <span>{node.total_tokens} tokens</span>
                        <span>{formatDuration(node.latency_ms)}</span>
                        {node.depends_on.length > 0 && (
                          <span>
                            {t("dependsOn")}: {node.depends_on.join(", ")}
                          </span>
                        )}
                      </div>
                      {node.status === "failed" && (
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <span className="text-xs text-rose-700">
                            {node.error_code}: {node.error_message}
                          </span>
                          <button
                            type="button"
                            onClick={() => void act("cancel", node.id)}
                            disabled={busy !== null}
                            className="rounded border border-border px-2 py-0.5 text-xs text-muted-foreground disabled:opacity-50"
                          >
                            {busy === `retry:${node.id}` ? t("retrying") : t("retryNode")}
                          </button>
                        </div>
                      )}
                      {node.output !== null && node.output !== undefined && (
                        <details className="mt-2">
                          <summary className="cursor-pointer text-xs text-muted-foreground">
                            {t("showOutput")}
                          </summary>
                          <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-muted p-2 text-sm leading-relaxed text-foreground/80">
                            {outputText(node.output)}
                          </pre>
                        </details>
                      )}
                    </li>
                  ))}
                </ol>
              </div>

              {selected.output !== null && selected.output !== undefined && (
                <div className="card">
                  <h3 className="text-sm font-semibold">{t("finalOutput")}</h3>
                  <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-muted p-3 text-sm leading-relaxed text-foreground/80">
                    {outputText(selected.output)}
                  </pre>
                </div>
              )}
            </>
          )}
        </section>
      </div>

    </main>
  );
}
