#!/bin/sh
# 容器启动入口：先跑数据库迁移，再启动应用。
#
# 为什么在启动时迁移：V1.0 是单后端实例，迁移耗时 <1s，省掉「忘了跑迁移导致
# 接口 500」这类事故。多实例/滚动升级时必须改成独立的 migrate job ——
# 那时同时启动的容器会争抢同一批 DDL（见 ROADMAP Day 29）。
#
# RUN_MIGRATIONS=false 可跳过（例如只起一个连生产库的调试容器）。
set -eu

if [ "${RUN_MIGRATIONS:-true}" != "false" ]; then
    echo "[entrypoint] applying database migrations ..."
    alembic upgrade head
    echo "[entrypoint] migrations up to date"
fi

# 仅初始化新账号，不让应用进程继承初始密码。
if [ -n "${SUPERADMIN_EMAIL:-}" ] || [ -n "${SUPERADMIN_PASSWORD:-}" ]; then
    python -m app.platform.superadmin bootstrap
fi
unset SUPERADMIN_EMAIL SUPERADMIN_PASSWORD SUPERADMIN_DISPLAY_NAME

exec "$@"
