"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { PageHeader } from "@/components/PageHeader";
import { apiRequest } from "@/lib/api";
import {
  type Skill,
  type SkillList,
  type SkillPreview,
  type SkillValidateResult,
  type SkillVersion,
  type SkillVersionDetail,
  type SkillVersionList,
} from "@/lib/skills";
import { readSession } from "@/lib/session";

type Phase = "loading" | "anonymous" | "ready" | "error";

const inputClass =
  "w-full rounded-lg border border-border bg-background px-3 py-2 text-sm outline-none focus:border-primary/60";
const labelClass = "mb-1 block text-xs text-muted-foreground";
const cardClass = "rounded-xl border border-border bg-background/50 p-5";

const SAMPLE = `---
key: prd-writer
name: PRD Writer
version: 1.0.0
category: product
description: 把一句需求写成可验收的 PRD
tags: [prd, requirements]
tools: []
---

# 工作方式

1. 先复述用户目标，确认边界。
2. 按「背景 / 目标 / 用户故事 / 验收标准」组织 PRD。
3. 验收标准必须可测试，避免「体验良好」这类主观描述。
`;

export default function SkillsPage() {
  const t = useTranslations("skills");
  const tErrors = useTranslations("errors");

  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<"imported" | "published" | null>(null);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [selected, setSelected] = useState<Skill | null>(null);
  const [versions, setVersions] = useState<SkillVersion[]>([]);
  const [versionDetail, setVersionDetail] = useState<SkillVersionDetail | null>(null);
  const [preview, setPreview] = useState<SkillPreview | null>(null);
  const [importText, setImportText] = useState("");
  const [parsed, setParsed] = useState<SkillValidateResult | null>(null);
  const [publishText, setPublishText] = useState("");
  const [busy, setBusy] = useState(false);

  const describeError = useCallback(
    (err: unknown): string => {
      const code = (err as { code?: string }).code ?? "UNKNOWN";
      return tErrors.has(code) ? tErrors(code) : tErrors("UNKNOWN");
    },
    [tErrors],
  );

  const load = useCallback(async () => {
    if (!readSession()) {
      setPhase("anonymous");
      return;
    }
    try {
      const list = await apiRequest<SkillList>("/skills?limit=200", {}, { auth: true });
      setSkills(list.items);
      setSelected((current) => {
        if (current) return list.items.find((item) => item.id === current.id) ?? null;
        return list.items[0] ?? null;
      });
      setPhase("ready");
    } catch (err) {
      setError(describeError(err));
      setPhase("error");
    }
  }, [describeError]);

  useEffect(() => {
    void load();
  }, [load]);

  const loadVersions = useCallback(async (skill: Skill | null) => {
    if (!skill) {
      setVersions([]);
      setVersionDetail(null);
      setPreview(null);
      return;
    }
    try {
      const list = await apiRequest<SkillVersionList>(
        `/skills/${skill.id}/versions`,
        {},
        { auth: true },
      );
      setVersions(list.items);
      const latest =
        list.items.find((item) => item.version === skill.current_version) ?? list.items[0];
      if (latest) {
        const detail = await apiRequest<SkillVersionDetail>(
          `/skills/${skill.id}/versions/${latest.version}`,
          {},
          { auth: true },
        );
        setVersionDetail(detail);
      } else {
        setVersionDetail(null);
      }
      const rendered = await apiRequest<SkillPreview>(
        "/skills/preview",
        { method: "POST", body: JSON.stringify({ slugs: [skill.slug] }) },
        { auth: true },
      );
      setPreview(rendered);
    } catch {
      setVersions([]);
      setVersionDetail(null);
      setPreview(null);
    }
  }, []);

  useEffect(() => {
    void loadVersions(selected);
  }, [selected, loadVersions]);

  async function handleValidate() {
    if (!importText.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const result = await apiRequest<SkillValidateResult>(
        "/skills/validate",
        { method: "POST", body: JSON.stringify({ content: importText }) },
        { auth: true },
      );
      setParsed(result);
      setNotice(null);
    } catch (err) {
      setParsed(null);
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleImport() {
    if (!importText.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await apiRequest<Skill>(
        "/skills",
        { method: "POST", body: JSON.stringify({ content: importText, enabled: true }) },
        { auth: true },
      );
      setSkills((current) => [created, ...current.filter((item) => item.id !== created.id)]);
      setSelected(created);
      setImportText("");
      setParsed(null);
      setNotice("imported");
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleToggle(skill: Skill) {
    setBusy(true);
    try {
      const updated = await apiRequest<Skill>(
        `/skills/${skill.id}`,
        { method: "PATCH", body: JSON.stringify({ enabled: !skill.enabled }) },
        { auth: true },
      );
      setSkills((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      setSelected((current) => (current?.id === updated.id ? updated : current));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handlePublish() {
    if (!selected || !publishText.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<Skill>(
        `/skills/${selected.id}/versions`,
        { method: "POST", body: JSON.stringify({ content: publishText }) },
        { auth: true },
      );
      setSkills((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      setSelected(updated);
      setPublishText("");
      setNotice("published");
      await loadVersions(updated);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  if (phase === "loading") {
    return (
      <main className="mx-auto flex min-h-screen max-w-6xl flex-col px-6 py-10">
        <PageHeader />
        <div className="space-y-3">
          <div className="h-24 animate-pulse rounded-xl bg-muted/20" />
          <div className="h-24 animate-pulse rounded-xl bg-muted/20" />
        </div>
      </main>
    );
  }

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex min-h-screen max-w-6xl flex-col px-6 py-10">
        <PageHeader />
        <div className={cardClass}>
          <p className="text-sm text-muted-foreground">{t("loginRequired")}</p>
        </div>
      </main>
    );
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-6xl flex-col gap-6 px-6 py-10">
      <PageHeader />

      <header className="space-y-2">
        <span className="inline-flex rounded-full border border-border px-2.5 py-0.5 text-[11px] text-muted-foreground">
          {t("badge")}
        </span>
        <h1 className="text-2xl font-semibold">{t("title")}</h1>
        <p className="text-sm text-muted-foreground">{t("subtitle")}</p>
      </header>

      {error ? (
        <div className="rounded-lg bg-rose-500/10 p-3 text-xs text-rose-300">{error}</div>
      ) : null}
      {notice ? (
        <div className="rounded-lg bg-emerald-500/10 p-3 text-xs text-emerald-300">
          {t(notice === "imported" ? "importedNotice" : "publishedNotice")}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="space-y-4">
          <h2 className="text-sm font-medium text-muted-foreground">{t("listTitle")}</h2>
          {skills.length === 0 ? (
            <div className={cardClass}>
              <p className="text-sm text-muted-foreground">{t("empty")}</p>
              <p className="mt-1 text-xs text-muted-foreground">{t("emptyHint")}</p>
            </div>
          ) : (
            skills.map((skill) => (
              <button
                key={skill.id}
                type="button"
                onClick={() => setSelected(skill)}
                className={`w-full rounded-xl border p-4 text-left transition ${
                  selected?.id === skill.id
                    ? "border-primary/60 bg-primary/10"
                    : "border-border bg-background/50 hover:border-primary/40"
                }`}
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="font-medium">{skill.name}</span>
                  <span className="rounded-full border border-border px-2 py-0.5 text-[11px] text-muted-foreground">
                    {skill.category}
                  </span>
                </div>
                <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                  {t("skillMeta", {
                    slug: skill.slug,
                    version: skill.current_version,
                    semver: skill.version?.manifest.version ?? "-",
                  })}{" "}
                  ·{" "}
                  <span className={skill.enabled ? "text-emerald-300" : "text-rose-300"}>
                    {skill.enabled ? t("enabled") : t("disabled")}
                  </span>
                </p>
                {skill.description ? (
                  <p className="mt-1 text-xs text-muted-foreground">{skill.description}</p>
                ) : null}
                <div className="mt-3">
                  <span
                    onClick={(event) => {
                      event.stopPropagation();
                      void handleToggle(skill);
                    }}
                    className="cursor-pointer rounded-lg border border-border px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground"
                  >
                    {skill.enabled ? t("disable") : t("enable")}
                  </span>
                </div>
              </button>
            ))
          )}
        </section>

        <section className="space-y-4">
          <h2 className="text-sm font-medium text-muted-foreground">{t("importTitle")}</h2>
          <div className={`${cardClass} space-y-3`}>
            <textarea
              className={`${inputClass} h-72 font-mono text-xs leading-relaxed`}
              placeholder={SAMPLE}
              value={importText}
              onChange={(event) => {
                setImportText(event.target.value);
                setParsed(null);
              }}
            />
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={busy || !importText.trim()}
                onClick={() => void handleValidate()}
                className="rounded-lg border border-border px-4 py-2 text-sm font-medium disabled:opacity-50"
              >
                {t("validate")}
              </button>
              <button
                type="button"
                disabled={busy || !importText.trim()}
                onClick={() => void handleImport()}
                className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground disabled:opacity-50"
              >
                {busy ? t("processing") : t("import")}
              </button>
              <button
                type="button"
                onClick={() => {
                  setImportText(SAMPLE);
                  setParsed(null);
                }}
                className="rounded-lg border border-border px-4 py-2 text-sm font-medium text-muted-foreground"
              >
                {t("fillSample")}
              </button>
            </div>
            {parsed ? (
              <div className="space-y-1 rounded-lg border border-emerald-500/30 bg-emerald-500/5 p-3 text-[11px] text-emerald-200">
                <p>
                  {t("validated", {
                    name: parsed.manifest.name,
                    version: parsed.manifest.version,
                    category: parsed.manifest.category,
                  })}
                </p>
                <p className="font-mono text-muted-foreground">
                  {t("validatedMeta", {
                    key: parsed.manifest.key,
                    chars: parsed.body_chars,
                    checksum: parsed.checksum.slice(0, 12),
                  })}
                </p>
                {parsed.manifest.tags?.length ? (
                  <p className="text-muted-foreground">
                    {t("tagsLine", { tags: parsed.manifest.tags.join(", ") })}
                  </p>
                ) : null}
              </div>
            ) : null}
            <p className="text-[11px] leading-relaxed text-muted-foreground">{t("formatHint")}</p>
          </div>
        </section>
      </div>

      {selected ? (
        <section className="space-y-4">
          <h2 className="text-sm font-medium text-muted-foreground">
            {t("versionsTitle", { name: selected.name })}
          </h2>
          <div className="grid gap-4 lg:grid-cols-2">
            <div className={`${cardClass} space-y-3`}>
              <p className="text-xs text-muted-foreground">
                {t("versionsCount", { count: versions.length })}
              </p>
              <div className="space-y-1">
                {versions.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      void apiRequest<SkillVersionDetail>(
                        `/skills/${selected.id}/versions/${item.version}`,
                        {},
                        { auth: true },
                      )
                        .then(setVersionDetail)
                        .catch(() => setVersionDetail(null));
                    }}
                    className={`flex w-full items-center justify-between rounded-lg border px-3 py-2 text-left text-[11px] ${
                      versionDetail?.version === item.version
                        ? "border-primary/60 bg-primary/10"
                        : "border-border"
                    }`}
                  >
                    <span className="font-mono">
                      {t("versionMeta", {
                        version: item.version,
                        semver: item.manifest.version ?? "-",
                        chars: item.body_chars,
                      })}
                    </span>
                    <span className="text-muted-foreground">
                      {new Date(item.created_at).toLocaleDateString()}
                    </span>
                  </button>
                ))}
              </div>
              <div>
                <label className={labelClass} htmlFor="publish">
                  {t("publishLabel", { slug: selected.slug })}
                </label>
                <textarea
                  id="publish"
                  className={`${inputClass} h-48 font-mono text-xs leading-relaxed`}
                  value={publishText}
                  onChange={(event) => setPublishText(event.target.value)}
                />
                <button
                  type="button"
                  disabled={busy || !publishText.trim()}
                  onClick={() => void handlePublish()}
                  className="mt-2 rounded-lg border border-border px-4 py-2 text-sm font-medium disabled:opacity-50"
                >
                  {busy ? t("publishing") : t("publish")}
                </button>
              </div>
            </div>

            <div className={`${cardClass} space-y-3`}>
              <p className="text-xs text-muted-foreground">{t("previewTitle")}</p>
              {preview ? (
                <>
                  <p className="text-[11px] text-muted-foreground">
                    {preview.items[0]?.enabled ? t("previewEnabled") : t("previewDisabled")} ·{" "}
                    {t("previewMeta", {
                      chars: preview.prompt_chars,
                      limit: preview.limit,
                    })}
                  </p>
                  <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-muted/10 p-3 text-[11px] leading-relaxed">
                    {preview.prompt || t("previewEmpty")}
                  </pre>
                </>
              ) : (
                <p className="text-xs text-muted-foreground">{t("loading")}</p>
              )}
              <div className="space-y-1">
                <p className="text-[11px] text-muted-foreground">
                  {t("contentTitle", { version: versionDetail?.version ?? "-" })}
                </p>
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-muted/10 p-3 text-[11px] leading-relaxed">
                  {versionDetail?.content ?? t("contentEmpty")}
                </pre>
              </div>
            </div>
          </div>
        </section>
      ) : null}
    </main>
  );
}
