"""HTTP 适配层。

铁律（ARCHITECTURE.md §4.2-5）：api 层只做「取参数 → 调 service → 转 DTO」，
不写业务判断、不直接访问数据库。
"""
