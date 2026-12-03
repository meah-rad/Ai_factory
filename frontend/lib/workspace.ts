export interface WorkspaceInfo {
  project_id: string;
  path: string;
  initialized: boolean;
  branch: string | null;
  head: string | null;
}

export type TreeEntryKind = "file" | "dir";

export interface TreeEntry {
  path: string;
  name: string;
  kind: TreeEntryKind;
  size?: number | null;
}

export interface Tree {
  path: string;
  entries: TreeEntry[];
  truncated: boolean;
}

export interface FileContent {
  path: string;
  size: number;
  content: string;
  truncated: boolean;
}

export interface GitStatusEntry {
  status: string;
  path: string;
}

export interface GitStatus {
  branch: string;
  dirty: boolean;
  entries: GitStatusEntry[];
}

export interface GitCommit {
  sha: string;
  subject: string;
  author: string;
  committed_at: string;
}

export interface GitLog {
  entries: GitCommit[];
}

export function formatBytes(size: number | null | undefined): string {
  if (size === null || size === undefined) return "—";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}
