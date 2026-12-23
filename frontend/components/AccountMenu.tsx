"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";

import { Icon } from "@/components/Icon";
import { apiRequest } from "@/lib/api";
import { clearSession, readSession, readTeamId, writeTeamId } from "@/lib/session";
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
  is_superadmin: boolean;
  teams: TeamBrief[];
  current_team_id: string | null;
}
interface TeamAdmin {
  id: string;
  name: string;
  slug: string;
  default_locale: string;
  is_active: boolean;
  created_at: string;
  admin_user_id: string | null;
  member_count: number;
}
interface Member {
  user_id: string;
  email: string;
  display_name: string;
  locale: string;
  role: string;
  joined_at: string;
}

type Status = "loading" | "anonymous" | "ready";

function initials(name: string): string {
  const trimmed = name.trim();
  if (!trimmed) return "?";
  const words = trimmed.split(/\s+/);
  if (words.length === 1) return trimmed.slice(0, 2).toUpperCase();
  return (words[0][0] + words[words.length - 1][0]).toUpperCase();
}

export function AccountMenu() {
  const t = useTranslations("account");
  const router = useRouter();
  const [status, setStatus] = useState<Status>("loading");
  const [me, setMe] = useState<Me | null>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const [joinOpen, setJoinOpen] = useState(false);
  const [available, setAvailable] = useState<TeamBrief[]>([]);
  const [adminOpen, setAdminOpen] = useState(false);
  const [teamMembersOpen, setTeamMembersOpen] = useState(false);
  const [adminTeams, setAdminTeams] = useState<TeamAdmin[]>([]);
  const [selectedAdminTeam, setSelectedAdminTeam] = useState<string>("");
  const [members, setMembers] = useState<Member[]>([]);
  const [newTeamName, setNewTeamName] = useState("");
  const wrapRef = useRef<HTMLDivElement>(null);

  async function loadMe(): Promise<Me | null> {
    if (!readSession()) { setStatus("anonymous"); return null; }
    try {
      const data = await apiRequest<Me>("/auth/me", {}, { auth: true });
      setMe(data);
      if (data.current_team_id) writeTeamId(data.current_team_id);
      setStatus("ready");
      return data;
    } catch {
      setStatus("anonymous");
      return null;
    }
  }

  useEffect(() => { void loadMe(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open && !joinOpen && !adminOpen && !teamMembersOpen) return;
    function onPointerDown(event: MouseEvent) {
      if (!wrapRef.current?.contains(event.target as Node)) { setOpen(false); setJoinOpen(false); setAdminOpen(false); setTeamMembersOpen(false); }
    }
    function onKey(event: KeyboardEvent) { if (event.key === "Escape") { setOpen(false); setJoinOpen(false); setAdminOpen(false); setTeamMembersOpen(false); } }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onPointerDown); document.removeEventListener("keydown", onKey); };
  }, [open, joinOpen, adminOpen, teamMembersOpen]);

  async function openJoin() {
    setBusy(true);
    try {
      const teams = await apiRequest<TeamBrief[]>("/teams/available", {}, { auth: true });
      setAvailable(teams);
      setJoinOpen(true);
    } finally { setBusy(false); }
  }

  async function handleJoin(teamId: string) {
    setBusy(true);
    try {
      const team = await apiRequest<TeamBrief>("/teams/join", { method: "POST", body: JSON.stringify({ team_id: teamId }) }, { auth: true });
      writeTeamId(team.id);
      await loadMe();
      setJoinOpen(false);
      setOpen(false);
      window.location.reload();
    } finally { setBusy(false); }
  }

  async function openAdmin() {
    setBusy(true);
    try {
      const teams = await apiRequest<TeamAdmin[]>("/teams/platform", {}, { auth: true });
      setAdminTeams(teams);
      setSelectedAdminTeam(teams[0]?.id ?? "");
      if (teams[0]) await loadMembers(teams[0].id);
      setAdminOpen(true);
    } finally { setBusy(false); }
  }

  async function loadMembers(teamId: string) {
    if (!teamId) { setMembers([]); return; }
    const result = await apiRequest<{ items: Member[] }>(`/teams/platform/${teamId}/members`, {}, { auth: true });
    setMembers(result.items);
  }

  async function createTeam() {
    const name = newTeamName.trim();
    if (!name) return;
    setBusy(true);
    try {
      await apiRequest("/teams/platform", { method: "POST", body: JSON.stringify({ name }) }, { auth: true });
      setNewTeamName("");
      const teams = await apiRequest<TeamAdmin[]>("/teams/platform", {}, { auth: true });
      setAdminTeams(teams);
      const id = teams[teams.length - 1]?.id ?? "";
      setSelectedAdminTeam(id);
      await loadMembers(id);
    } finally { setBusy(false); }
  }

  async function renameTeam(team: TeamAdmin) {
    const name = window.prompt(t("teamRenamePrompt"), team.name)?.trim();
    if (!name || name === team.name) return;
    setBusy(true);
    try {
      await apiRequest(`/teams/platform/${team.id}`, { method: "PATCH", body: JSON.stringify({ name }) }, { auth: true });
      const teams = await apiRequest<TeamAdmin[]>("/teams/platform", {}, { auth: true });
      setAdminTeams(teams);
    } finally { setBusy(false); }
  }

  async function disableTeam(team: TeamAdmin) {
    if (!window.confirm(t("teamDisableConfirm", { name: team.name }))) return;
    setBusy(true);
    try {
      await apiRequest(`/teams/platform/${team.id}`, { method: "DELETE" }, { auth: true });
      const teams = await apiRequest<TeamAdmin[]>("/teams/platform", {}, { auth: true });
      setAdminTeams(teams);
      if (selectedAdminTeam === team.id) { setSelectedAdminTeam(""); setMembers([]); }
    } finally { setBusy(false); }
  }

  async function transferAdmin(userId: string) {
    if (!selectedAdminTeam || !window.confirm(t("transferAdminConfirm"))) return;
    setBusy(true);
    try {
      await apiRequest(`/teams/platform/${selectedAdminTeam}/transfer-admin`, { method: "POST", body: JSON.stringify({ user_id: userId }) }, { auth: true });
      await loadMembers(selectedAdminTeam);
      const teams = await apiRequest<TeamAdmin[]>("/teams/platform", {}, { auth: true });
      setAdminTeams(teams);
    } finally { setBusy(false); }
  }

  async function openTeamMembers(teamId: string) {
    if (!teamId) return;
    setBusy(true);
    try {
      const result = await apiRequest<{ items: Member[] }>(`/teams/${teamId}/members`, {}, { auth: true, teamId });
      setMembers(result.items);
      setTeamMembersOpen(true);
    } finally { setBusy(false); }
  }

  async function handleSignOut() {
    setTeamMembersOpen(false);
    setBusy(true);
    const session = readSession();
    try {
      if (session) await apiRequest("/auth/logout", { method: "POST", body: JSON.stringify({ refresh_token: session.refreshToken }) }, { auth: true });
    } catch { /* local logout still wins */ }
    clearSession(); setMe(null); setStatus("anonymous"); setBusy(false); setOpen(false); router.refresh();
  }

  if (status === "loading") return <div className="h-9 w-9 animate-pulse rounded-full bg-muted" />;
  if (status === "anonymous" || !me) return <div className="flex items-center gap-2"><Link href="/register" className="hidden text-sm font-medium text-muted-foreground hover:text-foreground sm:inline">{t("signUp")}</Link><Link href="/login" className="btn btn-primary btn-sm">{t("signIn")}</Link></div>;

  const current = readTeamId() ?? me.current_team_id;
  const currentTeam = me.teams.find((team) => team.id === current);

  return (
    <div ref={wrapRef} className="relative">
      <button type="button" onClick={() => setOpen((value) => !value)} aria-expanded={open} aria-haspopup="menu" className="flex items-center gap-2 rounded-full border border-border bg-card py-1 pl-1 pr-2.5 transition-colors hover:bg-muted">
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">{initials(me.user.display_name)}</span>
        <span className="hidden max-w-[10rem] truncate text-sm font-medium md:inline">{me.user.display_name}</span>
        <Icon name="chevron" className="hidden h-4 w-4 text-muted-foreground sm:block" />
      </button>

      {open && !joinOpen && !adminOpen && !teamMembersOpen && <div role="menu" className="absolute right-0 z-50 mt-2 w-80 rounded-xl border border-border bg-card p-1.5 shadow-pop">
        <div className="px-2.5 py-2"><p className="truncate text-sm font-semibold">{me.user.display_name}</p><p className="truncate text-sm text-muted-foreground">{me.user.email}</p><p className="mt-1 break-all font-mono text-[11px] text-muted-foreground">{me.user.id}</p></div>
        <div className="my-1 border-t border-border" />
        <div className="px-2.5 py-2">
          <p className="mb-1.5 text-sm font-medium uppercase tracking-wide text-muted-foreground">{t("team")}</p>
          {currentTeam ? <div className="rounded-lg bg-muted px-3 py-2"><p className="font-medium">{currentTeam.name} · {currentTeam.role}</p><p className="mt-1 break-all font-mono text-[11px] text-muted-foreground">{currentTeam.id}</p><p className="mt-1 text-xs text-muted-foreground">{t("teamImmutable")}</p></div> : <div className="space-y-2"><p className="text-sm text-muted-foreground">{t("noTeam")}</p>{!me.is_superadmin && <button type="button" disabled={busy} onClick={() => void openJoin()} className="btn btn-secondary btn-sm w-full">{t("joinTeam")}</button>}</div>}
          {(currentTeam?.role === "owner" || currentTeam?.role === "admin") && <button type="button" disabled={busy} onClick={() => void openTeamMembers(currentTeam.id)} className="btn btn-secondary btn-sm mt-2 w-full">{t("teamMembers")}</button>}
          {me.is_superadmin && <button type="button" disabled={busy} onClick={() => void openAdmin()} className="btn btn-secondary btn-sm mt-2 w-full">{t("teamManagement")}</button>}
        </div>
        <div className="my-1 border-t border-border" />
        <button type="button" role="menuitem" onClick={() => void handleSignOut()} disabled={busy} className="w-full rounded-md px-2.5 py-2 text-left text-sm text-rose-700 transition-colors hover:bg-rose-50 disabled:opacity-50">{t("signOut")}</button>
      </div>}

      {joinOpen && <div className="absolute right-0 z-50 mt-2 w-80 rounded-xl border border-border bg-card p-4 shadow-pop"><div className="flex items-center justify-between"><h3 className="font-semibold">{t("joinTeam")}</h3><button type="button" onClick={() => setJoinOpen(false)} className="text-muted-foreground">×</button></div><p className="mt-1 text-xs text-muted-foreground">{t("teamImmutable")}</p><div className="mt-3 max-h-64 space-y-2 overflow-auto">{available.length ? available.map((team) => <button key={team.id} type="button" disabled={busy} onClick={() => void handleJoin(team.id)} className="w-full rounded-lg border border-border px-3 py-2 text-left hover:bg-muted"><span className="font-medium">{team.name}</span><span className="block text-xs text-muted-foreground">{team.slug}</span></button>) : <p className="text-sm text-muted-foreground">{t("noAvailableTeams")}</p>}</div></div>}

      {teamMembersOpen && <div className="absolute right-0 z-50 mt-2 w-[min(90vw,30rem)] rounded-xl border border-border bg-card p-4 shadow-pop"><div className="flex items-center justify-between"><h3 className="font-semibold">{t("teamMembers")}</h3><button type="button" onClick={() => setTeamMembersOpen(false)} className="text-muted-foreground">×</button></div><p className="mt-1 text-xs text-muted-foreground">{currentTeam?.name}</p><div className="mt-3 max-h-80 space-y-2 overflow-auto">{members.length ? members.map((member) => <div key={member.user_id} className="rounded-lg border border-border px-3 py-2 text-xs"><p className="truncate font-medium">{member.display_name}</p><p className="truncate text-muted-foreground">{member.email} · {member.role}</p><p className="mt-1 break-all font-mono text-[10px] text-muted-foreground">{member.user_id}</p></div>) : <p className="text-sm text-muted-foreground">{t("emptyMembers")}</p>}</div></div>}

      {adminOpen && <div className="absolute right-0 z-50 mt-2 w-[min(90vw,30rem)] rounded-xl border border-border bg-card p-4 shadow-pop"><div className="flex items-center justify-between"><h3 className="font-semibold">{t("teamManagement")}</h3><button type="button" onClick={() => setAdminOpen(false)} className="text-muted-foreground">×</button></div><div className="mt-3 flex gap-2"><input value={newTeamName} onChange={(event) => setNewTeamName(event.target.value)} placeholder={t("teamNamePlaceholder")} maxLength={64} className="input h-9 min-w-0 flex-1 text-sm"/><button type="button" disabled={busy || !newTeamName.trim()} onClick={() => void createTeam()} className="btn btn-secondary btn-sm shrink-0">{t("createTeam")}</button></div><div className="mt-3 max-h-80 space-y-2 overflow-auto">{adminTeams.map((team) => <div key={team.id} className={`rounded-lg border px-3 py-2 ${team.is_active ? "border-border" : "border-dashed border-muted-foreground/40 opacity-60"}`}><div className="flex items-start justify-between gap-2"><button type="button" className="min-w-0 text-left" onClick={() => { setSelectedAdminTeam(team.id); void loadMembers(team.id); }}><p className="truncate font-medium">{team.name}</p><p className="text-xs text-muted-foreground">{team.member_count} {t("members")} · {team.is_active ? t("active") : t("inactive")}</p></button><div className="flex shrink-0 gap-1"><button type="button" disabled={busy} onClick={() => void renameTeam(team)} className="btn-ghost px-2 text-xs">{t("renameTeam")}</button>{team.is_active && <button type="button" disabled={busy} onClick={() => void disableTeam(team)} className="btn-ghost px-2 text-xs text-rose-700">{t("disableTeam")}</button>}</div></div>{selectedAdminTeam === team.id && <div className="mt-2 border-t border-border pt-2">{members.length ? <div className="space-y-1">{members.map((member) => <div key={member.user_id} className="flex items-center justify-between gap-2 text-xs"><span className="min-w-0 truncate">{member.display_name} · {member.email}<span className="ml-1 text-muted-foreground">({member.role})</span></span>{member.role !== "owner" && team.is_active && <button type="button" disabled={busy} onClick={() => void transferAdmin(member.user_id)} className="btn-ghost shrink-0 px-2 text-xs">{t("transferAdmin")}</button>}</div>)}</div> : <p className="text-xs text-muted-foreground">{t("emptyMembers")}</p>}<p className="mt-2 text-[11px] text-muted-foreground">{t("platformCaretaker")}</p></div>}</div>)}</div></div>}
    </div>
  );
}
