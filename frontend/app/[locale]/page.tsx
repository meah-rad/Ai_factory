import { getTranslations } from "next-intl/server";

import { AccountMenu } from "@/components/AccountMenu";
import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import { getHealth } from "@/lib/api";
import { Link } from "@/lib/navigation";

// 健康状态实时读取，不在构建期固化
export const dynamic = "force-dynamic";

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

export default async function HomePage() {
  const t = await getTranslations("home");
  const tCommon = await getTranslations("common");
  const health = await getHealth();

  const pipeline = t.raw("pipeline") as string[];
  const capabilities = t.raw("capabilities.items") as string[];
  const nextSteps = t.raw("next.items") as string[];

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
              {tCommon("brand")}
            </h1>
            <p className="text-xs text-muted-foreground">
              {tCommon("tagline")} · V1.0
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="rounded-full border border-border px-2.5 py-1 font-mono text-muted-foreground">
            v{health?.version ?? "0.1.0"}
          </span>
          <span className="rounded-full border border-border px-2.5 py-1 font-mono text-muted-foreground">
            {health?.environment ?? "unknown"}
          </span>
          <Link
            href="/projects"
            className="px-1 text-muted-foreground transition-colors hover:text-foreground"
          >
            {tCommon("projects")}
          </Link>
          <AccountMenu />
          <LocaleSwitcher />
        </div>
      </header>

      {/* 主标题 */}
      <section className="relative mt-16 max-w-3xl">
        <p className="mb-3 inline-flex items-center gap-2 rounded-full border border-border bg-muted/30 px-3 py-1 text-xs text-muted-foreground">
          <span className="h-1.5 w-1.5 rounded-full bg-primary" />
          {t("badge")}
        </p>
        <h2 className="text-4xl font-semibold leading-tight tracking-tight sm:text-5xl">
          {t("heroLine1")}
          <br />
          <span className="text-primary">{t("heroLine2")}</span>
        </h2>
        <p className="mt-5 text-sm leading-relaxed text-muted-foreground">
          {t("heroSubtitle")}
        </p>
      </section>

      {/* 流水线 */}
      <section className="relative mt-10 flex flex-wrap items-center gap-2">
        {pipeline.map((step, index) => (
          <div key={step} className="flex items-center gap-2">
            <span className="rounded-md border border-border bg-muted/30 px-2.5 py-1.5 text-xs text-muted-foreground">
              {step}
            </span>
            {index < pipeline.length - 1 && (
              <span className="text-xs text-border">→</span>
            )}
          </div>
        ))}
      </section>

      {/* 状态 + 能力 */}
      <section className="relative mt-10 grid gap-5 lg:grid-cols-5">
        <div className="rounded-xl border border-border bg-muted/10 p-5 lg:col-span-2">
          <div className="mb-2 flex items-center justify-between">
            <h3 className="text-sm font-medium">{t("status.title")}</h3>
            <span className="text-xs text-muted-foreground">
              {health ? t("status.live") : t("status.unreachable")}
            </span>
          </div>

          <StatusRow
            label={t("status.backend")}
            detail={
              health
                ? health.status === "ok"
                  ? t("status.healthy")
                  : t("status.degraded")
                : t("status.unreachable")
            }
            state={apiState}
          />
          <StatusRow
            label={t("status.postgres")}
            detail={
              health?.latency_ms.database != null
                ? `${health.latency_ms.database.toFixed(1)} ms`
                : "—"
            }
            state={dbState}
          />
          <StatusRow
            label={t("status.redis")}
            detail={
              health?.latency_ms.redis != null
                ? `${health.latency_ms.redis.toFixed(1)} ms`
                : "—"
            }
            state={redisState}
          />

          {!health && (
            <p className="mt-3 rounded-md bg-rose-500/10 p-2 text-xs text-rose-300">
              {t("status.unreachableDetail")}
            </p>
          )}

          <div className="mt-4 space-y-1 border-t border-border/60 pt-3 text-xs text-muted-foreground">
            <p>
              {tCommon("apiDocs")}{" "}
              <a
                className="text-primary underline-offset-4 hover:underline"
                href="/api/v1/docs"
              >
                /api/v1/docs
              </a>
            </p>
            <p>
              {tCommon("health")}{" "}
              <a
                className="text-primary underline-offset-4 hover:underline"
                href="/health"
              >
                /health
              </a>
            </p>
          </div>
        </div>

        <div className="rounded-xl border border-border bg-muted/10 p-5 lg:col-span-3">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-medium">{t("capabilities.title")}</h3>
            <span className="rounded-full bg-emerald-400/10 px-2 py-0.5 text-xs text-emerald-300">
              {t("capabilities.badge")}
            </span>
          </div>
          <ul className="space-y-2">
            {capabilities.map((item) => (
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
          <h3 className="text-sm font-medium">{t("next.title")}</h3>
          <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs text-primary">
            {t("next.badge")}
          </span>
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          {nextSteps.map((item) => (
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
          <span>
            {tCommon("brand")} · {t("footer.phase")}
          </span>
          <span className="font-mono">{t("footer.docs")}</span>
        </div>
      </footer>
    </main>
  );
}
