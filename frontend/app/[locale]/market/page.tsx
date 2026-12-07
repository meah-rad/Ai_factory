"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { defaultLocale } from "@/lib/locales";
import { Link } from "@/lib/navigation";
import { canRole, useTeamRole } from "@/lib/permissions";
import { type Project, type ProjectList } from "@/lib/projects";
import {
  localized,
  mergeCards,
  type MarketApp,
  type MarketAppList,
  type MarketCard,
  type MarketCloneResult,
  type TeamAnalytics,
} from "@/lib/market";

type SortKey = "score" | "wow" | "uv" | "recent";

function describe(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return error instanceof Error ? error.message : String(error);
}

export default function MarketPage() {
  const t = useTranslations("market");
  const locale = useLocale();
  const { role } = useTeamRole();
  const canWrite = canRole(role, "project:write");

  const [cards, setCards] = useState<MarketCard[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<SortKey>("score");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [projectId, setProjectId] = useState("");
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [visibility, setVisibility] = useState<"team" | "private">("team");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [market, analytics, projectList] = await Promise.all([
        apiRequest<MarketAppList>("/market/apps?include_inactive=true", {}, { auth: true }),
        apiRequest<TeamAnalytics>("/analytics/apps?range=7d", {}, { auth: true }).catch(
          () => ({ range: "7d", apps: [], total_pv: 0, total_uv: 0, total_errors: 0, generated_at: "" }),
        ),
        apiRequest<ProjectList>("/projects", {}, { auth: true })
          .then((data) => data.items)
          .catch(() => []),
      ]);
      setCards(mergeCards(market.items, analytics.apps));
      setProjects(projectList);
      setProjectId((current) => current || projectList[0]?.id || "");
    } catch (err) {
      setError(describe(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const filtered = needle
      ? cards.filter((card) =>
          [card.project_name, card.project_slug, ...Object.values(card.title_i18n), ...Object.values(card.summary_i18n)]
            .join(" ")
            .toLowerCase()
            .includes(needle),
        )
      : cards;
    return [...filtered].sort((a, b) => {
      if (sort === "score") return (b.score ?? -1) - (a.score ?? -1);
      if (sort === "wow") return (b.wow_pct ?? -999) - (a.wow_pct ?? -999);
      if (sort === "uv") return b.week_uv - a.week_uv;
      return b.published_at.localeCompare(a.published_at);
    });
  }, [cards, query, sort]);

  async function publish() {
    if (!projectId || !title.trim() || !summary.trim()) return;
    setBusy("publish");
    setError(null);
    try {
      await apiRequest<MarketApp>(
        "/market/apps",
        {
          method: "POST",
          body: JSON.stringify({
            project_id: projectId,
            title_i18n: { [locale]: title.trim() },
            summary_i18n: { [locale]: summary.trim() },
            visibility,
          }),
        },
        { auth: true },
      );
      setTitle("");
      setSummary("");
      setNotice(t("published"));
      await load();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(null);
    }
  }

  async function toggle(card: MarketCard) {
    setBusy(card.id);
    setError(null);
    try {
      await apiRequest<MarketApp>(
        `/market/apps/${card.id}/${card.is_active ? "delist" : "relist"}`,
        { method: "POST" },
        { auth: true },
      );
      await load();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(null);
    }
  }

  async function clone(card: MarketCard) {
    setBusy(card.id);
    setError(null);
    try {
      const result = await apiRequest<MarketCloneResult>(
        `/market/apps/${card.id}/clone`,
        {
          method: "POST",
          body: JSON.stringify({
            name: localized(card.title_i18n, locale, card.project_name, defaultLocale),
          }),
        },
        { auth: true },
      );
      setNotice(t("cloned", { count: result.files_copied }));
      await load();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      <PageHeader />
      <div className="mt-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">{t("title")}</h1>
          <p className="mt-1 text-sm text-neutral-500">{t("subtitle")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t("searchPlaceholder")}
            className="w-56 rounded-lg border border-neutral-300 px-3 py-2 text-sm"
          />
          <select
            value={sort}
            onChange={(event) => setSort(event.target.value as SortKey)}
            className="rounded-lg border border-neutral-300 px-3 py-2 text-sm"
          >
            <option value="score">{t("sortScore")}</option>
            <option value="wow">{t("sortWow")}</option>
            <option value="uv">{t("sortUv")}</option>
            <option value="recent">{t("sortRecent")}</option>
          </select>
        </div>
      </div>

      {error && <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
      {notice && <p className="mt-4 rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{notice}</p>}

      {canWrite && (
        <section className="mt-6 rounded-xl border border-neutral-200 p-4">
          <h2 className="text-sm font-semibold">{t("publishTitle")}</h2>
          <p className="mt-1 text-xs text-neutral-500">{t("publishHint")}</p>
          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <select
              value={projectId}
              onChange={(event) => setProjectId(event.target.value)}
              className="rounded-lg border border-neutral-300 px-3 py-2 text-sm"
            >
              <option value="">{t("chooseProject")}</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
            <select
              value={visibility}
              onChange={(event) => setVisibility(event.target.value as "team" | "private")}
              className="rounded-lg border border-neutral-300 px-3 py-2 text-sm"
            >
              <option value="team">{t("visibilityTeam")}</option>
              <option value="private">{t("visibilityPrivate")}</option>
            </select>
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder={t("titlePlaceholder")}
              className="rounded-lg border border-neutral-300 px-3 py-2 text-sm"
            />
            <input
              value={summary}
              onChange={(event) => setSummary(event.target.value)}
              placeholder={t("summaryPlaceholder")}
              className="rounded-lg border border-neutral-300 px-3 py-2 text-sm"
            />
          </div>
          <button
            onClick={publish}
            disabled={busy !== null || !projectId || !title.trim() || !summary.trim()}
            className="mt-3 rounded-lg bg-neutral-900 px-4 py-2 text-sm text-white disabled:opacity-40"
          >
            {t("publish")}
          </button>
        </section>
      )}

      {loading ? (
        <p className="mt-8 text-sm text-neutral-500">{t("loading")}</p>
      ) : visible.length === 0 ? (
        <p className="mt-8 rounded-xl border border-dashed border-neutral-300 p-8 text-center text-sm text-neutral-500">
          {t("empty")}
        </p>
      ) : (
        <div className="mt-6 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {visible.map((card) => (
            <article key={card.id} className="flex flex-col rounded-xl border border-neutral-200 p-4">
              <div className="flex items-start justify-between gap-2">
                <h3 className="font-semibold">
                  {localized(card.title_i18n, locale, card.project_name, defaultLocale)}
                </h3>
                {card.is_active ? null : (
                  <span className="rounded bg-neutral-100 px-2 py-0.5 text-xs text-neutral-500">{t("inactive")}</span>
                )}
              </div>
              <p className="mt-2 line-clamp-3 flex-1 text-sm text-neutral-600">
                {localized(card.summary_i18n, locale, "", defaultLocale) || t("noSummary")}
              </p>
              <div className="mt-3 flex flex-wrap gap-2 text-xs">
                <span className="rounded bg-sky-50 px-2 py-1 text-sky-700">
                  {t("weekUv", { count: card.week_uv })}
                </span>
                <span className="rounded bg-violet-50 px-2 py-1 text-violet-700">
                  {t("score", { score: card.score ?? "-" })}
                </span>
                <span className="rounded bg-amber-50 px-2 py-1 text-amber-700">
                  {card.wow_pct === null ? t("wowNew") : t("wow", { value: card.wow_pct })}
                </span>
                <span className="rounded bg-neutral-100 px-2 py-1 text-neutral-600">
                  {t("installs", { count: card.install_count })}
                </span>
              </div>
              <div className="mt-4 flex flex-wrap gap-2 text-sm">
                {card.url ? (
                  <a
                    href={card.url}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded-lg border border-neutral-300 px-3 py-1.5"
                  >
                    {t("open")}
                  </a>
                ) : null}
                <Link href={`/projects/${card.project_id}`} className="rounded-lg border border-neutral-300 px-3 py-1.5">
                  {t("details")}
                </Link>
                {canWrite && (
                  <button
                    onClick={() => clone(card)}
                    disabled={busy !== null}
                    className="rounded-lg bg-neutral-900 px-3 py-1.5 text-white disabled:opacity-40"
                  >
                    {busy === card.id ? t("working") : t("clone")}
                  </button>
                )}
                {canWrite && (
                  <button
                    onClick={() => toggle(card)}
                    disabled={busy !== null}
                    className="rounded-lg border border-neutral-300 px-3 py-1.5 disabled:opacity-40"
                  >
                    {card.is_active ? t("delist") : t("relist")}
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
    </main>
  );
}
