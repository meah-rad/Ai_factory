import createNextIntlPlugin from "next-intl/plugin";

const withNextIntl = createNextIntlPlugin("./i18n/request.ts");

/** @type {import('next').NextConfig} */

// 后端内部地址：服务端渲染与 rewrite 都走容器网络，浏览器侧不感知
const backendUrl = process.env.API_BASE_URL ?? "http://backend:8000";

const nextConfig = {
  // 产出最小运行镜像（Dockerfile 只拷贝 .next/standalone）
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,

  // Agent 单次执行要几十秒（推理模型实测 50–70s），Next 的 rewrite 代理默认会在
  // 30s 左右以 `socket hang up / ECONNRESET` 断开，浏览器只看到 500。
  // 这里放宽到 3 分钟；Day 8 起执行改为异步任务，请求本身就变短了。
  experimental: {
    proxyTimeout: 180_000,
  },
  // Old workspace bookmarks lead to the console; the Agent APIs remain available.
  async redirects() {
    const section = ":section(analytics|graphs|market|projects|settings|templates)";
    return [
      { source: `/${section}/:rest*`, destination: "/", permanent: false },
      { source: `/:locale/${section}/:rest*`, destination: "/:locale", permanent: false },
    ];
  },
  // 同源代理：浏览器访问 /api/v1/* → 后端，避免 CORS 与 cookie 跨域问题
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${backendUrl}/api/v1/:path*`,
      },
      {
        source: "/health",
        destination: `${backendUrl}/health`,
      },
    ];
  },
};

export default withNextIntl(nextConfig);
