"""Day 18 回滚策略的纯函数测试。

回滚的核心规则是「哪些历史版本允许回滚」以及新容器命名；这两段逻辑不依赖
数据库与 docker，适合在单元测试里锁住，避免以后改动把边界放宽。
"""

from __future__ import annotations

import pytest

from app.modules.m08_release.schemas.deploy import DeploymentOut
from app.modules.m08_release.service.deploy_service import (
    _container_name,
    _is_missing_container,
    rollback_allowed,
)


@pytest.mark.parametrize(
    ("status", "is_current", "expected"),
    [
        # 当前正在运行的版本不需要回滚到自己
        ("deployed", True, False),
        # 历史 deployed 记录（正常应已停止）仍允许回滚，属于对账后的兜底
        ("deployed", False, True),
        ("stopped", False, True),
        ("failed", False, True),
        # 还没跑完的版本没有可用的运行结果
        ("pending", False, False),
        ("deploying", False, False),
    ],
)
def test_rollback_allowed(status: str, is_current: bool, expected: bool) -> None:
    assert rollback_allowed(status, is_current=is_current) is expected


def test_container_name_is_docker_safe() -> None:
    assert _container_name("My Project!!", 3) == "aif-app-my-project-v3"


def test_container_name_truncates_long_slug() -> None:
    name = _container_name("a" * 80, 12)
    assert name == f"aif-app-{'a' * 48}-v12"
    assert len(name) <= 63


def test_missing_container_detection() -> None:
    assert _is_missing_container({"error": "docker start 失败：No such container: x"})
    assert _is_missing_container({"log": "错误：容器不存在"})
    assert not _is_missing_container({"error": "docker start 失败（退出码 1）"})


def test_deployment_out_exposes_rollback_source() -> None:
    assert "rolled_back_from" in DeploymentOut.model_fields
    assert DeploymentOut.model_fields["rolled_back_from"].default is None
