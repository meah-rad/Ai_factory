"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { Link } from "@/lib/navigation";
import {
  templateDescription,
  templateName,
  type InstantiateResult,
  type TemplateDetail,
  type TemplateOut,
} from "@/lib/templates";

const LOCALES = ["zh-CN", "en", "vi"] as const;

function describe(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return error instanceof Error ? error.message : String(error);
}

export default function TemplatesPage() {
  const t = useTranslations("templates");
  const locale = useLocale();

  const [items, setItems] = useState<TemplateOut[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<TemplateDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [result, setResult] = useState<InstantiateResult | null>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [targetLocale, setTargetLocale] = useState(locale);
  const [requirement, setRequirement] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<TemplateOut[]>(
        "/templates",
        {},
        { auth: true },
      );
      setItems(data);
      setSelected((current) => current ?? data[0]?.key ?? null);
    } catch (err) {
      setError(describe(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const loadDetail = useCallback(async (key: string) => {
    try {
      const data = await apiRequest<TemplateDetail>(
        `/templates/${key}`,
        {},
        { auth: true },
      );
      setDetail(data);
    } catch (err) {
      setError(describe(err));
    }
  }, []);

  useEffect(() => {
    if (selected) void loadDetail(selected);
  }, [selected, loadDetail]);

  const current = useMemo(
    () => items.find((item) => item.key === selected) ?? null,
    [items, selected],
  );

  useEffect(() => {
    if (!current) return;
    setName((prev) => prev || templateName(current, locale));
    setDescription(
      (prev) => prev || templateDescription(current, locale),
    );
  }, [current, locale]);

  const instantiate = async () => {
    if (!current) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const data = await apiRequest<InstantiateResult>(
        `/templates/${current.key}/instantiate`,
        {
          method: "POST",
          body: JSON.stringify({
            name: name.trim() || templateName(current, locale),
            description: description.trim() || null,
            locale: targetLocale,
            locales: [targetLocale],
            requirement: requirement.trim() || null,
          }),
        },
        { auth: true },
      );
      setResult(data);
      setNotice(t("created"));
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  };

  const copyTemplate = async () => {
    if (!current) return;
    setBusy(true);
    setError(null);
    try {
      await apiRequest(
        `/templates/${current.key}/copy`,
        { method: "POST", body: JSON.stringify({}) },
        { auth: true },
      );
      setNotice(t("copied"));
      await load();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto flex max-w-6xl flex-col gap-6 p-6">
      <PageHeader />

      <section className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            {t("title")}
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
            {t("subtitle")}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={loading}
          className="rounded-md border border-border px-3 py-2 text-sm transition-colors hover:border-primary disabled:opacity-50"
        >
          {t("refresh")}
        </button>
      </section>

      {error ? (
        <p className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {error}
        </p>
      ) : null}
      {notice ? (
        <p className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-400">
          {notice}
        </p>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <aside className="flex flex-col gap-3">
          {loading && items.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("loading")}</p>
          ) : null}
          {items.map((item) => (
            <button
              key={item.key}
              type="button"
              onClick={() => {
                setSelected(item.key);
                setResult(null);
                setName("");
                setDescription("");
              }}
              className={`rounded-xl border p-4 text-left transition-colors ${
                selected === item.key
                  ? "border-primary bg-primary/5"
                  : "border-border hover:border-primary/60"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">
                  {templateName(item, locale)}
                </span>
                <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">
                  {item.is_builtin ? t("builtin") : t("team")}
                </span>
              </div>
              <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">
                {templateDescription(item, locale)}
              </p>
              <p className="mt-2 font-mono text-[11px] text-muted-foreground">
                {item.key} · {item.file_count} {t("files")}
              </p>
            </button>
          ))}
        </aside>

        <section className="flex flex-col gap-4 rounded-xl border border-border p-5">
          {current ? (
            <>
              <header className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-lg font-semibold">
                    {templateName(current, locale)}
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    {current.category} · {current.skills.join(", ") || t("noSkills")}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void copyTemplate()}
                  disabled={busy}
                  className="rounded-md border border-border px-3 py-1.5 text-xs transition-colors hover:border-primary disabled:opacity-50"
                >
                  {t("copy")}
                </button>
              </header>

              {detail ? (
                <div className="rounded-lg bg-muted/40 p-3">
                  <p className="mb-2 text-xs font-medium text-muted-foreground">
                    {t("fileList")}
                  </p>
                  <ul className="grid gap-1 font-mono text-[11px] text-muted-foreground sm:grid-cols-2">
                    {detail.files.map((file) => (
                      <li key={file.path}>
                        {file.path}{" "}
                        <span className="opacity-60">({file.size}B)</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              <div className="grid gap-3 sm:grid-cols-2">
                <label className="flex flex-col gap-1 text-sm">
                  <span className="text-xs text-muted-foreground">
                    {t("projectName")}
                  </span>
                  <input
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    maxLength={80}
                    className="rounded-md border border-border bg-background px-3 py-2"
                    placeholder={templateName(current, locale)}
                  />
                </label>
                <label className="flex flex-col gap-1 text-sm">
                  <span className="text-xs text-muted-foreground">
                    {t("projectLocale")}
                  </span>
                  <select
                    value={targetLocale}
                    onChange={(event) => setTargetLocale(event.target.value)}
                    className="rounded-md border border-border bg-background px-3 py-2"
                  >
                    {LOCALES.map((code) => (
                      <option key={code} value={code}>
                        {code}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <label className="flex flex-col gap-1 text-sm">
                <span className="text-xs text-muted-foreground">
                  {t("projectDescription")}
                </span>
                <input
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                  maxLength={500}
                  className="rounded-md border border-border bg-background px-3 py-2"
                />
              </label>

              <label className="flex flex-col gap-1 text-sm">
                <span className="text-xs text-muted-foreground">
                  {t("requirement")}
                </span>
                <textarea
                  value={requirement}
                  onChange={(event) => setRequirement(event.target.value)}
                  maxLength={20000}
                  rows={3}
                  className="rounded-md border border-border bg-background px-3 py-2"
                  placeholder={t("requirementHint")}
                />
              </label>

              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() => void instantiate()}
                  disabled={busy}
                  className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
                >
                  {busy ? t("creating") : t("createProject")}
                </button>
                <p className="text-xs text-muted-foreground">
                  {t("createHint")}
                </p>
              </div>

              {result ? (
                <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/5 p-4 text-sm">
                  <p className="font-medium text-emerald-400">
                    {t("resultTitle")}
                  </p>
                  <p className="mt-1 text-muted-foreground">
                    {t("resultBody", {
                      slug: result.project_slug,
                      files: result.files_written,
                    })}
                  </p>
                  {result.skills_missing.length > 0 ? (
                    <p className="mt-1 text-xs text-amber-400">
                      {t("missingSkills", {
                        skills: result.skills_missing.join(", "),
                      })}
                    </p>
                  ) : null}
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Link
                      href={`/projects/${result.project_id}/workspace`}
                      className="rounded-md border border-border px-3 py-1.5 text-xs hover:border-primary"
                    >
                      {t("openWorkspace")}
                    </Link>
                    <Link
                      href={`/projects/${result.project_id}/production`}
                      className="rounded-md border border-border px-3 py-1.5 text-xs hover:border-primary"
                    >
                      {t("openProduction")}
                    </Link>
                  </div>
                </div>
              ) : null}
            </>
          ) : (
            <p className="text-sm text-muted-foreground">{t("empty")}</p>
          )}
        </section>
      </div>
    </main>
  );
}
