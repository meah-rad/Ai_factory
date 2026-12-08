import { getTranslations } from "next-intl/server";

import { AccountMenu } from "@/components/AccountMenu";
import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import { getHealth } from "@/lib/api";
import { Link } from "@/lib/navigation";

// 健康状态实时读取，不在构建期固化
export const dynamic = "force-dynamic";

type CheckState = "ok" | "failed" | "unknown";

const DOT: Record<CheckState, string> = {
  ok: "bg-emerald-500",
  failed: "bg-rose-500",
  unknown: "bg-amber-500",
};

const TONE: Record<CheckState, string> = {
  ok: "text-emerald-700",
  failed: "text-rose-700",
  unknown: "text-amber-700",
};

function StatusRow({
  label,
  detail,
  state,
}: {
  label: string;
  detail: string;
  state: CheckState;
}) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-border py-2.5 last:border-0">
      <span className="flex items-center gap-2.5 text-sm text-foreground">
        <span className={`h-2 w-2 rounded-full ${DOT[state]}`} />
        {label}
      </span>
      <span className={`font-mono text-xs ${TONE[state]}`}>{detail}</span>
    </div>
  );
}

function Eyebrow({ children }: { children: React.ReactNode }) {
  return (
    <p className="mb-3 text-sm font-semibold uppercase tracking-wider text-primary">
      {children}
    </p>
  );
}

export default async function HomePage() {
  const t = await getTranslations("home");
  const tCommon = await getTranslations("common");
  const health = await getHealth();

  const pipeline = t.raw("pipeline") as string[];
  const cards = t.raw("capabilities.cards") as { title: string; body: string }[];
  const steps = t.raw("next.items") as string[];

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
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-border bg-card/80 backdrop-blur">
        <div className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-4 px-6">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-[13px] font-bold text-primary-foreground">
              AI
            </span>
            <span className="flex flex-col leading-tight">
              <span className="text-sm font-semibold">{tCommon("brand")}</span>
              <span className="hidden text-xs text-muted-foreground sm:block">
                {tCommon("tagline")}
              </span>
            </span>
          </Link>
          <div className="flex items-center gap-3">
            <span className="hidden rounded-md border border-border px-2 py-1 font-mono text-xs text-muted-foreground md:inline">
              v{health?.version ?? "1.0.0"}
            </span>
            <AccountMenu />
            <LocaleSwitcher />
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-6">
        <section className="grid gap-10 py-14 lg:grid-cols-[1.1fr_1fr] lg:items-center lg:gap-16 lg:py-20">
          <div>
            <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1 text-sm font-medium text-muted-foreground">
              <span className="h-1.5 w-1.5 rounded-full bg-primary" />
              {t("badge")}
            </p>
            <h1 className="text-4xl font-semibold leading-[1.15] tracking-tight sm:text-5xl">
              {t("heroLine1")}
              <br />
              <span className="text-primary">{t("heroLine2")}</span>
            </h1>
            <p className="mt-6 max-w-xl text-base leading-relaxed text-muted-foreground">
              {t("heroSubtitle")}
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link href="/projects" className="btn btn-primary">
                {t("heroPrimary")}
              </Link>
              <Link href="/login" className="btn btn-secondary">
                {t("heroSecondary")}
              </Link>
            </div>
          </div>

          <div className="card">
            <div className="mb-1 flex items-center justify-between">
              <h2 className="text-base font-semibold">{t("status.title")}</h2>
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
              <p className="mt-3 rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">
                {t("status.unreachableDetail")}
              </p>
            )}

            <div className="mt-4 flex flex-wrap gap-x-5 gap-y-1 border-t border-border pt-3 text-xs text-muted-foreground">
              <a className="hover:text-primary" href="/api/v1/docs">
                {tCommon("apiDocs")} · /api/v1/docs
              </a>
              <a className="hover:text-primary" href="/health">
                {tCommon("health")} · /health
              </a>
            </div>
          </div>
        </section>
        <section className="border-t border-border py-10">
          <Eyebrow>{t("pipelineTitle")}</Eyebrow>
          <ol className="flex flex-wrap items-center gap-x-2 gap-y-3">
            {pipeline.map((step, index) => (
              <li key={step} className="flex items-center gap-2">
                <span className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-sm">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-primary/10 font-mono text-xs font-semibold text-primary">
                    {index + 1}
                  </span>
                  {step}
                </span>
                {index < pipeline.length - 1 && (
                  <span aria-hidden className="text-sm text-muted-foreground">
                    →
                  </span>
                )}
              </li>
            ))}
          </ol>
        </section>
        <section className="border-t border-border py-10">
          <Eyebrow>{t("capabilities.eyebrow")}</Eyebrow>
          <h2 className="text-2xl font-semibold tracking-tight">
            {t("capabilities.title")}
          </h2>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-muted-foreground">
            {t("capabilities.subtitle")}
          </p>
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {cards.map((card) => (
              <div key={card.title} className="card">
                <h3 className="text-base font-semibold">{card.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                  {card.body}
                </p>
              </div>
            ))}
          </div>
        </section>
        <section className="border-t border-border py-10">
          <Eyebrow>{t("next.badge")}</Eyebrow>
          <h2 className="text-2xl font-semibold tracking-tight">{t("next.title")}</h2>
          <ol className="mt-6 grid gap-4 sm:grid-cols-3">
            {steps.map((step, index) => (
              <li key={step} className="card">
                <span className="font-mono text-sm font-semibold text-primary">
                  0{index + 1}
                </span>
                <p className="mt-2 text-sm leading-relaxed">{step}</p>
              </li>
            ))}
          </ol>
        </section>
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-2 px-6 py-5 text-xs text-muted-foreground">
          <span>
            {tCommon("brand")} · {t("footer.phase")}
          </span>
          <span className="flex items-center gap-4 font-mono">
            <a className="hover:text-primary" href="/api/v1/docs">
              /api/v1/docs
            </a>
            <a className="hover:text-primary" href="/health">
              /health
            </a>
          </span>
        </div>
      </footer>
    </div>
  );
}
