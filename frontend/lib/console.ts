export interface Me {
  timezone: string;
  user: { id: string; display_name: string; email: string };
  is_superadmin: boolean;
}

export interface AppRow {
  project_id: string;
  name: string;
  project_status: string;
  team_id: string;
  team: string;
  deployment_id: string | null;
  status: "deployed" | "stopped" | "unpublished";
  revision: number | null;
  url: string | null;
  host_port: number | null;
  deployed_at: string | null;
  pv: number;
  uv: number;
  errors: number;
  cpu_pct: number | null;
  mem_mb: number | null;
  net_rx_mb: number | null;
  net_tx_mb: number | null;
  sampled_at: string | null;
  creator_id?: string | null;
  deployer_id?: string | null;
  latest_deployer_id?: string | null;
  latest_status?: string | null;
}

export interface Overview {
  projects: AppRow[];
  users: (Me["user"] & { is_active: boolean; is_superadmin: boolean })[];
  teams: { id: string; name: string; slug: string; is_active: boolean }[];
  memberships: { team_id: string; user_id: string; role: string }[];
  collaborators: { project_id: string; user_id: string; role: string }[];
}

export function related(row: AppRow, userId: string, data: Overview) {
  return [row.creator_id, row.deployer_id, row.latest_deployer_id].includes(userId) ||
    data.collaborators.some((c) => c.project_id === row.project_id && c.user_id === userId);
}

export const accountScope = { auth: true, teamId: null };
