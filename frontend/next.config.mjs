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

  // 同源代理：浏览器访问 /api/v1/* → 后端，避免 CORS 与 cookie 跨域问题
  // （生产环境由 Traefik 在同一域名下分流，路径保持不变）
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
