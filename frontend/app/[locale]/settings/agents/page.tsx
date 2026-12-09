"use client";

import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Icon } from "@/components/Icon";
import { apiRequest } from "@/lib/api";
import {
  type Agent,
  type AgentList,
  type AgentRun,
  type AgentTemplate,
  type AgentVersion,
  type RunList,
  type TemplateList,
  type ToolList,
} from "@/lib/agents";
import type { Provider, ProviderList } from "@/lib/models";
import type { Skill, SkillList } from "@/lib/skills";
import { readSession } from "@/lib/session";

type Phase = "loading" | "anonymous" | "ready" | "error";
type PanelTab = "basic" | "prompt" | "capability" | "debug";

/** 与后端 dev_service.CODER_REQUIRED_TOOLS 保持一致：缺一个开发阶段就起不来。 */
const CODER_REQUIRED_TOOLS = ["read_file", "write_file", "list_dir"];

const DEFAULT_SCHEMA = {
  type: "object",
  required: ["summary", "tasks"],
  properties: {
    summary: { type: "string" },
    tasks: {
      type: "array",
      items: {
        type: "object",
        required: ["id", "title"],
        properties: { id: { type: "string" }, title: { type: "string" } },
      },
    },
  },
};

export default function AgentsPage() {
  const t = useTranslations("agents");
  const tCommon = useTranslations("common");
  const tErrors = useTranslations("errors");
  const locale = useLocale();

  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const loadedIdRef = useRef<string | null>(null);
  const savedNoticeRef = useRef<string | null>(null);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [templates, setTemplates] = useState<AgentTemplate[]>([]);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [toolSpecs, setToolSpecs] = useState<ToolList["items"]>([]);
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [busy, setBusy] = useState(false);

  const [selected, setSelected] = useState<Agent | null>(null);
  const [panelTab, setPanelTab] = useState<PanelTab>("basic");
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [versions, setVersions] = useState<AgentVersion[]>([]);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);

  // 新建对话框
  const [createOpen, setCreateOpen] = useState(false);
  const [templateKey, setTemplateKey] = useState("planner");
  const [name, setName] = useState("Planner");
  const [providerId, setProviderId] = useState("");
  const [model, setModel] = useState("");
  const [prompt, setPrompt] = useState("");
  const [temperature, setTemperature] = useState("0.3");
  const [maxTokens, setMaxTokens] = useState("2048");
  const [outputSchema, setOutputSchema] = useState("");
  const [skillSlugs, setSkillSlugs] = useState<string[]>([]);
  const [toolNames, setToolNames] = useState<string[]>([]);

  // 配置面板（选中 Agent 的可编辑副本）
  const [eName, setEName] = useState("");
  const [eDescription, setEDescription] = useState("");
  const [eProviderId, setEProviderId] = useState("");
  const [eModel, setEModel] = useState("");
  const [ePrompt, setEPrompt] = useState("");
  const [eTemperature, setETemperature] = useState("0.2");
  const [eMaxTokens, setEMaxTokens] = useState("2048");
  const [eMaxSteps, setEMaxSteps] = useState("8");
  const [eSchema, setESchema] = useState("");
  const [eSkills, setESkills] = useState<string[]>([]);
  const [eTools, setETools] = useState<string[]>([]);

  // 试跑
  const [runProjectId, setRunProjectId] = useState("");
  const [runInput, setRunInput] = useState("");
  const [runResult, setRunResult] = useState<AgentRun | null>(null);

  const describeError = useCallback(
    (err: unknown): string => {
      const code = (err as { code?: string }).code ?? "UNKNOWN";
      return tErrors.has(code) ? tErrors(code) : tErrors("UNKNOWN");
    },
    [tErrors],
  );

  const load = useCallback(async () => {
    const session = readSession();
    if (!session) {
      setPhase("anonymous");
      return;
    }
    try {
      const [agentList, templateList, providerList, skillList, toolList, projectList] =
        await Promise.all([
          apiRequest<AgentList>("/agents", {}, { auth: true }),
          apiRequest<TemplateList>("/agents/templates", {}, { auth: true }),
          apiRequest<ProviderList>("/providers", {}, { auth: true }),
          apiRequest<SkillList>("/skills?enabled=true&limit=200", {}, { auth: true }),
          apiRequest<ToolList>("/agents/tools", {}, { auth: true }),
          apiRequest<{ items: { id: string; name: string }[] }>("/projects", {}, { auth: true }),
        ]);
      setAgents(agentList.items);
      setTemplates(templateList.items);
      setProviders(providerList.items.filter((item) => item.enabled));
      setSkills(skillList.items);
      setToolSpecs(toolList.items);
      setProjects(projectList.items);
      const first = providerList.items.find((item) => item.enabled);
      if (first) {
        setProviderId((current) => current || first.id);
        setModel((current) => current || (first.models[0]?.id ?? ""));
      }
      setSelected((current) => {
        if (current) return agentList.items.find((item) => item.id === current.id) ?? null;
        return agentList.items[0] ?? null;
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

  // 模板变化时把提示词、名称与建议工具填进创建表单。
  // tools 必须一起带过来：Coder 没有 read_file/write_file/list_dir 时，
  // 一键生产会在开发阶段被后端拒绝（DEV_AGENT_MISSING）。
  useEffect(() => {
    const found = templates.find((item) => item.key === templateKey);
    if (!found) return;
    setPrompt(found.system_prompt);
    setName(found.name);
    setToolNames(found.tools ?? []);
    setOutputSchema(JSON.stringify(DEFAULT_SCHEMA, null, 2));
  }, [templateKey, templates, createOpen]);

  // 选中 Agent 时把它当前版本的字段填进配置面板，并拉运行历史与版本列表。
  useEffect(() => {
    if (!selected) {
      loadedIdRef.current = null;
      setRuns([]);
      setVersions([]);
      return;
    }
    if (loadedIdRef.current !== selected.id) {
      loadedIdRef.current = selected.id;
      setEName(selected.name);
      setEDescription(selected.description ?? "");
      setEProviderId(selected.provider_id ?? "");
      setEModel(selected.model);
      setEPrompt(selected.version.system_prompt);
      setETemperature(String(selected.version.temperature));
      setEMaxTokens(String(selected.version.max_tokens));
      setEMaxSteps(String(selected.version.max_steps));
      setESchema(
        selected.version.output_schema
          ? JSON.stringify(selected.version.output_schema, null, 2)
          : "",
      );
      setESkills(selected.version.skills ?? []);
      setETools(selected.version.tools ?? []);
    }
    setRunResult(null);
    if (savedNoticeRef.current) {
      setNotice(savedNoticeRef.current);
      savedNoticeRef.current = null;
    } else {
      setNotice(null);
    }

    let cancelled = false;
    void (async () => {
      try {
        const list = await apiRequest<RunList>(
          `/agents/${selected.id}/runs?limit=5`,
          {},
          { auth: true },
        );
        if (!cancelled) setRuns(list.items);
      } catch {
        if (!cancelled) setRuns([]);
      }
      try {
        const history = await apiRequest<AgentVersion[]>(
          `/agents/${selected.id}/versions`,
          {},
          { auth: true },
        );
        if (!cancelled) setVersions(history);
      } catch {
        if (!cancelled) setVersions([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selected]);

  const selectedProvider = useMemo(
    () => providers.find((item) => item.id === providerId) ?? null,
    [providers, providerId],
  );
  const editedProvider = useMemo(
    () => providers.find((item) => item.id === eProviderId) ?? null,
    [providers, eProviderId],
  );

  function roleLabel(role: string): string {
    switch (role) {
      case "planner":
        return t("role.planner");
      case "architect":
        return t("role.architect");
      case "coder":
        return t("role.coder");
      case "tester":
        return t("role.tester");
      default:
        return t("role.custom");
    }
  }

  function toggleIn(list: string[], key: string): string[] {
    return list.includes(key) ? list.filter((item) => item !== key) : [...list, key];
  }

  function openPanel(agent: Agent) {
    const samePanelOpen = selected?.id === agent.id;
    setSelected(agent);
    setPanelTab("basic");
    if (samePanelOpen) {
      panelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    window.setTimeout(() => {
      panelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 60);
  }

  async function handleCreate() {
    setBusy(true);
    setError(null);
    try {
      let schema: Record<string, unknown> | null = null;
      if (outputSchema.trim()) schema = JSON.parse(outputSchema) as Record<string, unknown>;
      const created = await apiRequest<Agent>(
        "/agents",
        {
          method: "POST",
          body: JSON.stringify({
            name: name.trim(),
            role: templateKey,
            description: templates.find((item) => item.key === templateKey)?.description ?? null,
            provider_id: providerId,
            model: model.trim(),
            system_prompt: prompt,
            output_schema: schema,
            temperature: Number(temperature),
            max_tokens: Number(maxTokens),
            max_steps: 20,
            skills: skillSlugs,
            tools: toolNames,
          }),
        },
        { auth: true },
      );
      setAgents((current) => [...current, created]);
      setSelected(created);
      setCreateOpen(false);
      setSkillSlugs([]);
      setPanelTab("basic");
    } catch (err) {
      const code = (err as { code?: string }).code ?? "UNKNOWN";
      setError(code === "VALIDATION_FAILED" ? t("schemaInvalid") : describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleSave() {
    if (!selected) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      let schema: Record<string, unknown> | null = null;
      if (eSchema.trim()) schema = JSON.parse(eSchema) as Record<string, unknown>;
      const updated = await apiRequest<Agent>(
        `/agents/${selected.id}`,
        {
          method: "PATCH",
          body: JSON.stringify({
            name: eName.trim(),
            description: eDescription.trim() ? eDescription.trim() : null,
            provider_id: eProviderId || null,
            model: eModel.trim(),
            system_prompt: ePrompt,
            output_schema: schema,
            temperature: Number(eTemperature),
            max_tokens: Number(eMaxTokens),
            max_steps: Number(eMaxSteps),
            skills: eSkills,
            tools: eTools,
          }),
        },
        { auth: true },
      );
      setAgents((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      savedNoticeRef.current = t("savedVersion", { version: updated.current_version });
      setSelected(updated);
      setNotice(savedNoticeRef.current);
    } catch (err) {
      const code = (err as { code?: string }).code ?? "UNKNOWN";
      setError(code === "VALIDATION_FAILED" ? t("schemaInvalid") : describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleToggle(agent: Agent) {
    setBusy(true);
    try {
      const updated = await apiRequest<Agent>(
        `/agents/${agent.id}`,
        { method: "PATCH", body: JSON.stringify({ enabled: !agent.enabled }) },
        { auth: true },
      );
      setAgents((current) => current.map((item) => (item.id === updated.id ? updated : item)));
      setSelected((current) => (current?.id === updated.id ? updated : current));
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(agent: Agent) {
    setBusy(true);
    try {
      await apiRequest<void>(`/agents/${agent.id}`, { method: "DELETE" }, { auth: true });
      setAgents((current) => current.filter((item) => item.id !== agent.id));
      setSelected((current) => (current?.id === agent.id ? null : current));
      setConfirmId(null);
    } catch (err) {
      setError(describeError(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleRun() {
    if (!selected || !runInput.trim()) return;
    setBusy(true);
    setError(null);
    setRunResult(null);
    try {
      const run = await apiRequest<AgentRun>(
        `/agents/${selected.id}/run`,
        {
          method: "POST",
          body: JSON.stringify({ input: runInput, project_id: runProjectId || null }),
        },
        { auth: true },
      );
      setRunResult(run);
      const list = await apiRequest<RunList>(
        `/agents/${selected.id}/runs?limit=5`,
        {},
        { auth: true },
      );
      setRuns(list.items);
    } catch (err) {
      const code = (err as { code?: string }).code ?? "UNKNOWN";
      setError(code === "AGENT_OUTPUT_INVALID" ? t("outputInvalid") : describeError(err));
    } finally {
      setBusy(false);
    }
  }

  // 对话框：Esc 关闭 + 打开时锁定背景滚动
  useEffect(() => {
    if (!createOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setCreateOpen(false);
    };
    document.addEventListener("keydown", onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previous;
    };
  }, [createOpen]);

  if (phase === "loading") {
    return (
      <main className="mx-auto flex w-full max-w-5xl flex-col px-6 py-8 lg:px-8">
        <div className="space-y-3">
          <div className="h-20 animate-pulse rounded-xl bg-muted" />
          <div className="h-20 animate-pulse rounded-xl bg-muted" />
        </div>
      </main>
    );
  }

  if (phase === "anonymous") {
    return (
      <main className="mx-auto flex w-full max-w-5xl flex-col px-6 py-8 lg:px-8">
        <div className="card">
          <p className="text-sm text-muted-foreground">{t("loginRequired")}</p>
        </div>
      </main>
    );
  }

  const missingCoderTools = CODER_REQUIRED_TOOLS.filter((tool) => !eTools.includes(tool));
  const coderIncomplete = selected?.role === "coder" && missingCoderTools.length > 0;

  return (
    <main className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-6 py-8 lg:px-8">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{t("title")}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{t("subtitle")}</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setCreateOpen(true)}>
          <Icon name="plus" className="h-4 w-4" />
          {t("createEntry")}
        </button>
      </header>

      {error ? (
        <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div
          role="status"
          aria-live="polite"
          className="sticky top-16 z-20 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800 shadow-card"
        >
          {notice}
        </div>
      ) : null}

      <section className="card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-4">
          <div>
            <h2 className="text-base font-semibold">{t("listTitle")}</h2>
            <p className="mt-0.5 text-sm text-muted-foreground">{t("listHint")}</p>
          </div>
          <span className="badge badge-neutral">{agents.length}</span>
        </div>

        {agents.length === 0 ? (
          <div className="px-5 py-10 text-center">
            <p className="text-sm font-medium">{t("empty")}</p>
            <p className="mt-1 text-sm text-muted-foreground">{t("emptyHint")}</p>
            <button
              type="button"
              className="btn btn-primary mt-4"
              onClick={() => setCreateOpen(true)}
            >
              {t("createEntry")}
            </button>
          </div>
        ) : (
          <ul>
            {agents.map((agent) => (
              <li
                key={agent.id}
                className={`flex flex-col gap-3 border-t border-border px-5 py-4 first:border-t-0 sm:flex-row sm:items-center sm:justify-between ${
                  selected?.id === agent.id ? "bg-primary/5" : ""
                }`}
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{agent.name}</span>
                    <span className="badge badge-neutral">{roleLabel(agent.role)}</span>
                    <span
                      className={`badge ${agent.enabled ? "badge-success" : "badge-warning"}`}
                    >
                      {agent.enabled ? t("enabled") : t("disabled")}
                    </span>
                  </div>
                  <p className="mt-1 truncate text-sm text-muted-foreground">
                    {agent.model} · v{agent.current_version}
                    {agent.description ? ` · ${agent.description}` : ""}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => openPanel(agent)}
                  >
                    {t("configure")}
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={busy}
                    onClick={() => void handleToggle(agent)}
                  >
                    {agent.enabled ? t("disable") : t("enable")}
                  </button>
                  {confirmId === agent.id ? (
                    <>
                      <button
                        type="button"
                        className="btn btn-sm bg-rose-600 text-white hover:bg-rose-700"
                        disabled={busy}
                        onClick={() => void handleDelete(agent)}
                      >
                        {t("deleteConfirmAction")}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => setConfirmId(null)}
                      >
                        {t("cancel")}
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm text-rose-700"
                      onClick={() => setConfirmId(agent.id)}
                    >
                      {tCommon("delete")}
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {selected ? (
        <section ref={panelRef} className="card scroll-mt-24 overflow-hidden">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-border px-5 py-4">
            <div>
              <h2 className="text-base font-semibold">{t("configTitle", { name: selected.name })}</h2>
              <p className="mt-0.5 text-sm text-muted-foreground">
                {t("runningVersion", { version: selected.current_version, model: selected.model })}
              </p>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setSelected(null)}
            >
              <Icon name="close" className="h-4 w-4" />
              {t("close")}
            </button>
          </div>

          <div className="flex flex-wrap gap-1 border-b border-border bg-muted/60 px-3 py-2">
            {(
              [
                ["basic", t("tabBasic")],
                ["prompt", t("tabPrompt")],
                ["capability", t("tabCapability")],
                ["debug", t("tabDebug")],
              ] as [PanelTab, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setPanelTab(key)}
                className={`rounded-md px-3 py-1.5 text-sm ${
                  panelTab === key
                    ? "bg-card font-medium text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="space-y-5 px-5 py-5">
            {panelTab === "basic" ? (
              <>
                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label className="label" htmlFor="agent-name">
                      {t("name")}
                    </label>
                    <input
                      id="agent-name"
                      className="input"
                      value={eName}
                      onChange={(event) => setEName(event.target.value)}
                    />
                  </div>
                  <div>
                    <label className="label" htmlFor="agent-description">
                      {t("description")}
                    </label>
                    <input
                      id="agent-description"
                      className="input"
                      value={eDescription}
                      onChange={(event) => setEDescription(event.target.value)}
                    />
                  </div>
                  <div>
                    <label className="label" htmlFor="agent-provider">
                      {t("provider")}
                    </label>
                    <select
                      id="agent-provider"
                      className="input"
                      value={eProviderId}
                      onChange={(event) => {
                        setEProviderId(event.target.value);
                        const found = providers.find((item) => item.id === event.target.value);
                        setEModel(found?.models[0]?.id ?? eModel);
                      }}
                    >
                      <option value="">{t("noProvider")}</option>
                      {providers.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="label" htmlFor="agent-model">
                      {t("model")}
                    </label>
                    <select
                      id="agent-model"
                      className="input"
                      value={eModel}
                      onChange={(event) => setEModel(event.target.value)}
                    >
                      {eModel && !(editedProvider?.models ?? []).some((m) => m.id === eModel) ? (
                        <option value={eModel}>{eModel}</option>
                      ) : null}
                      {(editedProvider?.models ?? []).map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.id}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="grid gap-4 sm:grid-cols-3">
                  <div>
                    <label className="label" htmlFor="agent-temperature">
                      {t("temperature")}
                    </label>
                    <input
                      id="agent-temperature"
                      className="input"
                      value={eTemperature}
                      onChange={(event) => setETemperature(event.target.value)}
                    />
                  </div>
                  <div>
                    <label className="label" htmlFor="agent-max-tokens">
                      {t("maxTokens")}
                    </label>
                    <input
                      id="agent-max-tokens"
                      className="input"
                      value={eMaxTokens}
                      onChange={(event) => setEMaxTokens(event.target.value)}
                    />
                  </div>
                  <div>
                    <label className="label" htmlFor="agent-max-steps">
                      {t("maxSteps")}
                    </label>
                    <input
                      id="agent-max-steps"
                      className="input"
                      value={eMaxSteps}
                      onChange={(event) => setEMaxSteps(event.target.value)}
                    />
                    <p className="mt-1 text-sm text-muted-foreground">{t("maxStepsHint")}</p>
                  </div>
                </div>
              </>
            ) : null}

            {panelTab === "prompt" ? (
              <>
                <div>
                  <label className="label" htmlFor="agent-prompt">
                    {t("systemPrompt")}
                  </label>
                  <textarea
                    id="agent-prompt"
                    className="input h-64 font-mono text-sm leading-relaxed"
                    value={ePrompt}
                    onChange={(event) => setEPrompt(event.target.value)}
                  />
                </div>
                <div>
                  <label className="label" htmlFor="agent-schema">
                    {t("outputSchema")}
                  </label>
                  <textarea
                    id="agent-schema"
                    className="input h-40 font-mono text-sm leading-relaxed"
                    value={eSchema}
                    onChange={(event) => setESchema(event.target.value)}
                  />
                  <p className="mt-1 text-sm text-muted-foreground">{t("outputSchemaHint")}</p>
                </div>
              </>
            ) : null}

            {panelTab === "capability" ? (
              <>
                <div>
                  <p className="label">{t("skillsLabel")}</p>
                  {skills.length === 0 ? (
                    <div className="rounded-lg border border-dashed border-border px-3 py-3 text-sm text-muted-foreground">
                      {t("skillsEmpty")}
                    </div>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {skills.map((skill) => {
                        const active = eSkills.includes(skill.slug);
                        return (
                          <button
                            key={skill.id}
                            type="button"
                            onClick={() => setESkills((current) => toggleIn(current, skill.slug))}
                            className={`rounded-lg border px-3 py-1.5 text-sm ${
                              active
                                ? "border-primary/60 bg-primary/10 text-foreground"
                                : "border-border text-muted-foreground hover:text-foreground"
                            }`}
                          >
                            {skill.name}
                            <span className="ml-1 font-mono text-xs text-muted-foreground">
                              v{skill.current_version}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                  <p className="mt-1 text-sm text-muted-foreground">{t("bindHint")}</p>
                </div>

                <div>
                  <p className="label">{t("toolsLabel")}</p>
                  <div className="flex flex-wrap gap-2">
                    {toolSpecs.map((tool) => {
                      const active = eTools.includes(tool.name);
                      return (
                        <button
                          key={tool.name}
                          type="button"
                          title={tool.description}
                          onClick={() => setETools((current) => toggleIn(current, tool.name))}
                          className={`rounded-lg border px-3 py-1.5 font-mono text-sm ${
                            active
                              ? "border-primary/60 bg-primary/10 text-foreground"
                              : "border-border text-muted-foreground hover:text-foreground"
                          }`}
                        >
                          {tool.name}
                        </button>
                      );
                    })}
                  </div>
                  <p className="mt-1 text-sm text-muted-foreground">{t("toolsHint")}</p>
                  {coderIncomplete ? (
                    <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                      {t("coderToolsWarning", { tools: missingCoderTools.join(" / ") })}
                    </p>
                  ) : null}
                </div>
              </>
            ) : null}

            {panelTab === "debug" ? (
              <>
                <div className="rounded-lg border border-border bg-muted/50 px-3 py-2">
                  <p className="text-sm font-medium">{t("debugTitle")}</p>
                  <p className="mt-1 text-sm text-muted-foreground">{t("debugHint")}</p>
                </div>
                <div>
                  <label className="label" htmlFor="run-project">
                    {t("runProject")}
                  </label>
                  <select
                    id="run-project"
                    className="input"
                    value={runProjectId}
                    onChange={(event) => setRunProjectId(event.target.value)}
                  >
                    <option value="">{t("runProjectNone")}</option>
                    {projects.map((project) => (
                      <option key={project.id} value={project.id}>
                        {project.name}
                      </option>
                    ))}
                  </select>
                  <p className="mt-1 text-sm text-muted-foreground">{t("runProjectHint")}</p>
                </div>
                <textarea
                  className="input h-28 text-sm"
                  placeholder={t("runPlaceholder")}
                  value={runInput}
                  onChange={(event) => setRunInput(event.target.value)}
                />
                <button
                  type="button"
                  disabled={busy || !runInput.trim() || !selected.enabled}
                  onClick={() => void handleRun()}
                  className="btn btn-primary"
                >
                  {busy ? t("running") : t("run")}
                </button>

                {runResult ? (
                  <div className="space-y-3 rounded-lg border border-border p-3">
                    <p className="text-sm text-muted-foreground">
                      {t("runMeta", {
                        version: runResult.agent_version,
                        tokens: runResult.total_tokens,
                        latency: runResult.latency_ms,
                      })}
                    </p>
                    {runResult.skills.length > 0 ? (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-sm text-muted-foreground">{t("runSkills")}</span>
                        {runResult.skills.map((skill) => (
                          <span
                            key={skill.slug}
                            className={`badge ${
                              skill.injected ? "badge-success" : "badge-neutral"
                            }`}
                          >
                            {skill.name} v{skill.version} ·{" "}
                            {skill.injected ? t("injected") : t("skipped")}
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {runResult.tool_calls.length > 0 ? (
                      <div className="space-y-1 rounded-lg border border-border p-2">
                        <p className="text-sm text-muted-foreground">{t("runTools")}</p>
                        {runResult.tool_calls.map((call) => (
                          <div
                            key={`${call.step}-${call.tool}`}
                            className="flex items-center justify-between gap-2 font-mono text-xs"
                          >
                            <span>
                              {call.step}. {call.tool}({Object.keys(call.arguments).join(", ")})
                            </span>
                            <span
                              className={
                                call.status === "ok" ? "text-emerald-700" : "text-rose-700"
                              }
                            >
                              {call.status}
                              {call.exit_code !== null ? ` · exit ${call.exit_code}` : ""} ·{" "}
                              {call.duration_ms}ms
                            </span>
                          </div>
                        ))}
                      </div>
                    ) : null}
                    <pre className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg bg-muted p-3 font-mono text-xs text-slate-700">
                      {runResult.data ? JSON.stringify(runResult.data, null, 2) : runResult.text}
                    </pre>
                  </div>
                ) : null}

                {runs.length > 0 ? (
                  <div className="space-y-1">
                    <p className="text-sm text-muted-foreground">{t("history")}</p>
                    {runs.map((run) => (
                      <div
                        key={run.id}
                        className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-1.5 text-sm text-muted-foreground"
                      >
                        <span>
                          v{run.agent_version} · {run.status} · {run.total_tokens} tokens
                        </span>
                        <span>{new Date(run.created_at).toLocaleString(locale)}</span>
                      </div>
                    ))}
                  </div>
                ) : null}

                {versions.length > 0 ? (
                  <div className="space-y-1">
                    <p className="text-sm text-muted-foreground">{t("versionHistory")}</p>
                    {versions.map((version) => (
                      <div
                        key={version.version}
                        className="flex items-center justify-between gap-2 rounded-lg border border-border px-3 py-1.5 text-sm text-muted-foreground"
                      >
                        <span>
                          v{version.version} · {version.max_tokens} tokens · {version.tools.length}{" "}
                          {t("toolsLabel")}
                        </span>
                        <span>{new Date(version.created_at).toLocaleString(locale)}</span>
                      </div>
                    ))}
                  </div>
                ) : null}
              </>
            ) : null}
          </div>

          {panelTab !== "debug" ? (
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-muted/40 px-5 py-3">
              <p className="text-sm text-muted-foreground">{t("saveHint")}</p>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy || !ePrompt.trim() || !eName.trim() || !eModel.trim()}
                onClick={() => void handleSave()}
              >
                {busy ? t("saving") : t("save")}
              </button>
            </div>
          ) : null}
        </section>
      ) : null}

      {createOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4 sm:items-center"
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-agent-title"
          onClick={(event) => {
            if (event.target === event.currentTarget) setCreateOpen(false);
          }}
        >
          <div className="card my-8 flex max-h-[calc(100dvh-4rem)] w-full max-w-2xl flex-col p-0 shadow-pop">
            <div className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
              <div>
                <h2 id="create-agent-title" className="text-lg font-semibold">
                  {t("dialogTitle")}
                </h2>
                <p className="mt-1 text-sm text-muted-foreground">{t("dialogHint")}</p>
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setCreateOpen(false)}
              >
                <Icon name="close" className="h-4 w-4" />
                {t("close")}
              </button>
            </div>

            <div className="space-y-4 overflow-y-auto px-5 py-4">

            <div>
              <p className="label">{t("templateLabel")}</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {templates.map((item) => (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => setTemplateKey(item.key)}
                    className={`rounded-lg border px-3 py-2 text-left ${
                      templateKey === item.key
                        ? "border-primary/60 bg-primary/5"
                        : "border-border hover:border-primary/40"
                    }`}
                  >
                    <span className="block text-sm font-medium">{item.name}</span>
                    <span className="mt-0.5 block text-sm text-muted-foreground">
                      {item.description}
                    </span>
                  </button>
                ))}
              </div>
              <p className="mt-1 text-sm text-muted-foreground">{t("templateHint")}</p>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="label" htmlFor="create-name">
                  {t("name")}
                </label>
                <input
                  id="create-name"
                  className="input"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
              </div>
              <div>
                <label className="label" htmlFor="create-provider">
                  {t("provider")}
                </label>
                <select
                  id="create-provider"
                  className="input"
                  value={providerId}
                  onChange={(event) => {
                    setProviderId(event.target.value);
                    const found = providers.find((item) => item.id === event.target.value);
                    setModel(found?.models[0]?.id ?? "");
                  }}
                >
                  {providers.length === 0 ? <option value="">{t("noProvider")}</option> : null}
                  {providers.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="label" htmlFor="create-model">
                  {t("model")}
                </label>
                <select
                  id="create-model"
                  className="input"
                  value={model}
                  onChange={(event) => setModel(event.target.value)}
                >
                  {(selectedProvider?.models ?? []).map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.id}
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="label" htmlFor="create-temperature">
                    {t("temperature")}
                  </label>
                  <input
                    id="create-temperature"
                    className="input"
                    value={temperature}
                    onChange={(event) => setTemperature(event.target.value)}
                  />
                </div>
                <div>
                  <label className="label" htmlFor="create-max-tokens">
                    {t("maxTokens")}
                  </label>
                  <input
                    id="create-max-tokens"
                    className="input"
                    value={maxTokens}
                    onChange={(event) => setMaxTokens(event.target.value)}
                  />
                </div>
              </div>
            </div>

            <div>
              <label className="label" htmlFor="create-prompt">
                {t("systemPrompt")}
              </label>
              <textarea
                id="create-prompt"
                className="input h-36 font-mono text-sm leading-relaxed"
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
              />
            </div>

            <div>
              <p className="label">{t("skillsLabel")}</p>
              {skills.length === 0 ? (
                <p className="text-sm text-muted-foreground">{t("skillsEmpty")}</p>
              ) : (
                <div className="flex flex-wrap gap-2">
                  {skills.map((skill) => {
                    const active = skillSlugs.includes(skill.slug);
                    return (
                      <button
                        key={skill.id}
                        type="button"
                        onClick={() => setSkillSlugs((current) => toggleIn(current, skill.slug))}
                        className={`rounded-lg border px-3 py-1.5 text-sm ${
                          active
                            ? "border-primary/60 bg-primary/10 text-foreground"
                            : "border-border text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        {skill.name}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <div>
              <p className="label">{t("toolsLabel")}</p>
              <div className="flex flex-wrap gap-2">
                {toolSpecs.map((tool) => {
                  const active = toolNames.includes(tool.name);
                  return (
                    <button
                      key={tool.name}
                      type="button"
                      title={tool.description}
                      onClick={() => setToolNames((current) => toggleIn(current, tool.name))}
                      className={`rounded-lg border px-3 py-1.5 font-mono text-sm ${
                        active
                          ? "border-primary/60 bg-primary/10 text-foreground"
                          : "border-border text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {tool.name}
                    </button>
                  );
                })}
              </div>
              <p className="mt-1 text-sm text-muted-foreground">{t("toolsHint")}</p>
            </div>

            <details className="rounded-lg border border-border px-3 py-2">
              <summary className="cursor-pointer text-sm text-muted-foreground">
                {t("advancedSummary")}
              </summary>
              <div className="mt-2">
                <label className="label" htmlFor="create-schema">
                  {t("outputSchema")}
                </label>
                <textarea
                  id="create-schema"
                  className="input h-32 font-mono text-sm leading-relaxed"
                  value={outputSchema}
                  onChange={(event) => setOutputSchema(event.target.value)}
                />
                <p className="mt-1 text-sm text-muted-foreground">{t("outputSchemaHint")}</p>
              </div>
            </details>

            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border px-5 py-3">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setCreateOpen(false)}
              >
                {t("cancel")}
              </button>
              <button
                type="button"
                disabled={busy || !providerId || !model || !prompt.trim()}
                onClick={() => void handleCreate()}
                className="btn btn-primary"
              >
                {busy ? t("creating") : t("create")}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </main>
  );
}
