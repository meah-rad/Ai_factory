"""M05 接口：Skill 导入、不可变版本、启停与绑定预览（Day 10）。"""

from __future__ import annotations

import io
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_principal
from app.core.principal import Principal
from app.modules.m05_skills.schemas.skill import (
    ProjectSkillIn,
    ProjectSkillListOut,
    ProjectSkillOut,
    ProjectSkillPatchIn,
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


_SKILL_ASSET_ROOT = Path(__file__).resolve().parents[1] / "assets" / "aifactory-deploy"

router = APIRouter(prefix="/skills", tags=["skills"])


# 静态路径必须放在 `/{skill_id}` 之前，否则 "validate" 会被当成 UUID 解析。
@router.get("/platform/aifactory-deploy/download")
async def download_aifactory_deploy_skill(
    principal: Principal = Depends(get_principal),
) -> Response:
    """Download the platform's canonical deployment Skill as a zip bundle."""
    del principal  # Authentication is required; the bundle itself is platform-wide.
    if not _SKILL_ASSET_ROOT.is_dir():
        return Response(status_code=404)

    payload = io.BytesIO()
    with zipfile.ZipFile(payload, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file_path in sorted(path for path in _SKILL_ASSET_ROOT.rglob("*") if path.is_file()):
            relative = file_path.relative_to(_SKILL_ASSET_ROOT).as_posix()
            archive.write(file_path, f"aifactory-deploy/{relative}")

    return Response(
        content=payload.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="aifactory-deploy.zip"'},
    )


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


# ------------------------------ 项目 Skill 绑定（Day 25） ------------------------------


@router.get(
    "/projects/{project_id}/skills", response_model=ProjectSkillListOut
)
async def list_project_skills(
    project_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> ProjectSkillListOut:
    return await skill_service.list_project_skills(
        principal=principal, project_id=project_id
    )


@router.post(
    "/projects/{project_id}/skills",
    response_model=ProjectSkillOut,
    status_code=status.HTTP_201_CREATED,
)
async def bind_project_skill(
    project_id: uuid.UUID,
    payload: ProjectSkillIn,
    principal: Principal = Depends(get_principal),
) -> ProjectSkillOut:
    return await skill_service.bind_project_skill(
        principal=principal, project_id=project_id, payload=payload
    )


@router.patch(
    "/projects/{project_id}/skills/{skill_id}", response_model=ProjectSkillOut
)
async def patch_project_skill(
    project_id: uuid.UUID,
    skill_id: uuid.UUID,
    payload: ProjectSkillPatchIn,
    principal: Principal = Depends(get_principal),
) -> ProjectSkillOut:
    return await skill_service.patch_project_skill(
        principal=principal,
        project_id=project_id,
        skill_id=skill_id,
        payload=payload,
    )


@router.delete(
    "/projects/{project_id}/skills/{skill_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def unbind_project_skill(
    project_id: uuid.UUID,
    skill_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
) -> Response:
    await skill_service.unbind_project_skill(
        principal=principal, project_id=project_id, skill_id=skill_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
