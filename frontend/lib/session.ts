/**
 * 浏览器端会话存储。
 *
 * 为什么用 localStorage：V1.0 前端只有少量客户端交互，令牌放 httpOnly cookie 需要后端
 * 再处理 CSRF 与 SameSite 组合（见 ADR-017），Day 26 安全加固时再换。
 * 代价如实记录：任何 XSS 都能读走令牌；因此禁止把用户输入当 HTML 渲染。
 *
 * 所有函数都做了 SSR 守卫 —— 服务端渲染时 `window` 不存在，返回空值而不是抛错。
 */

export interface StoredSession {
  accessToken: string;
  refreshToken: string;
  /** access token 到期时间（unix 毫秒） */
  accessExpiresAt: number;
}

/** 后端 TokenOut 的最小结构，避免 session 反向依赖 api.ts 造成循环 import */
export interface TokenPairLike {
  access_token: string;
  access_expires_in: number;
  refresh_token: string;
  refresh_expires_in: number;
}

export const SESSION_KEY = "aif.session";
const TEAM_KEY = "aif.team_id";

function storage(): Storage | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage;
  } catch {
    // 隐私模式下 localStorage 可能直接抛异常
    return null;
  }
}

export function readSession(): StoredSession | null {
  const store = storage();
  if (!store) return null;
  const raw = store.getItem(SESSION_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Partial<StoredSession>;
    if (!parsed.accessToken || !parsed.refreshToken) return null;
    return {
      accessToken: parsed.accessToken,
      refreshToken: parsed.refreshToken,
      accessExpiresAt: Number(parsed.accessExpiresAt ?? 0),
    };
  } catch {
    return null;
  }
}

export function writeSession(pair: TokenPairLike): StoredSession {
  const session: StoredSession = {
    accessToken: pair.access_token,
    refreshToken: pair.refresh_token,
    accessExpiresAt: Date.now() + pair.access_expires_in * 1000,
  };
  storage()?.setItem(SESSION_KEY, JSON.stringify(session));
  return session;
}

export function clearSession(): void {
  const store = storage();
  if (!store) return;
  store.removeItem(SESSION_KEY);
  store.removeItem(TEAM_KEY);
}

export function readTeamId(): string | null {
  return storage()?.getItem(TEAM_KEY) ?? null;
}

export function writeTeamId(teamId: string | null): void {
  const store = storage();
  if (!store) return;
  if (teamId) store.setItem(TEAM_KEY, teamId);
  else store.removeItem(TEAM_KEY);
}
