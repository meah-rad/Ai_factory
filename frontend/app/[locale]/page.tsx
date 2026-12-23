"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { AccountMenu } from "@/components/AccountMenu";
import { ConsoleProjects } from "@/components/ConsoleProjects";
import { Icon } from "@/components/Icon";
import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import { ApiError, apiRequest } from "@/lib/api";
import { accountScope, type AppAction, type AppRow, type Me, type Overview } from "@/lib/console";
import { downloadAifactoryDeploySkill } from "@/lib/skills";
import { useRouter } from "@/lib/navigation";
import { readSession, SESSION_KEY } from "@/lib/session";

export default function ConsolePage() {
  const t = useTranslations("console");
  const common = useTranslations("common");
  const router = useRouter();
  const [me, setMe] = useState<Me>();
  const [platform, setPlatform] = useState(false);
  const [days, setDays] = useState(7);
  const [refresh, setRefresh] = useState(0);
  const [data, setData] = useState<{ apps: AppRow[]; overview?: Overview }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState("");
  const [skillDownloadBusy, setSkillDownloadBusy] = useState(false);

  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 4000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  useEffect(() => {
    if (!readSession()) {
      router.replace("/login");
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    setError("");
    setLoading(true);
    async function load() {
      try {
        const profile = await apiRequest<Me>("/auth/me", { signal }, accountScope);
        if (signal.aborted) return;
        setMe(profile);
        if (platform && !profile.is_superadmin) {
          setData(undefined);
          setPlatform(false);
          return;
        }
        if (platform) {
          const overview = await apiRequest<Overview>(`/console/platform?days=${days}`, { signal }, accountScope);
          if (!signal.aborted) setData({ apps: overview.projects, overview });
        } else {
          const apps = await apiRequest<AppRow[]>(`/console/apps?days=${days}`, { signal }, accountScope);
          if (!signal.aborted) setData({ apps });
        }
      } catch (e) {
        if (signal.aborted) return;
        setData(undefined);
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
        else setError(t("loadError"));
      } finally {
        if (!signal.aborted) setLoading(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [platform, days, refresh, router, t]);

  useEffect(() => {
    function onSessionChange(e: StorageEvent) {
      if (!e.key || e.key === SESSION_KEY) window.location.reload();
    }
    window.addEventListener("storage", onSessionChange);
    return () => window.removeEventListener("storage", onSessionChange);
  }, []);

  async function downloadSkill() {
    if (skillDownloadBusy) return;
    setSkillDownloadBusy(true);
    setError("");
    try {
      const blob = await downloadAifactoryDeploySkill();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "aifactory-deploy.zip";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch {
      setError(common("skillDownloadError"));
    } finally {
      setSkillDownloadBusy(false);
    }
  }

  async function operate(app: AppRow, action: AppAction) {
    if (busy || loading || !app.deployment_id || (platform && !me?.is_superadmin)) return;
    if (!platform && action === "restart") return;
    const name = platform ? [app.team, app.name, app.host_port && `:${app.host_port}`].filter(Boolean).join(" · ") : app.name;
    if (action === "delete" && !window.confirm(t("confirm", { name }))) return;
    if (platform && (action === "stop" || action === "restart") &&
        !window.confirm(t("confirmInterrupt", { name, action: t(action) }))) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const suffix = action === "delete" ? "" : `/${action}`;
      const base = platform ? "/console/platform/apps" : "/console/apps";
      await apiRequest(`${base}/${app.deployment_id}${suffix}`,
        { method: action === "delete" ? "DELETE" : "POST" },
        platform ? accountScope : { auth: true, teamId: app.team_id });
      if (platform) setNotice(t("actionDone", { name, action: t(action) }));
      setRefresh((i) => i + 1);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace("/login");
      else setError(t("actionError", { name }));
    } finally {
      setBusy(false);
    }
  }

  const locked = loading || busy;
  return (
    <>
      <header className="border-b border-border bg-card">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 px-4 sm:px-8">
          <div className="flex h-16 items-center gap-2.5 font-semibold">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-primary text-sm font-bold text-white">AI</span>
            <span className="hidden sm:inline">{common("brand")}</span>
          </div>
          {me?.is_superadmin && (
            <nav className="order-last flex w-full gap-6 text-sm font-medium lg:order-none lg:ml-4 lg:w-auto">
              {[false, true].map((admin) => (
                <button key={String(admin)} disabled={busy} aria-pressed={admin === platform}
                  className={`h-12 border-b-2 lg:h-16 ${admin === platform ? "border-primary text-primary" : "border-transparent text-muted-foreground"}`}
                  onClick={() => { if (admin !== platform) { setData(undefined); setPlatform(admin); } }}>
                  {t(admin ? "platform" : "mine")}
                </button>
              ))}
            </nav>
          )}
          <div className="ml-auto flex items-center gap-2 text-sm">
            <button
              type="button"
              className="btn-ghost inline-flex items-center gap-1.5 whitespace-nowrap px-2.5"
              onClick={() => void downloadSkill()}
              disabled={skillDownloadBusy || busy}
              title={common("skillDownload")}
            >
              <Icon name="download" className="h-4 w-4" />
              <span className="hidden sm:inline">{skillDownloadBusy ? common("downloading") : common("skillDownload")}</span>
            </button>
            <a
              href="https://github.com/meah-rad/Ai_factory/tree/codex/superadmin-console"
              target="_blank"
              rel="noreferrer"
              className="btn-ghost inline-flex items-center gap-1.5 whitespace-nowrap px-2.5"
              title={common("githubProject")}
            >
              <span className="font-semibold">GitHub</span>
              <Icon name="external" className="h-3.5 w-3.5" />
            </a>
            <LocaleSwitcher />
            <AccountMenu />
          </div>
        </div>
            </header>
      <main className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-8 sm:py-10" aria-busy={locked}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-2xl tracking-tight sm:text-3xl">{t(platform ? "platform" : "mine")}</h1>
          <div className="flex gap-2">
            <select className="input w-auto" aria-label={t("period")} disabled={locked} value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {[1, 7, 30].map((n) => <option key={n} value={n}>{t(`period${n}`)}</option>)}
            </select>
            <button type="button" className="btn-secondary" onClick={() => setRefresh((i) => i + 1)} disabled={locked}>
              <Icon name="refresh" className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />{t("refresh")}
            </button>
          </div>
        </div>
        {platform && notice && <p role="status" className="fixed bottom-5 left-1/2 z-20 w-max max-w-[90vw] -translate-x-1/2 break-words rounded-lg bg-foreground px-4 py-3 text-sm text-background shadow-lg">{notice}</p>}
        {error && <p className="rounded-lg bg-rose-50 p-4 text-sm text-danger" role="alert">{error}</p>}
        {!data && loading && <p role="status" className="py-16 text-center text-muted-foreground">{t("loading")}</p>}
        {data && <ConsoleProjects {...data} timeZone={me?.timezone ?? "UTC"} locked={locked} operate={operate} refresh={() => setRefresh((i) => i + 1)} />}
      </main>
    </>
  );
}
