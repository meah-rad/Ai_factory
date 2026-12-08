"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useTranslations } from "next-intl";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { Link } from "@/lib/navigation";
import { canRole, useTeamRole } from "@/lib/permissions";
import { readTeamId } from "@/lib/session";

interface Member {
  user_id: string;
  email: string;
  display_name: string;
  role: "owner" | "admin" | "member" | "viewer";
  joined_at: string;
}

interface MemberList {
  items: Member[];
}

interface Team {
  id: string;
  name: string;
  slug: string;
}

function describe(error: unknown): string {
  return error instanceof ApiError ? error.message : String(error);
}

export default function TeamSettingsPage() {
  const t = useTranslations("team");
  const { role } = useTeamRole();
  const canManage = canRole(role, "team:manage");

  const [teamId, setTeamId] = useState<string | null>(null);
  const [teamName, setTeamName] = useState("");
  const [members, setMembers] = useState<Member[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (id: string) => {
    setLoading(true);
    try {
      const [teams, list] = await Promise.all([
        apiRequest<Team[]>("/teams", {}, { auth: true }),
        apiRequest<MemberList>(`/teams/${id}/members`, {}, { auth: true }),
      ]);
      setTeamName(teams.find((item) => item.id === id)?.name ?? "");
      setMembers(list.items);
      setError(null);
    } catch (err) {
      setError(describe(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const id = readTeamId();
    setTeamId(id);
    if (!id) {
      setLoading(false);
      return;
    }
    void load(id);
  }, [load]);

  async function addMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!teamId) return;
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email") ?? "").trim();
    const memberRole = String(form.get("role") ?? "member");
    if (!email) return;
    setBusy(true);
    try {
      await apiRequest(
        `/teams/${teamId}/members`,
        { method: "POST", body: JSON.stringify({ email, role: memberRole }) },
        { auth: true },
      );
      event.currentTarget.reset();
      await load(teamId);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function changeRole(member: Member, next: string) {
    if (!teamId) return;
    setBusy(true);
    try {
      await apiRequest(
        `/teams/${teamId}/members/${member.user_id}`,
        { method: "PATCH", body: JSON.stringify({ role: next }) },
        { auth: true },
      );
      await load(teamId);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function removeMember(member: Member) {
    if (!teamId) return;
    if (!window.confirm(t("confirmRemove", { email: member.email }))) return;
    setBusy(true);
    try {
      await apiRequest(
        `/teams/${teamId}/members/${member.user_id}`,
        { method: "DELETE" },
        { auth: true },
      );
      await load(teamId);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader />
      <section className="mt-10">
        <h1 className="text-2xl font-semibold tracking-tight">{t("title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {teamName || t("subtitle")}
        </p>
        <Link
          href="/settings/audit"
          className="mt-3 inline-block rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-white/5"
        >
          {t("auditLink")}
        </Link>
      </section>

      {error ? (
        <p className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </p>
      ) : null}

      <section className="rounded-2xl border border-border bg-surface/60 p-5 text-sm text-muted-foreground">
        {t("roleHint")}
      </section>

      {canManage ? (
        <form
          onSubmit={addMember}
          className="flex flex-col gap-3 rounded-2xl border border-border bg-surface/60 p-5 sm:flex-row sm:items-end"
        >
          <label className="flex-1 text-sm">
            <span className="mb-1 block text-muted-foreground">{t("email")}</span>
            <input
              name="email"
              type="email"
              required
              className="w-full rounded-lg border border-border bg-background px-3 py-2"
            />
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-muted-foreground">{t("role")}</span>
            <select
              name="role"
              defaultValue="member"
              className="rounded-lg border border-border bg-background px-3 py-2"
            >
              <option value="viewer">{t("roles.viewer")}</option>
              <option value="member">{t("roles.member")}</option>
              <option value="admin">{t("roles.admin")}</option>
            </select>
          </label>
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground disabled:opacity-50"
          >
            {t("invite")}
          </button>
        </form>
      ) : null}

      <section className="overflow-hidden rounded-2xl border border-border">
        <table className="w-full text-sm">
          <thead className="bg-surface/80 text-left text-xs text-muted-foreground">
            <tr>
              <th className="px-4 py-3">{t("name")}</th>
              <th className="px-4 py-3">{t("email")}</th>
              <th className="px-4 py-3">{t("role")}</th>
              <th className="px-4 py-3" />
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={4} className="px-4 py-6 text-muted-foreground">
                  {t("loading")}
                </td>
              </tr>
            ) : (
              members.map((member) => (
                <tr key={member.user_id} className="border-t border-border/60">
                  <td className="px-4 py-3">{member.display_name}</td>
                  <td className="px-4 py-3 text-muted-foreground">{member.email}</td>
                  <td className="px-4 py-3">
                    {canManage && member.role !== "owner" ? (
                      <select
                        value={member.role}
                        disabled={busy}
                        onChange={(event) => void changeRole(member, event.target.value)}
                        className="rounded-lg border border-border bg-background px-2 py-1"
                      >
                        <option value="viewer">{t("roles.viewer")}</option>
                        <option value="member">{t("roles.member")}</option>
                        <option value="admin">{t("roles.admin")}</option>
                      </select>
                    ) : (
                      t(`roles.${member.role}` as never)
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {canManage && member.role !== "owner" ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void removeMember(member)}
                        className="rounded-lg border border-rose-500/40 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10"
                      >
                        {t("remove")}
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </section>
    </div>
  );
}
