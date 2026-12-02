# backend/

FastAPI 模块化单体后端。分层、依赖规则、事务边界见仓库根 `ARCHITECTURE.md` §4。

## 目录

```
backend/
├── Dockerfile
├── requirements.txt
├── .dockerignore
└── app/
    ├── main.py            # 应用装配（中间件 / 异常 / 路由）
    ├── core/              # 跨模块基础设施
    │   ├── config.py      # 配置，启动即校验（弱密钥拒绝启动）
    │   ├── db.py          # 异步引擎 / 会话 / 事务 / 探活
    │   ├── redis.py       # Redis 客户端 / 探活
    │   ├── logging.py     # JSON 日志 + request_id
    │   └── errors.py      # AppError 族 + 统一错误包
    ├── api/               # HTTP 适配层（只做协议转换）
    │   ├── router.py      # /api/v1 装配
    │   └── health.py      # 健康检查
    ├── modules/           # M01–M11，每个模块内部 api/service/repo/models/schemas
    └── platform/          # 编排器 / 模型路由 / Skill 运行时（跨模块能力）
```

## 本地开发（不走 Docker）

```bash
cd backend
python -m venv .venv
.venv/Scripts/activate          # Windows
pip install -r requirements.txt

# 需要能连到 postgres / redis，最省事的办法是只起这两个容器：
docker compose up -d postgres redis

set DATABASE_URL=postgresql+asyncpg://aif:<pass>@127.0.0.1:5432/aifactory
set SECRET_KEY=<openssl rand -hex 32>
uvicorn app.main:app --reload
```

## 约定提醒

- 新增接口：在 `modules/mXX/api/` 建 Router，再到 `api/router.py` 注册。
- 业务异常：继承 `core.errors.AppError`，`code` 必须在 `API_CONVENTIONS.md` §8 登记。
- 不要在 api 层写 `if` 业务判断、不要直接查库。
