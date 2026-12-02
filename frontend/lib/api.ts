/**
 * 后端 API 客户端。
 *
 * 两套访问方式，别混用：
 * - 服务端组件 / SSR：必须用内部绝对地址（容器网络 http://backend:8000）
 * - 浏览器组件：用相对路径 /api/v1（经 Next rewrite 或 Traefik 同源代理，无 CORS）
 */

export type DependencyStatus = "ok" | "failed";

export interface HealthResponse {
  status: "ok" | "degraded";
  version: string;
  environment: string;
  checks: Record<string, DependencyStatus>;
  latency_ms: Record<string, number>;
}

/** 服务端专用内部地址 */
const INTERNAL_BASE = process.env.API_BASE_URL ?? "http://backend:8000";

/** 浏览器侧基础路径 */
export const API_BASE_PATH = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api/v1";

/** 统一错误对象，对应 API_CONVENTIONS.md §3.3 错误包 */
export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, unknown>;
  readonly requestId?: string;

  constructor(
    code: string,
    message: string,
    status: number,
    details: Record<string, unknown> = {},
    requestId?: string,
  ) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.details = details;
    this.requestId = requestId;
  }
}

/**
 * 服务端读取健康状态。依赖不可用（503）时后端仍返回结构化 body，这里照常解析。
 * 完全连不上时返回 null，由页面展示「无法连接」。
 */
export async function getHealth(): Promise<HealthResponse | null> {
  try {
    const res = await fetch(`${INTERNAL_BASE}/health`, { cache: "no-store" });
    if (!res.ok && res.status !== 503) return null;
    return (await res.json()) as HealthResponse;
  } catch {
    return null;
  }
}

/**
 * 浏览器侧通用请求（Day 3 接 JWT 后在此注入 Authorization 与 401 自动刷新）。
 * 服务端组件不要调用本函数 —— 相对路径在 Node 环境无法解析。
 */
export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const res = await fetch(`${API_BASE_PATH}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init.headers ?? {}),
    },
  });

  if (res.status === 204) return undefined as T;

  const body = await res.json().catch(() => null);

  if (!res.ok) {
    const err = (body as { error?: Record<string, unknown> } | null)?.error ?? {};
    throw new ApiError(
      String(err.code ?? "INTERNAL_ERROR"),
      String(err.message ?? `请求失败（HTTP ${res.status}）`),
      res.status,
      (err.details as Record<string, unknown>) ?? {},
      err.request_id as string | undefined,
    );
  }

  return body as T;
}
