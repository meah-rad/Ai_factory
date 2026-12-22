#!/usr/bin/env python3
"""Publish a local text-based web project to an AI Software Factory project."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MAX_FILE_BYTES = 3_800_000
DEFAULT_IGNORES = {
    ".git", ".secrets", ".next", "node_modules", "dist", "build", "coverage", "__pycache__",
    ".venv", "venv", ".idea", ".vscode", ".DS_Store", "Thumbs.db",
}
SECRET_NAMES = {".env", ".env.local", ".env.production", "id_rsa", "id_ed25519"}


class ApiError(RuntimeError):
    pass


def request(base: str, token: str, team: str, method: str, path: str, body=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if team:
        headers["X-Team-Id"] = team
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base.rstrip("/") + "/api/v1" + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1200]
        raise ApiError(f"{method} {path}: HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise ApiError(f"无法连接平台 {base}: {exc.reason}") from exc


def project_files(root: Path):
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in DEFAULT_IGNORES for part in rel.parts) or path.name in SECRET_NAMES or path.name.lower().startswith(".env"):
            continue
        if path.is_symlink() or not path.is_file():
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ApiError(f"文件超过平台单文件上限（3.8 MB）：{rel}")
        content = path.read_bytes()
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ApiError(f"发现非 UTF-8 文件，当前上传入口不支持二进制文件：{rel}") from exc
        yield rel.as_posix(), text


def main():
    parser = argparse.ArgumentParser(description="同步本地项目、构建镜像并部署到 AI Software Factory")
    parser.add_argument("path", nargs="?", default=".", help="本地项目目录，默认当前目录")
    parser.add_argument("--base-url", default=os.getenv("AIFACTORY_URL"), help="平台地址；也可设置 AIFACTORY_URL")
    parser.add_argument("--team-id", default=os.getenv("AIFACTORY_TEAM_ID"), help="团队 UUID；也可设置 AIFACTORY_TEAM_ID")
    parser.add_argument("--project-id", default=os.getenv("AIFACTORY_PROJECT_ID"), help="平台项目 UUID；也可设置 AIFACTORY_PROJECT_ID")
    parser.add_argument("--token", default=os.getenv("AIFACTORY_TOKEN"), help="访问令牌；也可设置 AIFACTORY_TOKEN")
    host = parser.add_mutually_exclusive_group()
    host.add_argument("--auto-host", action="store_true", help="使用平台自动分配的域名，替换旧的部署目标域名")
    host.add_argument("--host", default=None, help="可选应用域名，例如 mytool.apps.example.com")
    parser.add_argument("--list", action="store_true", help="列出账号、团队和可见项目，不发布")
    parser.add_argument("--new-team", help="首次发布：创建一个新团队，须与 --new-project 同用")
    parser.add_argument("--new-project", help="首次发布：在指定团队创建新项目")
    args = parser.parse_args()
    if not args.base_url or not args.token:
        parser.error("请配置 AIFACTORY_URL 和 AIFACTORY_TOKEN")
    if args.list:
        if args.new_team or args.new_project:
            parser.error("--list 不能与创建选项一起使用")
        me = request(args.base_url, args.token, "", "GET", "/auth/me")
        print(f"用户 {me['user']['id']}")
        for team in me["teams"]:
            print(f"团队 {team['name']} ({team['role']}): {team['id']}")
            projects = request(args.base_url, args.token, team["id"], "GET", "/projects")
            for project in projects["items"]:
                print(f"  {project['name']}: {project['id']}")
        return 0
    if bool(args.new_team) == bool(args.team_id):
        parser.error("请指定 AIFACTORY_TEAM_ID 或 --new-team，不能同时设置")
    if bool(args.new_project) == bool(args.project_id) or (args.new_team and not args.new_project):
        parser.error("请指定 AIFACTORY_PROJECT_ID 或 --new-project；新团队必须创建新项目")
    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        parser.error(f"项目目录不存在：{root}")
    files = list(project_files(root))
    if not files:
        raise ApiError("项目中没有可上传的 UTF-8 文本文件")

    # Validate local files before creating any remote resources. Print IDs immediately
    # so retries after build failures can reuse the same team and project.
    if args.new_team:
        team = request(args.base_url, args.token, "", "POST", "/teams", {"name": args.new_team})
        args.team_id = team["id"]
        print(f"AIFACTORY_TEAM_ID={args.team_id}", flush=True)
    if args.new_project:
        project = request(args.base_url, args.token, args.team_id, "POST", "/projects",
                          {"name": args.new_project})
        args.project_id = project["id"]
        print(f"AIFACTORY_PROJECT_ID={args.project_id}", flush=True)
    prefix = "/projects/" + urllib.parse.quote(args.project_id, safe="")
    print(f"同步 {len(files)} 个文件到平台工作区…")
    request(args.base_url, args.token, args.team_id, "POST", prefix + "/workspace")
    for index, (relative, content) in enumerate(files, 1):
        request(args.base_url, args.token, args.team_id, "PUT", prefix + "/workspace/file", {
            "path": relative, "content": content,
        })
        print(f"  [{index}/{len(files)}] {relative}")
    # A deleted runtime can be redeployed without modifying the source first.
    status = request(args.base_url, args.token, args.team_id, "GET", prefix + "/workspace/git/status")
    if status["dirty"]:
        request(args.base_url, args.token, args.team_id, "POST", prefix + "/workspace/git/commit", {
            "message": "Publish local project via AI Factory Skill",
        })

    print("开始构建镜像…")
    build = request(args.base_url, args.token, args.team_id, "POST", prefix + "/builds", {})
    build_id = build["id"]
    deadline = time.monotonic() + 1800
    while time.monotonic() < deadline:
        build = request(args.base_url, args.token, args.team_id, "GET", f"/builds/{build_id}")
        state = build.get("status")
        if state == "succeeded":
            break
        if state == "failed":
            raise ApiError("镜像构建失败：\n" + str(build.get("build_log") or build.get("error_code") or "请查看平台构建日志"))
        print(f"  构建状态：{state}")
        time.sleep(3)
    else:
        raise ApiError("等待构建超时，请到平台查看构建状态")

    image_ref = build.get("tag")
    if not image_ref:
        raise ApiError("构建成功响应中没有镜像 tag，无法部署")
    existing_target = request(args.base_url, args.token, args.team_id, "GET", prefix + "/deploy-target")
    target = {
        "kind": "traefik",
        "image_ref": image_ref,
        "enabled": (existing_target or {}).get("enabled", True),
        "env": (existing_target or {}).get("env", {}),
    }
    if args.host:
        target["app_host"] = args.host
    elif not args.auto_host and existing_target and existing_target.get("app_host"):
        target["app_host"] = existing_target["app_host"]
    request(args.base_url, args.token, args.team_id, "PUT", prefix + "/deploy-target", target)
    deployment = request(args.base_url, args.token, args.team_id, "POST", prefix + "/deployments", {"build_id": build_id})
    deployment_id = deployment["id"]
    print("部署任务已提交…")
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        deployment = request(args.base_url, args.token, args.team_id, "GET", f"/deployments/{deployment_id}")
        state = deployment.get("status")
        if state == "deployed":
            print(f"部署完成：{deployment.get('url')}")
            return 0
        if state == "failed":
            raise ApiError("部署失败：\n" + str(deployment.get("log") or deployment.get("error_code") or "请查看平台部署日志"))
        print(f"  部署状态：{state}")
        time.sleep(3)
    raise ApiError("等待部署超时，请到平台查看部署状态")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as exc:
        print(f"发布失败：{exc}", file=sys.stderr)
        sys.exit(1)


