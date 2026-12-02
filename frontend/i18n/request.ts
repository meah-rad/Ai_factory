import type { AbstractIntlMessages } from "next-intl";
import { getRequestConfig } from "next-intl/server";

import { messagesByLocale } from "@/i18n/messages.generated";
import { defaultLocale, isSupportedLocale } from "@/lib/locales";

/**
 * 请求级语言解析（next-intl v3 `i18n/request.ts` 约定）。
 *
 * 路由层已经保证 `[locale]` 段是注册表里的语言，这里再兜一层：
 * 非法段回退默认语言，而不是抛异常让整页 500。
 *
 * 词典通过 `messages.generated.ts` 静态导入 —— 打包器必须能静态看到路径，
 * 所以不能用 `import(\`../messages/${locale}.json\`)` 这种动态表达式。
 */
export default getRequestConfig(async ({ requestLocale }) => {
  const requested = await requestLocale;
  const locale =
    requested && isSupportedLocale(requested) ? requested : defaultLocale;

  const messages = (
    messagesByLocale as unknown as Record<string, AbstractIntlMessages>
  )[locale];

  return {
    locale,
    // 时区固定 UTC：服务端渲染与客户端水合必须得到同一个时间字符串
    timeZone: "UTC",
    messages,
  };
});
