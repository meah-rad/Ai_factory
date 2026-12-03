"""M05 接口：Skill 导入、不可变版本、启停与绑定预览（Day 10）。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_principal
from app.core.principal import Principal
from app.modules.m05_skills.schemas.skill import (
    SkillContentIn,
    SkillImportIn,
    SkillListOut,
    SkillOut,
    SkillPatchIn,
    SkillPreviewIn,
    SkillPreviewOut,
    SkillValidateOut,
    SkillVersionDetailOut,
    SkillVersionOut,
)
from app.modules.m05_skills.service import skill_service

router = APIRouter(prefix="/skills", tags=["skills"])


# 静态路径必须放在 `/{skill_id}` 之前，否则 "validate" 会被当成 UUID 解析。
@router.post("/validate", response_model=SkillValidateOut)
async def validate_skill(
    payload: SkillContentIn, principal: Principal = Depends(get_principal)
) -> SkillValidateOut:
    return await skill_service.validate_content(principal=principal, payload=payload)


@router.post("/preview", response_model=SkillPreviewOut)
async def preview_skills(
    payload: SkillPreviewIn, principal: Principal = Depends(get_principal)
) -> SkillPreviewOut:
    return await skill_service.preview_bindings(principal=principal, slugs=payload.slugs)


@router.get("", response_model=SkillListOut)
async def get_skills(
    principal: Principal = Depends(get_principal),
    category: str | None = Query(default=None, max_length=64),
    enabled: bool | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=200),
) -> SkillListOut:
    return await skill_service.list_skills(
        principal=principal, category=category, enabled=enabled, q=q, limit=limit
    )


@router.post("", response_model=SkillOut, status_code=201)
async def import_skill(
    payload: SkillImportIn, principal: Principal = Depends(get_principal)
) -> SkillOut:
    return await skill_service.import_skill(principal=principal, payload=payload)


@router.get("/{skill_id}", response_model=SkillOut)
async def get_skill(
    skill_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> SkillOut:
    return await skill_service.get_skill(principal=principal, skill_id=skill_id)


@router.patch("/{skill_id}", response_model=SkillOut)
async def patch_skill(
    skill_id: uuid.UUID,
    payload: SkillPatchIn,
    principal: Principal = Depends(get_principal),
) -> SkillOut:
    return await skill_service.set_enabled(
        principal=principal, skill_id=skill_id, payload=payload
    )


@router.get("/{skill_id}/versions", response_model=list[SkillVersionOut])
async def get_versions(
    skill_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> list[SkillVersionOut]:
    return await skill_service.list_versions(principal=principal, skill_id=skill_id)


@router.post("/{skill_id}/versions", response_model=SkillOut, status_code=201)
async def post_version(
    skill_id: uuid.UUID,
    payload: SkillContentIn,
    principal: Principal = Depends(get_principal),
) -> SkillOut:
    return await skill_service.publish_version(
        principal=principal, skill_id=skill_id, payload=payload
    )


@router.get("/{skill_id}/versions/{version}", response_model=SkillVersionDetailOut)
async def get_version(
    skill_id: uuid.UUID,
    version: int,
    principal: Principal = Depends(get_principal),
) -> SkillVersionDetailOut:
    return await skill_service.get_version(
        principal=principal, skill_id=skill_id, version=version
    )
