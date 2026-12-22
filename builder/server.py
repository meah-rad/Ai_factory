"""构建器：唯一持有 docker.sock 的服务（Day 15，ADR-031）。

后端不碰 docker.sock，只通过内网 HTTP + 共享密钥调用这里。本服务只接受
「在 /workspaces 下、用固定 tag 规则」的构建请求，不接受任意命令、任意参数。
"""

from __future__ import annotations

import hmac
import json
import os
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from uuid import UUID

TOKEN = os.environ.get("BUILDER_TOKEN", "")
WORKSPACE_ROOT = Path(os.environ.get("WORKSPACE_ROOT", "/workspaces")).resolve()
BUILD_TIMEOUT_SECONDS = int(os.environ.get("BUILD_TIMEOUT_SECONDS", "900"))
MAX_LOG_CHARS = 200_000

TAG_RE = re.compile(r"^aifactory/apps/[a-z0-9][a-z0-9-]{0,62}:v[0-9]{1,6}$")
DOCKERFILE_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
CONTAINER_RE = re.compile(r"^aif-app-[a-z0-9][a-z0-9-]{0,60}$")
ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
HOST_BIND_IP = os.environ.get("HOST_BIND_IP", "")
if HOST_BIND_IP:
    HOST_BIND_IP = str(IPv4Address(HOST_BIND_IP))
DEPLOY_NETWORK = os.environ.get("DEPLOY_NETWORK", "aif-edge")
DEPLOY_PORT_START = int(os.environ.get("DEPLOY_PORT_START", "14100"))
DEPLOY_PORT_END = int(os.environ.get("DEPLOY_PORT_END", "16100"))
# 应用容器的统一资源上限（Day 18，ADR-035）：Docker VM 的 85%，不可由部署接口绕过。
DEPLOY_MEMORY_LIMIT = os.environ.get("DEPLOY_MEMORY_LIMIT", "23296m")
DEPLOY_MEMORY_SWAP = os.environ.get("DEPLOY_MEMORY_SWAP", DEPLOY_MEMORY_LIMIT)
DEPLOY_CPU_LIMIT = os.environ.get("DEPLOY_CPU_LIMIT", "10")
DEPLOY_PIDS_LIMIT = os.environ.get("DEPLOY_PIDS_LIMIT", "512")
DISK_ALERT_PERCENT = int(os.environ.get("DISK_ALERT_PERCENT", "80"))
MEMORY_RE = re.compile(r"^[0-9]{1,6}[bkmg]$", re.IGNORECASE)
CPU_RE = re.compile(r"^[0-9]{1,3}(\.[0-9]{1,3})?$")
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


def _traefik_remove(name: str) -> bool:
    """删除容器对应的路由文件（含停用后的 .yml.off）。"""
    if not TRAEFIK_DYNAMIC_DIR:
        return False
    removed = False
    for candidate in (
        _traefik_config_path(name),
        _traefik_config_path(name).with_suffix(".yml.off"),
    ):
        if not candidate.exists():
            continue
        try:
            candidate.unlink()
            removed = True
        except OSError:
            continue
    return removed


def _resource_limit_args() -> list[str]:
    """校验并生成 docker run 的资源限制参数（Day 18，ADR-035）。"""
    if not MEMORY_RE.match(DEPLOY_MEMORY_LIMIT):
        raise ValueError("DEPLOY_MEMORY_LIMIT 必须形如 512m / 4g")
    if not MEMORY_RE.match(DEPLOY_MEMORY_SWAP):
        raise ValueError("DEPLOY_MEMORY_SWAP 必须形如 512m / 4g")
    if not CPU_RE.match(DEPLOY_CPU_LIMIT) or float(DEPLOY_CPU_LIMIT) <= 0:
        raise ValueError("DEPLOY_CPU_LIMIT 必须是正数，例如 2 或 1.5")
    try:
        pids = int(DEPLOY_PIDS_LIMIT)
    except ValueError as exc:
        raise ValueError("DEPLOY_PIDS_LIMIT 必须是整数") from exc
    if pids < 16:
        raise ValueError("DEPLOY_PIDS_LIMIT 不能小于 16")
    return [
        "--memory",
        DEPLOY_MEMORY_LIMIT,
        "--memory-swap",
        DEPLOY_MEMORY_SWAP,
        "--cpus",
        DEPLOY_CPU_LIMIT,
        "--pids-limit",
        str(pids),
    ]


def _resource_limits() -> dict:
    return {
        "memory": DEPLOY_MEMORY_LIMIT,
        "memory_swap": DEPLOY_MEMORY_SWAP,
        "cpus": float(DEPLOY_CPU_LIMIT),
        "pids": int(DEPLOY_PIDS_LIMIT),
    }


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
    """启动应用容器并发布分配的宿主机端口。"""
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
    if port < 1 or port > 65535:
        return _error("port 必须在 1-65535 之间")

    try:
        host_port = int(payload.get("host_port"))
    except (TypeError, ValueError):
        return _error("host_port 必须是整数")
    if host_port < DEPLOY_PORT_START or host_port > DEPLOY_PORT_END:
        return _error(f"host_port 必须在 {DEPLOY_PORT_START}-{DEPLOY_PORT_END} 范围内")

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
        # Traefik service keys include the full container name plus the server port suffix.
        if not re.fullmatch(r"[a-zA-Z0-9._/-]{1,128}", key):
            return _error("label 键不合法")
        label_args.extend(["--label", f"{key}={value[:200]}"])

    host = ""
    for key, value in labels.items():
        if key.endswith(".rule"):
            match = HOST_IN_RULE.search(value)
            if match:
                host = match.group(1)
                break
    require_route = payload.get("require_route", False)
    if require_route and not (host and TRAEFIK_DYNAMIC_DIR):
        return _error("HTTPS 发布缺少 Traefik 域名或动态路由目录", status=503)

    try:
        limit_args = _resource_limit_args()
    except ValueError as exc:
        return _error(str(exc), status=503)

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
        f"{HOST_BIND_IP}:{host_port}:{port}" if HOST_BIND_IP else f"{host_port}:{port}",
        *limit_args,
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        *env_args,
        *label_args,
        image,
    ]
    code, log = _docker(argv, timeout=120)
    if code != 0:
        _traefik_toggle(name, False)
        return _error(f"docker run 失败（退出码 {code}）", status=422, log=log)

    if host:
        try:
            _traefik_route(name, host)
        except OSError as exc:
            if require_route:
                return _error(f"Traefik 写路由失败：{exc}", status=503)
            log = (log + f"\n[traefik] 写路由失败：{exc}").strip()
    return 200, {
        "ok": True,
        "container": name,
        "log": log,
        "port": port,
        "limits": _resource_limits(),
    }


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


def _container_remove(payload: dict) -> tuple[int, dict]:
    """删除应用容器及其路由文件（Day 18）：清理旧版本与孤儿都用它。"""
    name = payload.get("name")
    if not isinstance(name, str) or not CONTAINER_RE.match(name):
        return _error("name 必须匹配 aif-app-<slug>")
    code, log = _docker(["docker", "rm", "-f", name], timeout=120)
    missing = "No such container" in log
    if code != 0 and not missing:
        return _error(f"docker rm 失败（退出码 {code}）", status=422, log=log)
    route_removed = _traefik_remove(name)
    return 200, {
        "ok": True,
        "container": name,
        "removed": code == 0,
        "route_removed": route_removed,
        "log": log,
    }


def _containers_list(_payload: dict) -> tuple[int, dict]:
    code, log = _docker(
        [
            "docker",
            "ps",
            "-a",
            "--filter",
            "name=aif-app-",
            "--format",
            "{{.Names}}\t{{.State}}",
        ],
        timeout=30,
    )
    if code != 0:
        return _error("列出容器失败", status=503, log=log)
    items = []
    for line in log.splitlines():
        name, _, state = line.partition("\t")
        if CONTAINER_RE.match(name):
            items.append({"name": name, "state": state or "unknown"})
    return 200, {"ok": True, "items": items}


def _image_inspect(payload: dict) -> tuple[int, dict]:
    """部署前确认镜像仍在本机（Day 18 回滚用）。"""
    ref = payload.get("ref") or payload.get("image")
    if not isinstance(ref, str) or not TAG_RE.match(ref):
        return _error("ref 必须是 aifactory/apps/<slug>:v<数字>")
    code, log = _docker(
        ["docker", "image", "inspect", "-f", "{{.Id}} {{.Size}}", ref], timeout=30
    )
    if code != 0:
        return 200, {"ok": True, "ref": ref, "exists": False, "log": log}
    image_id, _, size_text = log.strip().partition(" ")
    try:
        size_bytes = int(size_text.strip() or "0")
    except ValueError:
        size_bytes = 0
    return 200, {
        "ok": True,
        "ref": ref,
        "exists": True,
        "image_id": image_id,
        "size_bytes": size_bytes,
    }


def _system_disk(_payload: dict) -> tuple[int, dict]:
    """磁盘水位：容器/镜像/构建缓存占用 + 文件系统百分比（Day 18 磁盘告警）。"""
    usage = shutil.disk_usage("/")
    percent = round(usage.used / usage.total * 100, 1) if usage.total else 0.0
    code, log = _docker(["docker", "system", "df", "--format", "{{json .}}"], timeout=30)
    rows: list[dict] = []
    if code == 0:
        for line in log.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except ValueError:
                continue
            if isinstance(raw, dict):
                rows.append(
                    {
                        "type": raw.get("Type", ""),
                        "total": raw.get("Total", ""),
                        "active": raw.get("Active", ""),
                        "size": raw.get("Size", ""),
                        "reclaimable": raw.get("Reclaimable", ""),
                    }
                )
    return 200, {
        "ok": True,
        "disk": {
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "free_bytes": usage.free,
            "percent": percent,
        },
        "alert": percent >= DISK_ALERT_PERCENT,
        "alert_percent": DISK_ALERT_PERCENT,
        "docker": rows,
        "log": log if code != 0 else "",
    }


# Only project labels and accounting fields leave Docker. Never copy Config.Env or logs.
_OWNER = ' '.join('{{index .Config.Labels "aifactory.' + key + '"}}'
                  for key in ('team', 'project', 'build'))
_IMAGE = '{{.Id}} {{.Size}} ' + _OWNER
_CONTAINER = ('{{.Id}} {{.Name}} {{.Image}} {{.Config.Image}} {{.State.Status}} '
              '{{.SizeRw}} {{index .Config.Labels "aifactory.managed"}} ' + _OWNER
              + '{{with index .Config.Labels "aifactory.deployment"}} {{.}}{{end}}')


def _lines(args: list[str], *, missing: str = '') -> list[str]:
    code, output = _docker(['docker', *args], timeout=15)
    if code == 1 and missing and any(
        output == f'{prefix}: No such {kind}: {missing}'
        for prefix in ('Error', 'Error response from daemon')
        for kind in ('image', 'container', 'object')
    ):
        return []
    if code or len(output) >= MAX_LOG_CHARS:
        raise ValueError('Docker request failed or inventory truncated')
    return output.splitlines()


def _inspect_resources(kind: str, refs: list[str], *, allow_missing: bool = False) -> list[dict]:
    result = []
    opts = ['--size', '--format', _CONTAINER] if kind == 'container' else ['--format', _IMAGE]
    for i in range(0, len(refs), 64):
        batch = refs[i:i+64]
        rows = _lines([kind, 'inspect', *opts, *batch], missing=batch[0] if allow_missing else '')
        if len(rows) != len(batch) and not (allow_missing and not rows):
            raise ValueError('Incomplete inventory')
        for row in rows:
            if kind == 'container':
                cid, name, image, tag, state, size, managed, team, project, build, *ids = row.split(' ')
                if len(ids) > 1:
                    raise ValueError('Invalid labels')
                if not re.fullmatch('[a-f0-9]{64}', cid):
                    raise ValueError('Invalid ID')
                extra = dict(cid=cid, deployment=ids[0] if ids else None, name=name.removeprefix('/'), tag=tag, state=state, managed=managed)
            else:
                image, size, team, project, build = row.split(' ')
                extra = {}
            if not re.fullmatch('sha256:[a-f0-9]{64}', image) or int(size) < 0:
                raise ValueError('Invalid resource')
            result.append(dict(team=team, project=project, build=build, image=image,
                               size=int(size), **extra))
    return result


def _inventory() -> dict:
    images = _lines(['image', 'ls', '-q', '--no-trunc', '--filter', 'label=aifactory.build'])
    containers = _lines(['ps', '-aq', '--no-trunc', '--filter', 'label=aifactory.managed=true'])
    if not all(re.fullmatch('sha256:[a-f0-9]{64}', ref) for ref in images) or not all(
        re.fullmatch('[a-f0-9]{64}', ref) for ref in containers
    ):
        raise ValueError('Invalid inventory')
    return {'images': _inspect_resources('image', sorted(set(images))),
            'containers': _inspect_resources('container', containers)}


def _reserved_ports() -> list[int]:
    # Include stopped and non-platform containers, and dynamically mapped host ports.
    ids = _lines(['ps', '-aq', '--no-trunc'])
    if not all(re.fullmatch('[a-f0-9]{64}', ref) for ref in ids):
        raise ValueError('Invalid inventory')
    ports = set()
    fmt = '[{{json .HostConfig.PortBindings}},{{json .NetworkSettings.Ports}}]'
    for i in range(0, len(ids), 64):
        batch = ids[i:i+64]
        rows = _lines(['container', 'inspect', '--format', fmt, *batch])
        if len(rows) != len(batch):
            raise ValueError('Incomplete ports')
        for row in rows:
            for mapping in json.loads(row):
                for bindings in (mapping or {}).values():
                    for binding in bindings or []:
                        port = int(binding['HostPort'] or 0)
                        if DEPLOY_PORT_START <= port <= DEPLOY_PORT_END:
                            ports.add(port)
    return sorted(ports)


def _verified_resource(kind: str, payload: dict) -> dict | None:
    tag = payload['tag']
    if kind not in ('container', 'image') or not TAG_RE.fullmatch(tag):
        raise ValueError('Invalid resource')
    ref = payload['name'] if kind == 'container' else tag
    if kind == 'container' and not CONTAINER_RE.fullmatch(ref):
        raise ValueError('Invalid name')
    owner = {key: str(UUID(payload[key])) for key in ('team', 'project', 'build')}
    rows = _inspect_resources(kind, [ref], allow_missing=True)
    if not rows:
        return None
    row = rows[0]
    if any(row[k] != v for k, v in owner.items()) or (
        payload.get('image') and row['image'] != payload['image']
    ):
        return {}
    if kind == 'container' and (row['managed'] != 'true' or row['name'] != ref or row['tag'] != tag):
        return {}
    return row


def _manage_instance(payload: dict) -> None:
    action = payload['action']
    if action not in ('start', 'stop', 'restart', 'delete') or not payload['image']:
        raise ValueError('Invalid instance operation')
    deployment = str(UUID(payload['deployment']))
    row = _verified_resource('container', payload)
    # Older containers may lack a deployment label. Always require the exact build and digest.
    if not row or row['deployment'] not in (None, deployment):
        raise ValueError('Instance mismatch')
    if action == 'start' and row['state'] not in ('created', 'exited'):
        raise ValueError('Not stopped')
    # Pin the inspected ID. Only explicit instance deletion may interrupt a live app.
    args = ['rm', '-f'] if action == 'delete' else [action]
    code, _ = _docker(['docker', *args, row['cid']], timeout=120)
    if code:
        raise ValueError('Instance operation failed')
    if action == 'delete':
        _traefik_remove(row['name'])
    else:
        _traefik_toggle(row['name'], action != 'stop')


def _cleanup_resource(payload: dict) -> str:
    kind = payload['kind']
    row = _verified_resource(kind, payload)
    if row is None:
        return 'absent'
    if not row:
        return 'protected'
    if kind == 'container':
        if row['state'] not in ('exited', 'created', 'dead'):
            return 'protected'
        # Never force removal. Pin the inspected container even if a name is reused.
        _lines(['container', 'rm', row['cid']])
        _traefik_remove(row['name'])
    else:
        # Untagging can succeed even for an in-use image with multiple tags.
        if _lines(['ps', '-aq', '--filter', 'ancestor=' + row['image']]):
            return 'protected'
        _lines(['image', 'rm', '--no-prune', payload['tag']])
    return 'removed'


def _storage(path: str, payload: dict) -> tuple[int, dict]:
    try:
        if path == '/maintenance/storage':
            return 200, {'ok': True, **_inventory()}
        if path == '/maintenance/ports':
            return 200, {'ok': True, 'ports': _reserved_ports()}
        if path == '/maintenance/instance':
            _manage_instance(payload)
            return 200, {'ok': True}
        if path == '/maintenance/cleanup':
            return 200, {'ok': True, 'result': _cleanup_resource(payload)}
        return _error('Unknown operation', status=404)
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        return _error('Docker 资源核验或操作失败', status=409)


def _maintenance_orphans(payload: dict) -> tuple[int, dict]:
    """孤儿巡检（Day 18，ADR-034）。

    `keep` 是后端所有「仍应存在」的容器名（deployed/deploying）；不在其中的
    aif-app-* 容器与路由文件都是垃圾。默认 dry-run，apply=true 才真删。
    """
    keep_raw = payload.get("keep") or []
    if not isinstance(keep_raw, list):
        return _error("keep 必须是容器名数组")
    keep: set[str] = set()
    for name in keep_raw:
        if not isinstance(name, str) or not CONTAINER_RE.match(name):
            return _error("keep 里包含不合法的容器名")
        keep.add(name)
    apply = bool(payload.get("apply", False))

    code, log = _docker(
        [
            "docker",
            "ps",
            "-a",
            "--filter",
            "name=aif-app-",
            "--format",
            "{{.Names}}\t{{.State}}",
        ],
        timeout=30,
    )
    if code != 0:
        return _error("列出容器失败", status=503, log=log)
    containers: list[dict] = []
    for line in log.splitlines():
        name, _, state = line.partition("\t")
        if CONTAINER_RE.match(name) and name not in keep:
            if state not in ("exited", "dead", "created"):
                keep.add(name)  # Never remove a live instance/route based on a stale snapshot.
            else:
                containers.append({"name": name, "state": state})

    routes: list[str] = []
    if TRAEFIK_DYNAMIC_DIR:
        directory = Path(TRAEFIK_DYNAMIC_DIR)
        if directory.is_dir():
            for path in sorted(directory.glob("*.yml*")):
                name = path.name
                if name.endswith(".yml.off"):
                    name = name[: -len(".yml.off")]
                elif name.endswith(".yml"):
                    name = name[: -len(".yml")]
                else:
                    continue
                if CONTAINER_RE.match(name) and name not in keep:
                    routes.append(path.name)

    removed_containers: list[str] = []
    removed_routes: list[str] = []
    if apply:
        for item in containers:
            code, rm_log = _docker(["docker", "rm", item["name"]], timeout=120)
            if code == 0 or "No such container" in rm_log:
                removed_containers.append(item["name"])
            else:
                keep.add(item["name"])
        for route_name in routes:
            name = (
                route_name[: -len(".yml.off")]
                if route_name.endswith(".yml.off")
                else route_name[: -len(".yml")]
            )
            if name not in keep:
                _traefik_remove(name)
                removed_routes.append(route_name)

    return 200, {
        "ok": True,
        "dry_run": not apply,
        "kept": sorted(keep),
        "containers": containers,
        "routes": routes,
        "removed_containers": removed_containers,
        "removed_routes": removed_routes,
    }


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
        if self.path.startswith("/containers/list"):
            if not self._authorized():
                return
            status, body = _containers_list({})
            self._send(status, body)
            return
        if self.path.startswith("/images/inspect"):
            if not self._authorized():
                return
            from urllib.parse import parse_qs, urlparse

            query = parse_qs(urlparse(self.path).query)
            status, body = _image_inspect({"ref": (query.get("ref") or [""])[0]})
            self._send(status, body)
            return
        if self.path.startswith("/system/disk"):
            if not self._authorized():
                return
            status, body = _system_disk({})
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
            "/containers/remove",
            "/maintenance/orphans",
            "/maintenance/storage", "/maintenance/ports", "/maintenance/cleanup", "/maintenance/instance",
        }:
            self._send(404, {"ok": False, "error": "not found"})
            return
        if not self._authorized():
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 262_144:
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
        elif self.path == "/containers/remove":
            status, body = _container_remove(payload)
        elif self.path in ("/maintenance/storage", "/maintenance/ports", "/maintenance/cleanup", "/maintenance/instance"):
            status, body = _storage(self.path, payload)
        elif self.path == "/maintenance/orphans":
            status, body = _maintenance_orphans(payload)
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
