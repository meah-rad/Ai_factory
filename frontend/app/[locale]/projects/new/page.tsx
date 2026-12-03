"use client";

import { useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { Link, useRouter } from "@/lib/navigation";
import { localeEntries } from "@/lib/locales";
import {
  TECH_STACK_KEYS,
  type CreateProjectInput,
  type Project,
  type TechStackKey,
} from "@/lib/projects";

export default function NewProjectPage() {
  const t = useTranslations("projects");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const router = useRouter();

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [requirement, setRequirement] = useState("");
  const [projectLocale, setProjectLocale] = useState(locale);
  const [locales, setLocales] = useState<string[]>([locale]);
  const [tech, setTech] = useState<Partial<Record<TechStackKey, string>>>({});
  const [gitUrl, setGitUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function toggleLocale(code: string) {
    setLocales((current) =>
      current.includes(code)
        ? current.filter((item) => item !== code)
        : [...current, code],
    );
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    setError("");

    const techStack: Partial<Record<TechStackKey, string>> = {};
    for (const key of TECH_STACK_KEYS) {
      const value = (tech[key] ?? "").trim();
      if (value) techStack[key] = value;
    }

    const body: CreateProjectInput = {
      name: name.trim(),
      description: description.trim() || null,
      locale: projectLocale,
      locales,
      tech_stack: techStack,
      git_url: gitUrl.trim() || null,
      requirement: requirement.trim() || null,
    };

    try {
      const project = await apiRequest<Project>(
        "/projects",
        { method: "POST", body: JSON.stringify(body) },
        { auth: true },
      );
      router.push(`/projects/${project.id}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(tErrors.has(err.code) ? tErrors(err.code) : tErrors("UNKNOWN"));
      } else {
        setError(tErrors("NETWORK_ERROR"));
      }
    } finally {
      setBusy(false);
    }
  }

  const fieldClass =
    "w-full rounded-lg border border-border bg-background/60 px-3 py-2 text-sm outline-none focus:border-primary/60";
  const labelClass = "mb-1.5 block text-xs text-muted-foreground";

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col px-6 py-10">
      <PageHeader />

      <div className="mt-10 flex items-center gap-2 text-xs text-muted-foreground">
        <Link href="/projects" className="hover:text-foreground">
          {t("back")}
        </Link>
      </div>

      <h2 className="mt-3 text-2xl font-semibold tracking-tight">
        {t("createTitle")}
      </h2>
      <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
        {t("createSubtitle")}
      </p>

      <form onSubmit={handleSubmit} className="mt-6 space-y-4">
        <div>
          <label className={labelClass} htmlFor="name">
            {t("name")}
          </label>
          <input
            id="name"
            required
            maxLength={80}
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder={t("namePlaceholder")}
            className={fieldClass}
          />
        </div>

        <div>
          <label className={labelClass} htmlFor="description">
            {t("description")}
          </label>
          <textarea
            id="description"
            rows={2}
            maxLength={4000}
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder={t("descriptionPlaceholder")}
            className={fieldClass}
          />
        </div>

        <div>
          <label className={labelClass} htmlFor="requirement">
            {t("requirement")}
          </label>
          <textarea
            id="requirement"
            rows={5}
            maxLength={20000}
            value={requirement}
            onChange={(event) => setRequirement(event.target.value)}
            placeholder={t("requirementPlaceholder")}
            className={fieldClass}
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className={labelClass} htmlFor="locale">
              {t("locale")}
            </label>
            <select
              id="locale"
              value={projectLocale}
              onChange={(event) => setProjectLocale(event.target.value)}
              className={fieldClass}
            >
              {localeEntries.map((entry) => (
                <option key={entry.code} value={entry.code}>
                  {entry.native_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <span className={labelClass}>{t("locales")}</span>
            <div className="flex flex-wrap gap-2 pt-1">
              {localeEntries.map((entry) => (
                <label
                  key={entry.code}
                  className={`cursor-pointer rounded-full border px-3 py-1 text-xs ${
                    locales.includes(entry.code)
                      ? "border-primary/50 bg-primary/15 text-primary"
                      : "border-border text-muted-foreground"
                  }`}
                >
                  <input
                    type="checkbox"
                    className="sr-only"
                    checked={locales.includes(entry.code)}
                    onChange={() => toggleLocale(entry.code)}
                  />
                  {entry.native_name}
                </label>
              ))}
            </div>
          </div>
        </div>

        <fieldset className="rounded-xl border border-border p-4">
          <legend className="px-1 text-xs text-muted-foreground">
            {t("techStack")}
          </legend>
          <div className="grid gap-3 sm:grid-cols-2">
            {TECH_STACK_KEYS.map((key) => (
              <div key={key}>
                <label className={labelClass} htmlFor={`tech-${key}`}>
                  {t(
                    key === "frontend"
                      ? "techFrontend"
                      : key === "backend"
                        ? "techBackend"
                        : key === "database"
                          ? "techDatabase"
                          : key === "runtime"
                            ? "techRuntime"
                            : "techNotes",
                  )}
                </label>
                <input
                  id={`tech-${key}`}
                  maxLength={120}
                  value={tech[key] ?? ""}
                  onChange={(event) =>
                    setTech((current) => ({ ...current, [key]: event.target.value }))
                  }
                  placeholder={t("techPlaceholder")}
                  className={fieldClass}
                />
              </div>
            ))}
          </div>
        </fieldset>

        <div>
          <label className={labelClass} htmlFor="gitUrl">
            {t("gitUrl")}
          </label>
          <input
            id="gitUrl"
            maxLength={255}
            value={gitUrl}
            onChange={(event) => setGitUrl(event.target.value)}
            placeholder={t("gitUrlPlaceholder")}
            className={fieldClass}
          />
        </div>

        <p className="text-xs leading-relaxed text-muted-foreground">
          {t("createHint")}
        </p>

        {error && (
          <p className="rounded-lg bg-rose-500/10 p-3 text-xs text-rose-300">
            {error}
          </p>
        )}

        <div className="flex items-center gap-3">
          <button
            type="submit"
            disabled={busy || !name.trim()}
            className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            {busy ? t("creating") : t("create")}
          </button>
          <Link
            href="/projects"
            className="rounded-lg border border-border px-4 py-2 text-sm text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
          >
            {t("cancel")}
          </Link>
        </div>
      </form>
    </main>
  );
}
