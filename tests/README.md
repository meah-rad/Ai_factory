# tests/ — 跨模块契约测试

模块内部的单元测试放在各自模块目录（`backend/app/modules/mXX/tests/`）。
**本目录只放跨模块的契约测试** —— 验证模块边界本身没被破坏。

## 计划中的测试

| 文件 | 验证什么 | 对应规则 |
|---|---|---|
| `test_layering.py` | 禁止跨模块 import repo/models | ARCHITECTURE §4.2 |
| `test_api_contract.py` | 接口响应形状符合 API_CONVENTIONS | API_CONVENTIONS §3 |
| `test_error_codes.py` | 抛出的 code 都在错误码表里登记 | API_CONVENTIONS §8 |
| `test_tenant_isolation.py` | 跨团队访问一律 404 | MODULES M01 验收 |
| `test_state_machine.py` | 非法状态迁移被拒绝 | ARCHITECTURE §5.2 |
| `test_e2e_pipeline.py` | 需求 → 发布全链路（Day 19） | ROADMAP Day 19 |

## 跑法（Day 2 起）

```bash
docker compose exec backend pytest /app/tests -v
```

> 现在（Day 1）本目录为空：还没有任何模块，也就没有可测的边界。
