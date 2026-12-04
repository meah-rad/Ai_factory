export type BuildStatus = "pending" | "building" | "succeeded" | "failed" | "cancelled";

export interface BuildImage {
  id: string;
  team_id: string;
  project_id: string;
  version: number;
  tag: string;
  commit_sha: string | null;
  status: BuildStatus;
  error_code: string | null;
  image_id: string | null;
  size_bytes: number;
  duration_ms: number;
  created_at: string;
  finished_at: string | null;
  build_log: string;
}

export interface BuildList {
  items: BuildImage[];
}

export interface DockerfilePreview {
  path: string;
  source: "workspace" | "generated";
  stack: string;
  dockerfile: string;
}

export const isActiveBuild = (status: BuildStatus): boolean =>
  status === "pending" || status === "building";

export function formatBytes(bytes: number): string {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`;
}

export function shortImageId(imageId: string | null): string {
  if (!imageId) return "—";
  const value = imageId.replace(/^sha256:/, "");
  return value.slice(0, 12);
}
