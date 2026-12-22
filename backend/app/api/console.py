"""Hosted runtime console. Platform access never impersonates a team member."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal
from app.modules.m08_release.service import deploy_service
from app.platform import console, operations, storage

router = APIRouter(prefix="/console", tags=["console"])
Actor = Annotated[Principal, Depends(get_principal)]
Session = Annotated[AsyncSession, Depends(get_session)]
Days = Annotated[int, Query(ge=1, le=30)]


@router.get("/apps")
async def my_apps(principal: Actor, session: Session, days: Days = 7) -> list[console.AppRow]:
    return await console.my_apps(session, principal, days)


@router.get("/platform")
async def platform(principal: Actor, session: Session, days: Days = 7) -> console.PlatformOverview:
    return await console.overview(session, principal, days)


@router.post("/apps/{deployment_id}/start", status_code=204)
async def start(deployment_id: UUID, principal: Actor, session: Session) -> None:
    await deploy_service.manage_my_app(principal, session, deployment_id, "start")


@router.post("/apps/{deployment_id}/stop", status_code=204)
async def stop(deployment_id: UUID, principal: Actor, session: Session) -> None:
    await deploy_service.manage_my_app(principal, session, deployment_id, "stop")


@router.delete("/apps/{deployment_id}", status_code=204)
async def remove(deployment_id: UUID, principal: Actor, session: Session) -> None:
    await deploy_service.manage_my_app(principal, session, deployment_id, "remove")


@router.post("/platform/apps/{deployment_id}/{action}", status_code=204)
async def platform_control(deployment_id: UUID, action: Literal["start", "stop", "restart"],
                           principal: Actor, session: Session) -> None:
    await operations.manage_instance(session, principal, deployment_id, action)


@router.delete("/platform/apps/{deployment_id}", status_code=204)
async def platform_remove(deployment_id: UUID, principal: Actor, session: Session) -> None:
    await operations.manage_instance(session, principal, deployment_id, "delete")


@router.get("/platform/projects/{project_id}/cleanup")
async def cleanup_preview(project_id: UUID, principal: Actor, session: Session) -> storage.Preview:
    return await storage.preview(session, principal, project_id)


@router.post("/platform/projects/{project_id}/cleanup")
async def cleanup(project_id: UUID, selection: storage.Selection, principal: Actor,
                  session: Session, response: Response) -> storage.CleanupResult:
    result = await storage.cleanup(session, principal, project_id, selection)
    if result.skipped or (selection.release_port and not result.released_port):
        response.status_code = 207
    return result
