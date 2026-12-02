import { getTranslations } from "next-intl/server";

import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import { LoginForm } from "@/components/LoginForm";
import { Link } from "@/lib/navigation";

export const dynamic = "force-dynamic";

export default async function LoginPage() {
  const t = await getTranslations("login");
  const tCommon = await getTranslations("common");

  return (
    <main className="relative mx-auto flex min-h-screen max-w-md flex-col px-6 py-10">
      <div className="bg-grid pointer-events-none absolute inset-x-0 top-0 h-56" />

      <header className="relative flex items-center justify-between">
        <Link href="/" className="flex items-center gap-2">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/15 ring-1 ring-primary/40">
            <span className="text-xs font-bold text-primary">AI</span>
          </span>
          <span className="text-sm font-medium">{tCommon("brand")}</span>
        </Link>
        <LocaleSwitcher />
      </header>

      <section className="relative mt-16 rounded-xl border border-border bg-muted/10 p-6">
        <h1 className="text-xl font-semibold tracking-tight">{t("title")}</h1>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
          {t("subtitle")}
        </p>
        <LoginForm />
      </section>

      <footer className="relative mt-auto pt-10 text-center text-xs text-muted-foreground">
        <span className="font-mono">{t("errorTitle")}: errors.&lt;CODE&gt;</span>
      </footer>
    </main>
  );
}
