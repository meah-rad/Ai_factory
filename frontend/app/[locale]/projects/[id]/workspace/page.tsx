"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useParams } from "next/navigation";

import { PageHeader } from "@/components/PageHeader";
import { ApiError, apiRequest } from "@/lib/api";
import { Link } from "@/lib/navigation";
import { readSession } from "@/lib/session";
import { formatDateTime } from "@/lib/projects";
import {
  formatBytes,
  type CommitResult,
  type FileContent,
  type GitCommit,
  type GitDiff,
  type GitStatus,
  type Tree,
  type WorkspaceInfo,
} from "@/lib/workspace";

type Phase = "loading" | "anonymous" | "ready" | "error";

function hasCollapsedAncestor(path: string, collapsed: Set<string>): boolean {
  const parts = path.split("/");
  for (let index = 1; index < parts.length; index += 1) {
    if (collapsed.has(parts.slice(0, index).join("/"))) {
      return true;
    }
  }
  return false;
}
export default function WorkspacePage() {
  const t = useTranslations("workspace");
  const tErrors = useTranslations("errors");
  const locale = useLocale();
  const params = useParams<{ id: string }>();
  const projectId = params.id;

  const [phase, setPhase] = useState<Phase>("loading");
  const [info, setInfo] = useState<WorkspaceInfo | null>(null);
  const [tree, setTree] = useState<Tree | null>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [file, setFile] = useState<FileContent | null>(null);
  const [draft, setDraft] = useState("");
  const [editing, setEditing] = useState(false);
  const [diff, setDiff] = useState<GitDiff | null>(null);
  const [newPath, setNewPath] = useState("");
  const [gitStatus, setGitStatus] = useState<GitStatus | null>(null);
  const [commits, setCommits] = useState<GitCommit[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const describe = useCallback(
    (err: unknown) => {
      if (err instanceof ApiError) {
        const code = err.code ?? "UNKNOWN";
        return tErrors.has(code) ? tErrors(code) : tErrors("UNKNOWN");
      }
      return tErrors("UNKNOWN");
    },
    [tErrors],
  );

  const loadTree = useCallback(async () => {
    const data = await apiRequest<Tree>(`/projects/${projectId}/workspace/tree`, {}, { auth: true });
    setTree(data);
  }, [projectId]);

  const loadGit = useCallback(async () => {
    const [status, log] = await Promise.all([
      apiRequest<GitStatus>(`/projects/${projectId}/workspace/git/status`, {}, { auth: true }),
      apiRequest<{ entries: GitCommit[] }>(
        `/projects/${projectId}/workspace/git/log?limit=20`,
        {},
        { auth: true },
      ),
    ]);
    setGitStatus(status);
    setCommits(log.entries ?? []);
  }, [projectId]);

  const load = useCallback(async () => {
    setError("");
    if (!readSession()) {
      setPhase("anonymous");
      return;
    }
    try {
      const workspace = await apiRequest<WorkspaceInfo>(
        `/projects/${projectId}/workspace`,
        {},
        { auth: true },
      );
      setInfo(workspace);
      setPhase("ready");
      if (workspace.initialized) {
        await Promise.all([loadTree(), loadGit()]);
      }
    } catch (err) {
      setError(describe(err));
      setPhase("error");
    }
  }, [describe, loadGit, loadTree, projectId]);

  useEffect(() => {
    void load();
  }, [load]);

  const initialize = async () => {
    setBusy(true);
    setError("");
    try {
      const workspace = await apiRequest<WorkspaceInfo>(
        `/projects/${projectId}/workspace`,
        { method: "POST" },
        { auth: true },
      );
      setInfo(workspace);
      setNotice(t("initialized"));
      await Promise.all([loadTree(), loadGit()]);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  };

  const openFile = async (path: string) => {
    setError("");
    setEditing(false);
    setDiff(null);
    try {
      const data = await apiRequest<FileContent>(
        `/projects/${projectId}/workspace/file?path=${encodeURIComponent(path)}`,
        {},
        { auth: true },
      );
      setFile(data);
      setDraft(data.content);
      setNotice("");
    } catch (err) {
      setFile(null);
      setError(describe(err));
    }
  };

  const saveFile = async () => {
    if (!file || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await apiRequest<FileContent>(
        `/projects/${projectId}/workspace/file`,
        {
          method: "PUT",
          body: JSON.stringify({ path: file.path, content: draft }),
        },
        { auth: true },
      );
      setFile(updated);
      setEditing(false);
      setNotice(t("saved"));
      await Promise.all([loadTree(), loadGit()]);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  };

  const viewDiff = async () => {
    if (!file) return;
    setError("");
    try {
      const data = await apiRequest<GitDiff>(
        `/projects/${projectId}/workspace/git/diff?path=${encodeURIComponent(file.path)}`,
        {},
        { auth: true },
      );
      setDiff(data);
    } catch (err) {
      setError(describe(err));
    }
  };

  const viewWorkspaceDiff = async () => {
    setError("");
    try {
      const data = await apiRequest<GitDiff>(
        `/projects/${projectId}/workspace/git/diff`,
        {},
        { auth: true },
      );
      setDiff(data);
    } catch (err) {
      setError(describe(err));
    }
  };

  const createFile = async (event: FormEvent) => {
    event.preventDefault();
    const path = newPath.trim().replace(/^\/+/, "");
    if (!path || busy) return;
    setBusy(true);
    setError("");
    try {
      await apiRequest<FileContent>(
        `/projects/${projectId}/workspace/file`,
        { method: "PUT", body: JSON.stringify({ path, content: "" }) },
        { auth: true },
      );
      setNewPath("");
      setNotice(t("created"));
      await Promise.all([loadTree(), loadGit()]);
      await openFile(path);
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  };

  const commit = async (event: FormEvent) => {
    event.preventDefault();
    if (!message.trim()) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await apiRequest<CommitResult>(
        `/projects/${projectId}/workspace/git/commit`,
        { method: "POST", body: JSON.stringify({ message: message.trim() }) },
        { auth: true },
      );
      setMessage("");
      setNotice(t("committed", { sha: result.sha.slice(0, 7), count: result.files_changed }));
      await loadGit();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  };

  const toggleDir = (path: string) => {
    setCollapsed((previous) => {
      const next = new Set(previous);
      if (next.has(path)) {
        next.delete(path);
      } else {
        next.add(path);
      }
      return next;
    });
  };

  const count = tree ? tree.entries.length : 0;

  if (phase === "loading") {
    return (
      <div className="min-h-screen">
        <PageHeader />
        <main className="mx-auto max-w-6xl px-6 py-16 text-sm text-muted">{t("loading")}</main>
      </div>
    );
  }

  if (phase === "anonymous") {
    return (
      <div className="min-h-screen">
        <PageHeader />
        <main className="mx-auto max-w-6xl px-6 py-16">
          <p className="text-sm text-muted">{t("loginRequired")}</p>
          <Link href="/login" className="mt-4 inline-block text-sm underline underline-offset-4">
            {t("goSignIn")}
          </Link>
        </main>
      </div>
    );
  }

  return (
    <div className="min-h-screen">
      <PageHeader />
      <main className="mx-auto max-w-6xl px-6 py-10">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs text-muted">
              <Link href="/projects" className="hover:underline">
                {t("backToProjects")}
              </Link>
              {" / "}
              <Link href={`/projects/${projectId}`} className="hover:underline">
                {t("backToProject")}
              </Link>
            </p>
            <h1 className="mt-1 text-2xl font-semibold">{t("title")}</h1>
            <p className="mt-1 text-sm text-muted">{t("subtitle")}</p>
          </div>
          {info?.initialized ? (
            <div className="text-right text-xs text-muted">
              <div>
                {t("branch")}: <span className="text-fg">{info.branch ?? "main"}</span>
              </div>
              <div className="font-mono">{info.head ? info.head.slice(0, 7) : "—"}</div>
            </div>
          ) : null}
        </div>

        {error ? (
          <p className="mt-6 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-300">
            {error}
          </p>
        ) : null}
        {notice ? (
          <p className="mt-6 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-300">
            {notice}
          </p>
        ) : null}

        {!info?.initialized ? (
          <section className="mt-8 rounded-xl border border-line bg-panel p-6">
            <h2 className="text-base font-medium">{t("notInitialized")}</h2>
            <p className="mt-2 max-w-2xl text-sm text-muted">{t("notInitializedHint")}</p>
            <button
              type="button"
              onClick={() => void initialize()}
              disabled={busy}
              className="mt-4 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
            >
              {busy ? t("initializing") : t("init")}
            </button>
          </section>
        ) : (
          <div className="mt-8 grid gap-6 lg:grid-cols-[320px_1fr]">
            <section className="rounded-xl border border-line bg-panel">
              <header className="border-b border-line px-4 py-3 text-sm font-medium">
                {t("files")}
              </header>
              <div className="flex flex-wrap items-center gap-1 border-b border-line px-3 py-2 text-xs text-muted">
                <span className="rounded px-1.5 py-0.5">/</span>
                <span className="ml-auto">{count}</span>
              </div>
              <form onSubmit={createFile} className="flex gap-1.5 border-b border-line px-3 py-2">
                <input
                  value={newPath}
                  onChange={(event) => setNewPath(event.target.value)}
                  placeholder={t("newFilePlaceholder")}
                  maxLength={512}
                  className="min-w-0 flex-1 rounded border border-line bg-transparent px-2 py-1 text-xs outline-none focus:border-primary"
                />
                <button
                  type="submit"
                  disabled={busy || !newPath.trim()}
                  className="rounded border border-line px-2 py-1 text-xs text-muted hover:border-primary/50 hover:text-fg disabled:opacity-40"
                >
                  {t("create")}
                </button>
              </form>
              <ul className="max-h-[420px] overflow-auto py-1 text-sm">
                {(tree?.entries ?? []).map((entry) => {
                  const depth = entry.path.split("/").length - 1;
                  if (hasCollapsedAncestor(entry.path, collapsed)) {
                    return null;
                  }
                  const isDir = entry.kind === "dir";
                  return (
                    <li key={entry.path}>
                      <button
                        type="button"
                        onClick={() =>
                          isDir ? toggleDir(entry.path) : void openFile(entry.path)
                        }
                        style={{ paddingLeft: 12 + depth * 14 }}
                        className={`flex w-full items-center gap-2 py-1.5 pr-4 text-left hover:bg-white/5 ${
                          file?.path === entry.path ? "bg-white/5 text-fg" : ""
                        }`}
                      >
                        <span className="w-3 shrink-0 text-muted">
                          {isDir ? (collapsed.has(entry.path) ? "▸" : "▾") : "·"}
                        </span>
                        {depth > 0 ? (
                          <span className="shrink-0 text-[10px] text-muted">
                            {entry.path.slice(0, entry.path.length - entry.name.length)}
                          </span>
                        ) : null}
                        <span className="truncate">{entry.name}</span>
                        {isDir ? null : (
                          <span className="ml-auto shrink-0 text-[10px] text-muted">
                            {formatBytes(entry.size)}
                          </span>
                        )}
                      </button>
                    </li>
                  );
                })}
                {tree && tree.entries.length === 0 ? (
                  <li className="px-4 py-3 text-xs text-muted">{t("emptyDir")}</li>
                ) : null}
              </ul>
              {tree?.truncated ? (
                <p className="border-t border-line px-4 py-2 text-[11px] text-muted">
                  {t("truncated")}
                </p>
              ) : null}
            </section>

            <div className="space-y-6">
              <section className="rounded-xl border border-line bg-panel">
                <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3 text-sm font-medium">
                  <span className="truncate">{file ? file.path : t("preview")}</span>
                  {file ? (
                    <span className="flex items-center gap-2 text-[11px] font-normal text-muted">
                      <span>{formatBytes(file.size)}</span>
                      {editing ? (
                        <>
                          <button
                            type="button"
                            onClick={() => void saveFile()}
                            disabled={busy}
                            className="rounded border border-primary/50 bg-primary/15 px-2 py-1 text-primary disabled:opacity-40"
                          >
                            {busy ? t("saving") : t("save")}
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setEditing(false);
                              setDraft(file.content);
                            }}
                            disabled={busy}
                            className="rounded border border-line px-2 py-1 hover:text-fg disabled:opacity-40"
                          >
                            {t("cancel")}
                          </button>
                        </>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => setEditing(true)}
                            className="rounded border border-line px-2 py-1 hover:text-fg"
                          >
                            {t("edit")}
                          </button>
                          <button
                            type="button"
                            onClick={() => void viewDiff()}
                            className="rounded border border-line px-2 py-1 hover:text-fg"
                          >
                            {t("viewDiff")}
                          </button>
                        </>
                      )}
                    </span>
                  ) : null}
                </header>
                {file ? (
                  editing ? (
                    <textarea
                      value={draft}
                      onChange={(event) => setDraft(event.target.value)}
                      spellCheck={false}
                      className="h-[420px] w-full resize-y bg-transparent px-4 py-3 font-mono text-xs leading-relaxed outline-none"
                    />
                  ) : (
                    <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap break-words px-4 py-3 text-xs leading-relaxed text-fg/90">
                      {file.content}
                    </pre>
                  )
                ) : (
                  <p className="px-4 py-8 text-center text-xs text-muted">{t("noFileSelected")}</p>
                )}
              </section>

              {diff ? (
                <section className="rounded-xl border border-line bg-panel">
                  <header className="flex items-center justify-between border-b border-line px-4 py-3 text-sm font-medium">
                    <span className="truncate">
                      {t("diff")} · {diff.path || "/"}
                    </span>
                    <span className="text-[11px] font-normal text-muted">
                      {diff.diff.trim() ? null : t("diffEmpty")}
                    </span>
                  </header>
                  <pre className="max-h-[360px] overflow-auto px-4 py-3 font-mono text-xs leading-relaxed">
                    {diff.diff.split("\n").map((line, index) => (
                      <div
                        key={index}
                        className={
                          line.startsWith("+") && !line.startsWith("+++")
                            ? "text-emerald-300"
                            : line.startsWith("-") && !line.startsWith("---")
                              ? "text-rose-300"
                              : line.startsWith("@@")
                                ? "text-cyan-300"
                                : "text-fg/80"
                        }
                      >
                        {line || " "}
                      </div>
                    ))}
                  </pre>
                  {diff.truncated ? (
                    <p className="border-t border-line px-4 py-2 text-[11px] text-muted">
                      {t("diffTruncated")}
                    </p>
                  ) : null}
                </section>
              ) : null}

              <section className="rounded-xl border border-line bg-panel">
                <header className="flex items-center justify-between border-b border-line px-4 py-3 text-sm font-medium">
                  <span>{t("gitStatus")}</span>
                  <span className="flex items-center gap-2 text-[11px] font-normal">
                    <button
                      type="button"
                      onClick={() => void viewWorkspaceDiff()}
                      className="rounded border border-line px-2 py-0.5 text-muted hover:text-fg"
                    >
                      {t("viewDiff")}
                    </button>
                    <span
                      className={gitStatus?.dirty ? "text-amber-300" : "text-emerald-300"}
                    >
                      {gitStatus?.dirty ? t("dirty") : t("clean")}
                    </span>
                  </span>
                </header>
                <ul className="max-h-40 overflow-auto px-4 py-2 text-xs">
                  {(gitStatus?.entries ?? []).map((entry) => (
                    <li key={entry.path} className="flex gap-3 py-0.5 font-mono">
                      <span className="w-6 shrink-0 text-muted">{entry.status}</span>
                      <span className="truncate">{entry.path}</span>
                    </li>
                  ))}
                  {gitStatus && gitStatus.entries.length === 0 ? (
                    <li className="py-1 text-muted">{t("nothingToCommit")}</li>
                  ) : null}
                </ul>
                <form onSubmit={commit} className="flex gap-2 border-t border-line px-4 py-3">
                  <input
                    value={message}
                    onChange={(event) => setMessage(event.target.value)}
                    placeholder={t("commitPlaceholder")}
                    maxLength={200}
                    className="min-w-0 flex-1 rounded-lg border border-line bg-transparent px-3 py-1.5 text-sm outline-none focus:border-primary"
                  />
                  <button
                    type="submit"
                    disabled={busy || !message.trim()}
                    className="rounded-lg bg-primary px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
                  >
                    {busy ? t("committing") : t("commit")}
                  </button>
                </form>
              </section>

              <section className="rounded-xl border border-line bg-panel">
                <header className="border-b border-line px-4 py-3 text-sm font-medium">
                  {t("commits")}
                </header>
                <ul className="divide-y divide-line/60">
                  {commits.map((entry) => (
                    <li key={entry.sha} className="px-4 py-2.5 text-xs">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-muted">{entry.sha.slice(0, 7)}</span>
                        <span className="truncate">{entry.subject}</span>
                      </div>
                      <div className="mt-0.5 text-[11px] text-muted">
                        {entry.author} · {formatDateTime(entry.committed_at, locale)}
                      </div>
                    </li>
                  ))}
                  {commits.length === 0 ? (
                    <li className="px-4 py-6 text-center text-xs text-muted">{t("noCommits")}</li>
                  ) : null}
                </ul>
              </section>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
