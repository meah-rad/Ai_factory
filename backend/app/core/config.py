"""应用配置：12-factor，启动即校验，缺项/弱项直接拒绝启动。

所有可配置项都在 .env.example 中有对应条目；这里的默认值只服务于本地开发。
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DNS_HOST_RE = re.compile(
    r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$"
)

# 弱密钥黑名单片段：命中即拒绝启动（防止有人把示例值带上生产）
_WEAK_SECRET_MARKERS = ("change-me", "changeme", "secret", "password", "example")


class Settings(BaseSettings):
    """全部环境变量。

    命名规则：环境变量名是本类字段名的大写形式（大小写不敏感）。
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # 容器里还有 PATH/HOSTNAME 等大量无关变量
        case_sensitive=False,
    )

    # ---------------------------- 应用 ----------------------------
    app_name: str = "AI Software Factory"
    app_timezone: str = "UTC"
    app_version: str = "0.1.0"
    environment: Literal["development", "staging", "production"] = "development"
    debug: bool = True
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # ---------------------------- 安全 ----------------------------
    secret_key: str = Field(min_length=32, description="JWT 签名与字段加密根密钥")

    # 会话（API_CONVENTIONS.md §9）：access 短命 + refresh 轮换。
    # access 只放内存不落库，refresh 落库摘要以便撤销，两者都不进 URL。
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=240)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=90)
    password_min_length: int = Field(default=8, ge=8, le=128)
    # 登录失败限流（API_CONVENTIONS.md §12）：同一 IP+邮箱 连续失败达阈值后锁定
    login_max_failures: int = Field(default=10, ge=3, le=100)
    login_lock_minutes: int = Field(default=15, ge=1, le=1440)

    # ---------------------------- 依赖服务 ----------------------------
    database_url: str
    redis_url: str = "redis://redis:6379/0"
    celery_broker_url: str = "redis://redis:6379/0"
    celery_result_backend: str = "redis://redis:6379/1"

    # ---------------------------- 工作区 ----------------------------
    workspace_root: Path = Path("/workspaces")

    # ---------------------------- 沙箱（Day 5 / ADR-019）--------------------------
    # 命令执行只在 sandbox 容器内发生；backend 只通过 HTTP 委派，绝不本地 spawn。
    sandbox_url: str = "http://sandbox:8100"
    sandbox_token: str = ""
    # 给 httpx 的超时要比沙箱自身的上限略大，让沙箱的超时先触发（能带回部分输出）
    sandbox_request_timeout_seconds: float = Field(default=150.0, ge=5.0, le=600.0)

    # ---------------------------- 构建器（Day 15 / ADR-031）--------------------
    # docker.sock 只在 builder 容器里；backend 用共享密钥走内网 HTTP。
    builder_url: str = "http://builder:8200"
    builder_token: str = ""
    builder_request_timeout_seconds: float = Field(default=960.0, ge=60.0, le=1800.0)
    build_timeout_seconds: int = Field(default=900, ge=60, le=1800)

    # ---------------------------- 部署（Day 16 / ADR-032）----------------------
    # 应用统一挂在 aif-edge，由 Traefik 按 Host 路由。
    deploy_url_mode: Literal["port", "https"] = "port"
    deploy_base_domain: str = "apps.localhost"
    deploy_public_host: str = "localhost"
    deploy_port_start: int = Field(default=14100, ge=14100, le=16100)
    deploy_port_end: int = Field(default=16100, ge=14100, le=16100)
    deploy_network: str = "aif-edge"
    deploy_request_timeout_seconds: float = Field(default=180.0, ge=10.0, le=600.0)
    # Day 18：成功部署后删除上一版容器与路由；每日清理孤儿容器/路由。
    deploy_cleanup_old_enabled: bool = True
    deploy_patrol_enabled: bool = True
    deploy_patrol_interval_seconds: int = Field(default=86_400, ge=300, le=86_400)
    deploy_patrol_initial_delay_seconds: int = Field(default=300, ge=0, le=3_600)
    deploy_disk_alert_percent: int = Field(default=80, ge=50, le=99)

    @model_validator(mode="after")
    def validate_deployment(self) -> "Settings":
        if self.deploy_port_start > self.deploy_port_end:
            raise ValueError("DEPLOY_PORT_START must not exceed DEPLOY_PORT_END")
        if self.deploy_url_mode == "https":
            domain = self.deploy_base_domain.strip().lower()
            # app-<32 hex digits>. + suffix must fit DeployTarget.app_host (160).
            if (len(domain) > 123 or not DNS_HOST_RE.fullmatch(domain)
                    or domain.endswith(".localhost") or domain.split(".")[-1].isdigit()):
                raise ValueError("HTTPS 模式需设置 DEPLOY_BASE_DOMAIN，例如 example.net，不带 *. 或协议")
            self.deploy_base_domain = domain
        return self

    # Day 19：完整生产流水线的轮询与各段超时（后台任务按段独立计时）。
    production_poll_interval_seconds: int = Field(default=3, ge=1, le=30)
    production_dev_timeout_seconds: int = Field(default=1800, ge=300, le=7200)
    production_test_timeout_seconds: int = Field(default=600, ge=120, le=3600)
    production_build_timeout_seconds: int = Field(default=900, ge=120, le=1800)
    production_deploy_timeout_seconds: int = Field(default=300, ge=60, le=900)
    production_verify_timeout_seconds: int = Field(default=180, ge=30, le=600)

    # ---------------------- 运行管理 / 使用分析（Day 17）-----------------------
    # Traefik 的 accesslog 与 backend 共享同一个卷；解析失败不影响服务启动。
    traefik_log_dir: Path = Path("/traefik-logs")
    runtime_sampler_enabled: bool = True
    runtime_sample_interval_seconds: int = Field(default=30, ge=10, le=600)
    runtime_retention_days: int = Field(default=14, ge=1, le=90)
    analytics_ingest_enabled: bool = True
    analytics_ingest_interval_seconds: int = Field(default=60, ge=15, le=600)
    analytics_event_retention_days: int = Field(default=30, ge=1, le=365)

    # Day 27：进程重启后的孤儿运行恢复与漏跑汇总补算。
    recovery_on_startup_enabled: bool = True
    analytics_startup_backfill_days: int = Field(default=2, ge=0, le=30)

    # Day 21：Prometheus 抓取入口。默认开启，内网 Compose 由 Prometheus 拉取；
    # 关闭时返回 404，避免公网部署误暴露容器与模型消耗信息。
    metrics_enabled: bool = True
    # access.log 超过该字节数时 /metrics 的 aif_traefik_access_log_alert 置 1，配合轮转脚本使用。
    traefik_log_alert_bytes: int = Field(default=50_000_000, ge=1_000_000, le=1_000_000_000)

    # 文件接口上限：防止模型「读整个 node_modules」或「写入 100MB 文件」拖垮节点
    workspace_max_read_bytes: int = Field(default=1_000_000, ge=1_024)
    workspace_max_write_bytes: int = Field(default=2_000_000, ge=1_024)
    workspace_max_tree_entries: int = Field(default=2_000, ge=10, le=50_000)
    workspace_max_tree_depth: int = Field(default=8, ge=1, le=32)

    # ---------------------------- Agent 预算护栏 ----------------------------
    agent_max_steps: int = Field(default=30, ge=1, le=200)
    agent_max_tokens: int = Field(default=200_000, ge=1_000)
    agent_timeout_seconds: int = Field(default=900, ge=30)
    task_max_retries: int = Field(default=3, ge=0, le=10)

    # ---------------------------- Web ----------------------------
    allowed_origins: list[str] = ["http://localhost:3000"]

    # ---------------------------- 校验 ----------------------------

    @field_validator("app_timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("APP_TIMEZONE 请使用 IANA 时区，例如 UTC 或 Asia/Shanghai") from exc
        return value

    @field_validator("secret_key")
    @classmethod
    def _reject_weak_secret(cls, v: str) -> str:
        lowered = v.lower()
        if any(marker in lowered for marker in _WEAK_SECRET_MARKERS):
            raise ValueError(
                "SECRET_KEY 使用了示例/弱值，拒绝启动。"
                "请生成强密钥：openssl rand -hex 32"
            )
        return v

    @field_validator("database_url")
    @classmethod
    def _require_async_driver(cls, v: str) -> str:
        if not v.startswith("postgresql+asyncpg://"):
            raise ValueError(
                "DATABASE_URL 必须使用异步驱动，形如 "
                "postgresql+asyncpg://user:pass@host:5432/db"
            )
        return v

    @field_validator("workspace_root")
    @classmethod
    def _must_be_absolute(cls, v: Path) -> Path:
        if not v.is_absolute():
            raise ValueError("WORKSPACE_ROOT 必须是绝对路径（容器内通常是 /workspaces）")
        return v

    # ---------------------------- 派生属性 ----------------------------

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def safe_summary(self) -> dict[str, object]:
        """可安全写日志的配置摘要 —— 绝不包含任何密钥或连接串密码。"""
        return {
            "app_version": self.app_version,
            "environment": self.environment,
            "debug": self.debug,
            "log_level": self.log_level,
            "workspace_root": str(self.workspace_root),
            "sandbox_url": self.sandbox_url,
            "sandbox_token_configured": bool(self.sandbox_token),
            "workspace_max_read_bytes": self.workspace_max_read_bytes,
            "agent_max_steps": self.agent_max_steps,
            "agent_max_tokens": self.agent_max_tokens,
            "agent_timeout_seconds": self.agent_timeout_seconds,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内单例。测试可用 get_settings.cache_clear() 重置。"""
    return Settings()  # type: ignore[call-arg]  # 由环境变量/`.env` 提供
