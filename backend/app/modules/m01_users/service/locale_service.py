"""M01 语言服务：注册表读取、语言校验、回退链解析（ADR-015）。

**这是全后端唯一实现语言回退链的地方。** 其他模块要解析 `*_i18n` 字段时调用
`translate()`，不得各自再写一套 fallback —— 三套 fallback 必然不一致，
表现为「同一个缺失译文在不同页面显示不同内容」。

进程内缓存：注册表是小表、几乎不变，缓存 60 秒；改语言后最多 1 分钟生效。
这是有意的取舍 —— 语言切换不需要「立即生效到毫秒」。
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from app.core.db import get_session_factory
from app.core.errors import LocaleUnsupported
from app.modules.m01_users.repo import locale_repo

_CACHE_TTL_SECONDS = 60.0
_CHAIN_MAX_DEPTH = 5

_cache: "_Snapshot | None" = None


@dataclass(frozen=True)
class LocaleInfo:
    code: str
    native_name: str
    english_name: str
    direction: str
    fallback_code: str | None
    sort_order: int
    is_default: bool


@dataclass(frozen=True)
class _Snapshot:
    locales: tuple[LocaleInfo, ...]
    default_locale: str
    fetched_at: float

    def codes(self) -> list[str]:
        return [item.code for item in self.locales]

    def by_code(self, code: str) -> LocaleInfo | None:
        for item in self.locales:
            if item.code == code:
                return item
        return None


def canonicalize(code: str) -> str:
    """把 `zh_cn` / `ZH-CN` 归一成 BCP-47 的规范大小写 `zh-CN`。

    只做格式归一，不做合法性判断 —— 合法性由注册表决定。
    """
    parts = [p for p in re.split(r"[-_]", code.strip()) if p]
    if not parts:
        return ""
    out = [parts[0].lower()]
    for part in parts[1:]:
        if len(part) == 4 and part.isalpha():
            out.append(part.title())  # 书写系统，如 Hans / Latn
        elif len(part) == 2 and part.isalpha():
            out.append(part.upper())  # 地区，如 CN / US
        else:
            out.append(part)
    return "-".join(out)


def base_language(code: str) -> str:
    """`en-US` → `en`；无子标签时原样返回。"""
    return code.split("-", 1)[0]


async def _load_snapshot(*, force: bool = False) -> _Snapshot:
    global _cache
    now = time.monotonic()
    if not force and _cache is not None and now - _cache.fetched_at < _CACHE_TTL_SECONDS:
        return _cache

    async with get_session_factory()() as session:
        rows = await locale_repo.list_locales(session, active_only=False)
        raw_default = await locale_repo.get_setting(session, locale_repo.DEFAULT_LOCALE_SETTING)

    default_code = ""
    if isinstance(raw_default, dict):
        value = raw_default.get("code")
        if isinstance(value, str):
            default_code = canonicalize(value)
    if not default_code:
        # 没配置时退到排序最前的启用语言，绝不抛异常（否则首页都打不开）
        active = [r for r in rows if r.is_active]
        default_code = canonicalize(active[0].code) if active else "zh-CN"

    locales = tuple(
        LocaleInfo(
            code=canonicalize(row.code),
            native_name=row.native_name,
            english_name=row.english_name,
            direction=row.direction,
            fallback_code=canonicalize(row.fallback_code) if row.fallback_code else None,
            sort_order=row.sort_order,
            is_default=canonicalize(row.code) == default_code,
        )
        for row in rows
        if row.is_active
    )
    _cache = _Snapshot(
        locales=tuple(sorted(locales, key=lambda x: (x.sort_order, x.code))),
        default_locale=default_code,
        fetched_at=now,
    )
    return _cache


async def list_locales(*, active_only: bool = True) -> list[LocaleInfo]:
    snapshot = await _load_snapshot()
    return list(snapshot.locales) if active_only else list(snapshot.locales)


async def default_locale() -> str:
    return (await _load_snapshot()).default_locale


async def assert_locale(code: str | None) -> str:
    """校验语言是否启用，返回规范写法的 code；不合法抛 `LOCALE_UNSUPPORTED`。"""
    snapshot = await _load_snapshot()
    if not code:
        return snapshot.default_locale
    candidate = canonicalize(code)
    if candidate not in snapshot.codes():
        raise LocaleUnsupported(
            f"Language '{code}' is not enabled on this platform",
            details={"locale": code, "supported": snapshot.codes()},
        )
    return candidate


async def resolve_locale(
    requested: str | Sequence[str] | None,
    *,
    team_id: Any = None,
    user_id: Any = None,
) -> str:
    """按 `请求语言 → 团队默认 → 平台默认` 顺序选出可用语言。

    团队/用户级覆盖要等 `m01_teams.default_locale` / `m01_users.locale` 落地（Day 3），
    因此当前实现只做「请求语言 → 平台默认」；参数位先留好，避免调用方以后改签名。
    """
    snapshot = await _load_snapshot()
    supported = snapshot.codes()

    candidates: list[str] = []
    if isinstance(requested, str):
        candidates.append(requested)
    elif requested:
        candidates.extend([item for item in requested if isinstance(item, str)])

    for raw in candidates:
        candidate = canonicalize(raw)
        if candidate in supported:
            return candidate
        # en-US 有请求、注册表只有 en 时也算命中，但只在显式请求时放宽
        base = base_language(candidate)
        if base in supported and base != candidate:
            return base

    return snapshot.default_locale


async def build_fallback_chain(locale: str) -> list[str]:
    """回退链：自身 → 注册表 fallback_code（可多级）→ 平台默认 → 基础语言去重。"""
    snapshot = await _load_snapshot()
    supported = snapshot.codes()
    chain: list[str] = []

    current: str | None = canonicalize(locale) if locale else None
    depth = 0
    while current and depth < _CHAIN_MAX_DEPTH:
        if current not in chain and current in supported:
            chain.append(current)
        info = snapshot.by_code(current)
        current = info.fallback_code if info else None
        depth += 1

    for extra in (snapshot.default_locale, base_language(chain[0]) if chain else None):
        if extra and extra in supported and extra not in chain:
            chain.append(extra)

    return chain or [snapshot.default_locale]


async def translate(
    mapping: Mapping[str, str] | None,
    locale: str,
    *,
    key: str | None = None,
) -> str:
    """按回退链从语言映射中取值。

    返回 `[missing:<key>]` 而不是空字符串 —— 空字符串会静默变成「标签旁边什么都没有」，
    标记出来才能在测试与截图检查里被发现。
    """
    if not mapping:
        return f"[missing:{key}]" if key else "[missing]"

    chain = await build_fallback_chain(locale)
    for code in chain:
        value = mapping.get(code)
        if isinstance(value, str) and value.strip():
            return value

    # 链上都没有：退到映射里的任意非空值，总比空白好
    for value in mapping.values():
        if isinstance(value, str) and value.strip():
            return value

    return f"[missing:{key}]" if key else "[missing]"


def reset_cache() -> None:
    """测试与「刚改完语言表」时用。"""
    global _cache
    _cache = None
