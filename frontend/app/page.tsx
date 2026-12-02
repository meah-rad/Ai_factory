import { getHealth } from "@/lib/api";

// 健康状态实时读取，不在构建期固化
export const dynamic = "force-dynamic";

const PIPELINE = [
  "需求",
  "PRD",
  "任务 DAG",
  "Agent 开发",
  "测试修复",
  "镜像构建",
  "发布上线",
];

const DAY1_DELIVERED = [
  "Git 仓库与目录骨架（docs / frontend / backend / agents / skills / templates / workers / sandbox / deploy / tests）",
  "ARCHITECTURE.md：14 条 ADR + 分层依赖规则 + 安全边界",
  "MODULES.md：M01–M11 拥有表、对外 service 接口、跨模块禁令",
  "API_CONVENTIONS.md：错误包、状态码矩阵、双分页、SSE、39 个错误码、i18n 约定",
  "ADR-015 三语方案（zh-CN / en / vi）+ ADR-016 应用使用分析与运营",
  "docker-compose.yml：PostgreSQL / Redis / Backend / Frontend 四服务带健康检查",
];

const DAY2_NEXT = [
  "Next.js 接入 Tailwind + shadcn/ui，建立应用布局与导航",
  "FastAPI 中间件与统一错误处理收口，Alembic 初始化",
  "import-linter 契约：把分层规则变成 CI 检查",
  "前端 lib/api.ts 客户端联调后端",
];

type CheckState = "ok" | "failed" | "unknown";

function StatusRow({
  label,
  detail,
  state,
}: {
  label: string;
  detail: string;
  state: CheckState;
}) {
  const tone =
    state === "ok"
      ? "bg-emerald-400 shadow-[0_0_12px] shadow-emerald-400/60"
      : state === "failed"
        ? "bg-rose-500 shadow-[0_0_12px] shadow-rose-500/60"
        : "bg-amber-400 shadow-[0_0_12px] shadow-amber-400/60";

  const text =
    state === "ok"
      ? "text-emerald-300"
      : state === "failed"
        ? "text-rose-300"
        : "text-amber-300";

  return (
    <div className="flex items-center justify-between border-b border-border/60 py-3 last:border-0">
      <div className="flex items-center gap-3">
        <span className={`h-2 w-2 rounded-full ${tone}`} />
        <span className="text-sm text-foreground">{label}</span>
      </div>
      <span className={`font-mono text-xs ${text}`}>{detail}</span>
    </div>
  );
}

export default async function Page() {
  const health = await getHealth();

  const dbState: CheckState = !health
    ? "unknown"
    : health.checks.database === "ok"
      ? "ok"
      : "failed";
  const redisState: CheckState = !health
    ? "unknown"
    : health.checks.redis === "ok"
      ? "ok"
      : "failed";

  const apiState: CheckState = !health
    ? "failed"
    : health.status === "ok"
      ? "ok"
      : "unknown";

  return (
    <main className="relative mx-auto flex min-h-screen max-w-6xl flex-col px-6 py-10">
      <div className="bg-grid pointer-events-none absolute inset-x-0 top-0 h-72" />

      {/* 顶部 */}
      <header className="relative flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary/15 ring-1 ring-primary/40">
            <span className="text-sm font-bold text-primary">AI</span>
          </div>
          <div>
            <h1 className="text-base font-semibold tracking-tight">
              AI Software Factory
            </h1>
            <p className="text-xs text-muted-foreground">
              需求驱动的软件生产线 · V1.0
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs">
          <span className="rounded-full border border-border px-2.5 py-1 font-mono text-muted-foreground">
            v{health?.version ?? "0.1.0"}
          </span>
          <span className="rounded-full border border-border px-2.5 py-1 font-mono text-muted-foreground">
            {health?.environment ?? "unknown"}
          </span>
        </div>
      </header>

      {/* 主标题 */}
      <section className="relative mt-16 max-w-3xl">
        <p className="mb-3 inline-flex items-center gap-2 rounded-full border border-border bg-muted/30 px-3 py-1 text-xs text-muted-foreground">
          <span className="h-1.5 w-1.5 rounded-full bg-primary" />
          Day 1 完成 · 架构已冻结
        </p>
        <h2 className="text-4xl font-semibold leading-tight tracking-tight sm:text-5xl">
          把需求直接变成
          <br />
          <span className="text-primary">可部署的软件</span>
        </h2>
        <p className="mt-5 text-sm leading-relaxed text-muted-foreground">
          平台不再让开发者手写代码：输入需求，AI 产出 PRD、拆解任务、调度多
          Agent 开发、自动测试修复、构建镜像并发布为独立应用；团队只负责提需求、定规则、验收结果。
        </p>
      </section>

      {/* 流水线 */}
      <section className="relative mt-10 flex flex-wrap items-center gap-2">
        {PIPELINE.map((step, index) => (
          <div key={step} className="flex items-center gap-2">
            <span className="rounded-md border border-border bg-muted/30 px-2.5 py-1.5 text-xs text-muted-foreground">
              {step}
            </span>
            {index < PIPELINE.length - 1 && (
              <span className="text-xs text-border">→</span>
            )}
          </div>
        ))}
      </section>

      {/* 状态 + 进度 */}
      <section className="relative mt-10 grid gap-5 lg:grid-cols-5">
        {/* 运行状态 */}
        <div className="lg:col-span-2 rounded-xl border border-border bg-muted/10 p-5">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-medium">运行状态</h3>
            <span className="text-xs text-muted-foreground">
              {health ? "实时" : "不可达"}
            </span>
          </div>

          <StatusRow
            label="Backend API"
            detail={
              health
                ? health.status === "ok"
                  ? "healthy"
                  : "degraded"
                : "unreachable"
            }
            state={apiState}
          />
          <StatusRow
            label="PostgreSQL"
            detail={
              health?.latency_ms.database != null
                ? `${health.latency_ms.database.toFixed(1)} ms`
                : "—"
            }
            state={dbState}
          />
          <StatusRow
            label="Redis"
            detail={
              health?.latency_ms.redis != null
                ? `${health.latency_ms.redis.toFixed(1)} ms`
                : "—"
            }
            state={redisState}
          />

          {!health && (
            <p className="mt-3 rounded-md bg-rose-500/10 p-2 text-xs text-rose-300">
              无法连接后端。检查 <code className="font-mono">docker compose ps</code>{" "}
              中 backend 是否 healthy。
            </p>
          )}

          <div className="mt-4 space-y-1 border-t border-border/60 pt-3 text-xs text-muted-foreground">
            <p>
              API 文档{" "}
              <a
                className="text-primary underline-offset-4 hover:underline"
                href="/api/v1/docs"
              >
                /api/v1/docs
              </a>
            </p>
            <p>
              健康检查{" "}
              <a
                className="text-primary underline-offset-4 hover:underline"
                href="/health"
              >
                /health
              </a>
            </p>
          </div>
        </div>

        {/* Day 1 交付 */}
        <div className="lg:col-span-3 rounded-xl border border-border bg-muted/10 p-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-medium">Day 1 交付物</h3>
            <span className="rounded-full bg-emerald-400/10 px-2 py-0.5 text-xs text-emerald-300">
              已完成
            </span>
          </div>
          <ul className="space-y-2">
            {DAY1_DELIVERED.map((item) => (
              <li key={item} className="flex gap-2 text-xs leading-relaxed">
                <span className="mt-0.5 text-emerald-400">✓</span>
                <span className="text-muted-foreground">{item}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {/* 下一步 */}
      <section className="relative mt-5 rounded-xl border border-border bg-muted/10 p-5">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-medium">Day 2 计划：基础框架</h3>
          <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs text-primary">
            待开始
          </span>
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          {DAY2_NEXT.map((item) => (
            <div
              key={item}
              className="flex gap-2 rounded-md border border-border/60 bg-background/40 p-2.5 text-xs leading-relaxed text-muted-foreground"
            >
              <span className="mt-0.5 text-border">○</span>
              <span>{item}</span>
            </div>
          ))}
        </div>
      </section>

      <footer className="relative mt-auto pt-10 text-xs text-muted-foreground">
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-4">
          <span>AI Software Factory · 30 天计划 · Phase 1（1/5）</span>
          <span className="font-mono">ARCHITECTURE / MODULES / API_CONVENTIONS</span>
        </div>
      </footer>
    </main>
  );
}
