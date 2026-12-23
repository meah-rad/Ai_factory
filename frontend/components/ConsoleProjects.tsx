"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { CleanupDialog } from "@/components/CleanupDialog";
import { Icon } from "@/components/Icon";
import { formatBytes, related, type AppAction, type AppRow, type Overview } from "@/lib/console";

type Tab = "projects" | "teams" | "users";
type Props = {
  apps: AppRow[];
  timeZone: string;
  overview?: Overview;
  locked: boolean;
  refresh: () => void;
  operate: (app: AppRow, action: AppAction) => void;
};

const controls = [
  ["start", "play", "enabled:text-emerald-700"],
  ["stop", "stop", "enabled:text-amber-700"],
  ["restart", "refresh", "enabled:text-primary"],
  ["delete", "trash", "enabled:text-danger enabled:hover:bg-rose-50"],
] as const;

function formatTime(value: string | null, locale: string, timeZone: string) {
  if (!value) return "—";
  const date = new Date(value);
  try {
    return date.toLocaleString(locale, { timeZone }) + " " + timeZone;
  } catch {
    // Older browsers may not yet know a recently introduced IANA zone.
    return date.toLocaleString(locale, { timeZone: "UTC" }) + " UTC";
  }
}

export function ConsoleProjects({ apps, overview, timeZone, locked, operate, refresh }: Props) {
  const [cleanup, setCleanup] = useState<AppRow>();
  const t = useTranslations("console");
  const locale = useLocale();
  const [tab, setTab] = useState<Tab>("projects");
  const [team, setTeam] = useState("");
  const [user, setUser] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [pageSize, setPageSize] = useState(10);
  const [projectPage, setProjectPage] = useState(1);
  const running = apps.filter((app) => app.status === "deployed").length;
  const metrics = overview ? [
    ["projects", apps.length, "projects"], ["deployed", running, "models"],
    ["teams", overview.teams.length, "graphs"], ["users", overview.users.length, "team"],
  ] as const : [
    ["total", apps.length, "projects"], ["deployed", running, "models"],
    ["stopped", apps.length - running, "stop"], ["pv", apps.reduce((sum, app) => sum + app.pv, 0), "analytics"],
  ] as const;
  const matches = (text: string) => text.toLowerCase().includes(query.trim().toLowerCase());
  const people = new Map(overview?.users.map((person) => [person.id, person.display_name]));
  const name = (id?: string | null) => (id && people.get(id)) || "—";
  const rows = apps.filter((app) => (!team || team === app.team_id) &&
    (!user || (overview && related(app, user, overview))) && (!status || status === app.status) &&
    matches(`${app.name} ${app.team} ${app.url ?? ""} ${app.host_port ?? ""} ${name(app.creator_id)} ${name(app.deployer_id)}`));
  const projectPageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const safeProjectPage = Math.min(projectPage, projectPageCount);
  const pagedRows = rows.slice((safeProjectPage - 1) * pageSize, safeProjectPage * pageSize);
  useEffect(() => {
    setProjectPage(1);
  }, [tab, query, team, user, status, pageSize]);
  function switchTab(next: Tab, teamId = "", userId = "") {
    setQuery(""); setStatus(""); setTeam(teamId); setUser(userId); setTab(next);
  }
  const tabs: Tab[] = ["projects", "teams", "users"];
  const states = overview ? ["deployed", "stopped", "unpublished"] : ["deployed", "stopped"];
  const grid = "grid grid-cols-2 items-center gap-3 px-5 py-5 " + (overview
    ? "lg:py-3 lg:grid-cols-[minmax(0,1.55fr)_1fr_1fr_1.15fr_minmax(176px,1.2fr)_minmax(0,1.15fr)]"
    : "lg:grid-cols-[minmax(0,1.7fr)_1fr_1fr_1.25fr_1.2fr]");
  return (
    <>
      <dl className="card grid grid-cols-2 gap-y-6 px-0 sm:grid-cols-4">
        {metrics.map(([label, count, icon]) => (
          <div key={label} className="px-5 even:border-l sm:border-l sm:px-7 sm:first:border-0 border-border">
            <dt className="flex items-center gap-2 text-sm text-muted-foreground">
              <Icon name={icon} className={`h-5 w-5 ${label === "deployed" ? "text-emerald-600" : "text-primary"}`} />{t(label)}
            </dt>
            <dd className="mt-2 text-3xl font-semibold tabular-nums">{count.toLocaleString(locale)}</dd>
          </div>
        ))}
      </dl>
      <section className="card overflow-hidden p-0">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border p-5">
          {overview ? (
            <div className="flex gap-1 rounded-lg bg-muted p-1">
              {tabs.map((key) => <button key={key} aria-pressed={tab === key} onClick={() => switchTab(key)}
                className={`rounded-md px-3 py-1.5 text-sm font-medium ${tab === key ? "bg-card text-primary shadow-sm" : "text-muted-foreground"}`}>
                {t(key)}
              </button>)}
            </div>
          ) : <h2 className="card-title">{t("instances")}</h2>}
          <div className="flex w-full flex-wrap gap-2 sm:w-auto">
            <label className="relative min-w-36 flex-1 sm:w-52 sm:flex-none">
              <Icon name="search" className="absolute left-3 top-2.5 h-[18px] w-[18px] text-muted-foreground" />
              <input type="search" className="input pl-9" aria-label={t("search")} placeholder={t("search")}
                value={query} onChange={(e) => setQuery(e.target.value)} />
            </label>
            {tab === "projects" && <>
              {overview && <>
                <select className="input w-auto max-w-44" aria-label={t("teams")} value={team} onChange={(e) => setTeam(e.target.value)}>
                  <option value="">{t("allTeams")}</option>
                  {overview.teams.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.slug}</option>)}
                </select>
                <select className="input w-auto max-w-44" aria-label={t("users")} value={user} onChange={(e) => setUser(e.target.value)}>
                  <option value="">{t("allUsers")}</option>
                  {overview.users.map((item) => <option key={item.id} value={item.id}>{item.display_name} · {item.email}</option>)}
                </select>
              </>}
              <select className="input w-auto" aria-label={t("status")} value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">{t("allStates")}</option>
                {states.map((key) => <option key={key} value={key}>{t(key)}</option>)}
              </select>
            </>}
          </div>
        </div>
        {tab !== "projects" && overview ? (
          <Directory tab={tab} data={overview} query={query} pageSize={pageSize} onPageSizeChange={(size) => setPageSize(size)} drill={(teamId, userId) => switchTab("projects", teamId, userId)} />
        ) : <>
          <div className={`${grid} hidden bg-surface !py-3 text-xs font-medium text-muted-foreground lg:grid`}>
            <span>{t("project")}</span><span>{t("status")}</span><span>{t("traffic")}</span>
            <span>{t("resource")}</span>
            {overview && <span className="text-center">{t("management")}</span>}
            <span className="text-right">{t(overview ? "people" : "actions")}</span>
          </div>
          <div className="divide-y divide-border">
            {pagedRows.map((app) => {
              const running = app.status === "deployed";
              const https = app.url?.startsWith("https://");
              const deploying = app.latest_status === "pending" || app.latest_status === "deploying";
              const hasAttempt = deploying || app.latest_status === "failed";
              const disabled = locked || deploying || !app.deployment_id || (!running && app.status !== "stopped");
              return <article key={app.project_id} className="text-sm">
                <div className={grid}>
                  <div className="min-w-0">
                    <h3 className="break-words text-base">{app.name}</h3>
                    <div className="mt-1 break-words text-xs text-muted-foreground">{app.team} {app.revision && ` · v${app.revision}`}</div>
                  </div>
                  <div className="min-w-0 space-y-1 break-words text-right lg:text-left">
                    <span className={`badge ${running ? "badge-success" : "badge-neutral"}`}>
                      <span className="h-1.5 w-1.5 rounded-full bg-current" />{t(app.status)}
                    </span>
                    {hasAttempt && <div className="text-xs text-warning">{t(app.latest_status!)} · {name(app.latest_deployer_id)}</div>}
                    {app.host_port && <div className="text-xs text-muted-foreground">
                      {running && https && `:${app.host_port} · `}
                      {running && app.url && /^https?:\/\//i.test(app.url) ? (
                        <a className="inline-flex items-center gap-1 text-primary hover:underline" href={app.url} target="_blank" rel="noreferrer" title={app.url}>
                          {https ? "HTTPS" : `:${app.host_port}`}<Icon name="external" className="h-4 w-4" />
                        </a>
                      ) : `:${app.host_port}`}
                    </div>}
                  </div>
                  <div className="tabular-nums">
                    <div className="text-xs text-muted-foreground lg:hidden">{t("traffic")}</div>
                    {app.pv.toLocaleString(locale)} <span className="text-muted-foreground">/ {app.uv.toLocaleString(locale)}</span>
                  </div>
                  <dl className="grid grid-cols-[auto_auto] justify-self-end gap-x-3 gap-y-0.5 text-xs tabular-nums lg:justify-self-start [&>dt]:text-muted-foreground [&>dd]:text-right">
                    <dt>CPU</dt><dd>{running && app.cpu_pct != null ? `${app.cpu_pct.toFixed(1)}%` : "—"}</dd>
                    <dt>{t("memory")}</dt><dd>{running && app.mem_mb != null ? `${app.mem_mb.toFixed(1)} MB` : "—"}</dd>
                    <dt>{t("disk")}</dt><dd>{app.disk ? formatBytes(app.disk.image_bytes + app.disk.writable_bytes) : "—"}</dd>
                  </dl>
                  {overview && <div role="group" aria-label={`${t("management")} · ${app.name}`}
                    className="col-span-2 grid grid-cols-2 gap-1.5 sm:grid-cols-4 lg:col-span-1 lg:grid-cols-2">
                    {controls.map(([action, icon, color]) => (
                      <button key={action} type="button" onClick={() => operate(app, action)}
                        disabled={disabled || (action === "start" ? running : action !== "delete" && !running)}
                        className={`btn-secondary gap-1 px-1 py-2 text-xs disabled:text-muted-foreground lg:py-1.5 ${color}`}>
                        <Icon name={icon} className="h-3.5 w-3.5 shrink-0" />{t(action)}
                      </button>
                    ))}
                  </div>}
                  {overview ? <div className="col-span-2 break-words lg:col-span-1 lg:text-right">
                    <div>{t("creator")} · {name(app.creator_id)}</div>
                    <div className="mt-1 text-xs text-muted-foreground">{t("publisher")} · {name(app.deployer_id)}</div>
                    <button className="mt-1.5 inline-flex items-center gap-1 text-xs text-primary enabled:hover:underline disabled:opacity-50" disabled={locked || deploying} onClick={() => setCleanup(app)}>
                      <Icon name="trash" className="h-4 w-4" />{t("cleanup")}
                    </button>
                  </div> : <div className="col-span-2 flex justify-end gap-1 lg:col-span-1">
                    <button className="btn-secondary btn-sm" disabled={locked} onClick={() => operate(app, running ? "stop" : "start")}>
                      <Icon name={running ? "stop" : "play"} className="h-4 w-4" />{t(running ? "stop" : "start")}
                    </button>
                    <button className="btn-ghost btn-sm text-danger hover:bg-rose-50 hover:text-danger" disabled={locked} onClick={() => operate(app, "delete")}>
                      <Icon name="trash" className="h-4 w-4" />{t("delete")}
                    </button>
                  </div>}
                </div>
                <details className="-mt-3 px-5 pb-3 text-xs text-muted-foreground">
                  <summary className="w-fit cursor-pointer hover:text-primary">{t("details")}</summary>
                  <div className="mt-3 flex flex-wrap gap-x-6 gap-y-2 rounded-lg bg-muted p-3">
                    {app.disk && <>
                      <span>{t("image")}: {formatBytes(app.disk.image_bytes)}</span>
                      <span>{t("writable")}: {formatBytes(app.disk.writable_bytes)}</span>
                    </>}
                    <span>{t("sample")}: {formatTime(app.sampled_at, locale, timeZone)}</span>
                    <span>{t("network")}: {app.net_rx_mb == null ? "—" : `${app.net_rx_mb.toFixed(2)} / ${app.net_tx_mb?.toFixed(2)} MB`}</span>
                    <span>HTTP 5xx: {app.errors}</span>
                    <span>{t("released")}: {formatTime(app.deployed_at, locale, timeZone)}</span>
                    {overview && <>
                      <span>{t("project")}: {t(app.project_status)}</span>
                      <span>{t("collaborators")}: {overview.collaborators.filter((c) => c.project_id === app.project_id).map((c) => `${name(c.user_id)} (${c.role})`).join(", ") || "—"}</span>
                    </>}
                    <span className="break-all">ID: {app.project_id}</span>
                  </div>
                </details>
              </article>;
            })}
          </div>
          {!rows.length && <p className="px-6 py-16 text-center text-sm text-muted-foreground">{t(!overview && !apps.length ? "empty" : "noResults")}</p>}
          {rows.length > 0 && (
            <Pagination
              total={rows.length}
              page={safeProjectPage}
              pageSize={pageSize}
              onPageChange={setProjectPage}
              onPageSizeChange={(size) => { setPageSize(size); setProjectPage(1); }}
            />
          )}
        </>}
      </section>
      {tab === "projects" && <p className="text-xs leading-relaxed text-muted-foreground">{t("note")} {t("diskHint")}</p>}
      {overview && cleanup && <CleanupDialog app={cleanup} close={() => setCleanup(undefined)} refresh={refresh} />}
    </>
  );
}

function Directory({ tab, data, query, pageSize, onPageSizeChange, drill }: {
  tab: "teams" | "users";
  data: Overview;
  query: string;
  pageSize: number;
  onPageSizeChange: (size: number) => void;
  drill: (team: string, user: string) => void;
}) {
  const t = useTranslations("console");
  const [page, setPage] = useState(1);
  const teams = new Map(data.teams.map((item) => [item.id, item.name]));
  const users = new Map(data.users.map((item) => [item.id, item.display_name]));
  const needle = query.trim().toLowerCase();
  const items = (tab === "teams" ? data.teams : data.users).filter((item) =>
    !needle || ("email" in item ? `${item.display_name} ${item.email}` : `${item.name} ${item.slug}`).toLowerCase().includes(needle));
  const pageCount = Math.max(1, Math.ceil(items.length / pageSize));
  const safePage = Math.min(page, pageCount);
  const visibleItems = items.slice((safePage - 1) * pageSize, safePage * pageSize);
  useEffect(() => {
    setPage(1);
  }, [tab, query, pageSize]);
  if (!items.length) return <p className="py-16 text-center text-sm text-muted-foreground">{t("noResults")}</p>;
  return <>
    <div className="divide-y divide-border">
      {visibleItems.map((item) => {
        const person = "email" in item;
        const roles = data.memberships.filter((m) => item.id === (person ? m.user_id : m.team_id));
        const count = data.projects.filter((app) => person ? related(app, item.id, data) : item.id === app.team_id).length;
        return <div key={item.id} className="grid items-center gap-3 p-5 text-sm sm:grid-cols-[1fr_1.5fr_auto]">
          <div className="break-all">
            <h3>{person ? item.display_name : item.name} {person && item.is_superadmin && <span className="badge badge-info">{t("admin")}</span>}
              {!item.is_active && <span className="badge badge-neutral">{t("inactive")}</span>}
            </h3>
            <p className="mt-1 text-xs text-muted-foreground">{person ? item.email : item.slug}</p>
          </div>
          <div className="break-words text-muted-foreground">{roles.map((m) => `${person ? teams.get(m.team_id) : users.get(m.user_id)} (${m.role})`).join(", ") || "—"}</div>
          <button className="btn-secondary btn-sm" onClick={() => drill(person ? "" : item.id, person ? item.id : "")}>
            {t("projects")} · {count}<Icon name="chevron" className="h-4 w-4" />
          </button>
        </div>;
      })}
    </div>
    <Pagination
      total={items.length}
      page={safePage}
      pageSize={pageSize}
      onPageChange={setPage}
      onPageSizeChange={onPageSizeChange}
    />
  </>;
}

function Pagination({ total, page, pageSize, onPageChange, onPageSizeChange }: {
  total: number;
  page: number;
  pageSize: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (size: number) => void;
}) {
  const t = useTranslations("console");
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);
  return <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-5 py-3 text-sm text-muted-foreground">
    <span>{t("paginationSummary", { from, to, total })}</span>
    <div className="flex flex-wrap items-center gap-2">
      <label className="flex items-center gap-2">
        <span className="whitespace-nowrap">{t("pageSize")}</span>
        <select className="input w-auto py-1.5" value={pageSize} onChange={(event) => onPageSizeChange(Number(event.target.value))}>
          {[10, 20, 50].map((size) => <option key={size} value={size}>{size}</option>)}
        </select>
      </label>
      <button className="btn-secondary btn-sm" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>{t("previous")}</button>
      <span className="min-w-20 text-center tabular-nums">{t("paginationPage", { page, totalPages })}</span>
      <button className="btn-secondary btn-sm" disabled={page >= totalPages} onClick={() => onPageChange(page + 1)}>{t("next")}</button>
    </div>
  </div>;
}
