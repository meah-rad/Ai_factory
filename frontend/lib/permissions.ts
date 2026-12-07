"use client";

import { useEffect, useState } from "react";

import { apiRequest } from "@/lib/api";

export type TeamRole = "owner" | "admin" | "member" | "viewer";

const CAPS: Record<TeamRole, ReadonlySet<string>> = {
  owner: new Set([
    "project:read",
    "project:write",
    "deploy:execute",
    "model:admin",
    "skill:write",
    "analytics:read",
    "analytics:export",
    "team:manage",
  ]),
  admin: new Set([
    "project:read",
    "project:write",
    "deploy:execute",
    "model:admin",
    "skill:write",
    "analytics:read",
    "analytics:export",
    "team:manage",
  ]),
  member: new Set(["project:read", "project:write", "deploy:execute", "analytics:read"]),
  viewer: new Set(["project:read", "analytics:read"]),
};

/** 与后端 core/rbac.py 的 PERMISSION_MATRIX 对齐；只用于隐藏入口，不作为安全边界。 */
export function canRole(role: TeamRole | null, permission: string): boolean {
  return role !== null && CAPS[role].has(permission);
}

interface Me {
  teams: { id: string; role: TeamRole }[];
  current_team_id: string | null;
}

let cached: Promise<TeamRole | null> | null = null;

async function fetchRole(): Promise<TeamRole | null> {
  try {
    const me = await apiRequest<Me>("/auth/me", {}, { auth: true });
    const team = me.teams.find((item) => item.id === me.current_team_id) ?? me.teams[0];
    return team?.role ?? null;
  } catch {
    return null;
  }
}

export function useTeamRole(): { role: TeamRole | null; loading: boolean } {
  const [role, setRole] = useState<TeamRole | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    cached = cached ?? fetchRole();
    let mounted = true;
    void cached.then((value) => {
      if (mounted) {
        setRole(value);
        setLoading(false);
      }
    });
    return () => {
      mounted = false;
    };
  }, []);

  return { role, loading };
}

export function resetRoleCache(): void {
  cached = null;
}
