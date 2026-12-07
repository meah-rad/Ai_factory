"""M05 服务层：SKILL.md 导入、不可变版本、绑定解析。

三条不变式
----------
1. **版本不可变**：同一 slug 的内容只能追加新版本；内容相同 / semver 重用都拒绝，
   否则「这次执行用了哪一版 Skill」无法回答。
2. **导入是解析 + 落库两步**：解析错误（SKILL_MANIFEST_INVALID）与版本冲突
   （SKILL_VERSION_CONFLICT）是不同错误，不能被合成一个 500。
3. **绑定按 slug 解析、执行时锁定版本**：Agent 版本里只存 slug，执行时取当前版本，
   并把解析快照写进 run.input —— 版本升级后仍能还原当时注入的正文。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session_factory, transaction
from app.core.errors import (
    SkillManifestInvalid,
    SkillNotFound,
    SkillPromptTooLarge,
    SkillUnavailable,
    SkillVersionConflict,
    TeamRequired,
    ValidationFailed,
)
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m05_skills.models.skill import Skill, SkillVersion
from app.modules.m05_skills.repo import skill_repo
from app.modules.m05_skills.schemas.skill import (
    SkillContentIn,
    SkillImportIn,
    SkillListOut,
    SkillOut,
    SkillPatchIn,
    SkillPreviewOut,
    SkillResolveOut,
    SkillValidateOut,
    SkillVersionDetailOut,
    SkillVersionOut,
)
from app.modules.m05_skills.service.skill_parser import (
    ParsedSkill,
    SkillParseError,
    parse_skill_markdown,
    render_skill_block,
    split_body,
)

#: 单个 Agent 注入的 Skill 正文总字符上限。
#:
#: 不用 token 计数：不同供应商的 tokenizer 不可比，按字符定一个跨模型都成立的上限，
#: 16k 字符在中英文混排下大约 8k–16k token，给 system prompt 与输出留足空间。
MAX_AGENT_SKILL_CHARS = 16_000

SKILL_PROMPT_HEADER = (
    "以下是本 Agent 绑定的技能规范（Skill）。请严格按这些规范工作；"
    "与通用写作风格冲突时以技能规范为准，与用户本轮明确要求冲突时以用户要求为准。\n\n"
)


def _active_team(principal: Principal) -> uuid.UUID:
    team_id = principal.active_team_id
    if team_id is None:
        raise TeamRequired()
    return team_id


@dataclass(frozen=True)
class ResolvedSkill:
    slug: str
    name: str
    version: int
    semver: str
    enabled: bool
    checksum: str
    body: str


@dataclass(frozen=True)
class BindingResolution:
    items: list[ResolvedSkill] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def _parse(content: str) -> ParsedSkill:
    try:
        return parse_skill_markdown(content)
    except SkillParseError as exc:
        details = {"field": exc.field_name} if exc.field_name else {}
        raise SkillManifestInvalid(exc.message, details=details) from exc


def _current_version(skill: Skill) -> SkillVersion:
    for item in skill.versions:
        if item.version == skill.current_version:
            return item
    raise ValidationFailed(
        "Skill 的当前版本不存在（数据不一致）",
        details={"skill_id": str(skill.id), "current_version": skill.current_version},
    )


def _version_out(row: SkillVersion) -> SkillVersionOut:
    return SkillVersionOut(
        id=row.id,
        version=row.version,
        manifest=row.manifest,
        checksum=row.checksum,
        body_chars=len(split_body(row.content)),
        created_at=row.created_at,
    )


def _version_detail_out(row: SkillVersion) -> SkillVersionDetailOut:
    return SkillVersionDetailOut(
        id=row.id,
        version=row.version,
        manifest=row.manifest,
        checksum=row.checksum,
        body_chars=len(split_body(row.content)),
        created_at=row.created_at,
        content=row.content,
    )


def _skill_out(skill: Skill, version: SkillVersion | None = None) -> SkillOut:
    return SkillOut(
        id=skill.id,
        team_id=skill.team_id,
        slug=skill.slug,
        name=skill.name,
        category=skill.category,
        description=skill.description,
        enabled=skill.enabled,
        current_version=skill.current_version,
        created_by=skill.created_by,
        created_at=skill.created_at,
        updated_at=skill.updated_at,
        version=_version_out(version or _current_version(skill)),
    )


def _resolved_out(item: ResolvedSkill) -> SkillResolveOut:
    return SkillResolveOut(
        slug=item.slug,
        name=item.name,
        version=item.version,
        semver=item.semver,
        enabled=item.enabled,
        checksum=item.checksum,
        found=True,
    )


# ------------------------------ 绑定解析（供 M03 调用） ------------------------------


async def resolve_bindings(
    session: AsyncSession, *, team_id: uuid.UUID, slugs: list[str]
) -> BindingResolution:
    """按 slug 取当前版本。缺失的 slug 不抛错，交给调用方决定错误语义。"""
    clean: list[str] = []
    for raw in slugs:
        slug = raw.strip()
        if slug and slug not in clean:
            clean.append(slug)
    if not clean:
        return BindingResolution()

    rows = await skill_repo.list_by_slugs(session, team_id=team_id, slugs=clean)
    by_slug = {row.slug: row for row in rows}
    items: list[ResolvedSkill] = []
    missing: list[str] = []
    for slug in clean:
        row = by_slug.get(slug)
        if row is None:
            missing.append(slug)
            continue
        version = _current_version(row)
        items.append(
            ResolvedSkill(
                slug=row.slug,
                name=row.name,
                version=version.version,
                semver=str(version.manifest.get("version", "")),
                enabled=row.enabled,
                checksum=version.checksum,
                body=split_body(version.content),
            )
        )
    return BindingResolution(items=items, missing=missing)


def _injected(items: list[ResolvedSkill]) -> list[ResolvedSkill]:
    return [item for item in items if item.enabled]


def render_prompt(items: list[ResolvedSkill]) -> str:
    """把已启用的 Skill 渲染成一段可注入 system prompt 的文本。"""
    active = _injected(items)
    if not active:
        return ""
    blocks = [
        render_skill_block(item.name, item.semver or str(item.version), item.body)
        for item in active
    ]
    return SKILL_PROMPT_HEADER + "\n".join(blocks)


def prompt_chars(items: list[ResolvedSkill]) -> int:
    return len(render_prompt(items))


def _too_large(items: list[ResolvedSkill], chars: int) -> SkillPromptTooLarge:
    return SkillPromptTooLarge(
        details={
            "prompt_chars": chars,
            "limit": MAX_AGENT_SKILL_CHARS,
            "skills": [item.slug for item in _injected(items)],
            "hint": "精简 Skill 正文，或减少该 Agent 绑定的 Skill 数量",
        }
    )


async def assert_bindable(
    session: AsyncSession, *, team_id: uuid.UUID, slugs: list[str]
) -> None:
    """Agent 创建/更新时校验绑定：slug 必须存在，注入总量必须在上限内。"""
    resolution = await resolve_bindings(session, team_id=team_id, slugs=slugs)
    if resolution.missing:
        raise ValidationFailed(
            "Agent 绑定了不存在的 Skill",
            details={"missing_skills": resolution.missing},
        )
    chars = prompt_chars(resolution.items)
    if chars > MAX_AGENT_SKILL_CHARS:
        raise _too_large(resolution.items, chars)


async def resolve_for_run(
    session: AsyncSession, *, team_id: uuid.UUID, slugs: list[str]
) -> BindingResolution:
    """执行前解析：缺 Skill 就 fail-closed（不让 Agent 在缺规范的情况下继续跑）。"""
    resolution = await resolve_bindings(session, team_id=team_id, slugs=slugs)
    if resolution.missing:
        raise SkillUnavailable(
            details={
                "missing_skills": resolution.missing,
                "hint": "绑定的 Skill 已被移除；请编辑该 Agent 并重新选择 Skill",
            }
        )
    chars = prompt_chars(resolution.items)
    if chars > MAX_AGENT_SKILL_CHARS:
        raise _too_large(resolution.items, chars)
    return resolution


# ------------------------------ 读取 ------------------------------


async def list_skills(
    *,
    principal: Principal,
    category: str | None = None,
    enabled: bool | None = None,
    q: str | None = None,
    limit: int = 100,
) -> SkillListOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        rows = await skill_repo.list_for_team(
            session, team_id=team_id, category=category, enabled=enabled, q=q, limit=limit
        )
        return SkillListOut(items=[_skill_out(row) for row in rows])


async def get_skill(*, principal: Principal, skill_id: uuid.UUID) -> SkillOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        skill = await skill_repo.get(session, skill_id=skill_id, team_id=team_id)
        if skill is None:
            raise SkillNotFound()
        return _skill_out(skill)


async def list_versions(
    *, principal: Principal, skill_id: uuid.UUID
) -> list[SkillVersionOut]:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        skill = await skill_repo.get(session, skill_id=skill_id, team_id=team_id)
        if skill is None:
            raise SkillNotFound()
        rows = await skill_repo.list_versions(session, skill_id)
        return [_version_out(row) for row in rows]


async def get_version(
    *, principal: Principal, skill_id: uuid.UUID, version: int
) -> SkillVersionDetailOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        skill = await skill_repo.get(session, skill_id=skill_id, team_id=team_id)
        if skill is None:
            raise SkillNotFound()
        row = await skill_repo.get_version(session, skill_id=skill_id, version=version)
        if row is None:
            raise SkillNotFound(
                "该 Skill 不存在这个版本", details={"version": version}
            )
        return _version_detail_out(row)


# ------------------------------ 校验与预览 ------------------------------


async def validate_content(
    *, principal: Principal, payload: SkillContentIn
) -> SkillValidateOut:
    team_id = _active_team(principal)
    require_permission(principal, "skill:write", team_id=team_id)
    parsed = _parse(payload.content)
    return SkillValidateOut(
        manifest=parsed.frontmatter(),
        checksum=parsed.checksum,
        body_chars=len(split_body(parsed.content)),
    )


async def preview_bindings(
    *, principal: Principal, slugs: list[str]
) -> SkillPreviewOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        resolution = await resolve_bindings(session, team_id=team_id, slugs=slugs)
    prompt = render_prompt(resolution.items)
    return SkillPreviewOut(
        items=[_resolved_out(item) for item in resolution.items],
        missing=resolution.missing,
        prompt=prompt,
        prompt_chars=len(prompt),
        limit=MAX_AGENT_SKILL_CHARS,
        over_limit=len(prompt) > MAX_AGENT_SKILL_CHARS,
    )


# ------------------------------ 写入 ------------------------------


async def import_skill(*, principal: Principal, payload: SkillImportIn) -> SkillOut:
    team_id = _active_team(principal)
    require_permission(principal, "skill:write", team_id=team_id)
    parsed = _parse(payload.content)

    async with transaction() as session:
        existing = await skill_repo.get_by_slug(
            session, team_id=team_id, slug=parsed.key
        )
        if existing is not None:
            current = _current_version(existing)
            same = current.checksum == parsed.checksum
            raise SkillVersionConflict(
                (
                    f"Skill `{parsed.key}` 已存在且内容未变化（v{existing.current_version}）"
                    if same
                    else f"Skill `{parsed.key}` 已存在；改动请发布新版本"
                ),
                details={
                    "slug": parsed.key,
                    "skill_id": str(existing.id),
                    "current_version": existing.current_version,
                    "reason": "same_content" if same else "slug_exists",
                },
            )
        try:
            skill, version = await skill_repo.create(
                session,
                team_id=team_id,
                slug=parsed.key,
                name=parsed.name,
                category=parsed.category,
                description=parsed.description,
                enabled=payload.enabled,
                manifest=parsed.frontmatter(),
                content=parsed.content,
                checksum=parsed.checksum,
                created_by=principal.user_id,
            )
        except IntegrityError as exc:  # 并发导入
            raise SkillVersionConflict(
                f"Skill `{parsed.key}` 已被并发导入",
                details={"slug": parsed.key, "reason": "slug_exists"},
            ) from exc
        return _skill_out(skill, version)


async def publish_version(
    *, principal: Principal, skill_id: uuid.UUID, payload: SkillContentIn
) -> SkillOut:
    team_id = _active_team(principal)
    require_permission(principal, "skill:write", team_id=team_id)
    parsed = _parse(payload.content)

    async with transaction() as session:
        skill = await skill_repo.get(session, skill_id=skill_id, team_id=team_id)
        if skill is None:
            raise SkillNotFound()
        if parsed.key != skill.slug:
            raise SkillManifestInvalid(
                f"SKILL.md 的 key 是 `{parsed.key}`，与目标 Skill `{skill.slug}` 不一致",
                details={"expected_key": skill.slug, "got_key": parsed.key},
            )

        rows = await skill_repo.list_versions(session, skill_id)
        duplicate = next(
            (row for row in rows if row.checksum == parsed.checksum), None
        )
        if duplicate is not None:
            raise SkillVersionConflict(
                f"内容与已有版本 v{duplicate.version} 完全相同",
                details={
                    "reason": "same_content",
                    "version": duplicate.version,
                    "checksum": parsed.checksum,
                },
            )
        reused = next(
            (
                row
                for row in rows
                if str((row.manifest or {}).get("version", "")) == parsed.version
            ),
            None,
        )
        if reused is not None:
            raise SkillVersionConflict(
                f"semver `{parsed.version}` 已被 v{reused.version} 使用；请提升版本号",
                details={
                    "reason": "semver_reused",
                    "version": reused.version,
                    "semver": parsed.version,
                },
            )

        next_version = await skill_repo.max_version(session, skill_id) + 1
        try:
            row = await skill_repo.add_version(
                session,
                skill_id=skill_id,
                version=next_version,
                manifest=parsed.frontmatter(),
                content=parsed.content,
                checksum=parsed.checksum,
                created_by=principal.user_id,
            )
        except IntegrityError as exc:  # 并发发布同一版本号
            raise SkillVersionConflict(
                "该版本正被并发发布，请重试",
                details={"reason": "concurrent_publish", "semver": parsed.version},
            ) from exc
        await skill_repo.set_meta(
            session,
            skill,
            name=parsed.name,
            category=parsed.category,
            description=parsed.description,
            current_version=next_version,
        )
        return _skill_out(skill, row)


async def set_enabled(
    *, principal: Principal, skill_id: uuid.UUID, payload: SkillPatchIn
) -> SkillOut:
    team_id = _active_team(principal)
    require_permission(principal, "skill:write", team_id=team_id)
    async with transaction() as session:
        skill = await skill_repo.get(session, skill_id=skill_id, team_id=team_id)
        if skill is None:
            raise SkillNotFound()
        await skill_repo.set_meta(session, skill, enabled=payload.enabled)
        return _skill_out(skill)


# ------------------------------ 项目 Skill 绑定（Day 25） ------------------------------


def _binding_out(
    binding, skill: Skill
) -> "ProjectSkillOut":
    from app.modules.m05_skills.schemas.skill import ProjectSkillOut

    return ProjectSkillOut(
        id=binding.id,
        project_id=binding.project_id,
        skill_id=skill.id,
        slug=skill.slug,
        name=skill.name,
        category=skill.category,
        current_version=skill.current_version,
        pinned_version=binding.pinned_version,
        effective_version=binding.pinned_version or skill.current_version,
        enabled=binding.enabled,
        skill_enabled=skill.enabled,
        updated_at=binding.updated_at,
    )


async def _require_project(principal: Principal, project_id: uuid.UUID, permission: str):
    from app.modules.m02_projects.service import project_access

    async with get_session_factory()() as session:
        project = await project_access.require_project_permission(
            session, principal, project_id, permission
        )
        return project.team_id


async def list_project_skills(
    *, principal: Principal, project_id: uuid.UUID
) -> "ProjectSkillListOut":
    from app.modules.m05_skills.schemas.skill import ProjectSkillListOut

    await _require_project(principal, project_id, "project:read")
    async with get_session_factory()() as session:
        rows = await skill_repo.list_project_skills(session, project_id=project_id)
        return ProjectSkillListOut(
            items=[_binding_out(binding, skill) for binding, skill in rows]
        )


async def bind_project_skill(
    *, principal: Principal, project_id: uuid.UUID, payload: "ProjectSkillIn"
) -> "ProjectSkillOut":
    from app.modules.m05_skills.schemas.skill import ProjectSkillIn

    team_id = await _require_project(principal, project_id, "project:write")
    async with transaction() as session:
        skill = await skill_repo.get(
            session, skill_id=payload.skill_id, team_id=team_id
        )
        if skill is None:
            raise SkillNotFound()
        if payload.pinned_version is not None and not any(
            version.version == payload.pinned_version for version in skill.versions
        ):
            raise ValidationFailed(
                "固定版本不存在",
                details={"skill": skill.slug, "pinned_version": payload.pinned_version},
            )
        binding = await skill_repo.upsert_project_skill(
            session,
            project_id=project_id,
            skill_id=skill.id,
            pinned_version=payload.pinned_version,
            enabled=payload.enabled,
            created_by=principal.user_id,
        )
        skill.versions  # 确保关系已加载（selectin）
        return _binding_out(binding, skill)


async def patch_project_skill(
    *,
    principal: Principal,
    project_id: uuid.UUID,
    skill_id: uuid.UUID,
    payload: "ProjectSkillPatchIn",
) -> "ProjectSkillOut":
    from app.modules.m05_skills.schemas.skill import ProjectSkillPatchIn

    team_id = await _require_project(principal, project_id, "project:write")
    async with transaction() as session:
        skill = await skill_repo.get(session, skill_id=skill_id, team_id=team_id)
        if skill is None:
            raise SkillNotFound()
        binding = await skill_repo.get_project_skill(
            session, project_id=project_id, skill_id=skill_id
        )
        if binding is None:
            raise SkillNotFound(details={"binding": "project"})
        if payload.pinned_version is not None and not any(
            version.version == payload.pinned_version for version in skill.versions
        ):
            raise ValidationFailed(
                "固定版本不存在",
                details={"skill": skill.slug, "pinned_version": payload.pinned_version},
            )
        if payload.pinned_version is not None:
            binding.pinned_version = payload.pinned_version
        if payload.enabled is not None:
            binding.enabled = payload.enabled
        await session.flush()
        return _binding_out(binding, skill)


async def unbind_project_skill(
    *, principal: Principal, project_id: uuid.UUID, skill_id: uuid.UUID
) -> None:
    await _require_project(principal, project_id, "project:write")
    async with transaction() as session:
        deleted = await skill_repo.delete_project_skill(
            session, project_id=project_id, skill_id=skill_id
        )
        if not deleted:
            raise SkillNotFound(details={"binding": "project"})


async def resolve_project_skills(
    session: AsyncSession, *, team_id: uuid.UUID, project_id: uuid.UUID
) -> list[ResolvedSkill]:
    """解析项目绑定（启用的绑定 + 启用的 Skill），按绑定版本锁定。

    返回的顺序稳定（按 Skill 名称），便于测试与审计。
    """
    rows = await skill_repo.list_project_skills(session, project_id=project_id)
    items: list[ResolvedSkill] = []
    for binding, skill in rows:
        if not binding.enabled or not skill.enabled:
            continue
        target = binding.pinned_version or skill.current_version
        version = next((v for v in skill.versions if v.version == target), None)
        if version is None:
            continue
        items.append(
            ResolvedSkill(
                slug=skill.slug,
                name=skill.name,
                version=version.version,
                semver=str(version.manifest.get("version", "")),
                enabled=True,
                checksum=version.checksum,
                body=split_body(version.content),
            )
        )
    return items
