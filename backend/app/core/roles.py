"""角色定义：只放类型与顺序，不依赖任何模块（避免 principal ↔ rbac 循环 import）。"""

from __future__ import annotations

from typing import Literal

Role = Literal["owner", "admin", "member", "viewer"]

ROLE_ORDER: tuple[Role, ...] = ("viewer", "member", "admin", "owner")


def role_rank(role: Role) -> int:
    """数字越大权限越强。仅用于「比较强弱」的提示，鉴权一律走显式矩阵。"""
    return ROLE_ORDER.index(role)
