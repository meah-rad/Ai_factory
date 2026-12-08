export interface AuditLog {
  id: string;
  team_id: string | null;
  user_id: string | null;
  user_email: string | null;
  action: string;
  method: string;
  path: string;
  status_code: number;
  ip: string | null;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface AuditLogList {
  items: AuditLog[];
  total: number;
}
