# 一键自检（Windows PowerShell）

用法：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
```

> 本机只有 Windows PowerShell 5.1（没有 `pwsh` 7），所以入口统一写 `powershell`。
> 脚本文件必须是 **UTF-8 with BOM**：无 BOM 时 5.1 会按 GBK 解析中文注释并报出
> `Missing closing '}'` 之类的假语法错误。用编辑器改完请确认前三个字节是 `EF BB BF`：
>
> ```powershell
> [System.IO.File]::ReadAllBytes('scripts/check.ps1')[0..2] -join ','
> # 239,187,191
> ```

检查项：

1. docker compose 配置语法正确
2. 四个服务容器全部运行且 healthy
3. **文档一致性**：ADR-015 / ADR-016 文件存在、`MODULES.md` 含 M11 契约、
   `ARCHITECTURE.md` 已登记 ADR-16、架构/模块/接口/README/ROADMAP 中不再有 `M01–M10` 陈旧引用
4. `/health` 返回 200 且 database / redis 均为 ok
5. 前端首页返回 200

任何一项失败即以非 0 退出码结束，便于接 CI。

后续（Day 2 起）会再加一项 `check-i18n`：三个语言字典的 key 集合必须完全一致且无空值。
