"""Day 26：审计归类与路径逃逸的单元测试。"""

from __future__ import annotations

import pytest

from app.core.errors import WorkspacePathEscape
from app.modules.m01_users.service.audit_service import classify
from app.modules.m06_workspace.service.workspace_service import normalize_relative


@pytest.mark.parametrize(
    ("method", "path", "expected"),
    [
        ("POST", "/projects", "project.create"),
        ("PATCH", "/projects/abc", "project.update"),
        ("DELETE", "/teams/x/members/y", "team.delete"),
        ("POST", "/deployments/abc/rollback", "deploy.rollback"),
        ("POST", "/deployments/abc/stop", "deploy.stop"),
        ("POST", "/production-runs/abc/retry", "production.retry"),
        ("POST", "/skills/projects/p/skills", "skill.create"),
        ("POST", "/providers/x/test", "model.create"),
        ("GET", "/audit-logs", "audit.get"),
        ("POST", "/auth/login", "auth.create"),
    ],
)
def test_classify(method: str, path: str, expected: str) -> None:
    assert classify(method, path) == expected


def test_normalize_relative_accepts_nested_path() -> None:
    assert normalize_relative("src/app.py") == "src/app.py"
    assert normalize_relative("./src//app.py") == "src/app.py"


@pytest.mark.parametrize(
    "path",
    ["../etc/passwd", "/etc/passwd", ".git/config", "a/../../b", "C:\\Windows\\win.ini"],
)
def test_normalize_relative_rejects_escape(path: str) -> None:
    with pytest.raises(WorkspacePathEscape):
        normalize_relative(path)
