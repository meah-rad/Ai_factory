"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { Link } from "@/lib/navigation";
import { formatDateTime, type Project } from "@/lib/projects";
import { readSession } from "@/lib/session";
import {
  envToLines,
  isActiveDeploy,
  linesToEnv,
  type DeployPlan,
  type DeployStatus,
  type DeployTarget,
  type Deployment,
  type DeploymentList,
} from "@/lib/deploy";

type Phase = "loading" | "anonymous" | "ready" | "error";

const cardClass = "rounded-xl border border-border bg-white/[0.02] p-4";
const inputClass =
  "w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none focus:border-foreground/40";
const labelClass = "text-xs font-medium text-muted-foreground";

function statusTone(status: DeployStatus): string {
  if (status === "deployed") return "text-emerald-300 border-emerald-400/40 bg-emerald-400/10";
  if (status === "failed") return "text-rose-300 border-rose-400/40 bg-rose-400/10";
  if (status === "stopped") return "text-muted-foreground border-border";
  return "text-sky-300 border-sky-400/40 bg-sky-400/10";
}

export default function ProjectDeployPage() {
  const t = useTranslations("deploy");
  const tProjects = useTranslations("projects");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<Phase>("loading");
  const [project, setProject] = useState<Project | null>(null);
  const [plan, setPlan] = useState<DeployPlan | null>(null);
  const [deployments, setDeployments] = useState<Deployment[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [host, setHost] = useState("");
  const [envText, setEnvText] = useState("");
  const [imageRef, setImageRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [stopping, setStopping] = useState<string | null>(null);
  const [rollingBack, setRollingBack] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const describe = useCallback(
    (err: unknown): string => {
      if (err instanceof ApiError) {
        return tErrors.has(err.code) ? tErrors(err.code) : tErrors("UNKNOWN");
      }
      return tErrors("NETWORK_ERROR");
    },
    [tErrors],
  );

  const load = useCallback(
    async (quiet = false) => {
      if (!readSession()) {
        setPhase("anonymous");
        return;
      }
      if (!quiet) setPhase("loading");
      try {
        const [projectData, planData, listData] = await Promise.all([
          apiRequest<Project>(`/projects/${projectId}`),
          apiRequest<DeployPlan>(`/projects/${projectId}/deployment-plan`),
          apiRequest<DeploymentList>(`/projects/${projectId}/deployments?limit=30`),
        ]);
        setProject(projectData);
        setPlan(planData);
        setDeployments(listData.items);
        setHost((current) =>
          current || planData.target?.app_host || `${projectData.slug}.${planData.base_domain}`,
        );
        setEnvText((current) => current || envToLines(planData.target?.env ?? {}));
        setImageRef((current) => current || planData.target?.image_ref || planData.images[0] || "");
        setPhase("ready");
        setError("");
      } catch (err) {
        setError(describe(err));
        setPhase("error");
      }
    },
    [describe, projectId],
  );

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const hasActive = deployments.some((item) => isActiveDeploy(item.status));
    if (!hasActive) return;
    timer.current = setTimeout(() => void load(true), 1500);
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [deployments, load]);

  const selected = useMemo(
    () => deployments.find((item) => item.id === selectedId) ?? deployments[0] ?? null,
    [deployments, selectedId],
  );
  const rolledBackSource = selected?.rolled_back_from
    ? deployments.find((item) => item.id === selected.rolled_back_from) ?? null
    : null;
  const revisionById = useMemo(
    () => new Map(deployments.map((item) => [item.id, item.revision])),
    [deployments],
  );

  const target = plan?.target ?? null;
  const targetPort = target?.port ?? null;
  const liveDeploymentId = target?.last_deployment_id ?? null;

  // 当前运行版本不能「回滚到自己」；排队中的版本也没有可回滚的镜像。
  function canRollback(item: Deployment): boolean {
    if (item.status === "pending" || item.status === "deploying") return false;
    return item.id !== liveDeploymentId;
  }

  async function saveTarget() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiRequest<DeployTarget>(`/projects/${projectId}/deploy-target`, {
        method: "PUT",
        body: JSON.stringify({
          kind: "traefik",
          app_host: host.trim(),
          env: linesToEnv(envText),
          image_ref: imageRef || null,
          enabled: true,
        }),
      });
      setNotice(t("saved"));
      await load(true);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function deploy() {
    if (!plan?.images.length && !imageRef) {
      setError(t("noImage"));
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const created = await apiRequest<Deployment>(`/projects/${projectId}/deployments`, {
        method: "POST",
        body: JSON.stringify({ image_ref: imageRef || plan?.images[0] || null }),
      });
      setSelectedId(created.id);
      setNotice(t("queued"));
      await load(true);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function toggle(item: Deployment) {
    setStopping(item.id);
    setError("");
    try {
      const action = item.status === "deployed" ? "stop" : "start";
      const updated = await apiRequest<Deployment>(`/deployments/${item.id}/${action}`, {
        method: "POST",
      });
      setDeployments((current) =>
        current.map((row) => (row.id === updated.id ? updated : row)),
      );
      setSelectedId(updated.id);
    } catch (err) {
      setError(describe(err));
    } finally {
      setStopping(null);
    }
  }

  async function rollback(item: Deployment) {
    setRollingBack(item.id);
    setError("");
    setNotice("");
    try {
      // 回滚不是「切换状态」，而是用旧镜像新建一次部署，因此会得到新的 revision。
      const created = await apiRequest<Deployment>(`/deployments/${item.id}/rollback`, {
        method: "POST",
      });
      setSelectedId(created.id);
      setNotice(t("rollbackQueued"));
      await load(true);
    } catch (err) {
      setError(describe(err));
    } finally {
      setRollingBack(null);
    }
  }

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex min-h-screen max-w-4xl flex-col gap-6 px-6 py-10">
        <PageHeader />
        <p className="text-sm text-muted-foreground">{t("loginRequired")}</p>
        <Link className="text-sm underline" href="/login">
          {tProjects("loginNow")}
        </Link>
      </main>
    );
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-6xl flex-col gap-6 px-6 py-10">
      <PageHeader />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-semibold">{t("title")}</h1>
            <span className="rounded-full border border-border px-2 py-0.5 text-[11px] uppercase tracking-wide text-muted-foreground">
              {t("badge")}
            </span>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {project ? `${project.name} · ${project.slug}` : t("subtitle")}
          </p>
        </div>
        <Link className="text-sm text-muted-foreground underline" href={`/projects/${projectId}`}>
          {tProjects("backToDetail")}
        </Link>
      </div>

      {error ? (
        <div className="rounded-lg border border-rose-400/40 bg-rose-400/10 px-3 py-2 text-sm text-rose-200">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-3 py-2 text-sm text-emerald-200">
          {notice}
        </div>
      ) : null}

      {phase === "loading" ? <p className="text-sm text-muted-foreground">{t("loading")}</p> : null}

      {phase !== "loading" ? (
        <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
          <section className={cardClass}>
            <h2 className="text-sm font-semibold">{t("targetTitle")}</h2>
            <p className="mt-1 text-xs text-muted-foreground">{t("targetHint")}</p>
            <div className="mt-4 space-y-3">
              <label className="block space-y-1">
                <span className={labelClass}>{t("hostLabel")}</span>
                <input
                  className={inputClass}
                  value={host}
                  onChange={(event) => setHost(event.target.value)}
                  placeholder={`demo.${plan?.base_domain ?? "apps.localhost"}`}
                />
              </label>
              <label className="block space-y-1">
                <span className={labelClass}>{t("envLabel")}</span>
                <textarea
                  className={`${inputClass} h-24 font-mono`}
                  value={envText}
                  onChange={(event) => setEnvText(event.target.value)}
                  placeholder={"DATABASE_URL=postgres://…\nFEATURE_FLAG=on"}
                  spellCheck={false}
                />
                <span className="text-[11px] text-muted-foreground">{t("envHint")}</span>
              </label>
              <div className="flex items-center justify-between text-xs text-muted-foreground">
                <span>
                  {t("portLabel")}: {targetPort ?? "—"}
                </span>
                <button
                  className="rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5 disabled:opacity-50"
                  onClick={() => void saveTarget()}
                  disabled={busy}
                  type="button"
                >
                  {busy ? t("saving") : target ? t("update") : t("save")}
                </button>
              </div>
            </div>
          </section>

          <section className={cardClass}>
            <h2 className="text-sm font-semibold">{t("deployTitle")}</h2>
            <p className="mt-1 text-xs text-muted-foreground">{t("deployHint")}</p>
            <div className="mt-4 space-y-3">
              <label className="block space-y-1">
                <span className={labelClass}>{t("imageLabel")}</span>
                <select
                  className={inputClass}
                  value={imageRef}
                  onChange={(event) => setImageRef(event.target.value)}
                >
                  {plan?.images.length ? null : <option value="">{t("noImage")}</option>}
                  {plan?.images.map((tag) => (
                    <option key={tag} value={tag}>
                      {tag}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="w-full rounded-lg bg-foreground px-3 py-2 text-sm font-medium text-background disabled:opacity-50"
                onClick={() => void deploy()}
                disabled={busy || !target}
                type="button"
              >
                {busy ? t("deploying") : t("deploy")}
              </button>
              <p className="text-[11px] text-muted-foreground">
                {t("targetHint")} · {t("single")}
              </p>
            </div>
          </section>
        </div>
      ) : null}

      <section className={cardClass}>
        <h2 className="text-sm font-semibold">{t("historyTitle")}</h2>
        {deployments.length === 0 ? (
          <p className="mt-2 text-xs text-muted-foreground">{t("historyEmpty")}</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {deployments.map((item) => (
              <li key={item.id}>
                <div
                  className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-xs transition ${
                    selected?.id === item.id
                      ? "border-foreground/40 bg-white/5"
                      : "border-border hover:bg-white/5"
                  }`}
                >
                  <button
                    className="min-w-0 flex-1 text-left"
                    onClick={() => setSelectedId(item.id)}
                    type="button"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">
                        v{item.revision} · {item.container_name}
                      </span>
                      <span className={`rounded-full border px-2 py-0.5 ${statusTone(item.status)}`}>
                        {t(`status_${item.status}`)}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-3 text-muted-foreground">
                      <span>{item.image_ref}</span>
                      <span>: {item.port}</span>
                      <span>{formatDateTime(item.created_at, locale)}</span>
                      {item.rolled_back_from && revisionById.has(item.rolled_back_from) ? (
                        <span>
                          {t("rolledBackFrom", {
                            revision: revisionById.get(item.rolled_back_from) ?? "?",
                          })}
                        </span>
                      ) : null}
                    </div>
                  </button>
                  {canRollback(item) ? (
                    <button
                      className="shrink-0 rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5 disabled:opacity-50"
                      onClick={() => void rollback(item)}
                      disabled={rollingBack !== null || busy}
                      type="button"
                    >
                      {rollingBack === item.id ? t("rollingBack") : t("rollback")}
                    </button>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {selected ? (
        <section className={cardClass}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">
              {t("logTitle")} · v{selected.revision}
            </h2>
            <div className="flex items-center gap-2">
              {selected.status === "deployed" ? (
                <a
                  className="rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5"
                  href={selected.url || `http://localhost:${selected.port}`}
                  target="_blank"
                  rel="noreferrer"
                >
                  {t("open")}
                </a>
              ) : null}
              {selected.status === "deployed" || selected.status === "stopped" ? (
                <button
                  className="rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5 disabled:opacity-50"
                  onClick={() => void toggle(selected)}
                  disabled={stopping === selected.id}
                  type="button"
                >
                  {selected.status === "deployed" ? t("stop") : t("start")}
                </button>
              ) : null}
            </div>
          </div>
          <div className="mt-2 flex flex-wrap gap-3 text-xs text-muted-foreground">
            <span>{selected.url || `http://localhost:${selected.port}`}</span>
            <span>{selected.image_ref}</span>
            {rolledBackSource ? (
              <span>{t("rolledBackFrom", { revision: rolledBackSource.revision })}</span>
            ) : null}
            {selected.error_code ? <span className="text-rose-300">{selected.error_code}</span> : null}
          </div>
          <pre className="mt-3 max-h-72 overflow-auto rounded-lg border border-border bg-black/40 p-3 text-[11px] leading-relaxed text-muted-foreground">
            {selected.log || t("logEmpty")}
          </pre>
        </section>
      ) : null}
    </main>
  );
}
