"""构建器：唯一持有 docker.sock 的服务（Day 15，ADR-031）。

后端不碰 docker.sock，只通过内网 HTTP + 共享密钥调用这里。本服务只接受
「在 /workspaces 下、用固定 tag 规则」的构建请求，不接受任意命令、任意参数。
"""

from __future__ import annotations

import hmac
import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = os.environ.get("BUILDER_TOKEN", "")
WORKSPACE_ROOT = Path(os.environ.get("WORKSPACE_ROOT", "/workspaces")).resolve()
BUILD_TIMEOUT_SECONDS = int(os.environ.get("BUILD_TIMEOUT_SECONDS", "900"))
MAX_LOG_CHARS = 200_000

TAG_RE = re.compile(r"^aifactory/apps/[a-z0-9][a-z0-9-]{0,62}:v[0-9]{1,6}$")
DOCKERFILE_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
CONTAINER_RE = re.compile(r"^aif-app-[a-z0-9][a-z0-9-]{0,60}$")
ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
DEPLOY_NETWORK = os.environ.get("DEPLOY_NETWORK", "aif-edge")
DEPLOY_PORT_START = int(os.environ.get("DEPLOY_PORT_START", "9100"))
DEPLOY_PORT_END = int(os.environ.get("DEPLOY_PORT_END", "9199"))
# Traefik 3.1 的 Docker provider 只讲 Docker API 1.24，而本机 Engine 29 最低 1.44，
# 因此路由走 file provider：builder 启动/停止容器时同步写动态配置。
TRAEFIK_DYNAMIC_DIR = os.environ.get("TRAEFIK_DYNAMIC_DIR", "")
HOST_IN_RULE = re.compile(r"Host\(`([a-z0-9.-]+)`\)")


def _traefik_config_path(name: str) -> Path:
    return Path(TRAEFIK_DYNAMIC_DIR) / f"{name}.yml"


def _traefik_route(name: str, host: str) -> None:
    """为容器写一条 file provider 路由（幂等）。"""
    if not TRAEFIK_DYNAMIC_DIR or not HOST_IN_RULE.fullmatch(f"Host(`{host}`)"):
        return
    text = (
        "http:\n"
        "  routers:\n"
        f"    {name}:\n"
        f"      rule: Host(`{host}`)\n"
        "      entryPoints: [web]\n"
        f"      service: {name}\n"
        "  services:\n"
        f"    {name}:\n"
        "      loadBalancer:\n"
        "        servers:\n"
        f"          - url: http://{name}:8080\n"
    )
    Path(TRAEFIK_DYNAMIC_DIR).mkdir(parents=True, exist_ok=True)
    _traefik_config_path(name).write_text(text, encoding="utf-8")


def _traefik_toggle(name: str, enabled: bool) -> None:
    if not TRAEFIK_DYNAMIC_DIR:
        return
    path = _traefik_config_path(name)
    parked = path.with_suffix(".yml.off")
    if enabled and parked.exists():
        parked.replace(path)
    elif not enabled and path.exists():
        path.replace(parked)


_build_lock = threading.Lock()


def _error(message: str, *, status: int = 400, log: str = "") -> tuple[int, dict]:
    return status, {"ok": False, "error": message, "log": log}


def _validate_context(raw: object) -> Path | None:
    if not isinstance(raw, str) or not raw:
        return None
    candidate = Path(raw).resolve()
    if candidate != WORKSPACE_ROOT and WORKSPACE_ROOT not in candidate.parents:
        return None
    if not candidate.is_dir():
        return None
    return candidate


def _docker(argv: list[str], *, timeout: int = 60) -> tuple[int, str]:
    try:
        result = subprocess.run(  # noqa: S603 - 固定 argv，无 shell
            argv, capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return 124, "docker 命令超时"
    except OSError as exc:
        return 127, f"无法执行 docker：{exc}"
    text = ((result.stdout or "") + "\n" + (result.stderr or "")).strip()
    return result.returncode, text[:MAX_LOG_CHARS]


def _containers_run(payload: dict) -> tuple[int, dict]:
    """启动一个应用容器：镜像只能是本平台构建出来的，参数白名单固定。"""
    image = payload.get("image")
    if not isinstance(image, str) or not TAG_RE.match(image):
        return _error("image 必须是 aifactory/apps/<slug>:v<数字>")

    name = payload.get("name")
    if not isinstance(name, str) or not CONTAINER_RE.match(name):
        return _error("name 必须匹配 aif-app-<slug>")

    try:
        port = int(payload.get("port"))
    except (TypeError, ValueError):
        return _error("port 必须是整数")
    if port < DEPLOY_PORT_START or port > DEPLOY_PORT_END:
        return _error(f"port 必须在 {DEPLOY_PORT_START}-{DEPLOY_PORT_END} 之间")

    env = payload.get("env") or {}
    if not isinstance(env, dict):
        return _error("env 必须是对象")
    env_args: list[str] = []
    for key, value in env.items():
        if not isinstance(key, str) or not ENV_KEY_RE.match(key):
            return _error("env 键必须是全大写字母/数字/下划线")
        if not isinstance(value, str) or len(value) > 1024:
            return _error("env 值必须是不超过 1024 字符的字符串")
        env_args.extend(["-e", f"{key}={value}"])

    labels = payload.get("labels") or {}
    if not isinstance(labels, dict):
        return _error("labels 必须是对象")
    label_args: list[str] = []
    for key, value in labels.items():
        if not isinstance(key, str) or not isinstance(value, str):
            return _error("labels 的键和值必须是字符串")
        if not re.match(r"^[a-zA-Z0-9._/-]{1,96}$", key):
            return _error("label 键不合法")
        label_args.extend(["--label", f"{key}={value[:200]}"])

    argv = [
        "docker",
        "run",
        "-d",
        "--name",
        name,
        "--restart",
        "unless-stopped",
        "--network",
        DEPLOY_NETWORK,
        "-p",
        f"{port}:8080",
        *env_args,
        *label_args,
        image,
    ]
    code, log = _docker(argv, timeout=120)
    if code != 0:
        _traefik_toggle(name, False)
        return _error(f"docker run 失败（退出码 {code}）", status=422, log=log)

    host = ""
    for key, value in labels.items():
        if key.endswith(".rule"):
            match = HOST_IN_RULE.search(value)
            if match:
                host = match.group(1)
                break
    if host:
        try:
            _traefik_route(name, host)
        except OSError as exc:
            log = (log + f"\n[traefik] 写路由失败：{exc}").strip()
    return 200, {"ok": True, "container": name, "log": log, "port": port}


def _container_op(payload: dict, action: str) -> tuple[int, dict]:
    name = payload.get("name")
    if not isinstance(name, str) or not CONTAINER_RE.match(name):
        return _error("name 必须匹配 aif-app-<slug>")
    code, log = _docker(["docker", action, name], timeout=120)
    if code != 0:
        return _error(f"docker {action} 失败（退出码 {code}）", status=422, log=log)
    _traefik_toggle(name, action == "start")
    return 200, {"ok": True, "container": name, "log": log}


def _container_inspect(payload: dict) -> tuple[int, dict]:
    name = payload.get("name")
    if not isinstance(name, str) or not CONTAINER_RE.match(name):
        return _error("name 必须匹配 aif-app-<slug>")
    code, log = _docker(
        [
            "docker",
            "inspect",
            "-f",
            "{{.State.Status}} {{.State.ExitCode}} {{.RestartCount}} {{.State.StartedAt}}",
            name,
        ],
        timeout=30,
    )
    if code != 0:
        return 404, {"ok": False, "error": "容器不存在", "log": log}
    parts = log.split()
    status_text = parts[0] if parts else "unknown"
    exit_code = int(parts[1]) if len(parts) > 1 and parts[1].lstrip("-").isdigit() else 0
    restart_count = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
    started_at = parts[3] if len(parts) > 3 else ""
    return 200, {
        "ok": True,
        "container": name,
        "status": status_text,
        "exit_code": exit_code,
        "restart_count": restart_count,
        "started_at": started_at,
    }


_SIZE_UNITS = {
    "b": 1.0 / (1024 * 1024),
    "kb": 1.0 / 1024,
    "kib": 1.0 / 1024,
    "mb": 1.0,
    "mib": 1.0,
    "gb": 1024.0,
    "gib": 1024.0,
}


def _size_mb(value: str) -> float:
    """把 `12.34MiB` / `1.2kB` / `0B` 解析成 MB（容器 stats 输出格式）。"""
    text = (value or "").strip().replace(" ", "")
    for unit in ("KiB", "MiB", "GiB", "kB", "MB", "GB", "B"):
        if text.lower().endswith(unit.lower()):
            number = text[: len(text) - len(unit)]
            try:
                return round(float(number) * _SIZE_UNITS[unit.lower()], 2)
            except ValueError:
                return 0.0
    return 0.0


def _container_logs(payload: dict) -> tuple[int, dict]:
    name = payload.get("name")
    if not isinstance(name, str) or not CONTAINER_RE.match(name):
        return _error("name 必须匹配 aif-app-<slug>")
    try:
        tail = int(payload.get("tail", 200))
    except (TypeError, ValueError):
        return _error("tail 必须是整数")
    tail = max(1, min(tail, 500))
    code, log = _docker(["docker", "logs", "--tail", str(tail), "--timestamps", name], timeout=30)
    if code != 0:
        return 404, {"ok": False, "error": "读取容器日志失败", "log": log}
    return 200, {"ok": True, "container": name, "log": log}


def _container_stats(payload: dict) -> tuple[int, dict]:
    name = payload.get("name")
    if not isinstance(name, str) or not CONTAINER_RE.match(name):
        return _error("name 必须匹配 aif-app-<slug>")
    code, log = _docker(["docker", "stats", "--no-stream", "--format", "{{json .}}", name], timeout=30)
    if code != 0:
        return 404, {"ok": False, "error": "读取容器统计失败", "log": log}
    try:
        raw = json.loads(log.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return 422, {"ok": False, "error": "无法解析 docker stats 输出", "log": log}
    cpu_text = str(raw.get("CPUPerc", "0%")).rstrip("%")
    try:
        cpu_pct = round(float(cpu_text), 2)
    except ValueError:
        cpu_pct = 0.0
    mem_usage = str(raw.get("MemUsage", "0B / 0B")).split("/")[0]
    net_parts = str(raw.get("NetIO", "0B / 0B")).split("/")
    net_rx = _size_mb(net_parts[0]) if net_parts else 0.0
    net_tx = _size_mb(net_parts[1]) if len(net_parts) > 1 else 0.0
    return 200, {
        "ok": True,
        "container": name,
        "cpu_pct": cpu_pct,
        "mem_mb": _size_mb(mem_usage),
        "net_rx_mb": net_rx,
        "net_tx_mb": net_tx,
    }


def _container_restart(payload: dict) -> tuple[int, dict]:
    name = payload.get("name")
    if not isinstance(name, str) or not CONTAINER_RE.match(name):
        return _error("name 必须匹配 aif-app-<slug>")
    code, log = _docker(["docker", "restart", name], timeout=120)
    if code != 0:
        return _error(f"docker restart 失败（退出码 {code}）", status=422, log=log)
    _traefik_toggle(name, True)
    return 200, {"ok": True, "container": name, "log": log}


def _build(payload: dict) -> tuple[int, dict]:
    context = _validate_context(payload.get("context"))
    if context is None:
        return _error("context 必须是 /workspaces 下已存在的目录")

    dockerfile = payload.get("dockerfile", "Dockerfile")
    if not isinstance(dockerfile, str) or not DOCKERFILE_RE.match(dockerfile) or ".." in dockerfile:
        return _error("dockerfile 必须是工作区内的相对路径")

    tag = payload.get("tag")
    if not isinstance(tag, str) or not TAG_RE.match(tag):
        return _error("tag 必须匹配 aifactory/apps/<slug>:v<数字>")

    labels = payload.get("labels") or {}
    if not isinstance(labels, dict):
        return _error("labels 必须是对象")
    label_args: list[str] = []
    for key, value in labels.items():
        if not isinstance(key, str) or not isinstance(value, str):
            return _error("labels 的键和值必须是字符串")
        if not re.match(r"^[a-zA-Z0-9._-]{1,64}$", key):
            return _error("label 键不合法")
        label_args.extend(["--label", f"{key}={value[:200]}"])

    dockerfile_path = (context / dockerfile).resolve()
    if context not in dockerfile_path.parents and dockerfile_path != context:
        return _error("dockerfile 超出构建上下文")
    if not dockerfile_path.is_file():
        return _error(f"找不到 Dockerfile：{dockerfile}")

    argv = [
        "docker",
        "build",
        "--progress=plain",
        *label_args,
        "-f",
        str(dockerfile_path),
        "-t",
        tag,
        str(context),
    ]

    started = time.monotonic()
    try:
        with _build_lock:
            result = subprocess.run(  # noqa: S603 - 固定 argv，无 shell
                argv,
                capture_output=True,
                text=True,
                timeout=BUILD_TIMEOUT_SECONDS,
                check=False,
            )
    except subprocess.TimeoutExpired:
        return _error("构建超时", status=504)
    except OSError as exc:
        return _error(f"无法执行 docker：{exc}", status=503)

    log = ((result.stdout or "") + "\n" + (result.stderr or "")).strip()
    if len(log) > MAX_LOG_CHARS:
        log = log[:MAX_LOG_CHARS] + "\n…（已截断）"
    duration_ms = int((time.monotonic() - started) * 1000)

    if result.returncode != 0:
        return _error(f"docker build 退出码 {result.returncode}", status=422, log=log)

    image_id = ""
    size_bytes = 0
    try:
        inspect = subprocess.run(  # noqa: S603
            ["docker", "image", "inspect", "-f", "{{.Id}} {{.Size}}", tag],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if inspect.returncode == 0 and inspect.stdout.strip():
            image_id, _, size_text = inspect.stdout.strip().partition(" ")
            size_bytes = int(size_text.strip() or "0")
    except (OSError, ValueError):
        pass

    return 200, {
        "ok": True,
        "log": log,
        "exit_code": result.returncode,
        "image_id": image_id,
        "size_bytes": size_bytes,
        "duration_ms": duration_ms,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "aif-builder/0.1"

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self) -> bool:
        if not TOKEN:
            self._send(503, {"ok": False, "error": "BUILDER_TOKEN 未配置"})
            return False
        provided = self.headers.get("X-Builder-Token", "")
        if not hmac.compare_digest(provided, TOKEN):
            self._send(401, {"ok": False, "error": "构建器鉴权失败"})
            return False
        return True

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 协议
        if self.path == "/health":
            self._send(200, {"status": "ok"})
            return
        if self.path.startswith("/containers/inspect"):
            if not self._authorized():
                return
            from urllib.parse import parse_qs, urlparse

            query = parse_qs(urlparse(self.path).query)
            status, body = _container_inspect({"name": (query.get("name") or [""])[0]})
            self._send(status, body)
            return
        if self.path.startswith("/containers/logs"):
            if not self._authorized():
                return
            from urllib.parse import parse_qs, urlparse

            query = parse_qs(urlparse(self.path).query)
            status, body = _container_logs(
                {
                    "name": (query.get("name") or [""])[0],
                    "tail": (query.get("tail") or ["200"])[0],
                }
            )
            self._send(status, body)
            return
        if self.path.startswith("/containers/stats"):
            if not self._authorized():
                return
            from urllib.parse import parse_qs, urlparse

            query = parse_qs(urlparse(self.path).query)
            status, body = _container_stats({"name": (query.get("name") or [""])[0]})
            self._send(status, body)
            return
        self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path not in {
            "/build",
            "/containers/run",
            "/containers/stop",
            "/containers/start",
            "/containers/restart",
        }:
            self._send(404, {"ok": False, "error": "not found"})
            return
        if not self._authorized():
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 16_384:
                self._send(413, {"ok": False, "error": "请求体过大"})
                return
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("payload")
        except (ValueError, UnicodeDecodeError):
            self._send(400, {"ok": False, "error": "请求体不是合法 JSON 对象"})
            return
        started = time.monotonic()
        if self.path == "/build":
            status, body = _build(payload)
        elif self.path == "/containers/run":
            status, body = _containers_run(payload)
        elif self.path == "/containers/stop":
            status, body = _container_op(payload, "stop")
        elif self.path == "/containers/restart":
            status, body = _container_restart(payload)
        else:
            status, body = _container_op(payload, "start")
        duration_ms = int((time.monotonic() - started) * 1000)
        print(
            "%s %s -> %s in %dms"
            % (
                self.path,
                payload.get("tag") or payload.get("name"),
                status,
                duration_ms,
            ),
            flush=True,
        )
        self._send(status, body)

    def log_message(self, fmt: str, *args: object) -> None:  # noqa: A003
        return


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", 8200), Handler)
    server.daemon_threads = True
    print(f"builder listening on :8200, workspace_root={WORKSPACE_ROOT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
