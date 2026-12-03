# FastAPI 后端镜像
# 说明：不安装 curl —— 健康检查用 python stdlib 实现，减少镜像体积与构建期网络依赖

FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=UTC

WORKDIR /app

# 依赖单独一层，代码变更不会触发重装依赖
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 启动时先迁移再启动（见 docker-entrypoint.sh 注释）。CRLF 会让 /bin/sh 报
# "no such file or directory"，所以这里顺手归一一次换行符。
RUN sed -i 's/\r$//' /app/docker-entrypoint.sh && chmod +x /app/docker-entrypoint.sh

# 非 root 运行（安全基线）
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /workspaces \
    && chown -R appuser:appuser /app /workspaces
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=6 \
    CMD python -c "import sys,urllib.request;\
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3).status==200 else 1)"

ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
