"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";

import { ApiError, apiRequest } from "@/lib/api";
import { canRole, useTeamRole } from "@/lib/permissions";

interface Member {
  user_id: string;
  email: string;
  display_name: string;
  role: "editor" | "viewer";
  created_at: string;
}

interface MemberList {
  items: Member[];
}

function describe(error: unknown): string {
  return error instanceof ApiError ? error.message : String(error);
}

export default function ProjectMembersPage() {
  const t = useTranslations("projectMembers");
  const params = useParams<{ id: string }>();
  const projectId = params.id;
  const { role } = useTeamRole();
  const canManage = canRole(role, "team:manage");

  const [members, setMembers] = useState<Member[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiRequest<MemberList>(
        `/projects/${projectId}/members`,
        {},
        { auth: true },
      );
      setMembers(data.items);
      setError(null);
    } catch (err) {
      setError(describe(err));
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  async function addMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email") ?? "").trim();
    const memberRole = String(form.get("role") ?? "viewer");
    if (!email) return;
    setBusy(true);
    setError(null);
    try {
      await apiRequest(
        `/projects/${projectId}/members`,
        { method: "POST", body: JSON.stringify({ email, role: memberRole }) },
        { auth: true },
      );
      setNotice(t("added"));
      event.currentTarget.reset();
      await load();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function changeRole(member: Member, next: string) {
    setBusy(true);
    try {
      await apiRequest(
        `/projects/${projectId}/members/${member.user_id}`,
        { method: "PATCH", body: JSON.stringify({ role: next }) },
        { auth: true },
      );
      await load();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  async function removeMember(member: Member) {
    if (!window.confirm(t("confirmRemove", { email: member.email }))) return;
    setBusy(true);
    try {
      await apiRequest(
        `/projects/${projectId}/members/${member.user_id}`,
        { method: "DELETE" },
        { auth: true },
      );
      await load();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto w-full max-w-5xl space-y-6 px-6 py-8 lg:px-8">
      <section>
        <h1 className="text-2xl font-semibold tracking-tight">{t("title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{t("subtitle")}</p>
      </section>

      {error ? (
        <p className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
          {notice}
        </p>
      ) : null}

      <section className="card">
        <h2 className="text-base font-semibold">{t("hintTitle")}</h2>
        <p className="mt-2 text-sm text-muted-foreground">{t("hint")}</p>
      </section>

      {canManage ? (
        <form
          onSubmit={addMember}
          className="card flex flex-col gap-4 sm:flex-row sm:items-end"
        >
          <label className="flex-1">
            <span className="label">{t("email")}</span>
            <input
              name="email"
              type="email"
              required
              placeholder="member@example.com"
              className="input"
            />
          </label>
          <label>
            <span className="label">{t("role")}</span>
            <select
              name="role"
              defaultValue="viewer"
              className="input w-auto"
            >
              <option value="viewer">{t("roles.viewer")}</option>
              <option value="editor">{t("roles.editor")}</option>
            </select>
          </label>
          <button
            type="submit"
            disabled={busy}
            className="btn btn-primary"
          >
            {t("add")}
          </button>
        </form>
      ) : (
        <p className="card text-sm text-muted-foreground">
          {t("readOnly")}
        </p>
      )}

      <section className="overflow-hidden rounded-xl border border-border bg-card">
        <table className="table min-w-[560px]">
          <thead>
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
            ) : members.length === 0 ? (
              <tr>
                <td colSpan={4} className="px-4 py-6 text-muted-foreground">
                  {t("empty")}
                </td>
              </tr>
            ) : (
              members.map((member) => (
                <tr key={member.user_id} className="border-t border-border/60">
                  <td className="px-4 py-3">{member.display_name}</td>
                  <td className="px-4 py-3 text-muted-foreground">{member.email}</td>
                  <td className="px-4 py-3">
                    {canManage ? (
                      <select
                        value={member.role}
                        disabled={busy}
                        onChange={(event) => void changeRole(member, event.target.value)}
                        className="input w-auto py-1"
                      >
                        <option value="viewer">{t("roles.viewer")}</option>
                        <option value="editor">{t("roles.editor")}</option>
                      </select>
                    ) : (
                      t(`roles.${member.role}` as never)
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {canManage ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void removeMember(member)}
                        className="btn btn-secondary btn-sm text-rose-700"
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
    </main>
  );
}
