export type DeployStatus = "pending" | "deploying" | "deployed" | "failed" | "stopped";

export type DeployTarget = {
  id: string;
  team_id: string;
  project_id: string;
  kind: "traefik" | "port";
  app_host: string;
  host_port: number;
  port: number;
  image_ref: string | null;
  env: Record<string, string>;
  enabled: boolean;
  last_deployment_id: string | null;
  last_deployed_at: string | null;
  created_at: string;
  updated_at: string | null;
};

export type Deployment = {
  id: string;
  team_id: string;
  project_id: string;
  target_id: string;
  revision: number;
  image_ref: string;
  container_name: string;
  port: number;
  url: string;
  status: DeployStatus;
  error_code: string | null;
  log: string;
  rolled_back_from: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};

export type DeploymentList = { items: Deployment[] };

export type DeployPlan = {
  target: DeployTarget | null;
  images: string[];
  ports_used: number[];
  statuses: DeployStatus[];
  base_domain: string;
};

export function isActiveDeploy(status: DeployStatus): boolean {
  return status === "pending" || status === "deploying";
}

export function envToLines(env: Record<string, string>): string {
  return Object.entries(env)
    .map(([key, value]) => `${key}=${value}`)
    .join("\n");
}

export function linesToEnv(text: string): Record<string, string> {
  const result: Record<string, string> = {};
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const index = line.indexOf("=");
    if (index <= 0) continue;
    result[line.slice(0, index).trim()] = line.slice(index + 1);
  }
  return result;
}
