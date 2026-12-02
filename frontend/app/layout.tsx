import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "AI Software Factory",
  description:
    "把自然语言需求变成可运行、可部署、可迭代的软件：需求 → PRD → 任务 → 开发 → 测试 → 发布。",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
