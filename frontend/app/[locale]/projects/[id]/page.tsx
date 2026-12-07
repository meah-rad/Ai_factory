"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";

import { PageHeader } from "@/components/PageHeader";
import { ProjectStatusBadge } from "@/components/ProjectStatusBadge";
import { ApiError, apiRequest } from "@/lib/api";
import { Link, useRouter } from "@/lib/navigation";
import { canRole, useTeamRole } from "@/lib/permissions";
import {
  TECH_STACK_KEYS,
  formatDateTime,
  type Project,
  type ProjectConfigs,
  type Requirement,
  type RequirementList,
} from "@/lib/projects";

type Tab = "overview" | "requirements" | "configs" | "danger";

interface ConfigRow {
  key: string;
  value: string;
}

function toRows(values: Record<string, unknown>): ConfigRow[] {
  return Object.entries(values).map(([key, value]) => ({
    key,
    value: typeof value === "string" ? value : JSON.stringify(value),
  }));
}

/** 配置值按 JSON 解析，解析不了就当作字符串 —— 让用户能写 `8080` 也能写 `"8080"`。 */
function parseValue(raw: string): unknown {
  const text = raw.trim();
  if (!text) return "";
  try {
    return JSON.parse(text);
  } catch {
    return raw;
  }
}

export default function ProjectDetailPage() {
  const t = useTranslations("projects");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const router = useRouter();
  const params = useParams<{ id: string }>();
  const projectId = params.id;
  const { role } = useTeamRole();
  const canWrite = canRole(role, "project:write");
  const canDeploy = canRole(role, "deploy:execute");

  const [project, setProject] = useState<Project | null>(null);
  const [requirements, setRequirements] = useState<Requirement[]>([]);
  const [configs, setConfigs] = useState<ProjectConfigs | null>(null);
  const [rows, setRows] = useState<ConfigRow[]>([]);
  const [tab, setTab] = useState<Tab>("overview");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [nameDraft, setNameDraft] = useState("");
  const [newRequirement, setNewRequirement] = useState("");
  const [deleteConfirm, setDeleteConfirm] = useState("");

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
    setError("");
    try {
      const [projectData, requirementData, configData] = await Promise.all([
        apiRequest<Project>(`/projects/${projectId}`, {}, { auth: true }),
        apiRequest<RequirementList>(
          `/projects/${projectId}/requirements`,
          {},
          { auth: true },
        ),
        apiRequest<ProjectConfigs>(
          `/projects/${projectId}/configs`,
          {},
          { auth: true },
        ),
      ]);
      setProject(projectData);
      setNameDraft(projectData.name);
      setRequirements(requirementData.items);
      setConfigs(configData);
      setRows(toRows(configData.values));
    } catch (err) {
      setError(describe(err));
    }
  }, [projectId, describe]);

  useEffect(() => {
    void load();
  }, [load]);

  async function patch(body: Record<string, unknown>, okMessage: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await apiRequest<Project>(
        `/projects/${projectId}`,
        { method: "PATCH", body: JSON.stringify(body) },
        { auth: true },
      );
      setProject(updated);
      setNameDraft(updated.name);
      setNotice(okMessage);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleAppendRequirement(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!newRequirement.trim() || busy) return;
    setBusy(true);
    setError("");
    try {
      await apiRequest<Requirement>(
        `/projects/${projectId}/requirements`,
        { method: "POST", body: JSON.stringify({ raw_text: newRequirement.trim() }) },
        { auth: true },
      );
      setNewRequirement("");
      await load();
      setNotice(t("saved"));
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveConfigs() {
    setBusy(true);
    setError("");
    try {
      const values: Record<string, unknown> = {};
      const currentKeys = new Set<string>();
      for (const row of rows) {
        const key = row.key.trim();
        if (!key) continue;
        currentKeys.add(key);
        values[key] = parseValue(row.value);
      }
      if (configs) {
        for (const key of Object.keys(configs.values)) {
          if (!currentKeys.has(key)) values[key] = null;
        }
      }
      const updated = await apiRequest<ProjectConfigs>(
        `/projects/${projectId}/configs`,
        { method: "PATCH", body: JSON.stringify({ values }) },
        { auth: true },
      );
      setConfigs(updated);
      setRows(toRows(updated.values));
      setNotice(t("saved"));
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete() {
    if (!project || deleteConfirm !== project.name || busy) return;
    setBusy(true);
    setError("");
    try {
      await apiRequest(`/projects/${projectId}`, { method: "DELETE" }, { auth: true });
      router.push("/projects");
    } catch (err) {
      setError(describe(err));
      setBusy(false);
    }
  }

  const cardClass = "rounded-xl border border-border bg-muted/10 p-5";
  const fieldClass =
    "w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none focus:border-primary/60";
  const labelClass = "mb-1 block text-xs text-muted-foreground";
  const tabClass = (active: boolean) =>
    `rounded-full border px-3 py-1 text-xs transition-colors ${
      active
        ? "border-primary/50 bg-primary/15 text-primary"
        : "border-border text-muted-foreground hover:border-primary/30 hover:text-foreground"
    }`;

  if (!project) {
    return (
      <main className="mx-auto flex min-h-screen max-w-5xl flex-col px-6 py-10">
        <PageHeader />
        <p className="mt-16 text-sm text-muted-foreground">
          {error || t("loadFailed")}
        </p>
        <Link href="/projects" className="mt-3 text-xs text-primary hover:underline">
          {t("back")}
        </Link>
      </main>
    );
  }

  const archived = project.status === "archived";

  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col px-6 py-10">
      <PageHeader />

      <div className="mt-8 flex items-center gap-2 text-xs text-muted-foreground">
        <Link href="/projects" className="hover:text-foreground">
          {t("back")}
        </Link>
      </div>

      <section className="mt-2 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-3">
            <h2 className="text-2xl font-semibold tracking-tight">{project.name}</h2>
            <ProjectStatusBadge status={project.status} />
          </div>
          <p className="mt-1 font-mono text-[11px] text-border">{project.slug}</p>
        </div>
        <span className="text-[11px] text-muted-foreground">
          {t("updated")} {formatDateTime(project.updated_at, locale)}
        </span>
      </section>

      <div className="mt-4 flex flex-wrap gap-2">
        <Link
          href={`/projects/${projectId}/workspace`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5"
        >
          {t("openWorkspace")} →
        </Link>
        {canWrite ? (
        <Link
          href={`/projects/${projectId}/develop`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-400/40 bg-emerald-400/10 px-3 py-1.5 text-xs text-emerald-300 hover:bg-emerald-400/15"
        >
          {t("openDevelop")} →
        </Link>
        ) : null}
        <Link
          href={`/projects/${projectId}/tests`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-sky-400/40 bg-sky-400/10 px-3 py-1.5 text-xs text-sky-300 hover:bg-sky-400/15"
        >
          {t("openTests")} →
        </Link>
        <Link
          href={`/projects/${projectId}/builds`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-amber-400/40 bg-amber-400/10 px-3 py-1.5 text-xs text-amber-300 hover:bg-amber-400/15"
        >
          {t("openBuilds")} →
        </Link>
        {canWrite ? (
        <Link
          href={`/projects/${projectId}/production`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-orange-400/40 bg-orange-400/10 px-3 py-1.5 text-xs text-orange-300 hover:bg-orange-400/15"
        >
          {t("openProduction")} →
        </Link>
        ) : null}
        {canDeploy ? (
        <Link
          href={`/projects/${projectId}/deploy`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-fuchsia-400/40 bg-fuchsia-400/10 px-3 py-1.5 text-xs text-fuchsia-300 hover:bg-fuchsia-400/15"
        >
          {t("openDeploy")} →
        </Link>
        ) : null}
        <Link
          href={`/projects/${projectId}/members`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5"
        >
          {t("openMembers")} →
        </Link>
        <Link
          href={`/projects/${projectId}/runtime`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/40 bg-cyan-400/10 px-3 py-1.5 text-xs text-cyan-300 hover:bg-cyan-400/15"
        >
          {t("openRuntime")} →
        </Link>
        <Link
          href={`/projects/${projectId}/usage`}
          className="inline-flex items-center gap-1.5 rounded-lg border border-violet-400/40 bg-violet-400/10 px-3 py-1.5 text-xs text-violet-300 hover:bg-violet-400/15"
        >
          {t("openUsage")} →
        </Link>
      </div>

      {notice && (
        <p className="mt-3 rounded-lg bg-emerald-400/10 p-2.5 text-xs text-emerald-300">
          {notice}
        </p>
      )}
      {error && (
        <p className="mt-3 rounded-lg bg-rose-500/10 p-2.5 text-xs text-rose-300">
          {error}
        </p>
      )}

      <nav className="mt-5 flex flex-wrap gap-2">
        <button type="button" className={tabClass(tab === "overview")} onClick={() => setTab("overview")}>
          {t("overview")}
        </button>
        <button
          type="button"
          className={tabClass(tab === "requirements")}
          onClick={() => setTab("requirements")}
        >
          {t("requirements")}
          <span className="ml-1.5 text-[10px] opacity-70">{requirements.length}</span>
        </button>
        <button type="button" className={tabClass(tab === "configs")} onClick={() => setTab("configs")}>
          {t("configs")}
        </button>
        <button
          type="button"
          className={tabClass(tab === "danger")}
          onClick={() => setTab("danger")}
        >
          {t("danger")}
        </button>
      </nav>

      {tab === "overview" && (
        <div className="mt-5 space-y-4">
          <div className={cardClass}>
            <div className="flex flex-wrap items-end gap-3">
              <div className="min-w-[240px] flex-1">
                <label className={labelClass} htmlFor="projectName">
                  {t("name")}
                </label>
                <input
                  id="projectName"
                  value={nameDraft}
                  maxLength={80}
                  disabled={archived || busy}
                  onChange={(event) => setNameDraft(event.target.value)}
                  className={fieldClass}
                />
              </div>
              <button
                type="button"
                disabled={archived || busy || !nameDraft.trim() || nameDraft === project.name}
                onClick={() => void patch({ name: nameDraft.trim() }, t("saved"))}
                className="rounded-lg border border-border px-4 py-2 text-sm text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground disabled:opacity-50"
              >
                {busy ? t("saving") : t("save")}
              </button>
            </div>

            {project.description && (
              <p className="mt-4 text-xs leading-relaxed text-muted-foreground">
                {project.description}
              </p>
            )}

            <dl className="mt-4 grid gap-3 border-t border-border/60 pt-4 text-xs sm:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">{t("projectLocale")}</dt>
                <dd className="mt-0.5 text-foreground">{project.locale}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{t("projectLocales")}</dt>
                <dd className="mt-0.5 text-foreground">
                  {project.locales.length > 0 ? project.locales.join(" / ") : "—"}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{t("createdAt")}</dt>
                <dd className="mt-0.5 text-foreground">
                  {formatDateTime(project.created_at, locale)}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{t("gitUrl")}</dt>
                <dd className="mt-0.5 break-all text-foreground">
                  {project.git_url ?? "—"}
                </dd>
              </div>
            </dl>
          </div>

          <div className={cardClass}>
            <h3 className="text-sm font-medium">{t("techStackTitle")}</h3>
            <dl className="mt-3 grid gap-2 text-xs sm:grid-cols-2">
              {TECH_STACK_KEYS.map((key) => (
                <div key={key} className="flex gap-2">
                  <dt className="w-24 shrink-0 text-muted-foreground">{key}</dt>
                  <dd className="text-foreground">{project.tech_stack[key] ?? "—"}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
      )}

      {tab === "requirements" && (
        <div className="mt-5 space-y-4">
          <form onSubmit={handleAppendRequirement} className={cardClass}>
            <h3 className="text-sm font-medium">{t("appendTitle")}</h3>
            <textarea
              rows={4}
              maxLength={20000}
              value={newRequirement}
              disabled={archived || busy}
              onChange={(event) => setNewRequirement(event.target.value)}
              placeholder={t("appendPlaceholder")}
              className={`mt-2 ${fieldClass}`}
            />
            <div className="mt-2 flex items-center justify-between gap-3">
              <span className="text-[11px] text-muted-foreground">{t("archiveHint")}</span>
              <button
                type="submit"
                disabled={archived || busy || !newRequirement.trim()}
                className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground disabled:opacity-50"
              >
                {busy ? t("appending") : t("append")}
              </button>
            </div>
          </form>

          <div className={cardClass}>
            <h3 className="text-sm font-medium">{t("requirementHistory")}</h3>
            {requirements.length === 0 ? (
              <p className="mt-2 text-xs text-muted-foreground">{t("requirementEmpty")}</p>
            ) : (
              <ol className="mt-3 space-y-3">
                {requirements.map((item) => (
                  <li
                    key={item.id}
                    className="rounded-lg border border-border/60 bg-background/40 p-3"
                  >
                    <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                      <span className="font-mono">
                        v{item.version} · {item.source}
                      </span>
                      <span>{formatDateTime(item.created_at, locale)}</span>
                    </div>
                    <p className="mt-1.5 whitespace-pre-wrap text-xs leading-relaxed text-foreground">
                      {item.raw_text}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      )}

      {tab === "configs" && (
        <div className="mt-5">
          <div className={cardClass}>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-medium">{t("configs")}</h3>
              <span className="text-[11px] text-muted-foreground">{t("configsHint")}</span>
            </div>

            {rows.length === 0 ? (
              <p className="mt-3 text-xs text-muted-foreground">{t("configsEmpty")}</p>
            ) : (
              <div className="mt-3 space-y-2">
                {rows.map((row, index) => (
                  <div key={index} className="flex flex-wrap items-center gap-2">
                    <input
                      value={row.key}
                      placeholder={t("configKey")}
                      disabled={archived || busy}
                      onChange={(event) =>
                        setRows((current) =>
                          current.map((item, i) =>
                            i === index ? { ...item, key: event.target.value } : item,
                          ),
                        )
                      }
                      className="w-48 rounded-lg border border-border bg-background/60 px-2.5 py-1.5 font-mono text-xs outline-none focus:border-primary/60"
                    />
                    <input
                      value={row.value}
                      placeholder={t("configValue")}
                      disabled={archived || busy}
                      onChange={(event) =>
                        setRows((current) =>
                          current.map((item, i) =>
                            i === index ? { ...item, value: event.target.value } : item,
                          ),
                        )
                      }
                      className="min-w-[180px] flex-1 rounded-lg border border-border bg-background/60 px-2.5 py-1.5 font-mono text-xs outline-none focus:border-primary/60"
                    />
                    <button
                      type="button"
                      disabled={archived || busy}
                      onClick={() => setRows((current) => current.filter((_, i) => i !== index))}
                      className="rounded-lg border border-border px-2.5 py-1.5 text-xs text-muted-foreground hover:border-rose-500/40 hover:text-rose-300 disabled:opacity-50"
                    >
                      {t("removeConfig")}
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="mt-3 flex items-center gap-2">
              <button
                type="button"
                disabled={archived || busy}
                onClick={() => setRows((current) => [...current, { key: "", value: "" }])}
                className="rounded-lg border border-border px-3 py-1.5 text-xs text-muted-foreground hover:border-primary/40 hover:text-foreground disabled:opacity-50"
              >
                {t("addConfig")}
              </button>
              <button
                type="button"
                disabled={archived || busy}
                onClick={() => void handleSaveConfigs()}
                className="rounded-lg bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground disabled:opacity-50"
              >
                {busy ? t("saving") : t("saveConfig")}
              </button>
            </div>
          </div>
        </div>
      )}

      {tab === "danger" && (
        <div className="mt-5 space-y-4">
          <div className={cardClass}>
            <h3 className="text-sm font-medium">
              {archived ? t("restore") : t("archive")}
            </h3>
            <p className="mt-1 text-xs text-muted-foreground">{t("archiveHint")}</p>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void patch(
                  { status: archived ? "active" : "archived" },
                  archived ? t("restored") : t("archived"),
                )
              }
              className="mt-3 rounded-lg border border-border px-3 py-1.5 text-xs text-muted-foreground hover:border-primary/40 hover:text-foreground disabled:opacity-50"
            >
              {archived ? t("restore") : t("archive")}
            </button>
          </div>

          <div className="rounded-xl border border-rose-500/30 bg-rose-500/5 p-5">
            <h3 className="text-sm font-medium text-rose-300">{t("delete")}</h3>
            <p className="mt-1 text-xs text-muted-foreground">{t("dangerHint")}</p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <input
                value={deleteConfirm}
                onChange={(event) => setDeleteConfirm(event.target.value)}
                placeholder={t("deleteConfirm")}
                className="min-w-[220px] flex-1 rounded-lg border border-border bg-background/60 px-3 py-2 text-xs outline-none focus:border-rose-500/60"
              />
              <button
                type="button"
                disabled={busy || deleteConfirm !== project.name}
                onClick={() => void handleDelete()}
                className="rounded-lg bg-rose-500/90 px-3 py-2 text-xs font-medium text-white disabled:opacity-40"
              >
                {t("delete")}
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
