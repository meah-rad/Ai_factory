import { getTranslations } from "next-intl/server";

import { LocaleSwitcher } from "@/components/LocaleSwitcher";
import { LoginForm } from "@/components/LoginForm";
import { Link } from "@/lib/navigation";

export const dynamic = "force-dynamic";

export default async function LoginPage() {
  const t = await getTranslations("login");
  const tCommon = await getTranslations("common");

  return (
    <div className="flex min-h-screen flex-col">
      <header className="mx-auto flex h-16 w-full max-w-6xl items-center justify-between gap-4 px-6">
        <Link href="/" className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-[13px] font-bold text-primary-foreground">
            AI
          </span>
          <span className="text-sm font-semibold">{tCommon("brand")}</span>
        </Link>
        <LocaleSwitcher />
      </header>

      <main className="flex flex-1 items-center justify-center px-6 py-10">
        <div className="w-full max-w-sm">
          <h1 className="text-2xl font-semibold tracking-tight">{t("title")}</h1>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
            {t("subtitle")}
          </p>

          <div className="card mt-6">
            <LoginForm />
          </div>

          <div className="mt-6 space-y-2 text-sm text-muted-foreground">
            <p>
              {t("noAccount")}{" "}
              <Link href="/register" className="font-medium text-primary hover:underline">
                {t("createAccount")}
              </Link>
            </p>
            <Link href="/" className="hover:text-foreground">
              {t("backHome")}
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
