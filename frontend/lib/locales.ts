/**
 * 语言清单（前端侧的唯一入口）。
 *
 * 数据来自 `config/locales.json` —— 它是 `scripts/sync-locales.ps1` 从后端
 * `GET /api/v1/i18n/locales` 拉取的**构建期快照**。
 *
 * 为什么要快照而不是每次请求后端：
 * - middleware 在边缘运行时执行，不能连数据库；
 * - 语言清单变更是「部署级」事件（要一起上词典文件），不是运行时随机事件。
 *
 * 一致性由 `scripts/check-i18n.ps1` 保证：快照与注册表不一致时自检失败。
 * 因此前端代码里**不允许**出现写死的语言数组，一律从这里取。
 */

import snapshot from "@/config/locales.json";

export interface LocaleEntry {
  code: string;
  native_name: string;
  english_name: string;
  direction: string;
  fallback_code: string | null;
  is_default: boolean;
}

export const localeEntries: LocaleEntry[] = snapshot.items;
export const locales: string[] = snapshot.items.map((item) => item.code);
export const defaultLocale: string = snapshot.default_locale;

export function isSupportedLocale(value: string): boolean {
  return locales.includes(value);
}

export function getLocaleEntry(code: string): LocaleEntry | undefined {
  return localeEntries.find((item) => item.code === code);
}

/** 该语言的行文方向；未知语言按 ltr 处理，避免整页塌掉。 */
export function getDirection(code: string): "ltr" | "rtl" {
  return getLocaleEntry(code)?.direction === "rtl" ? "rtl" : "ltr";
}
