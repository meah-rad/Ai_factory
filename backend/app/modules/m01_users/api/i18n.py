"""语言注册表接口（API_CONVENTIONS.md §9.1）。

前端切换器、`[locale]` 路由与构建期词典校验都从这里取语言清单 —— 代码里没有写死的语言数组。
"""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.m01_users.schemas.locale import LocaleListOut, LocaleOut
from app.modules.m01_users.service import locale_service

router = APIRouter(tags=["i18n"])


@router.get(
    "/i18n/locales",
    response_model=LocaleListOut,
    summary="列出启用的语言",
    description=(
        "返回 `m01_locales` 注册表中启用的语言，供前端路由、语言切换器与词典校验使用。"
        "新增语言只需在此注册表插入记录并补一份词典，无需改代码。"
    ),
)
async def list_locales() -> LocaleListOut:
    locales = await locale_service.list_locales()
    default = await locale_service.default_locale()
    return LocaleListOut(
        items=[
            LocaleOut(
                code=item.code,
                native_name=item.native_name,
                english_name=item.english_name,
                direction=item.direction,
                fallback_code=item.fallback_code,
                is_default=item.code == default,
            )
            for item in locales
        ],
        default_locale=default,
    )
