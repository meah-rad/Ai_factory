/**
 * 后端 API 客户端。
 *
 * 两套访问方式，别混用：
 * - 服务端组件 / SSR：必须用内部绝对地址（容器网络 http://backend:8000）
 * - 浏览器组件：用相对路径 /api/v1（经 Next rewrite 或 Traefik 同源代理，无 CORS）
 */

import {
  clearSession,
  readSession,
  readTeamId,
  writeSession,
  type TokenPairLike,
} from "@/lib/session";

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
 * 浏览器侧通用请求（匿名或带令牌）。
 *
 * `auth: true` 时会附带 `Authorization` 与 `X-Team-Id`，并在收到 401 时**只重试一次**：
 * 用 refresh token 换新的一对令牌后重放原请求。刷新失败则清空会话并抛 UNAUTHENTICATED，
 * 由调用方决定跳登录页还是就地提示。
 *
 * 服务端组件不要调用本函数 —— 相对路径在 Node 环境无法解析。
 */
export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
  options: { auth?: boolean; teamId?: string | null } = {},
): Promise<T> {
  const auth = options.auth ?? false;
  let refreshed = false;

  for (;;) {
    const session = auth ? readSession() : null;
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      ...((init.headers as Record<string, string> | undefined) ?? {}),
    };

    if (session) headers.Authorization = `Bearer ${session.accessToken}`;
    if (auth) {
      const teamId = options.teamId === undefined ? readTeamId() : options.teamId;
      if (teamId) headers["X-Team-Id"] = teamId;
    }

    const res = await fetch(`${API_BASE_PATH}${path}`, {
      ...init,
      headers,
      cache: "no-store",
    });

    if (res.status === 401 && auth && session && !refreshed) {
      refreshed = true;
      if (await refreshSession()) continue;
    }

    return parseResponse<T>(res);
  }
}

/** 用 refresh token 换新令牌；同一时刻只发一次（并发 401 会共享同一个 Promise）。 */
let inFlightRefresh: Promise<boolean> | null = null;

export async function refreshSession(): Promise<boolean> {
  const session = readSession();
  if (!session) return false;
  if (inFlightRefresh) return inFlightRefresh;

  const task = (async () => {
    try {
      const res = await fetch(`${API_BASE_PATH}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: session.refreshToken }),
        cache: "no-store",
      });
      if (!res.ok) {
        clearSession();
        return false;
      }
      const pair = (await res.json()) as TokenPairLike;
      writeSession(pair);
      return true;
    } catch {
      // 网络失败不清会话：离线重连后仍可继续用刷新令牌
      return false;
    }
  })();

  inFlightRefresh = task;
  try {
    return await task;
  } finally {
    inFlightRefresh = null;
  }
}

async function parseResponse<T>(res: Response): Promise<T> {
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
