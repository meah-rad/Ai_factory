# 沙箱镜像：Agent 命令的唯一执行环境。
# 基线镜像用本机已缓存的 python:3.12-slim-bookworm（构建时无需拉取）。
FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=UTC

# git 是工作区的核心工具（init / status / log / commit 都靠它）。
# 只装 git 与 CA 证书，不装编译工具链 —— 沙箱越小，攻击面越小。
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# uid 10001 与 backend 的 appuser 一致：共享的命名卷必须两边都能读写。
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin sandbox \
    && mkdir -p /workspaces \
    && chown -R sandbox:sandbox /workspaces /app

USER sandbox

EXPOSE 8100

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=6 \
    CMD python -c "import sys,urllib.request;\
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8100/health',timeout=3).status==200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]
