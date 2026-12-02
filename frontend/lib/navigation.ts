import { createSharedPathnamesNavigation } from "next-intl/navigation";

import { locales } from "@/lib/locales";

/**
 * 语言感知的导航封装：`Link` 会自动带上当前语言前缀，`usePathname()` 返回
 * **不含**语言前缀的路径，因此切语言时只需 `router.replace(pathname, {locale})`。
 */
export const { Link, redirect, usePathname, useRouter } =
  createSharedPathnamesNavigation({ locales });
