"""业务模块包（M01–M10）。

每个模块内部结构固定（ARCHITECTURE.md §4.1）：

    mXX_name/
    ├── api/       # FastAPI Router：只做协议转换
    ├── service/   # 业务规则 + 事务边界；跨模块唯一可调用入口
    ├── repo/      # 数据访问，对外不可见
    ├── models/    # 本模块拥有的表，对外不可见
    └── schemas/   # Pydantic DTO

跨模块调用禁令见 MODULES.md 附录。
"""
