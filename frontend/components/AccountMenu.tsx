"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";

import { Icon } from "@/components/Icon";
import { apiRequest } from "@/lib/api";
import {
  clearSession,
  readSession,
  readTeamId,
  writeTeamId,
} from "@/lib/session";
import { Link, useRouter } from "@/lib/navigation";

interface TeamBrief {
  id: string;
  name: string;
  slug: string;
  role: string;
  default_locale: string;
}

interface Me {
  user: { id: string; email: string; display_name: string; locale: string };
  teams: TeamBrief[];
  current_team_id: string | null;
}

type Status = "loading" | "anonymous" | "ready";

function initials(name: string): string {
  const trimmed = name.trim();
  if (!trimmed) return "?";
  const words = trimmed.split(/\s+/);
  if (words.length === 1) return trimmed.slice(0, 2).toUpperCase();
  return (words[0][0] + words[words.length - 1][0]).toUpperCase();
}

/**
 * 顶栏账号区：头像按钮 + 下拉面板（团队切换、建团队、退出）。
 *
 * 会话存在 localStorage，服务端组件读不到，所以这里必须在客户端挂载后再请求 `/auth/me`。
 * 首屏期间渲染占位，避免「先显示登录按钮再跳成用户名」的闪烁。
 */
export function AccountMenu() {
  const t = useTranslations("account");
  const router = useRouter();

  const [status, setStatus] = useState<Status>("loading");
  const [me, setMe] = useState<Me | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);

  async function loadMe(): Promise<Me | null> {
    if (!readSession()) {
      setStatus("anonymous");
      return null;
    }
    try {
      const data = await apiRequest<Me>("/auth/me", {}, { auth: true });
      setMe(data);
      // 服务端返回的 current_team_id 是权威值（可能来自上次使用的团队）
      if (data.current_team_id) writeTeamId(data.current_team_id);
      setStatus("ready");
      return data;
    } catch {
      setStatus("anonymous");
      return null;
    }
  }

  useEffect(() => {
    void loadMe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent) {
      if (!wrapRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  async function handleSwitchTeam(teamId: string) {
    writeTeamId(teamId);
    setBusy(true);
    try {
      await loadMe();
      router.refresh();
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateTeam(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const name = String(form.get("teamName") ?? "").trim();
    if (!name) return;
    setBusy(true);
    try {
      const team = await apiRequest<TeamBrief>(
        "/teams",
        { method: "POST", body: JSON.stringify({ name }) },
        { auth: true },
      );
      writeTeamId(team.id);
      await loadMe();
      (event.currentTarget as HTMLFormElement).reset();
      router.refresh();
    } catch {
      await loadMe();
    } finally {
      setBusy(false);
    }
  }

  async function handleSignOut() {
    setBusy(true);
    const session = readSession();
    try {
      if (session) {
        await apiRequest(
          "/auth/logout",
          { method: "POST", body: JSON.stringify({ refresh_token: session.refreshToken }) },
          { auth: true },
        );
      }
    } catch {
      // 退出失败也要清本地：宁可本地登出，也不要把令牌留在浏览器里
    } finally {
      clearSession();
      setMe(null);
      setStatus("anonymous");
      setBusy(false);
      setOpen(false);
      router.refresh();
    }
  }

  if (status === "loading") {
    return <div className="h-9 w-9 animate-pulse rounded-full bg-muted" />;
  }

  if (status === "anonymous" || !me) {
    return (
      <div className="flex items-center gap-2">
        <Link
          href="/register"
          className="hidden text-sm font-medium text-muted-foreground hover:text-foreground sm:inline"
        >
          {t("signUp")}
        </Link>
        <Link href="/login" className="btn btn-primary btn-sm">
          {t("signIn")}
        </Link>
      </div>
    );
  }

  const current = readTeamId() ?? me.current_team_id;
  const currentTeam = me.teams.find((team) => team.id === current);

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-haspopup="menu"
        className="flex items-center gap-2 rounded-full border border-border bg-card py-1 pl-1 pr-2.5 transition-colors hover:bg-muted"
      >
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
          {initials(me.user.display_name)}
        </span>
        <span className="hidden max-w-[10rem] truncate text-sm font-medium md:inline">
          {me.user.display_name}
        </span>
        <Icon name="chevron" className="hidden h-4 w-4 text-muted-foreground sm:block" />
      </button>

      {open && (
        <div
          role="menu"
          className="absolute right-0 z-50 mt-2 w-72 rounded-xl border border-border bg-card p-1.5 shadow-pop"
        >
          <div className="px-2.5 py-2">
            <p className="truncate text-sm font-semibold">{me.user.display_name}</p>
            <p className="truncate text-sm text-muted-foreground">{me.user.email}</p>
          </div>

          <div className="my-1 border-t border-border" />

          <div className="px-2.5 py-2">
            <p className="mb-1.5 text-sm font-medium uppercase tracking-wide text-muted-foreground">
              {t("team")}
            </p>
            {me.teams.length > 0 ? (
              <select
                aria-label={t("team")}
                value={current ?? ""}
                disabled={busy}
                onChange={(event) => void handleSwitchTeam(event.target.value)}
                className="input h-9 text-sm"
              >
                {me.teams.map((team) => (
                  <option key={team.id} value={team.id}>
                    {team.name} · {team.role}
                  </option>
                ))}
              </select>
            ) : (
              <form onSubmit={handleCreateTeam} className="flex items-center gap-1.5">
                <input
                  name="teamName"
                  required
                  maxLength={64}
                  placeholder={t("teamNamePlaceholder")}
                  className="input h-9 text-sm"
                />
                <button type="submit" disabled={busy} className="btn btn-secondary btn-sm shrink-0">
                  {t("createTeam")}
                </button>
              </form>
            )}
            {currentTeam && (
              <p className="mt-1.5 text-sm text-muted-foreground">
                {t("signedInAs")} · {currentTeam.role}
              </p>
            )}
          </div>

          <div className="my-1 border-t border-border" />

          <button
            type="button"
            role="menuitem"
            onClick={() => void handleSignOut()}
            disabled={busy}
            className="w-full rounded-md px-2.5 py-2 text-left text-sm text-rose-700 transition-colors hover:bg-rose-50 disabled:opacity-50"
          >
            {t("signOut")}
          </button>
        </div>
      )}
    </div>
  );
}
