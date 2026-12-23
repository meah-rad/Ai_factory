/** M05 Skill 相关类型（与后端 schemas/skill.py 对齐）。 */

export interface SkillManifest {
  key: string;
  name: string;
  version: string;
  category: string;
  description: string;
  tags: string[];
  tools: string[];
}

export interface SkillVersion {
  id: string;
  version: number;
  manifest: Partial<SkillManifest>;
  checksum: string;
  /** 正文（不含 front-matter）的字符数，用来估算注入上下文。 */
  body_chars: number;
  created_at: string;
}

export interface SkillVersionDetail extends SkillVersion {
  content: string;
}

export interface Skill {
  id: string;
  team_id: string;
  slug: string;
  name: string;
  category: string;
  description: string;
  enabled: boolean;
  current_version: number;
  created_by: string | null;
  created_at: string;
  updated_at: string | null;
  version: SkillVersion | null;
}

export interface SkillList {
  items: Skill[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface SkillVersionList {
  items: SkillVersion[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface SkillValidateResult {
  manifest: SkillManifest;
  checksum: string;
  body_chars: number;
}

export interface SkillResolveItem {
  slug: string;
  name: string;
  version: number;
  semver: string;
  enabled: boolean;
  checksum: string;
  found: boolean;
}

export interface SkillPreview {
  items: SkillResolveItem[];
  missing: string[];
  prompt: string;
  prompt_chars: number;
  limit: number;
  over_limit: boolean;
}

/** Download the platform-provided aifactory-deploy skill as a zip bundle. */
export async function downloadAifactoryDeploySkill(): Promise<Blob> {
  const { API_BASE_PATH, refreshSession } = await import("@/lib/api");
  const { readSession } = await import("@/lib/session");

  let retried = false;
  while (true) {
    const session = readSession();
    if (!session) throw new Error("UNAUTHENTICATED");

    const response = await fetch(
      `${API_BASE_PATH}/skills/platform/aifactory-deploy/download`,
      {
        headers: {
          Accept: "application/zip",
          Authorization: `Bearer ${session.accessToken}`,
        },
        cache: "no-store",
      },
    );

    if (response.status === 401 && !retried && (await refreshSession())) {
      retried = true;
      continue;
    }
    if (!response.ok) throw new Error(`DOWNLOAD_FAILED_${response.status}`);
    return response.blob();
  }
}
