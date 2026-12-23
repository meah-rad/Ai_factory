import createMiddleware from "next-intl/middleware";

import { defaultLocale, locales } from "@/lib/locales";

/**
 * 语言路由协商：
 * 1. 已有 `/zh-CN`、`/en`、`/vi` 前缀 → 直接放行；
 * 2. 否则统一按平台默认语言重定向（当前为简体中文）；
 * 3. 无前缀的根路径 `/` 也会被重定向到 `<默认语言>/`。
 *
 * matcher 必须放过 `/api/*`（走后端反代）与 `/health`（Docker 健康检查），
 * 否则健康检查会被 307 到 `/zh-CN/health` 而失败。
 */
export default createMiddleware({
  locales,
  defaultLocale,
  localePrefix: "always",
  localeDetection: false,
  localeCookie: {
    name: "NEXT_LOCALE",
    maxAge: 60 * 60 * 24 * 365,
    sameSite: "lax",
  },
});

export const config = {
  matcher: ["/((?!api|health|_next|_vercel|.*\\..*).*)"],
};
