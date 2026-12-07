"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import {
  PROVIDER_KINDS,
  formatTokens,
  formatUsd,
  type Provider,
  type ProviderList,
  type ProviderTest,
  type UsageEventList,
  type UsageSummary,
} from "@/lib/models";
import { Link } from "@/lib/navigation";
import { readSession } from "@/lib/session";

type Phase = "loading" | "anonymous" | "ready" | "error";

interface FormState {
  name: string;
  base_url: string;
  resolve_ips: string;
  api_key: string;
  model: string;
  input_price: string;
  output_price: string;
}

const EMPTY_FORM: FormState = {
  name: "",
  base_url: "",
  resolve_ips: "",
  api_key: "",
  model: "",
  input_price: "",
  output_price: "",
};

export default function ProvidersPage() {
  const t = useTranslations("models");
  const tErrors = useTranslations("errors");

  const [phase, setPhase] = useState<Phase>("loading");
  const [providers, setProviders] = useState<Provider[]>([]);
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [events, setEvents] = useState<UsageEventList | null>(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [tests, setTests] = useState<Record<string, ProviderTest | "running">>({});
  const [notice, setNotice] = useState("");

  const describe = useCallback(
    (err: unknown): string => {
      if (err instanceof ApiError) {
        return tErrors.has(err.code) ? tErrors(err.code) : tErrors("UNKNOWN");
      }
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
    setError("");
    try {
      const [list, summary, recent] = await Promise.all([
        apiRequest<ProviderList>("/providers", {}, { auth: true }),
        apiRequest<UsageSummary>("/providers/usage?since_hours=24", {}, { auth: true }),
        apiRequest<UsageEventList>(
          "/providers/usage/events?since_hours=24&limit=8",
          {},
          { auth: true },
        ),
      ]);
      setProviders(list.items);
      setUsage(summary);
      setEvents(recent);
      setPhase("ready");
    } catch (err) {
      setError(describe(err));
      setPhase("error");
    }
  }, [describe]);

  useEffect(() => {
    void load();
  }, [load]);

  const submit = async () => {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      await apiRequest<Provider>(
        "/providers",
        {
          method: "POST",
          body: JSON.stringify({
            name: form.name.trim(),
            kind: PROVIDER_KINDS[0],
            base_url: form.base_url.trim(),
            resolve_ips: form.resolve_ips.trim() || null,
            api_key: form.api_key.trim(),
            models: form.model.trim()
              ? [
                  {
                    id: form.model.trim(),
                    display_name: form.model.trim(),
                    input_usd_per_1m: Number(form.input_price) || 0,
                    output_usd_per_1m: Number(form.output_price) || 0,
                  },
                ]
              : [],
          }),
        },
        { auth: true },
      );
      setForm(EMPTY_FORM);
      setNotice(t("created"));
      await load();
    } catch (err) {
      setError(describe(err));
    } finally {
      setSaving(false);
    }
  };

  const runTest = async (provider: Provider) => {
    setTests((prev) => ({ ...prev, [provider.id]: "running" }));
    try {
      const result = await apiRequest<ProviderTest>(
        `/providers/${provider.id}/test`,
        {
          method: "POST",
          body: JSON.stringify({ model: provider.models[0]?.id ?? undefined }),
        },
        { auth: true },
      );
      setTests((prev) => ({ ...prev, [provider.id]: result }));
    } catch (err) {
      setTests((prev) => ({
        ...prev,
        [provider.id]: {
          ok: false,
          latency_ms: 0,
          upstream_status: null,
          models: [],
          reply: null,
          message: describe(err),
        },
      }));
    }
  };

  const remove = async (provider: Provider) => {
    if (!window.confirm(t("confirmDelete", { name: provider.name }))) return;
    try {
      await apiRequest(`/providers/${provider.id}`, { method: "DELETE" }, { auth: true });
      await load();
    } catch (err) {
      setError(describe(err));
    }
  };

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex min-h-screen max-w-6xl flex-col px-6 py-10">
        <PageHeader />
        <section className="mt-24 text-center">
          <p className="text-sm text-muted-foreground">{t("loginRequired")}</p>
          <Link
            href="/login"
            className="mt-4 inline-block rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground"
          >
            {t("goLogin")}
          </Link>
        </section>
      </main>
    );
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-6xl flex-col px-6 py-10">
      <PageHeader />

      <section className="mt-10 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] uppercase tracking-widest text-primary">{t("badge")}</p>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight">{t("title")}</h2>
          <p className="mt-1 max-w-2xl text-xs leading-relaxed text-muted-foreground">
            {t("subtitle")}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="rounded-lg border border-border px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
        >
          {t("refresh")}
        </button>
      </section>

      {error && (
        <p className="mt-4 rounded-lg bg-rose-500/10 p-3 text-xs text-rose-300">{error}</p>
      )}
      {notice && (
        <p className="mt-4 rounded-lg bg-emerald-500/10 p-3 text-xs text-emerald-300">
          {notice}
        </p>
      )}

      {usage && (
        <section className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <Metric label={t("metricRequests")} value={String(usage.total_requests)} />
          <Metric label={t("metricTokens")} value={formatTokens(usage.total_tokens)} />
          <Metric label={t("metricPrompt")} value={formatTokens(usage.prompt_tokens)} />
          <Metric label={t("metricCompletion")} value={formatTokens(usage.completion_tokens)} />
          <Metric label={t("metricCost")} value={formatUsd(usage.cost_usd)} />
        </section>
      )}

      {events && events.items.length > 0 && (
        <section className="mt-6 rounded-xl border border-border bg-background/50 p-5">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium">{t("eventsTitle")}</h3>
            <span className="text-[11px] text-muted-foreground">{t("eventsHint")}</span>
          </div>
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-[11px]">
              <thead className="text-muted-foreground">
                <tr>
                  <th className="px-2 py-1 font-normal">{t("eventTime")}</th>
                  <th className="px-2 py-1 font-normal">{t("eventModel")}</th>
                  <th className="px-2 py-1 font-normal">{t("eventAgent")}</th>
                  <th className="px-2 py-1 text-right font-normal">{t("eventTokens")}</th>
                  <th className="px-2 py-1 text-right font-normal">{t("eventLatency")}</th>
                  <th className="px-2 py-1 text-right font-normal">{t("eventCost")}</th>
                  <th className="px-2 py-1 font-normal">{t("eventStatus")}</th>
                </tr>
              </thead>
              <tbody>
                {events.items.map((event) => (
                  <tr key={event.id} className="border-t border-border/60">
                    <td className="px-2 py-1.5 text-muted-foreground">
                      {new Date(event.created_at).toLocaleTimeString()}
                    </td>
                    <td className="px-2 py-1.5 font-mono">{event.model}</td>
                    <td className="px-2 py-1.5 text-muted-foreground">
                      {event.agent_name ?? "—"}
                    </td>
                    <td className="px-2 py-1.5 text-right">{formatTokens(event.total_tokens)}</td>
                    <td className="px-2 py-1.5 text-right">{event.latency_ms} ms</td>
                    <td className="px-2 py-1.5 text-right">{formatUsd(event.cost_usd)}</td>
                    <td
                      className={
                        event.status === "ok"
                          ? "px-2 py-1.5 text-emerald-300"
                          : "px-2 py-1.5 text-rose-300"
                      }
                    >
                      {event.status === "ok" ? "ok" : (event.error_code ?? "error")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {phase === "loading" && (
        <div className="mt-6 grid gap-4 lg:grid-cols-2">
          {[0, 1].map((key) => (
            <div
              key={key}
              className="h-40 animate-pulse rounded-xl border border-border bg-muted/20"
            />
          ))}
        </div>
      )}

      {phase !== "loading" && (
        <section className="mt-10">
          <h3 className="text-sm font-medium">{t("listTitle")}</h3>
          {providers.length === 0 ? (
            <div className="mt-4 rounded-xl border border-dashed border-border p-10 text-center">
              <p className="text-sm font-medium">{t("empty")}</p>
              <p className="mt-1 text-xs text-muted-foreground">{t("emptyHint")}</p>
            </div>
          ) : (
            <div className="mt-4 grid gap-4 lg:grid-cols-2">
              {providers.map((provider) => {
                const test = tests[provider.id];
                return (
                  <article
                    key={provider.id}
                    className="rounded-xl border border-border bg-background/50 p-5"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <h4 className="font-medium">{provider.name}</h4>
                        <p className="mt-1 break-all font-mono text-[11px] text-muted-foreground">
                          {provider.base_url}
                        </p>
                        {provider.resolve_ips ? (
                          <p className="mt-1 font-mono text-[11px] text-amber-300/80">
                            {t("pinnedIps", { ips: provider.resolve_ips })}
                          </p>
                        ) : null}
                      </div>
                      <span
                        className={
                          provider.enabled
                            ? "shrink-0 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300"
                            : "shrink-0 rounded-full border border-border px-2 py-0.5 text-[11px] text-muted-foreground"
                        }
                      >
                        {provider.enabled ? t("enabled") : t("disabled")}
                      </span>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                      <code className="rounded bg-muted/30 px-2 py-0.5 font-mono">
                        {t("keyMasked", { last4: provider.api_key_last4 })}
                      </code>
                      {provider.models.map((model) => (
                        <code
                          key={model.id}
                          className="rounded bg-muted/30 px-2 py-0.5 font-mono text-foreground"
                        >
                          {model.id}
                          {model.input_usd_per_1m || model.output_usd_per_1m
                            ? ` · ${formatUsd(model.input_usd_per_1m ?? 0)}/${formatUsd(
                                model.output_usd_per_1m ?? 0,
                              )}`
                            : ""}
                        </code>
                      ))}
                      {provider.models.length === 0 && <span>{t("noModels")}</span>}
                    </div>

                    <div className="mt-4 flex items-center gap-2">
                      <button
                        type="button"
                        className="rounded-lg border border-border px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground disabled:opacity-50"
                        disabled={test === "running"}
                        onClick={() => void runTest(provider)}
                      >
                        {test === "running" ? t("testing") : t("test")}
                      </button>
                      <button
                        type="button"
                        className="rounded-lg border border-transparent px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:text-rose-300"
                        onClick={() => void remove(provider)}
                      >
                        {t("delete")}
                      </button>
                    </div>

                    {test && test !== "running" && (
                      <p
                        className={
                          test.ok
                            ? "mt-3 rounded-lg bg-emerald-500/10 p-2 text-[11px] text-emerald-300"
                            : "mt-3 rounded-lg bg-rose-500/10 p-2 text-[11px] text-rose-300"
                        }
                      >
                        {test.ok
                          ? t("testOk", { ms: test.latency_ms, reply: test.reply ?? "—" })
                          : t("testFailed", { message: test.message })}
                      </p>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}

      <section className="mt-10 rounded-xl border border-border bg-background/50 p-5">
        <div>
          <h3 className="text-sm font-medium">{t("addTitle")}</h3>
          <p className="mt-1 text-xs text-muted-foreground">{t("addHint")}</p>
        </div>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <Field
            label={t("fieldName")}
            value={form.name}
            placeholder={t("fieldNamePlaceholder")}
            onChange={(value) => setForm({ ...form, name: value })}
          />
          <Field
            label={t("fieldBaseUrl")}
            value={form.base_url}
            placeholder="https://api.example.com/v1"
            onChange={(value) => setForm({ ...form, base_url: value })}
          />
          <Field
            label={t("fieldResolveIps")}
            value={form.resolve_ips}
            placeholder="172.80.127.126"
            onChange={(value) => setForm({ ...form, resolve_ips: value })}
          />
          <Field
            label={t("fieldApiKey")}
            value={form.api_key}
            placeholder="sk-..."
            type="password"
            onChange={(value) => setForm({ ...form, api_key: value })}
          />
          <Field
            label={t("fieldModel")}
            value={form.model}
            placeholder="gpt-4o-mini"
            onChange={(value) => setForm({ ...form, model: value })}
          />
          <Field
            label={t("fieldInputPrice")}
            value={form.input_price}
            placeholder="0"
            onChange={(value) => setForm({ ...form, input_price: value })}
          />
          <Field
            label={t("fieldOutputPrice")}
            value={form.output_price}
            placeholder="0"
            onChange={(value) => setForm({ ...form, output_price: value })}
          />
        </div>
        <p className="mt-2 text-xs text-muted-foreground">{t("fieldResolveIpsHint")}</p>
        <p className="mt-1 text-xs text-muted-foreground">{t("fieldPriceHint")}</p>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button
            type="button"
            className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-40"
            disabled={saving || !form.name || !form.base_url || !form.api_key}
            onClick={() => void submit()}
          >
            {saving ? t("saving") : t("save")}
          </button>
          <p className="text-[11px] text-muted-foreground">{t("keyNotice")}</p>
        </div>
      </section>
    </main>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-border bg-background/50 p-4">
      <p className="text-[11px] text-muted-foreground">{label}</p>
      <p className="mt-1 text-xl font-semibold tracking-tight">{value}</p>
    </div>
  );
}

function Field(props: {
  label: string;
  value: string;
  placeholder: string;
  type?: "text" | "password";
  onChange: (value: string) => void;
}) {
  return (
    <label className="block text-xs">
      <span className="text-muted-foreground">{props.label}</span>
      <input
        className="mt-1 w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none transition-colors focus:border-primary/60"
        type={props.type ?? "text"}
        value={props.value}
        placeholder={props.placeholder}
        onChange={(event) => props.onChange(event.target.value)}
      />
    </label>
  );
}
