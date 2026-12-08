"""Day 28 小规模基准：API 并发 / 已部署应用并发。

在 backend 容器内运行（容器已带 httpx），不额外起压测容器：

    python /tmp/bench_day28.py api --email ... --password ... --requests 120 --concurrency 6
    python /tmp/bench_day28.py hosts --hosts a.apps.localhost,b.apps.localhost --requests 20 --concurrency 4

hosts 模式通过 backend 所在的 aif-edge 网络访问 Traefik，用 Host 头选中应用路由，
因此不需要把应用端口映射到压测机。输出 JSON，供 check-day28 断言。
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import httpx

API_BASE = "http://127.0.0.1:8000/api/v1"
TRAEFIK_BASE = "http://traefik/"


@dataclass
class Sample:
    status: int
    ms: float
    error: str | None = None


def _summary(samples: list[Sample], elapsed: float) -> dict:
    latencies = sorted(item.ms for item in samples)
    errors = [item for item in samples if item.error or item.status >= 500]
    p95_index = min(len(latencies) - 1, max(0, int(round(len(latencies) * 0.95)) - 1))
    return {
        "requests": len(samples),
        "errors": len(errors),
        "rps": round(len(samples) / elapsed, 2) if elapsed > 0 else 0.0,
        "p50_ms": round(statistics.median(latencies), 1) if latencies else 0.0,
        "p95_ms": round(latencies[p95_index], 1) if latencies else 0.0,
        "p99_ms": round(latencies[min(len(latencies) - 1, int(len(latencies) * 0.99))], 1)
        if latencies
        else 0.0,
        "max_ms": round(latencies[-1], 1) if latencies else 0.0,
        "statuses": {str(code): sum(1 for s in samples if s.status == code) for code in sorted({s.status for s in samples})},
    }


def _run_http(
    urls: list[str],
    *,
    headers: dict[str, str],
    requests: int,
    concurrency: int,
) -> dict:
    def one(index: int) -> Sample:
        url = urls[index % len(urls)]
        started = time.perf_counter()
        try:
            response = httpx.get(url, headers=headers, timeout=15.0)
            return Sample(response.status_code, (time.perf_counter() - started) * 1000)
        except Exception as exc:  # noqa: BLE001 - 压测需要记录而不是中断
            return Sample(0, (time.perf_counter() - started) * 1000, type(exc).__name__)

    for _ in range(min(3, requests)):
        one(0)
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        samples = list(pool.map(one, range(requests)))
    return _summary(samples, time.perf_counter() - started)


def run_api(args: argparse.Namespace) -> dict:
    with httpx.Client(base_url=args.base, timeout=20.0) as client:
        login = client.post(
            "/auth/login", json={"email": args.email, "password": args.password}
        )
        login.raise_for_status()
        token = login.json()["tokens"]["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        if args.team:
            headers["X-Team-Id"] = args.team
        endpoints = ["/auth/me", "/projects", "/teams", "/analytics/overview?range=7d"]
        result = _run_http(
            [args.base + path for path in endpoints],
            headers=headers,
            requests=args.requests,
            concurrency=args.concurrency,
        )
    result["mode"] = "api"
    return result


def run_hosts(args: argparse.Namespace) -> dict:
    hosts = [item.strip() for item in args.hosts.split(",") if item.strip()]
    if not hosts:
        raise SystemExit("--hosts 不能为空")
    # 每个 host 单独发请求，Host 头必须随请求变化。
    def one(index: int) -> Sample:
        host = hosts[index % len(hosts)]
        started = time.perf_counter()
        try:
            response = httpx.get(
                TRAEFIK_BASE, headers={"Host": host}, timeout=15.0
            )
            return Sample(response.status_code, (time.perf_counter() - started) * 1000)
        except Exception as exc:  # noqa: BLE001
            return Sample(0, (time.perf_counter() - started) * 1000, type(exc).__name__)

    for _ in range(min(2, args.requests)):
        one(0)
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
        samples = list(pool.map(one, range(args.requests)))
    result = _summary(samples, time.perf_counter() - started)
    result["mode"] = "hosts"
    result["hosts"] = hosts
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["api", "hosts"])
    parser.add_argument("--base", default=API_BASE)
    parser.add_argument("--email", default="")
    parser.add_argument("--password", default="")
    parser.add_argument("--hosts", default="")
    parser.add_argument("--team", default="")
    parser.add_argument("--requests", type=int, default=120)
    parser.add_argument("--concurrency", type=int, default=6)
    args = parser.parse_args()

    result = run_api(args) if args.mode == "api" else run_hosts(args)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["errors"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
