"""Traefik access log 解析（纯函数，Day 17 / ADR-016）。

只信任 JSON 行；字段缺失就跳过该行。IP 不入库，只存加盐哈希；UA 归一到 family。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit


@dataclass(frozen=True, slots=True)
class ParsedVisit:
    ts: datetime
    router: str
    method: str
    path: str
    status: int
    duration_ms: int
    bytes_out: int
    ip_hash: str
    ua_family: str
    referer_host: str
    session_id: str


def _ua_family(user_agent: str) -> str:
    ua = (user_agent or "").lower()
    if not ua:
        return "unknown"
    for needle, family in (
        ("micromessenger", "wechat"),
        ("edg/", "edge"),
        ("firefox/", "firefox"),
        ("chrome/", "chrome"),
        ("safari/", "safari"),
        ("curl/", "curl"),
        ("python", "bot"),
        ("bot", "bot"),
    ):
        if needle in ua:
            return family
    return "other"


def _hash(value: str, salt: str, length: int) -> str:
    return hashlib.sha256(f"{salt}:{value}".encode("utf-8")).hexdigest()[:length]


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    candidate = value.replace("Z", "+00:00")
    if "." in candidate:
        head, _, tail = candidate.partition(".")
        digits = ""
        suffix = ""
        for index, char in enumerate(tail):
            if char.isdigit():
                digits += char
            else:
                suffix = tail[index:]
                break
        candidate = f"{head}.{digits[:6]}{suffix}" if digits else candidate
    try:
        return datetime.fromisoformat(candidate)
    except ValueError:
        return None


def parse_access_line(line: str, *, salt: str) -> ParsedVisit | None:
    """解析一行 access.log（JSON）。非 JSON 或缺少路由/时间就返回 None。"""
    text = line.strip()
    if not text:
        return None
    try:
        raw = json.loads(text)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None

    ts = _parse_time(raw.get("StartUTC") or raw.get("time") or raw.get("StartLocal"))
    if ts is None:
        return None

    router = raw.get("RouterName") or raw.get("ServiceName") or ""
    if isinstance(router, str):
        # Traefik 在 router 名后加 provider 后缀（@file / @docker），统一去掉。
        router = router.split("@", 1)[0]
    if not isinstance(router, str) or not router:
        return None

    status = raw.get("OriginStatus") or raw.get("DownstreamStatus") or 0
    try:
        status_code = int(status)
    except (TypeError, ValueError):
        status_code = 0

    duration_ns = raw.get("Duration", raw.get("OriginDuration", 0))
    try:
        duration_ms = max(0, int(int(duration_ns) / 1_000_000))
    except (TypeError, ValueError):
        duration_ms = 0

    try:
        bytes_out = max(0, int(raw.get("DownstreamContentSize", 0) or 0))
    except (TypeError, ValueError):
        bytes_out = 0

    client_ip = str(raw.get("ClientHost") or raw.get("ClientAddr") or "")
    client_ip = client_ip.split(":")[0]
    user_agent = str(raw.get("request_User-Agent") or raw.get("request_UserAgent") or "")
    referer = str(raw.get("request_Referer") or "")
    referer_host = ""
    if referer:
        try:
            referer_host = urlsplit(referer).netloc[:255]
        except ValueError:
            referer_host = ""

    path = str(raw.get("RequestPath") or "/")[:1024]
    method = str(raw.get("RequestMethod") or "GET")[:8]
    salt_value = salt or "aifactory"
    return ParsedVisit(
        ts=ts,
        router=router,
        method=method,
        path=path,
        status=status_code,
        duration_ms=duration_ms,
        bytes_out=bytes_out,
        ip_hash=_hash(client_ip, salt_value, 32),
        ua_family=_ua_family(user_agent),
        referer_host=referer_host,
        session_id=_hash(f"{client_ip}:{user_agent}", salt_value, 16),
    )


def grade_for(score: int) -> str:
    if score >= 80:
        return "A"
    if score >= 60:
        return "B"
    if score >= 40:
        return "C"
    if score >= 20:
        return "D"
    return "E"


def score_for(*, pv: int, uv: int, sessions: int, errors: int) -> tuple[int, dict]:
    """可解释评分（Day 17 最小版，Day 21 再细化因子权重）。

    40 分看「有没有人来」：uv 分档；30 分看「来得多不多」：pv/uv 深度；
    20 分看质量：错误率；10 分看回访：sessions/uv。
    """
    if uv <= 0:
        return 0, {"uv": uv, "pv": pv, "sessions": sessions, "errors": errors}
    uv_score = 40 if uv >= 50 else 30 if uv >= 10 else 20 if uv >= 3 else 10
    depth = pv / max(uv, 1)
    depth_score = 30 if depth >= 5 else 20 if depth >= 3 else 10 if depth >= 1.5 else 5
    error_rate = errors / max(pv, 1)
    quality_score = 20 if error_rate < 0.01 else 12 if error_rate < 0.05 else 0
    return_score = 10 if sessions / max(uv, 1) >= 1.5 else 5
    total = min(100, uv_score + depth_score + quality_score + return_score)
    return total, {
        "uv": uv,
        "pv": pv,
        "sessions": sessions,
        "errors": errors,
        "uv_score": uv_score,
        "depth_score": depth_score,
        "quality_score": quality_score,
        "return_score": return_score,
    }
