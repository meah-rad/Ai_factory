"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";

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

/**
 * 顶栏账号区：登录态摘要 + 团队切换 + 建团队 + 退出。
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
      (event.target as HTMLFormElement).reset();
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
      router.refresh();
    }
  }

  if (status === "loading") {
    return <div className="h-8 w-28 animate-pulse rounded-lg bg-muted/30" />;
  }

  if (status === "anonymous" || !me) {
    return (
      <div className="flex items-center gap-3 text-xs">
        <Link href="/register" className="text-muted-foreground transition-colors hover:text-foreground">
          {t("signUp")}
        </Link>
        <Link
          href="/login"
          className="rounded-lg bg-primary px-3 py-1.5 font-medium text-primary-foreground transition-opacity hover:opacity-90"
        >
          {t("signIn")}
        </Link>
      </div>
    );
  }

  const current = readTeamId() ?? me.current_team_id;

  return (
    <div className="flex flex-wrap items-center justify-end gap-2 text-xs">
      {me.teams.length > 0 ? (
        <select
          aria-label={t("team")}
          value={current ?? ""}
          disabled={busy}
          onChange={(event) => void handleSwitchTeam(event.target.value)}
          className="rounded-lg border border-border bg-background/60 px-2 py-1.5 outline-none focus:border-primary/60"
        >
          {me.teams.map((team) => (
            <option key={team.id} value={team.id}>
              {team.name} · {team.role}
            </option>
          ))}
        </select>
      ) : (
        <form onSubmit={handleCreateTeam} className="flex items-center gap-1">
          <input
            name="teamName"
            required
            maxLength={64}
            placeholder={t("teamNamePlaceholder")}
            className="w-32 rounded-lg border border-border bg-background/60 px-2 py-1.5 outline-none focus:border-primary/60"
          />
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg border border-border px-2 py-1.5 transition-colors hover:border-primary/50 disabled:opacity-50"
          >
            {t("createTeam")}
          </button>
        </form>
      )}

      <span className="hidden text-muted-foreground sm:inline">
        {t("signedInAs")} <span className="text-foreground">{me.user.display_name}</span>
      </span>

      <button
        type="button"
        onClick={() => void handleSignOut()}
        disabled={busy}
        className="rounded-lg border border-border px-2 py-1.5 text-muted-foreground transition-colors hover:border-rose-500/40 hover:text-rose-300 disabled:opacity-50"
      >
        {t("signOut")}
      </button>
    </div>
  );
}
