"""Day 15：Dockerfile 生成规则的单元测试（纯函数，不碰数据库/沙箱）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.modules.m08_release.service.release_service import (
    detect_stack,
    read_dockerfiles,
    render_dockerfile,
)


def _write(root: Path, name: str, content: str = "x") -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({}, "unknown"),
        ({"index.html": "<html></html>"}, "static"),
        ({"requirements.txt": "flask"}, "python"),
        ({"pyproject.toml": "[project]"}, "python"),
        ({"app.py": "print(1)"}, "python"),
        ({"package.json": "{}"}, "node"),
        # node 优先于 python：一个目录同时有两者时，前端工程更可能需要 node 构建
        ({"package.json": "{}", "app.py": "print(1)"}, "node"),
    ],
)
def test_detect_stack(tmp_path: Path, files: dict[str, str], expected: str) -> None:
    for name, content in files.items():
        _write(tmp_path, name, content)
    assert detect_stack(tmp_path) == expected


def test_python_dockerfile_contract() -> None:
    text = render_dockerfile("python", slug="demo")
    assert text.startswith("FROM python:3.12-slim-bookworm")
    assert "requirements.txt" in text
    assert "EXPOSE 8080" in text
    assert 'CMD ["python", "app.py"]' in text


def test_node_dockerfile_contract() -> None:
    text = render_dockerfile("node", slug="demo")
    assert "FROM node:22-alpine" in text
    assert "npm ci" in text
    assert "EXPOSE 8080" in text
    assert 'CMD ["npm", "start"]' in text


def test_static_dockerfile_contract() -> None:
    text = render_dockerfile("static", slug="demo")
    assert "FROM nginx:1.27-alpine" in text
    assert "listen 8080;" in text
    assert "COPY . /usr/share/nginx/html" in text


def test_unknown_dockerfile_explains_itself() -> None:
    text = render_dockerfile("unknown", slug="demo")
    assert "Dockerfile" in text
    assert "FROM alpine" in text


def test_workspace_dockerfile_wins(tmp_path: Path) -> None:
    _write(tmp_path, "app.py", "print(1)")
    _write(tmp_path, "Dockerfile", "FROM custom:1\n")
    path, source, text = read_dockerfiles(tmp_path, slug="demo")
    assert (path, source) == ("Dockerfile", "workspace")
    assert text == "FROM custom:1\n"


def test_workspace_dockerfile_in_docker_subdir(tmp_path: Path) -> None:
    _write(tmp_path, "Dockerfile", "FROM root:1\n")
    _write(tmp_path, "docker/Dockerfile", "FROM sub:1\n")
    path, source, text = read_dockerfiles(tmp_path, slug="demo")
    assert (path, source) == ("Dockerfile", "workspace")
    assert text == "FROM root:1\n"


def test_generated_when_missing(tmp_path: Path) -> None:
    _write(tmp_path, "requirements.txt", "flask")
    path, source, text = read_dockerfiles(tmp_path, slug="demo")
    assert path == "Dockerfile"
    assert source == "generated"
    assert "pip install" in text
