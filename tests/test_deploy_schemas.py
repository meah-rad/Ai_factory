"""M08 部署请求模型的纯函数校验（Day 16）。

只测 schema，不碰数据库：环境变量白名单、端口段、部署输入二选一由 service 负责。
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.m08_release.schemas.deploy import DeployTargetIn, DeploymentIn


def test_minimal_target_defaults() -> None:
    target = DeployTargetIn()
    assert target.kind == "traefik"
    assert target.env == {}
    assert target.enabled is True
    assert target.app_host is None


def test_target_accepts_env_and_host() -> None:
    target = DeployTargetIn(
        app_host="demo.apps.localhost",
        env={"APP_ENV": "prod", "FEATURE_1": "on"},
        image_ref="aifactory/apps/demo:v1",
    )
    assert target.app_host == "demo.apps.localhost"
    assert target.env["APP_ENV"] == "prod"


@pytest.mark.parametrize(
    "env",
    [
        {"lower": "x"},
        {"1BAD": "x"},
        {"": "x"},
        {"A" * 65: "x"},
        {"OK": "x" * 1025},
    ],
)
def test_target_rejects_bad_env(env: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        DeployTargetIn(env=env)


def test_target_rejects_too_many_env() -> None:
    with pytest.raises(ValidationError):
        DeployTargetIn(env={f"K{i:02d}": "x" for i in range(21)})


def test_target_rejects_unknown_kind() -> None:
    with pytest.raises(ValidationError):
        DeployTargetIn(kind="kubernetes")


def test_target_host_max_length() -> None:
    with pytest.raises(ValidationError):
        DeployTargetIn(app_host="a" * 161)


def test_deployment_allows_image_or_build() -> None:
    assert DeploymentIn(image_ref="aifactory/apps/demo:v1").build_id is None
    assert DeploymentIn(build_id="00000000-0000-0000-0000-000000000001").image_ref is None
    assert DeploymentIn().image_ref is None
