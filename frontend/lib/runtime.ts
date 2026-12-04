export type RuntimeContainer = {
  deployment_id: string;
  container_name: string;
  image_ref: string;
  revision: number;
  url: string;
  port: number;
  deployment_status: string;
  container_status: string;
  exit_code: number;
  restart_count: number;
  started_at: string;
  cpu_pct: number;
  mem_mb: number;
  anomalies: string[];
};

export type RuntimeOverview = {
  items: RuntimeContainer[];
  sampled_at: string;
};

export type ContainerStat = {
  id: number;
  cpu_pct: number;
  mem_mb: number;
  net_rx_mb: number;
  net_tx_mb: number;
  sampled_at: string;
};

export type LogEntry = {
  id: number;
  ts: string | null;
  stream: string;
  message: string;
};

export type LogList = {
  deployment_id: string;
  container_name: string;
  items: LogEntry[];
  truncated: boolean;
};

export function formatSampleTime(value: string, locale: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(locale, {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}
