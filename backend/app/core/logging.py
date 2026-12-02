"""结构化日志（JSON 行）+ request_id 贯穿。

日志字段固定：ts / level / logger / request_id / msg（+ 可选 extras）。
ARCHITECTURE.md §9：X-Request-Id 需贯穿 HTTP → Celery → 沙箱命令。
"""

from __future__ import annotations

import json
import logging
import sys
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

# 当前请求/任务的关联 ID。Celery 任务里由 worker 主动 set。
request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

_RESERVED = set(logging.makeLogRecord({}).__dict__.keys()) | {"message", "asctime"}


def new_request_id() -> str:
    return f"req_{uuid.uuid4().hex[:16]}"


class JsonFormatter(logging.Formatter):
    """一行一个 JSON 对象，方便 Loki / grep / jq。"""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_ctx.get(),
            "msg": record.getMessage(),
        }

        # 允许业务通过 logger.info("...", extra={"task_id": ...}) 追加字段
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value

        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(level: str = "INFO") -> None:
    """幂等：重复调用不会叠加 handler。"""
    root = logging.getLogger()
    root.setLevel(level)

    for handler in list(root.handlers):
        root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)

    # uvicorn 自带 handler 会与上面的重复输出，统一交回 root
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
