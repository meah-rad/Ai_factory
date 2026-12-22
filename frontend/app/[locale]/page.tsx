"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";

import { ConsoleProjects } from "@/components/ConsoleProjects";
import { Icon } from "@/components/Icon";
import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import { ApiError, apiRequest } from "@/lib/api";
import { accountScope, type AppRow, type Me, type Overview } from "@/lib/console";
import { useRouter } from "@/lib/navigation";
import { clearSession, readSession, SESSION_KEY } from "@/lib/session";

export default function ConsolePage() {
  const t = useTranslations("console");
  const common = useTranslations("common");
  const account = useTranslations("account");
  const router = useRouter();
  const [me, setMe] = useState<Me>();
  const [platform, setPlatform] = useState(false);
  const [days, setDays] = useState(7);
  const [refresh, setRefresh] = useState(0);
  const [data, setData] = useState<{ apps: AppRow[]; overview?: Overview }>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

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

  async function logout() {
    setBusy(true);
    const session = readSession();
    try {
      if (session) await apiRequest("/auth/logout", {
        method: "POST", body: JSON.stringify({ refresh_token: session.refreshToken }),
      }, accountScope);
    } catch { /* Clear the local session even when offline. */ }
    clearSession();
    setData(undefined);
    router.replace("/login");
  }

  async function operate(app: AppRow, action: "start" | "stop" | "delete") {
    if (busy || loading || !app.deployment_id || platform) return;
    if (action === "delete" && !window.confirm(t("confirm", { name: app.name }))) return;
    setBusy(true);
    setError("");
    try {
      const suffix = action === "delete" ? "" : `/${action}`;
      await apiRequest(`/console/apps/${app.deployment_id}${suffix}`,
        { method: action === "delete" ? "DELETE" : "POST" }, { auth: true, teamId: app.team_id });
      setRefresh((i) => i + 1);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) router.replace("/login");
      else setError(t("actionError", { name: app.name }));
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
          <div className="ml-auto flex items-center gap-3 text-sm">
            <LocaleSwitcher />
            {me && <>
              <span className="max-w-24 truncate sm:max-w-36" title={me.user.email}>{me.user.display_name}</span>
              <button className="btn-ghost px-1.5" onClick={logout} disabled={busy} aria-label={account("signOut")} title={account("signOut")}>
                <Icon name="logout" className="h-5 w-5" />
              </button>
            </>}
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
        {error && <p className="rounded-lg bg-rose-50 p-4 text-sm text-danger" role="alert">{error}</p>}
        {!data && loading && <p role="status" className="py-16 text-center text-muted-foreground">{t("loading")}</p>}
        {data && <ConsoleProjects {...data} timeZone={me?.timezone ?? "UTC"} locked={locked} operate={operate} refresh={() => setRefresh((i) => i + 1)} />}
      </main>
    </>
  );
}
