# workers/ — 异步任务执行器

Celery worker 与后端**共用同一镜像**（`aifactory/backend`），只是启动命令不同：

```yaml
# docker-compose 中将来增加的服务
worker:
  image: aifactory/backend:${APP_VERSION}
  command: celery -A app.worker.app worker -Q q_agent,q_build,q_default -c 2 -l INFO
```

## 为什么不在 backend 里开线程池

- 构建镜像、跑测试是分钟级任务，阻塞 HTTP 进程会拖垮整个平台
- 需要「可重试 / 可超时 / 可观测」，Celery 直接提供，自研线程池要重写一遍
- worker 可独立重启与扩容，不影响 API 可用性

## 队列划分（ARCHITECTURE.md §6）

| 队列 | 并发 | 承载 |
|---|---|---|
| `q_agent` | 4 | LLM 调用、Agent 步骤 |
| `q_build` | 1 | docker build / 测试执行（吃 CPU，必须限 1） |
| `q_default` | 2 | 通知、清理、统计 |

## 待落地（Day 8–9）

- [ ] `app/worker/app.py` Celery 实例与队列路由
- [ ] 预算护栏装饰器：`max_steps / max_tokens / timeout`
- [ ] 孤儿运行恢复 `recover_orphans()`（Day 27）
- [ ] beat 定时任务：日志清理、指标采样

> 现在（Day 1）本目录为空，compose 里也还没有 worker 服务 —— 因为还没有任何异步任务。
> 加了会变成「起了个什么也不干的容器」，反而掩盖真实状态。
